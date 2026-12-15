from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class IntentStatus(str, Enum):
    CREATING = "CREATING"
    PENDING = "PENDING"
    EXPIRED = "EXPIRED"
    CREATE_UNKNOWN = "CREATE_UNKNOWN"
    CANCELLED = "CANCELLED"


class TxnStatus(str, Enum):
    RECEIVED = "RECEIVED"
    VERIFIED = "VERIFIED"
    EXCEPTION = "EXCEPTION"


class ReconciliationStatus(str, Enum):
    NOT_STARTED = "NOT_STARTED"
    RECONCILING = "RECONCILING"
    RECONCILED = "RECONCILED"
    RETRYABLE = "RETRYABLE"
    UNKNOWN = "UNKNOWN"
    EXCEPTION = "EXCEPTION"


class ExceptionCode(str, Enum):
    AMOUNT_MISMATCH = "EXCEPTION_AMOUNT_MISMATCH"
    CURRENCY_UNSUPPORTED = "EXCEPTION_CURRENCY_UNSUPPORTED"
    ACCOUNT_MISMATCH = "EXCEPTION_ACCOUNT_MISMATCH"
    DUPLICATE_PAYMENT = "EXCEPTION_DUPLICATE"
    LATE_PAYMENT = "EXCEPTION_LATE_PAYMENT"
    ORDER_NOT_ELIGIBLE = "EXCEPTION_ORDER_NOT_ELIGIBLE"
    ORDER_ALREADY_PAID = "EXCEPTION_ORDER_ALREADY_PAID"
    ORDER_CANCELLED = "EXCEPTION_ORDER_CANCELLED"
    UNCORRELATED_WEBHOOK = "EXCEPTION_UNCORRELATED_WEBHOOK"
    SHOPIFY_UNCERTAIN = "EXCEPTION_SHOPIFY_UNCERTAIN"
    SHOPIFY_USER_ERROR = "EXCEPTION_SHOPIFY_USER_ERROR"


class IntentChannel(str, Enum):
    COMMERCE = "commerce"
    RECOVER = "recover"
    SOCIAL = "social"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    return utc_now().isoformat()


@dataclass
class ShopConfig:
    shop_domain: str
    installed: bool = True
    pey_api_key_id: str = ""
    pey_bank_account_id: str = ""
    allowed_manual_methods: list[str] = field(
        default_factory=lambda: ["Transferencia bancaria", "CoDi", "Bank Deposit"]
    )
    public_pay_enabled: bool = True
    demo_mode: bool = True
    reference_fee_bps: int = 360  # Editable reference fee (e.g. 3.60%) for merchant estimate only
    shopify_api_version: str = "2026-10"
    updated_at: str = field(default_factory=utc_now_iso)


@dataclass
class OrderSnapshot:
    shop_domain: str
    order_gid: str
    order_name: str
    outstanding_cents: int
    currency: str
    display_financial_status: str
    cancelled: bool
    payment_gateway_names: list[str]
    has_pending_authorization: bool = False
    can_mark_as_paid: bool = True
    created_at: str = ""
    channel_hint: str = "commerce"


@dataclass
class PaymentIntent:
    intent_id: str
    shop_domain: str
    order_gid: str
    order_name: str
    amount_cents: int
    currency: str
    status: IntentStatus
    channel: IntentChannel = IntentChannel.COMMERCE
    pey_api_key_id: str = ""
    pey_bank_account_id: str = ""
    codi_qr_id: str | None = None
    qr_string: str | None = None
    qr_image: str | None = None
    push_transaction_id: str | None = None
    push_codi_id: str | None = None
    num_ref: str = "0"
    concept: str = ""
    expires_at: str = ""
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    idempotency_key: str = ""
    reconciliation_status: ReconciliationStatus = ReconciliationStatus.NOT_STARTED
    winning_txn_id: str | None = None
    exception_code: str | None = None
    exception_detail: str | None = None


@dataclass
class BankTransaction:
    provider: str  # "pey"
    transaction_id: str
    shop_domain: str
    intent_id: str | None
    order_gid: str | None
    amount_cents: int
    currency: str
    event_type: str
    codi_qr_id: str | None = None
    api_key_id: str = ""
    bank_account_id: str = ""
    num_ref: str = ""
    date_paid: int = 0
    status: TxnStatus = TxnStatus.RECEIVED
    reconciliation_status: ReconciliationStatus = ReconciliationStatus.NOT_STARTED
    exception_code: str | None = None
    exception_detail: str | None = None
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)


@dataclass
class OrderLock:
    shop_domain: str
    order_gid: str
    winning_txn_id: str
    status: ReconciliationStatus
    version: int = 1
    lease_expires_at: str = ""
    updated_at: str = field(default_factory=utc_now_iso)


@dataclass
class PublicPayLink:
    token_hash: str
    shop_domain: str
    intent_id: str
    channel: IntentChannel
    expires_at: str
    revoked: bool = False
    created_at: str = field(default_factory=utc_now_iso)


@dataclass
class OutboxItem:
    outbox_id: str
    action: str  # "RECONCILE_TXN"
    payload: dict[str, Any]
    status: str = "PENDING"  # PENDING, PUBLISHED, DONE
    attempts: int = 0
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)


@dataclass
class AuditEvent:
    shop_domain: str
    event_id: str
    event_type: str
    summary: str
    details: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now_iso)
