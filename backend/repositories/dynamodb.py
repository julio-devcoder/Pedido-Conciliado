from __future__ import annotations

import json
import time
from dataclasses import asdict
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from domain.models import (
    AuditEvent,
    BankTransaction,
    IntentChannel,
    IntentStatus,
    OrderLock,
    OutboxItem,
    PaymentIntent,
    PublicPayLink,
    ReconciliationStatus,
    ShopConfig,
    TxnStatus,
    utc_now_iso,
)
from .base import LeaseActiveError, LockConflictError


def _strip_none(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v is not None}


class DynamoDBRepository:
    """Single-table DynamoDB repository following spec section 8."""

    def __init__(self, table_name: str, region_name: str | None = None) -> None:
        self._resource = boto3.resource("dynamodb", region_name=region_name)
        self._client = boto3.client("dynamodb", region_name=region_name)
        self._table_name = table_name
        self._table = self._resource.Table(table_name)

    def get_shop_config(self, shop_domain: str) -> ShopConfig | None:
        res = self._table.get_item(Key={"PK": f"SHOP#{shop_domain}", "SK": "CONFIG"})
        item = res.get("Item")
        if not item:
            return None
        return ShopConfig(
            shop_domain=item["shop_domain"],
            installed=bool(item.get("installed", True)),
            pey_api_key_id=item.get("pey_api_key_id", ""),
            pey_bank_account_id=item.get("pey_bank_account_id", ""),
            allowed_manual_methods=list(item.get("allowed_manual_methods", [])),
            public_pay_enabled=bool(item.get("public_pay_enabled", True)),
            demo_mode=bool(item.get("demo_mode", False)),
            reference_fee_bps=int(item.get("reference_fee_bps", 360)),
            shopify_api_version=item.get("shopify_api_version", "2026-10"),
            updated_at=item.get("updated_at", ""),
        )

    def put_shop_config(self, config: ShopConfig) -> None:
        config.updated_at = utc_now_iso()
        item = _strip_none(asdict(config))
        item["PK"] = f"SHOP#{config.shop_domain}"
        item["SK"] = "CONFIG"
        self._table.put_item(Item=item)

    def get_intent(self, shop_domain: str, intent_id: str) -> PaymentIntent | None:
        res = self._table.get_item(
            Key={"PK": f"SHOP#{shop_domain}", "SK": f"INTENT#{intent_id}"}
        )
        item = res.get("Item")
        return self._to_intent(item) if item else None

    def get_active_intent_for_order(self, shop_domain: str, order_gid: str) -> PaymentIntent | None:
        res = self._table.get_item(
            Key={"PK": f"SHOP#{shop_domain}", "SK": f"ORDER#{order_gid}"}
        )
        item = res.get("Item")
        if not item or not item.get("active_intent_id"):
            return None
        return self.get_intent(shop_domain, item["active_intent_id"])

    def list_intents_for_shop(self, shop_domain: str, limit: int = 100) -> list[PaymentIntent]:
        res = self._table.query(
            KeyConditionExpression=Key("PK").eq(f"SHOP#{shop_domain}")
            & Key("SK").begins_with("INTENT#"),
            Limit=limit,
        )
        items = [self._to_intent(it) for it in res.get("Items", [])]
        items.sort(key=lambda x: x.created_at, reverse=True)
        return items

    def save_intent(self, intent: PaymentIntent, set_active_for_order: bool = False) -> None:
        intent.updated_at = utc_now_iso()
        data = _strip_none(asdict(intent))
        data["status"] = intent.status.value
        data["channel"] = intent.channel.value
        data["reconciliation_status"] = intent.reconciliation_status.value
        data["PK"] = f"SHOP#{intent.shop_domain}"
        data["SK"] = f"INTENT#{intent.intent_id}"
        data["GSI1PK"] = f"SHOP#{intent.shop_domain}#INTENTS"
        data["GSI1SK"] = f"{intent.created_at}#{intent.intent_id}"
        self._table.put_item(Item=data)
        if set_active_for_order and intent.status in {
            IntentStatus.CREATING,
            IntentStatus.PENDING,
            IntentStatus.CREATE_UNKNOWN,
        }:
            self._table.put_item(
                Item={
                    "PK": f"SHOP#{intent.shop_domain}",
                    "SK": f"ORDER#{intent.order_gid}",
                    "active_intent_id": intent.intent_id,
                    "order_name": intent.order_name,
                    "amount_cents": intent.amount_cents,
                    "updated_at": intent.updated_at,
                }
            )

    def map_provider_intent(
        self, api_key_id: str, provider_intent_id: str, shop_domain: str, intent_id: str
    ) -> None:
        self._table.put_item(
            Item={
                "PK": f"PEY#{api_key_id}#{provider_intent_id}",
                "SK": "MAP",
                "shop_domain": shop_domain,
                "intent_id": intent_id,
                "updated_at": utc_now_iso(),
            }
        )

    def lookup_provider_intent(
        self, api_key_id: str, provider_intent_id: str
    ) -> tuple[str, str] | None:
        res = self._table.get_item(
            Key={"PK": f"PEY#{api_key_id}#{provider_intent_id}", "SK": "MAP"}
        )
        item = res.get("Item")
        if not item:
            return None
        return (item["shop_domain"], item["intent_id"])

    def record_webhook_and_outbox(
        self,
        provider: str,
        event_id: str,
        txn: BankTransaction | None,
        outbox: OutboxItem | None,
    ) -> bool:
        now = utc_now_iso()
        transact_items: list[dict[str, Any]] = [
            {
                "Put": {
                    "TableName": self._table_name,
                    "Item": {
                        "PK": {"S": f"EVENT#{provider}#{event_id}"},
                        "SK": {"S": "RECORD"},
                        "created_at": {"S": now},
                    },
                    "ConditionExpression": "attribute_not_exists(PK)",
                }
            }
        ]
        if txn is not None:
            transact_items.append(
                {
                    "Put": {
                        "TableName": self._table_name,
                        "Item": {
                            "PK": {"S": f"TXN#{txn.provider}#{txn.transaction_id}"},
                            "SK": {"S": "RECORD"},
                            "GSI1PK": {"S": f"SHOP#{txn.shop_domain}#TXNS"},
                            "GSI1SK": {"S": f"{txn.created_at}#{txn.transaction_id}"},
                            "payload_json": {"S": json.dumps(self._serialize_txn(txn))},
                        },
                        "ConditionExpression": "attribute_not_exists(PK)",
                    }
                }
            )
        if outbox is not None:
            transact_items.append(
                {
                    "Put": {
                        "TableName": self._table_name,
                        "Item": {
                            "PK": {"S": f"OUTBOX#{outbox.outbox_id}"},
                            "SK": {"S": "RECORD"},
                            "GSI1PK": {"S": "OUTBOX#PENDING"},
                            "GSI1SK": {"S": f"{outbox.created_at}#{outbox.outbox_id}"},
                            "outbox_id": {"S": outbox.outbox_id},
                            "action": {"S": outbox.action},
                            "status": {"S": outbox.status},
                            "payload_json": {"S": json.dumps(outbox.payload)},
                            "created_at": {"S": outbox.created_at},
                        },
                        "ConditionExpression": "attribute_not_exists(PK)",
                    }
                }
            )
        try:
            self._client.transact_write_items(TransactItems=transact_items)
            return True
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "TransactionCanceledException":
                return False
            raise

    def get_transaction(self, provider: str, transaction_id: str) -> BankTransaction | None:
        res = self._table.get_item(
            Key={"PK": f"TXN#{provider}#{transaction_id}", "SK": "RECORD"}
        )
        item = res.get("Item")
        if not item:
            return None
        return self._deserialize_txn(json.loads(item["payload_json"]))

    def save_transaction(self, txn: BankTransaction) -> None:
        txn.updated_at = utc_now_iso()
        self._table.put_item(
            Item={
                "PK": f"TXN#{txn.provider}#{txn.transaction_id}",
                "SK": "RECORD",
                "GSI1PK": f"SHOP#{txn.shop_domain}#TXNS",
                "GSI1SK": f"{txn.created_at}#{txn.transaction_id}",
                "payload_json": json.dumps(self._serialize_txn(txn)),
            }
        )

    def list_transactions_for_shop(self, shop_domain: str, limit: int = 100) -> list[BankTransaction]:
        res = self._table.query(
            IndexName="GSI1",
            KeyConditionExpression=Key("GSI1PK").eq(f"SHOP#{shop_domain}#TXNS"),
            ScanIndexForward=False,
            Limit=limit,
        )
        return [self._deserialize_txn(json.loads(it["payload_json"])) for it in res.get("Items", [])]

    def acquire_or_resume_order_lock(
        self, shop_domain: str, order_gid: str, txn_id: str, lease_expires_at: str
    ) -> OrderLock:
        now = utc_now_iso()
        pk = f"SHOP#{shop_domain}"
        sk = f"LOCK#{order_gid}"
        try:
            self._table.put_item(
                Item={
                    "PK": pk,
                    "SK": sk,
                    "shop_domain": shop_domain,
                    "order_gid": order_gid,
                    "winning_txn_id": txn_id,
                    "status": ReconciliationStatus.RECONCILING.value,
                    "version": 1,
                    "lease_expires_at": lease_expires_at,
                    "updated_at": now,
                },
                ConditionExpression="attribute_not_exists(PK)",
            )
            return OrderLock(
                shop_domain=shop_domain,
                order_gid=order_gid,
                winning_txn_id=txn_id,
                status=ReconciliationStatus.RECONCILING,
                version=1,
                lease_expires_at=lease_expires_at,
                updated_at=now,
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
            existing = self.get_order_lock(shop_domain, order_gid)
            if existing is None:
                raise
            if existing.winning_txn_id != txn_id:
                raise LockConflictError(existing.winning_txn_id) from exc
            if existing.status == ReconciliationStatus.RECONCILED:
                return existing
            next_status = (
                existing.status.value
                if existing.status == ReconciliationStatus.UNKNOWN
                else ReconciliationStatus.RECONCILING.value
            )
            next_version = existing.version + 1
            try:
                self._table.update_item(
                    Key={"PK": pk, "SK": sk},
                    UpdateExpression="SET lease_expires_at = :lease, #st = :next_st, version = :next_ver, updated_at = :now",
                    ConditionExpression="winning_txn_id = :txn AND version = :ver AND (#st <> :reconciling OR lease_expires_at <= :now)",
                    ExpressionAttributeNames={"#st": "status"},
                    ExpressionAttributeValues={
                        ":txn": txn_id,
                        ":ver": existing.version,
                        ":reconciling": ReconciliationStatus.RECONCILING.value,
                        ":now": now,
                        ":lease": lease_expires_at,
                        ":next_st": next_status,
                        ":next_ver": next_version,
                    },
                )
            except ClientError as update_exc:
                if update_exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                    raise LeaseActiveError(
                        "Another worker currently holds an active lease for this transaction."
                    ) from update_exc
                raise
            existing.lease_expires_at = lease_expires_at
            existing.status = ReconciliationStatus(next_status)
            existing.version = next_version
            existing.updated_at = now
            return existing

    def get_order_lock(self, shop_domain: str, order_gid: str) -> OrderLock | None:
        res = self._table.get_item(Key={"PK": f"SHOP#{shop_domain}", "SK": f"LOCK#{order_gid}"})
        item = res.get("Item")
        if not item:
            return None
        return OrderLock(
            shop_domain=item["shop_domain"],
            order_gid=item["order_gid"],
            winning_txn_id=item["winning_txn_id"],
            status=ReconciliationStatus(item["status"]),
            version=int(item.get("version", 1)),
            lease_expires_at=item.get("lease_expires_at", ""),
            updated_at=item.get("updated_at", ""),
        )

    def update_order_lock(self, lock: OrderLock) -> None:
        lock.updated_at = utc_now_iso()
        self._table.put_item(
            Item={
                "PK": f"SHOP#{lock.shop_domain}",
                "SK": f"LOCK#{lock.order_gid}",
                "shop_domain": lock.shop_domain,
                "order_gid": lock.order_gid,
                "winning_txn_id": lock.winning_txn_id,
                "status": lock.status.value,
                "version": lock.version,
                "lease_expires_at": lock.lease_expires_at,
                "updated_at": lock.updated_at,
            }
        )

    def save_public_link(self, link: PublicPayLink) -> None:
        self._table.put_item(
            Item={
                "PK": f"LINK#{link.token_hash}",
                "SK": "RECORD",
                "token_hash": link.token_hash,
                "shop_domain": link.shop_domain,
                "intent_id": link.intent_id,
                "channel": link.channel.value,
                "expires_at": link.expires_at,
                "revoked": link.revoked,
                "created_at": link.created_at,
            }
        )

    def get_public_link(self, token_hash: str) -> PublicPayLink | None:
        res = self._table.get_item(Key={"PK": f"LINK#{token_hash}", "SK": "RECORD"})
        item = res.get("Item")
        if not item:
            return None
        return PublicPayLink(
            token_hash=item["token_hash"],
            shop_domain=item["shop_domain"],
            intent_id=item["intent_id"],
            channel=IntentChannel(item.get("channel", "commerce")),
            expires_at=item["expires_at"],
            revoked=bool(item.get("revoked", False)),
            created_at=item.get("created_at", ""),
        )

    def list_pending_outbox(self, limit: int = 25) -> list[OutboxItem]:
        res = self._table.query(
            IndexName="GSI1",
            KeyConditionExpression=Key("GSI1PK").eq("OUTBOX#PENDING"),
            Limit=limit,
        )
        items: list[OutboxItem] = []
        for it in res.get("Items", []):
            items.append(
                OutboxItem(
                    outbox_id=it["outbox_id"],
                    action=it["action"],
                    payload=json.loads(it["payload_json"]),
                    status=it.get("status", "PENDING"),
                    attempts=int(it.get("attempts", 0)),
                    created_at=it.get("created_at", ""),
                )
            )
        return items

    def mark_outbox_status(self, outbox_id: str, status: str) -> None:
        self._table.update_item(
            Key={"PK": f"OUTBOX#{outbox_id}", "SK": "RECORD"},
            UpdateExpression="SET #s = :s, GSI1PK = :g, updated_at = :u",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={
                ":s": status,
                ":g": f"OUTBOX#{status}",
                ":u": utc_now_iso(),
            },
        )

    def append_audit(self, event: AuditEvent) -> None:
        self._table.put_item(
            Item={
                "PK": f"SHOP#{event.shop_domain}",
                "SK": f"AUDIT#{event.created_at}#{event.event_id}",
                "event_id": event.event_id,
                "event_type": event.event_type,
                "summary": event.summary,
                "details_json": json.dumps(event.details),
                "created_at": event.created_at,
            }
        )

    def list_audits(self, shop_domain: str, limit: int = 50) -> list[AuditEvent]:
        res = self._table.query(
            KeyConditionExpression=Key("PK").eq(f"SHOP#{shop_domain}")
            & Key("SK").begins_with("AUDIT#"),
            ScanIndexForward=False,
            Limit=limit,
        )
        return [
            AuditEvent(
                shop_domain=shop_domain,
                event_id=it["event_id"],
                event_type=it["event_type"],
                summary=it["summary"],
                details=json.loads(it.get("details_json", "{}")),
                created_at=it.get("created_at", ""),
            )
            for it in res.get("Items", [])
        ]

    def check_and_increment_rate_limit(
        self, key: str, max_requests: int, window_seconds: int
    ) -> bool:
        bucket = int(time.time() // window_seconds)
        pk = f"RATELIMIT#{key}#{bucket}"
        ttl = (bucket + 2) * window_seconds
        try:
            res = self._table.update_item(
                Key={"PK": pk, "SK": "COUNT"},
                UpdateExpression="ADD #c :one SET #ttl = :ttl",
                ExpressionAttributeNames={"#c": "count", "#ttl": "ttl"},
                ExpressionAttributeValues={":one": 1, ":ttl": ttl},
                ReturnValues="UPDATED_NEW",
            )
            count = int(res["Attributes"]["count"])
            return count <= max_requests
        except ClientError:
            return False

    @staticmethod
    def _to_intent(item: dict[str, Any]) -> PaymentIntent:
        return PaymentIntent(
            intent_id=item["intent_id"],
            shop_domain=item["shop_domain"],
            order_gid=item["order_gid"],
            order_name=item["order_name"],
            amount_cents=int(item["amount_cents"]),
            currency=item["currency"],
            status=IntentStatus(item["status"]),
            channel=IntentChannel(item.get("channel", "commerce")),
            pey_api_key_id=item.get("pey_api_key_id", ""),
            pey_bank_account_id=item.get("pey_bank_account_id", ""),
            codi_qr_id=item.get("codi_qr_id"),
            qr_string=item.get("qr_string"),
            qr_image=item.get("qr_image"),
            push_transaction_id=item.get("push_transaction_id"),
            push_codi_id=item.get("push_codi_id"),
            num_ref=item.get("num_ref", "0"),
            concept=item.get("concept", ""),
            expires_at=item.get("expires_at", ""),
            created_at=item.get("created_at", ""),
            updated_at=item.get("updated_at", ""),
            idempotency_key=item.get("idempotency_key", ""),
            reconciliation_status=ReconciliationStatus(
                item.get("reconciliation_status", ReconciliationStatus.NOT_STARTED.value)
            ),
            winning_txn_id=item.get("winning_txn_id"),
            exception_code=item.get("exception_code"),
            exception_detail=item.get("exception_detail"),
        )

    @staticmethod
    def _serialize_txn(txn: BankTransaction) -> dict[str, Any]:
        d = asdict(txn)
        d["status"] = txn.status.value
        d["reconciliation_status"] = txn.reconciliation_status.value
        return d

    @staticmethod
    def _deserialize_txn(d: dict[str, Any]) -> BankTransaction:
        return BankTransaction(
            provider=d["provider"],
            transaction_id=d["transaction_id"],
            shop_domain=d["shop_domain"],
            intent_id=d.get("intent_id"),
            order_gid=d.get("order_gid"),
            amount_cents=int(d["amount_cents"]),
            currency=d["currency"],
            event_type=d["event_type"],
            codi_qr_id=d.get("codi_qr_id"),
            api_key_id=d.get("api_key_id", ""),
            bank_account_id=d.get("bank_account_id", ""),
            num_ref=d.get("num_ref", ""),
            date_paid=int(d.get("date_paid", 0)),
            status=TxnStatus(d.get("status", TxnStatus.RECEIVED.value)),
            reconciliation_status=ReconciliationStatus(
                d.get("reconciliation_status", ReconciliationStatus.NOT_STARTED.value)
            ),
            exception_code=d.get("exception_code"),
            exception_detail=d.get("exception_detail"),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
        )
