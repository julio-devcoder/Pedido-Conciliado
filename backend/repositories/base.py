from __future__ import annotations

from typing import Protocol
from domain.models import (
    AuditEvent,
    BankTransaction,
    OrderLock,
    OutboxItem,
    PaymentIntent,
    PublicPayLink,
    ShopConfig,
)


class DuplicateRecordError(Exception):
    """Raised when a conditional write fails because the item already exists."""


class LockConflictError(Exception):
    """Raised when another transaction already holds the order lock."""

    def __init__(self, winning_txn_id: str) -> None:
        super().__init__(f"Order lock already held by transaction {winning_txn_id}")
        self.winning_txn_id = winning_txn_id


class LeaseActiveError(Exception):
    """Raised when another worker holds an active lease for the same transaction."""


class Repository(Protocol):
    # Shop config
    def get_shop_config(self, shop_domain: str) -> ShopConfig | None: ...
    def put_shop_config(self, config: ShopConfig) -> None: ...

    # Intents & correlation
    def get_intent(self, shop_domain: str, intent_id: str) -> PaymentIntent | None: ...
    def get_active_intent_for_order(self, shop_domain: str, order_gid: str) -> PaymentIntent | None: ...
    def list_intents_for_shop(self, shop_domain: str, limit: int = 100) -> list[PaymentIntent]: ...
    def save_intent(self, intent: PaymentIntent, set_active_for_order: bool = False) -> None: ...
    def map_provider_intent(self, api_key_id: str, provider_intent_id: str, shop_domain: str, intent_id: str) -> None: ...
    def lookup_provider_intent(self, api_key_id: str, provider_intent_id: str) -> tuple[str, str] | None: ...

    # Idempotent webhook ingestion + outbox atomic write
    def record_webhook_and_outbox(
        self,
        provider: str,
        event_id: str,
        txn: BankTransaction | None,
        outbox: OutboxItem | None,
    ) -> bool:
        """Atomically persist event dedup + optional txn + optional outbox.
        Returns True if newly persisted, False if event_id was already recorded.
        """
        ...

    # Transactions
    def get_transaction(self, provider: str, transaction_id: str) -> BankTransaction | None: ...
    def save_transaction(self, txn: BankTransaction) -> None: ...
    def list_transactions_for_shop(self, shop_domain: str, limit: int = 100) -> list[BankTransaction]: ...

    # Order lock (exactly one winning txn per order)
    def acquire_or_resume_order_lock(
        self, shop_domain: str, order_gid: str, txn_id: str, lease_expires_at: str
    ) -> OrderLock: ...
    def get_order_lock(self, shop_domain: str, order_gid: str) -> OrderLock | None: ...
    def update_order_lock(self, lock: OrderLock) -> None: ...

    # Public pay links (hashed tokens only)
    def save_public_link(self, link: PublicPayLink) -> None: ...
    def get_public_link(self, token_hash: str) -> PublicPayLink | None: ...

    # Outbox
    def list_pending_outbox(self, limit: int = 25) -> list[OutboxItem]: ...
    def mark_outbox_status(self, outbox_id: str, status: str) -> None: ...

    # Audit
    def append_audit(self, event: AuditEvent) -> None: ...
    def list_audits(self, shop_domain: str, limit: int = 50) -> list[AuditEvent]: ...

    # Rate limiting (sliding window counter)
    def check_and_increment_rate_limit(self, key: str, max_requests: int, window_seconds: int) -> bool: ...
