from __future__ import annotations

import copy
import threading
import time
from dataclasses import asdict
from domain.models import (
    AuditEvent,
    BankTransaction,
    IntentStatus,
    OrderLock,
    OutboxItem,
    PaymentIntent,
    PublicPayLink,
    ReconciliationStatus,
    ShopConfig,
    utc_now_iso,
)
from .base import LeaseActiveError, LockConflictError


class InMemoryRepository:
    """Thread-safe in-memory repository with strict conditional semantics for tests and demo mode."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._shops: dict[str, ShopConfig] = {}
        self._intents: dict[tuple[str, str], PaymentIntent] = {}
        self._active_order_intent: dict[tuple[str, str], str] = {}
        self._provider_map: dict[tuple[str, str], tuple[str, str]] = {}
        self._events: set[tuple[str, str]] = set()
        self._txns: dict[tuple[str, str], BankTransaction] = {}
        self._order_locks: dict[tuple[str, str], OrderLock] = {}
        self._links: dict[str, PublicPayLink] = {}
        self._outbox: dict[str, OutboxItem] = {}
        self._audits: dict[str, list[AuditEvent]] = {}
        self._rate_limits: dict[str, list[float]] = {}

    def get_shop_config(self, shop_domain: str) -> ShopConfig | None:
        with self._lock:
            cfg = self._shops.get(shop_domain)
            return copy.deepcopy(cfg) if cfg else None

    def put_shop_config(self, config: ShopConfig) -> None:
        with self._lock:
            config.updated_at = utc_now_iso()
            self._shops[config.shop_domain] = copy.deepcopy(config)

    def get_intent(self, shop_domain: str, intent_id: str) -> PaymentIntent | None:
        with self._lock:
            item = self._intents.get((shop_domain, intent_id))
            return copy.deepcopy(item) if item else None

    def get_active_intent_for_order(self, shop_domain: str, order_gid: str) -> PaymentIntent | None:
        with self._lock:
            intent_id = self._active_order_intent.get((shop_domain, order_gid))
            if not intent_id:
                return None
            intent = self._intents.get((shop_domain, intent_id))
            if not intent:
                return None
            return copy.deepcopy(intent)

    def list_intents_for_shop(self, shop_domain: str, limit: int = 100) -> list[PaymentIntent]:
        with self._lock:
            items = [
                copy.deepcopy(v)
                for (sd, _), v in self._intents.items()
                if sd == shop_domain
            ]
            items.sort(key=lambda x: x.created_at, reverse=True)
            return items[:limit]

    def save_intent(self, intent: PaymentIntent, set_active_for_order: bool = False) -> None:
        with self._lock:
            intent.updated_at = utc_now_iso()
            self._intents[(intent.shop_domain, intent.intent_id)] = copy.deepcopy(intent)
            if set_active_for_order and intent.status in {
                IntentStatus.CREATING,
                IntentStatus.PENDING,
                IntentStatus.CREATE_UNKNOWN,
            }:
                self._active_order_intent[(intent.shop_domain, intent.order_gid)] = intent.intent_id

    def map_provider_intent(
        self, api_key_id: str, provider_intent_id: str, shop_domain: str, intent_id: str
    ) -> None:
        with self._lock:
            self._provider_map[(api_key_id, provider_intent_id)] = (shop_domain, intent_id)

    def lookup_provider_intent(
        self, api_key_id: str, provider_intent_id: str
    ) -> tuple[str, str] | None:
        with self._lock:
            return self._provider_map.get((api_key_id, provider_intent_id))

    def record_webhook_and_outbox(
        self,
        provider: str,
        event_id: str,
        txn: BankTransaction | None,
        outbox: OutboxItem | None,
    ) -> bool:
        with self._lock:
            key = (provider, event_id)
            if key in self._events:
                return False
            self._events.add(key)
            if txn is not None:
                txn_key = (txn.provider, txn.transaction_id)
                if txn_key not in self._txns:
                    self._txns[txn_key] = copy.deepcopy(txn)
            if outbox is not None:
                self._outbox[outbox.outbox_id] = copy.deepcopy(outbox)
            return True

    def get_transaction(self, provider: str, transaction_id: str) -> BankTransaction | None:
        with self._lock:
            item = self._txns.get((provider, transaction_id))
            return copy.deepcopy(item) if item else None

    def save_transaction(self, txn: BankTransaction) -> None:
        with self._lock:
            txn.updated_at = utc_now_iso()
            self._txns[(txn.provider, txn.transaction_id)] = copy.deepcopy(txn)

    def list_transactions_for_shop(self, shop_domain: str, limit: int = 100) -> list[BankTransaction]:
        with self._lock:
            items = [
                copy.deepcopy(v)
                for v in self._txns.values()
                if v.shop_domain == shop_domain
            ]
            items.sort(key=lambda x: x.created_at, reverse=True)
            return items[:limit]

    def acquire_or_resume_order_lock(
        self, shop_domain: str, order_gid: str, txn_id: str, lease_expires_at: str
    ) -> OrderLock:
        with self._lock:
            key = (shop_domain, order_gid)
            existing = self._order_locks.get(key)
            if existing is None:
                new_lock = OrderLock(
                    shop_domain=shop_domain,
                    order_gid=order_gid,
                    winning_txn_id=txn_id,
                    status=ReconciliationStatus.RECONCILING,
                    version=1,
                    lease_expires_at=lease_expires_at,
                )
                self._order_locks[key] = copy.deepcopy(new_lock)
                return new_lock
            if existing.winning_txn_id != txn_id:
                raise LockConflictError(existing.winning_txn_id)
            if existing.status == ReconciliationStatus.RECONCILED:
                return copy.deepcopy(existing)
            now = utc_now_iso()
            if (
                existing.status == ReconciliationStatus.RECONCILING
                and existing.lease_expires_at
                and existing.lease_expires_at > now
            ):
                raise LeaseActiveError(f"Active lease held for {txn_id} until {existing.lease_expires_at}")
            # Same txn resuming durable state after expiry, RETRYABLE, or UNKNOWN
            existing.lease_expires_at = lease_expires_at
            if existing.status != ReconciliationStatus.UNKNOWN:
                existing.status = ReconciliationStatus.RECONCILING
            existing.version += 1
            existing.updated_at = now
            self._order_locks[key] = copy.deepcopy(existing)
            return copy.deepcopy(existing)

    def get_order_lock(self, shop_domain: str, order_gid: str) -> OrderLock | None:
        with self._lock:
            item = self._order_locks.get((shop_domain, order_gid))
            return copy.deepcopy(item) if item else None

    def update_order_lock(self, lock: OrderLock) -> None:
        with self._lock:
            lock.updated_at = utc_now_iso()
            self._order_locks[(lock.shop_domain, lock.order_gid)] = copy.deepcopy(lock)

    def save_public_link(self, link: PublicPayLink) -> None:
        with self._lock:
            self._links[link.token_hash] = copy.deepcopy(link)

    def get_public_link(self, token_hash: str) -> PublicPayLink | None:
        with self._lock:
            item = self._links.get(token_hash)
            return copy.deepcopy(item) if item else None

    def list_pending_outbox(self, limit: int = 25) -> list[OutboxItem]:
        with self._lock:
            items = [
                copy.deepcopy(v)
                for v in self._outbox.values()
                if v.status == "PENDING"
            ]
            items.sort(key=lambda x: x.created_at)
            return items[:limit]

    def mark_outbox_status(self, outbox_id: str, status: str) -> None:
        with self._lock:
            item = self._outbox.get(outbox_id)
            if item:
                item.status = status
                item.attempts += 1
                item.updated_at = utc_now_iso()

    def append_audit(self, event: AuditEvent) -> None:
        with self._lock:
            self._audits.setdefault(event.shop_domain, []).append(copy.deepcopy(event))

    def list_audits(self, shop_domain: str, limit: int = 50) -> list[AuditEvent]:
        with self._lock:
            items = list(self._audits.get(shop_domain, []))
            items.sort(key=lambda x: x.created_at, reverse=True)
            return copy.deepcopy(items[:limit])

    def check_and_increment_rate_limit(
        self, key: str, max_requests: int, window_seconds: int
    ) -> bool:
        with self._lock:
            now = time.time()
            cutoff = now - window_seconds
            bucket = [t for t in self._rate_limits.get(key, []) if t > cutoff]
            if len(bucket) >= max_requests:
                self._rate_limits[key] = bucket
                return False
            bucket.append(now)
            self._rate_limits[key] = bucket
            return True
