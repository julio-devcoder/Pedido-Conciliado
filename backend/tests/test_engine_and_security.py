from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from standardwebhooks.webhooks import Webhook

from adapters.pey import MockPeyClient
from adapters.queue import InMemoryQueuePublisher
from adapters.shopify import MockShopifyClient, ShopifyTransientError
from domain.engine import DomainError, PeyConnectEngine
from domain.models import (
    ExceptionCode,
    IntentChannel,
    IntentStatus,
    OrderSnapshot,
    ReconciliationStatus,
    ShopConfig,
    TxnStatus,
    utc_now,
)
from domain.money import MoneyValidationError, cents_to_mxn_str, parse_to_cents
from handlers.api import handle_api_request
from handlers.runtime import AppRuntime
from handlers.webhook import handle_webhook_request
from repositories.memory import InMemoryRepository

SHOP_A = "tienda-a.myshopify.com"
SHOP_B = "tienda-b.myshopify.com"
PEY_KEY_ID = "01TESTKEYA2026"
BANK_ACC_ID = "01TESTBANKA2026"
WEBHOOK_SECRET = "whsec_dGVzdF9zZWNyZXRfZm9yX3BleV9jb25uZWN0XzIwMjY="
SHOPIFY_CLIENT_ID = "test-client-id"
SHOPIFY_CLIENT_SECRET = "test-shopify-secret-key-2026"


def _make_order(
    shop: str = SHOP_A,
    order_gid: str = "gid://shopify/Order/1001",
    order_name: str = "#1001",
    amount_cents: int = 15000,
    currency: str = "MXN",
    status: str = "PENDING",
    cancelled: bool = False,
    gateways: list[str] | None = None,
    pending_auth: bool = False,
    can_mark: bool = True,
) -> OrderSnapshot:
    return OrderSnapshot(
        shop_domain=shop,
        order_gid=order_gid,
        order_name=order_name,
        outstanding_cents=amount_cents,
        currency=currency,
        display_financial_status=status,
        cancelled=cancelled,
        payment_gateway_names=gateways if gateways is not None else ["CoDi"],
        has_pending_authorization=pending_auth,
        can_mark_as_paid=can_mark,
        created_at="2026-12-15T12:00:00+00:00",
    )


def _sign_pey_webhook(
    payload: dict,
    *,
    secret: str = WEBHOOK_SECRET,
    msg_id: str = "msg_001",
    timestamp: int | None = None,
) -> tuple[bytes, dict[str, str]]:
    ts = timestamp if timestamp is not None else int(time.time())
    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    body_str = json.dumps(payload, separators=(",", ":"))
    wh = Webhook(secret)
    sig = wh.sign(msg_id, dt, body_str)
    headers = {
        "webhook-id": msg_id,
        "webhook-timestamp": str(ts),
        "webhook-signature": sig,
    }
    return body_str.encode("utf-8"), headers


def _make_shopify_jwt(shop: str, secret: str = SHOPIFY_CLIENT_SECRET, aud: str = SHOPIFY_CLIENT_ID, exp_offset: int = 300) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "iss": f"https://{shop}/admin",
            "dest": f"https://{shop}",
            "aud": aud,
            "sub": "12345",
            "exp": now + exp_offset,
            "iat": now,
        },
        secret,
        algorithm="HS256",
    )


@pytest.fixture
def env():
    repo = InMemoryRepository()
    repo.put_shop_config(
        ShopConfig(
            shop_domain=SHOP_A,
            installed=True,
            pey_api_key_id=PEY_KEY_ID,
            pey_bank_account_id=BANK_ACC_ID,
            allowed_manual_methods=["CoDi", "Transferencia bancaria"],
            public_pay_enabled=True,
            demo_mode=False,
        )
    )
    repo.put_shop_config(
        ShopConfig(
            shop_domain=SHOP_B,
            installed=True,
            pey_api_key_id="01TESTKEYB2026",
            pey_bank_account_id="01TESTBANKB2026",
            allowed_manual_methods=["CoDi"],
            public_pay_enabled=True,
            demo_mode=False,
        )
    )
    shopify = MockShopifyClient([_make_order(SHOP_A), _make_order(SHOP_B, "gid://shopify/Order/2001", "#2001")])
    pey = MockPeyClient()
    queue = InMemoryQueuePublisher()
    engine = PeyConnectEngine(repo=repo, shopify=shopify, pey=pey, queue=queue)
    rt = AppRuntime(
        engine=engine,
        repo=repo,
        shopify=shopify,
        pey=pey,
        queue=queue,
        shopify_client_id=SHOPIFY_CLIENT_ID,
        shopify_client_secret=SHOPIFY_CLIENT_SECRET,
        pey_webhook_secret=WEBHOOK_SECRET,
        demo_mode=False,
    )
    return rt


# ------------------------------------------------------------------
# Money validation
# ------------------------------------------------------------------
def test_money_strict_cents_parsing():
    assert parse_to_cents("150.50", "MXN") == 15050
    assert parse_to_cents(0.01, "MXN") == 1
    assert cents_to_mxn_str(15050) == "150.50"
    with pytest.raises(MoneyValidationError):
        parse_to_cents("10.005", "MXN")
    with pytest.raises(MoneyValidationError):
        parse_to_cents("10.00", "USD")
    with pytest.raises(MoneyValidationError):
        parse_to_cents("-5.00", "MXN")


# ------------------------------------------------------------------
# Case 1: Invalid Pey signature or timestamp outside window -> reject, zero effects
# ------------------------------------------------------------------
def test_invalid_pey_signature_and_stale_timestamp(env: AppRuntime):
    intent = env.engine.create_or_reuse_intent(SHOP_A, "gid://shopify/Order/1001")
    payload = {
        "type": "codi.qr.payment_received",
        "amount": 150,
        "apiKeyId": PEY_KEY_ID,
        "bankAccountId": BANK_ACC_ID,
        "codiQrId": intent.codi_qr_id,
        "transactionId": "txn_bad_sig",
    }
    raw, headers = _sign_pey_webhook(payload, msg_id="msg_bad_sig")
    headers["webhook-signature"] = "v1,invalidSignatureBase64=="

    with pytest.raises(DomainError) as exc:
        env.engine.ingest_pey_webhook(raw, headers, WEBHOOK_SECRET)
    assert exc.value.status_code == 401
    assert env.repo.get_transaction("pey", "txn_bad_sig") is None
    assert len(env.queue.messages) == 0

    # Stale timestamp (15 minutes old -> outside Standard Webhooks 5 min tolerance)
    raw_old, headers_old = _sign_pey_webhook(payload, msg_id="msg_old", timestamp=int(time.time()) - 900)
    with pytest.raises(DomainError) as exc2:
        env.engine.ingest_pey_webhook(raw_old, headers_old, WEBHOOK_SECRET)
    assert exc2.value.status_code == 401
    assert len(env.queue.messages) == 0


# ------------------------------------------------------------------
# Case 2 & 3: Valid signature + exact amount -> 1 reconciliation; replay -> zero double effect
# ------------------------------------------------------------------
def test_happy_path_qr_and_webhook_replay(env: AppRuntime):
    intent = env.engine.create_or_reuse_intent(SHOP_A, "gid://shopify/Order/1001", channel=IntentChannel.RECOVER)
    payload = {
        "type": "codi.qr.payment_received",
        "amount": 150,
        "apiKeyId": PEY_KEY_ID,
        "bankAccountId": BANK_ACC_ID,
        "codiQrId": intent.codi_qr_id,
        "transactionId": "txn_happy_001",
        "numRef": intent.num_ref,
        "datePaid": int(time.time()),
    }
    raw, headers = _sign_pey_webhook(payload, msg_id="msg_happy_001")
    res1 = env.engine.ingest_pey_webhook(raw, headers, WEBHOOK_SECRET)
    assert res1["accepted"] is True
    assert res1["duplicate"] is False
    assert len(env.queue.messages) == 1

    # Replay identical webhook
    res2 = env.engine.ingest_pey_webhook(raw, headers, WEBHOOK_SECRET)
    assert res2["duplicate"] is True
    assert len(env.queue.messages) == 1

    # Reconcile worker
    txn = env.engine.reconcile_transaction("pey", "txn_happy_001")
    assert txn.status == TxnStatus.VERIFIED
    assert txn.reconciliation_status == ReconciliationStatus.RECONCILED
    assert len(env.shopify.mark_paid_calls) == 1
    assert env.shopify.get_order(SHOP_A, "gid://shopify/Order/1001").display_financial_status == "PAID"

    # Re-running worker is idempotent
    txn_again = env.engine.reconcile_transaction("pey", "txn_happy_001")
    assert txn_again.reconciliation_status == ReconciliationStatus.RECONCILED
    assert len(env.shopify.mark_paid_calls) == 1

    metrics = env.engine.compute_metrics(SHOP_A)
    assert metrics["reconciledAmountCents"] == 15000
    assert metrics["reconciledOrdersCount"] == 1
    assert metrics["recoveredOrdersCount"] == 1


# ------------------------------------------------------------------
# Case 4: Two distinct txns for same QR/order in parallel -> 1 winner, 1 EXCEPTION_DUPLICATE
# ------------------------------------------------------------------
def test_parallel_duplicate_transactions_single_winner(env: AppRuntime):
    intent = env.engine.create_or_reuse_intent(SHOP_A, "gid://shopify/Order/1001")
    for idx, tid in enumerate(["txn_par_1", "txn_par_2"]):
        raw, hdrs = _sign_pey_webhook(
            {
                "type": "codi.qr.payment_received",
                "amount": 150,
                "apiKeyId": PEY_KEY_ID,
                "bankAccountId": BANK_ACC_ID,
                "codiQrId": intent.codi_qr_id,
                "transactionId": tid,
            },
            msg_id=f"msg_par_{idx}",
        )
        env.engine.ingest_pey_webhook(raw, hdrs, WEBHOOK_SECRET)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(env.engine.reconcile_transaction, "pey", "txn_par_1")
        f2 = pool.submit(env.engine.reconcile_transaction, "pey", "txn_par_2")
        results = [f1.result(), f2.result()]

    statuses = sorted(r.reconciliation_status.value for r in results)
    assert statuses == [ReconciliationStatus.EXCEPTION.value, ReconciliationStatus.RECONCILED.value]
    exc_txn = [r for r in results if r.reconciliation_status == ReconciliationStatus.EXCEPTION][0]
    assert exc_txn.exception_code == ExceptionCode.DUPLICATE_PAYMENT.value
    assert len(env.shopify.mark_paid_calls) == 1


# ------------------------------------------------------------------
# Case 5: Amount mismatch, wrong currency, wrong bank account -> exception, no mutation
# ------------------------------------------------------------------
def test_amount_and_account_mismatch_rejected(env: AppRuntime):
    intent = env.engine.create_or_reuse_intent(SHOP_A, "gid://shopify/Order/1001")

    # Wrong amount (149.99 instead of 150.00)
    raw1, hdr1 = _sign_pey_webhook(
        {
            "type": "codi.qr.payment_received",
            "amount": 149.99,
            "apiKeyId": PEY_KEY_ID,
            "bankAccountId": BANK_ACC_ID,
            "codiQrId": intent.codi_qr_id,
            "transactionId": "txn_underpaid",
        },
        msg_id="msg_underpaid",
    )
    env.engine.ingest_pey_webhook(raw1, hdr1, WEBHOOK_SECRET)
    t1 = env.engine.reconcile_transaction("pey", "txn_underpaid")
    assert t1.exception_code == ExceptionCode.AMOUNT_MISMATCH.value
    assert len(env.shopify.mark_paid_calls) == 0

    # Wrong bankAccountId
    raw2, hdr2 = _sign_pey_webhook(
        {
            "type": "codi.qr.payment_received",
            "amount": 150,
            "apiKeyId": PEY_KEY_ID,
            "bankAccountId": "01WRONGACCOUNT",
            "codiQrId": intent.codi_qr_id,
            "transactionId": "txn_wrong_acc",
        },
        msg_id="msg_wrong_acc",
    )
    env.engine.ingest_pey_webhook(raw2, hdr2, WEBHOOK_SECRET)
    t2 = env.engine.reconcile_transaction("pey", "txn_wrong_acc")
    assert t2.exception_code == ExceptionCode.ACCOUNT_MISMATCH.value
    assert len(env.shopify.mark_paid_calls) == 0


# ------------------------------------------------------------------
# Case 6: Expired QR + late payment -> recorded as EXCEPTION_LATE_PAYMENT, not ignored
# ------------------------------------------------------------------
def test_late_payment_after_qr_expiration(env: AppRuntime):
    intent = env.engine.create_or_reuse_intent(SHOP_A, "gid://shopify/Order/1001")
    # Force expiry in the past
    intent.expires_at = (utc_now() - timedelta(minutes=5)).isoformat()
    env.repo.save_intent(intent)

    raw, hdr = _sign_pey_webhook(
        {
            "type": "codi.qr.payment_received",
            "amount": 150,
            "apiKeyId": PEY_KEY_ID,
            "bankAccountId": BANK_ACC_ID,
            "codiQrId": intent.codi_qr_id,
            "transactionId": "txn_late_01",
        },
        msg_id="msg_late_01",
    )
    env.engine.ingest_pey_webhook(raw, hdr, WEBHOOK_SECRET)
    t = env.engine.reconcile_transaction("pey", "txn_late_01")
    assert t.exception_code == ExceptionCode.LATE_PAYMENT.value
    assert len(env.shopify.mark_paid_calls) == 0


# ------------------------------------------------------------------
# Case 7: Cancelled / already paid / pending auth order -> no mutation, exception
# ------------------------------------------------------------------
def test_cancelled_order_before_reconciliation(env: AppRuntime):
    intent = env.engine.create_or_reuse_intent(SHOP_A, "gid://shopify/Order/1001")
    # Order gets cancelled on Shopify before payment arrives
    env.shopify.orders[(SHOP_A, "gid://shopify/Order/1001")].cancelled = True

    raw, hdr = _sign_pey_webhook(
        {
            "type": "codi.qr.payment_received",
            "amount": 150,
            "apiKeyId": PEY_KEY_ID,
            "bankAccountId": BANK_ACC_ID,
            "codiQrId": intent.codi_qr_id,
            "transactionId": "txn_cancelled",
        },
        msg_id="msg_cancelled",
    )
    env.engine.ingest_pey_webhook(raw, hdr, WEBHOOK_SECRET)
    t = env.engine.reconcile_transaction("pey", "txn_cancelled")
    assert t.exception_code == ExceptionCode.ORDER_CANCELLED.value
    assert len(env.shopify.mark_paid_calls) == 0


# ------------------------------------------------------------------
# Case 8: Shopify timeout before effect vs timeout AFTER remote effect
# ------------------------------------------------------------------
def test_shopify_timeout_before_and_after_effect(env: AppRuntime):
    intent = env.engine.create_or_reuse_intent(SHOP_A, "gid://shopify/Order/1001")
    raw, hdr = _sign_pey_webhook(
        {
            "type": "codi.qr.payment_received",
            "amount": 150,
            "apiKeyId": PEY_KEY_ID,
            "bankAccountId": BANK_ACC_ID,
            "codiQrId": intent.codi_qr_id,
            "transactionId": "txn_timeout",
        },
        msg_id="msg_timeout",
    )
    env.engine.ingest_pey_webhook(raw, hdr, WEBHOOK_SECRET)

    # Timeout BEFORE effect -> raises transient error so SQS retries
    env.shopify.next_mark_paid_timeout_before_effect = True
    with pytest.raises(ShopifyTransientError):
        env.engine.reconcile_transaction("pey", "txn_timeout")
    assert env.repo.get_transaction("pey", "txn_timeout").reconciliation_status == ReconciliationStatus.RETRYABLE

    # Next attempt: timeout AFTER remote effect -> marks UNKNOWN (does NOT release lock)
    env.shopify.next_mark_paid_timeout_after_effect = True
    t_uncertain = env.engine.reconcile_transaction("pey", "txn_timeout")
    assert t_uncertain.reconciliation_status == ReconciliationStatus.UNKNOWN
    assert env.repo.get_order_lock(SHOP_A, "gid://shopify/Order/1001").winning_txn_id == "txn_timeout"

    # Re-verification sees order is PAID while lock is UNKNOWN -> flags EXCEPTION_SHOPIFY_UNCERTAIN (no blind retry!)
    t_after = env.engine.reconcile_transaction("pey", "txn_timeout")
    assert t_after.exception_code == ExceptionCode.SHOPIFY_UNCERTAIN.value


# ------------------------------------------------------------------
# Case 9: Crash between DB persistence and SQS publish -> outbox recovers
# ------------------------------------------------------------------
def test_outbox_recovers_after_sqs_publish_failure(env: AppRuntime):
    intent = env.engine.create_or_reuse_intent(SHOP_A, "gid://shopify/Order/1001")
    env.queue.fail_next = True

    raw, hdr = _sign_pey_webhook(
        {
            "type": "codi.qr.payment_received",
            "amount": 150,
            "apiKeyId": PEY_KEY_ID,
            "bankAccountId": BANK_ACC_ID,
            "codiQrId": intent.codi_qr_id,
            "transactionId": "txn_outbox_01",
        },
        msg_id="msg_outbox_01",
    )
    res = env.engine.ingest_pey_webhook(raw, hdr, WEBHOOK_SECRET)
    assert res["accepted"] is True
    assert res["enqueued"] is False
    assert len(env.queue.messages) == 0
    assert len(env.repo.list_pending_outbox()) == 1

    # EventBridge outbox dispatcher runs and recovers
    dispatched = env.engine.dispatch_pending_outbox()
    assert dispatched == 1
    assert len(env.queue.messages) == 1
    assert len(env.repo.list_pending_outbox()) == 0


# ------------------------------------------------------------------
# Case 10: GraphQL HTTP 200 with userErrors -> no false success
# ------------------------------------------------------------------
def test_graphql_user_errors_not_false_success(env: AppRuntime):
    intent = env.engine.create_or_reuse_intent(SHOP_A, "gid://shopify/Order/1001")
    env.shopify.next_mark_paid_user_errors = [{"field": ["id"], "message": "Missing mark_orders_as_paid permission"}]

    raw, hdr = _sign_pey_webhook(
        {
            "type": "codi.qr.payment_received",
            "amount": 150,
            "apiKeyId": PEY_KEY_ID,
            "bankAccountId": BANK_ACC_ID,
            "codiQrId": intent.codi_qr_id,
            "transactionId": "txn_uerr",
        },
        msg_id="msg_uerr",
    )
    env.engine.ingest_pey_webhook(raw, hdr, WEBHOOK_SECRET)
    t = env.engine.reconcile_transaction("pey", "txn_uerr")
    assert t.reconciliation_status == ReconciliationStatus.EXCEPTION
    assert t.exception_code == ExceptionCode.SHOPIFY_USER_ERROR.value


# ------------------------------------------------------------------
# Case 11: Invalid JWT & cross-tenant isolation (tenant A cannot read tenant B)
# ------------------------------------------------------------------
def test_jwt_auth_and_tenant_isolation(env: AppRuntime):
    intent_b = env.engine.create_or_reuse_intent(SHOP_B, "gid://shopify/Order/2001")

    # Invalid JWT -> 401
    resp_unauth = handle_api_request(
        {
            "requestContext": {"http": {"method": "GET"}},
            "rawPath": "/api/orders",
            "headers": {"authorization": "Bearer bad.jwt.token"},
        },
        env,
    )
    assert resp_unauth["statusCode"] == 401

    # Tenant A JWT trying to read Tenant B's intent -> 404 (no leakage)
    jwt_a = _make_shopify_jwt(SHOP_A)
    resp_cross = handle_api_request(
        {
            "requestContext": {"http": {"method": "GET"}},
            "rawPath": f"/api/intents/{intent_b.intent_id}",
            "headers": {"authorization": f"Bearer {jwt_a}"},
        },
        env,
    )
    assert resp_cross["statusCode"] == 404


# ------------------------------------------------------------------
# Case 12: Public token expired/invalid & Push consent/rate limit
# ------------------------------------------------------------------
def test_public_link_security_and_push_rate_limit(env: AppRuntime):
    intent = env.engine.create_or_reuse_intent(SHOP_A, "gid://shopify/Order/1001")
    share = env.engine.create_public_share_link(SHOP_A, intent.intent_id, channel=IntentChannel.RECOVER)
    token = share["token"]

    view = env.engine.get_public_pay_view(token)
    assert view["amountCents"] == 15000
    assert "email" not in view and "address" not in view

    # Missing consent -> 400
    with pytest.raises(DomainError) as exc_consent:
        env.engine.request_public_push(token, "5512345678", consent_granted=False, client_ip="1.2.3.4")
    assert exc_consent.value.status_code == 400

    # Valid Push calls up to rate limit (3 per token), 4th -> 429
    for _ in range(3):
        res = env.engine.request_public_push(token, "5512345678", consent_granted=True, client_ip="1.2.3.4")
        assert res["sent"] is True
        assert res["maskedPhone"] == "******5678"

    with pytest.raises(DomainError) as exc_rl:
        env.engine.request_public_push(token, "5512345678", consent_granted=True, client_ip="1.2.3.4")
    assert exc_rl.value.status_code == 429

    # Guessed token -> 404
    with pytest.raises(DomainError) as exc_bad:
        env.engine.get_public_pay_view("invalid-short")
    assert exc_bad.value.status_code == 404


# ------------------------------------------------------------------
# Case 13: App uninstall webhook revokes access & stops actions
# ------------------------------------------------------------------
def test_shopify_uninstall_revokes_shop(env: AppRuntime):
    raw = json.dumps({"id": 123, "domain": SHOP_A}).encode("utf-8")
    digest = base64.b64encode(
        hmac.new(SHOPIFY_CLIENT_SECRET.encode("utf-8"), raw, hashlib.sha256).digest()
    ).decode("utf-8")

    resp = handle_webhook_request(
        {
            "rawPath": "/webhooks/shopify",
            "headers": {
                "x-shopify-topic": "app/uninstalled",
                "x-shopify-shop-domain": SHOP_A,
                "x-shopify-hmac-sha256": digest,
            },
            "body": raw.decode("utf-8"),
        },
        env,
    )
    assert resp["statusCode"] == 200
    assert env.repo.get_shop_config(SHOP_A).installed is False

    with pytest.raises(DomainError) as exc:
        env.engine.create_or_reuse_intent(SHOP_A, "gid://shopify/Order/1001")
    assert exc.value.status_code == 403


# ------------------------------------------------------------------
# Case 14, 15, 16: Intent reuse on reload, unknown event, base64 webhook body
# ------------------------------------------------------------------
def test_intent_reuse_unknown_event_and_base64_webhook(env: AppRuntime):
    i1 = env.engine.create_or_reuse_intent(SHOP_A, "gid://shopify/Order/1001")
    i2 = env.engine.create_or_reuse_intent(SHOP_A, "gid://shopify/Order/1001")
    assert i1.intent_id == i2.intent_id
    assert len(env.pey.qr_calls) == 1

    # Unknown webhook event delivered base64-encoded by API Gateway
    raw, hdrs = _sign_pey_webhook({"type": "codi.unknown.event", "id": "x"}, msg_id="msg_unk")
    resp = handle_webhook_request(
        {
            "rawPath": "/webhooks/pey",
            "headers": hdrs,
            "body": base64.b64encode(raw).decode("ascii"),
            "isBase64Encoded": True,
        },
        env,
    )
    assert resp["statusCode"] == 200
    assert json.loads(resp["body"])["ignored"] is True


def test_shopify_orders_create_webhook_auto_creates_intent(env: AppRuntime):
    # Eligible manual order -> auto-creates QR CoDi intent + public pay link
    eligible_body = json.dumps({"admin_graphql_api_id": "gid://shopify/Order/1001"}).encode("utf-8")
    eligible_hmac = base64.b64encode(
        hmac.new(SHOPIFY_CLIENT_SECRET.encode("utf-8"), eligible_body, hashlib.sha256).digest()
    ).decode("utf-8")

    resp = handle_webhook_request(
        {
            "rawPath": "/webhooks/shopify",
            "headers": {
                "x-shopify-topic": "orders/create",
                "x-shopify-shop-domain": SHOP_A,
                "x-shopify-hmac-sha256": eligible_hmac,
            },
            "body": eligible_body.decode("utf-8"),
        },
        env,
    )
    assert resp["statusCode"] == 200
    data = json.loads(resp["body"])
    assert data["handled"] is True
    assert data["intentId"]
    assert data["codiQrId"]
    assert data["payPath"].startswith("/pay/")

    # Non-eligible card order -> cleanly skipped with 200 so Shopify does not retry
    env.shopify.add_order(
        _make_order(
            SHOP_A,
            order_gid="gid://shopify/Order/1002",
            order_name="#1002",
            gateways=["Shopify Payments"],
            pending_auth=True,
            can_mark=False,
        )
    )
    card_body = json.dumps({"id": 1002}).encode("utf-8")
    card_hmac = base64.b64encode(
        hmac.new(SHOPIFY_CLIENT_SECRET.encode("utf-8"), card_body, hashlib.sha256).digest()
    ).decode("utf-8")

    resp2 = handle_webhook_request(
        {
            "rawPath": "/webhooks/shopify",
            "headers": {
                "x-shopify-topic": "orders/create",
                "x-shopify-shop-domain": SHOP_A,
                "x-shopify-hmac-sha256": card_hmac,
            },
            "body": card_body.decode("utf-8"),
        },
        env,
    )
    assert resp2["statusCode"] == 200
    data2 = json.loads(resp2["body"])
    assert data2["skipped"] == "PENDING_AUTHORIZATION"


def test_webhook_correlates_when_shop_pey_api_key_id_is_empty(env: AppRuntime):
    cfg = env.repo.get_shop_config(SHOP_A)
    cfg.pey_api_key_id = ""
    env.repo.put_shop_config(cfg)

    intent = env.engine.create_or_reuse_intent(SHOP_A, "gid://shopify/Order/1001")
    raw, headers = _sign_pey_webhook(
        {
            "type": "codi.qr.payment_received",
            "amount": 150,
            "apiKeyId": "01RUNTIMEKEYFROMPEY",
            "bankAccountId": BANK_ACC_ID,
            "codiQrId": intent.codi_qr_id,
            "transactionId": "txn_empty_keyid_001",
        },
        msg_id="msg_empty_keyid_001",
    )
    res = env.engine.ingest_pey_webhook(raw, headers, WEBHOOK_SECRET)
    assert res["accepted"] is True
    txn = env.engine.reconcile_transaction("pey", "txn_empty_keyid_001")
    assert txn.reconciliation_status == ReconciliationStatus.RECONCILED


def test_same_transaction_parallel_workers_single_mark_paid(env: AppRuntime):
    intent = env.engine.create_or_reuse_intent(SHOP_A, "gid://shopify/Order/1001")
    raw, headers = _sign_pey_webhook(
        {
            "type": "codi.qr.payment_received",
            "amount": 150,
            "apiKeyId": PEY_KEY_ID,
            "bankAccountId": BANK_ACC_ID,
            "codiQrId": intent.codi_qr_id,
            "transactionId": "txn_same_race_001",
        },
        msg_id="msg_same_race_001",
    )
    env.engine.ingest_pey_webhook(raw, headers, WEBHOOK_SECRET)

    original_mark = env.shopify.mark_order_as_paid

    def slow_mark(shop_domain: str, order_gid: str):
        time.sleep(0.15)
        return original_mark(shop_domain, order_gid)

    env.shopify.mark_order_as_paid = slow_mark

    def run_worker():
        try:
            return ("OK", env.engine.reconcile_transaction("pey", "txn_same_race_001").reconciliation_status.value)
        except ShopifyTransientError:
            return ("DEFERRED", None)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(run_worker)
        f2 = pool.submit(run_worker)
        outcomes = [f1.result(), f2.result()]

    assert len(env.shopify.mark_paid_calls) == 1
    assert ("OK", "RECONCILED") in outcomes
    assert all(o in {("OK", "RECONCILED"), ("DEFERRED", None)} for o in outcomes)
