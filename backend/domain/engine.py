from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from adapters.pey import (
    PeyClient,
    PeyProviderError,
    PeyTimeoutError,
    WebhookSignatureError,
    verify_pey_webhook,
)
from adapters.queue import QueuePublishError, QueuePublisher
from adapters.shopify import (
    ShopifyAuthError,
    ShopifyClient,
    ShopifyTransientError,
    ShopifyUncertainOutcomeError,
    verify_shopify_webhook_hmac,
)
from domain.eligibility import evaluate_order_eligibility
from domain.models import (
    AuditEvent,
    BankTransaction,
    ExceptionCode,
    IntentChannel,
    IntentStatus,
    OrderSnapshot,
    OutboxItem,
    PaymentIntent,
    PublicPayLink,
    ReconciliationStatus,
    ShopConfig,
    TxnStatus,
    utc_now,
    utc_now_iso,
)
from domain.money import SUPPORTED_CURRENCY, MoneyValidationError, parse_to_cents
from domain.security import (
    generate_public_token,
    hash_public_token,
    mask_phone,
    sanitize_concept,
    sanitize_num_ref,
    validate_mx_phone,
)
from repositories.base import LeaseActiveError, LockConflictError, Repository


class DomainError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _is_expired(iso_timestamp: str, now: datetime | None = None) -> bool:
    if not iso_timestamp:
        return False
    current = now or utc_now()
    dt = datetime.fromisoformat(iso_timestamp.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return current >= dt


class PeyConnectEngine:
    """Single reconciliation & CoDi payment engine powering Commerce, Recover, and Social."""

    def __init__(
        self,
        repo: Repository,
        shopify: ShopifyClient,
        pey: PeyClient,
        queue: QueuePublisher,
    ) -> None:
        self.repo = repo
        self.shopify = shopify
        self.pey = pey
        self.queue = queue

    def _require_installed_shop(self, shop_domain: str) -> ShopConfig:
        cfg = self.repo.get_shop_config(shop_domain)
        if not cfg or not cfg.installed:
            raise DomainError(
                "SHOP_NOT_INSTALLED",
                "La tienda no está instalada o el acceso fue revocado.",
                status_code=403,
            )
        return cfg

    # ------------------------------------------------------------------
    # 1. Orders & Intent Creation (Admin)
    # ------------------------------------------------------------------
    def list_orders_with_eligibility(
        self, shop_domain: str, cursor: str | None = None, limit: int = 25
    ) -> dict[str, Any]:
        cfg = self._require_installed_shop(shop_domain)
        orders, next_cursor = self.shopify.list_orders(shop_domain, cursor=cursor, limit=limit)
        enriched = []
        for order in orders:
            elig = evaluate_order_eligibility(order, cfg.allowed_manual_methods)
            active_intent = self.repo.get_active_intent_for_order(shop_domain, order.order_gid)
            if active_intent and active_intent.status == IntentStatus.PENDING and _is_expired(active_intent.expires_at):
                active_intent.status = IntentStatus.EXPIRED
                self.repo.save_intent(active_intent, set_active_for_order=False)
            enriched.append(
                {
                    "orderGid": order.order_gid,
                    "orderName": order.order_name,
                    "outstandingCents": order.outstanding_cents,
                    "currency": order.currency,
                    "displayFinancialStatus": order.display_financial_status,
                    "cancelled": order.cancelled,
                    "paymentGatewayNames": order.payment_gateway_names,
                    "hasPendingAuthorization": order.has_pending_authorization,
                    "canMarkAsPaid": order.can_mark_as_paid,
                    "createdAt": order.created_at,
                    "channelHint": order.channel_hint,
                    "eligible": elig.eligible,
                    "ineligibleCode": elig.reason_code,
                    "ineligibleReason": elig.reason_message,
                    "activeIntent": self._serialize_intent(active_intent) if active_intent else None,
                }
            )
        return {"orders": enriched, "nextCursor": next_cursor}

    def create_or_reuse_intent(
        self,
        shop_domain: str,
        order_gid: str,
        channel: IntentChannel = IntentChannel.COMMERCE,
        idempotency_key: str = "",
        expiration_seconds: int = 900,
    ) -> PaymentIntent:
        cfg = self._require_installed_shop(shop_domain)

        # Always re-query live order from Shopify; never trust browser amount
        order = self.shopify.get_order(shop_domain, order_gid)
        if not order:
            raise DomainError("ORDER_NOT_FOUND", "Pedido no encontrado en esta tienda.", status_code=404)

        elig = evaluate_order_eligibility(order, cfg.allowed_manual_methods)
        if not elig.eligible:
            raise DomainError(
                elig.reason_code or "ORDER_NOT_ELIGIBLE",
                elig.reason_message or "El pedido no es elegible para cobro CoDi.",
                status_code=409,
            )

        # Check active intent for order (avoid duplicate QR on reload/retry)
        existing = self.repo.get_active_intent_for_order(shop_domain, order_gid)
        if existing:
            if existing.status == IntentStatus.PENDING and not _is_expired(existing.expires_at):
                if existing.amount_cents == order.outstanding_cents:
                    return existing
            elif existing.status == IntentStatus.CREATE_UNKNOWN:
                # Uncertain remote creation: do NOT blindly generate another QR
                return existing
            elif existing.status == IntentStatus.PENDING and _is_expired(existing.expires_at):
                existing.status = IntentStatus.EXPIRED
                self.repo.save_intent(existing, set_active_for_order=False)

        exp_seconds = max(360, int(expiration_seconds))
        expires_at = (utc_now() + timedelta(seconds=exp_seconds)).isoformat()
        intent_id = f"int_{uuid.uuid4().hex[:16]}"
        num_ref = sanitize_num_ref(order.order_name)
        shop_label = shop_domain.split(".")[0][:24]
        concept = sanitize_concept(shop_label, order.order_name)

        intent = PaymentIntent(
            intent_id=intent_id,
            shop_domain=shop_domain,
            order_gid=order.order_gid,
            order_name=order.order_name,
            amount_cents=order.outstanding_cents,
            currency=order.currency,
            status=IntentStatus.CREATING,
            channel=channel,
            pey_api_key_id=cfg.pey_api_key_id,
            pey_bank_account_id=cfg.pey_bank_account_id,
            num_ref=num_ref,
            concept=concept,
            expires_at=expires_at,
            idempotency_key=idempotency_key,
        )
        self.repo.save_intent(intent, set_active_for_order=True)

        try:
            qr = self.pey.create_codi_qr(
                amount_cents=intent.amount_cents,
                concept=concept,
                num_ref=num_ref,
                expiration_seconds=exp_seconds,
                bank_account_id=cfg.pey_bank_account_id or None,
                metadata={
                    "shopDomain": shop_domain,
                    "intentId": intent_id,
                    "orderName": order.order_name,
                    "channel": channel.value,
                },
                generate_image=False,
            )
        except PeyTimeoutError as exc:
            intent.status = IntentStatus.CREATE_UNKNOWN
            intent.exception_detail = str(exc)
            self.repo.save_intent(intent, set_active_for_order=True)
            self._audit(shop_domain, "INTENT_CREATE_UNKNOWN", f"Timeout creando QR para {order.order_name}", {"intentId": intent_id})
            raise DomainError(
                "PROVIDER_TIMEOUT",
                "Timeout al crear QR CoDi en Pey; estado incierto, verifica antes de reintentar.",
                status_code=503,
            ) from exc
        except PeyProviderError as exc:
            intent.status = IntentStatus.CANCELLED
            intent.exception_detail = str(exc)
            self.repo.save_intent(intent, set_active_for_order=False)
            raise DomainError("PROVIDER_ERROR", "No se pudo generar el QR CoDi en Pey.", status_code=502) from exc

        intent.codi_qr_id = qr.codi_qr_id
        intent.qr_string = qr.qr_string
        intent.qr_image = qr.qr_image
        intent.status = IntentStatus.PENDING
        self.repo.save_intent(intent, set_active_for_order=True)
        if cfg.pey_api_key_id:
            self.repo.map_provider_intent(cfg.pey_api_key_id, qr.codi_qr_id, shop_domain, intent_id)
        self.repo.map_provider_intent("*", qr.codi_qr_id, shop_domain, intent_id)
        self._audit(
            shop_domain,
            "INTENT_CREATED",
            f"QR CoDi creado para {order.order_name} ({channel.value})",
            {"intentId": intent_id, "codiQrId": qr.codi_qr_id, "amountCents": intent.amount_cents},
        )
        return intent

    # ------------------------------------------------------------------
    # 2. Public Share Link (Recover / Social) & Buyer Push
    # ------------------------------------------------------------------
    def create_public_share_link(
        self,
        shop_domain: str,
        intent_id: str,
        channel: IntentChannel = IntentChannel.RECOVER,
        ttl_seconds: int = 900,
    ) -> dict[str, Any]:
        cfg = self._require_installed_shop(shop_domain)
        if not cfg.public_pay_enabled:
            raise DomainError(
                "PUBLIC_PAY_DISABLED",
                "Los enlaces públicos de cobro están deshabilitados por política de tienda (G0).",
                status_code=403,
            )
        intent = self.repo.get_intent(shop_domain, intent_id)
        if not intent:
            raise DomainError("INTENT_NOT_FOUND", "Intención de cobro no encontrada.", status_code=404)
        if intent.reconciliation_status == ReconciliationStatus.RECONCILED:
            raise DomainError("ALREADY_RECONCILED", "Este pedido ya fue conciliado.", status_code=409)
        if _is_expired(intent.expires_at):
            raise DomainError("INTENT_EXPIRED", "La intención de cobro expiró; genera una nueva.", status_code=409)

        # Update channel if upgraded to recover/social
        if channel in {IntentChannel.RECOVER, IntentChannel.SOCIAL}:
            intent.channel = channel
            self.repo.save_intent(intent, set_active_for_order=False)

        raw_token, token_hash = generate_public_token()
        # Link expires no later than the intent itself
        link_exp = min(
            datetime.fromisoformat(intent.expires_at.replace("Z", "+00:00")),
            utc_now() + timedelta(seconds=max(300, ttl_seconds)),
        ).isoformat()
        link = PublicPayLink(
            token_hash=token_hash,
            shop_domain=shop_domain,
            intent_id=intent_id,
            channel=channel,
            expires_at=link_exp,
        )
        self.repo.save_public_link(link)
        self._audit(
            shop_domain,
            "PUBLIC_LINK_CREATED",
            f"Enlace de cobro generado para {intent.order_name} ({channel.value})",
            {"intentId": intent_id, "expiresAt": link_exp},
        )
        return {
            "token": raw_token,
            "path": f"/pay/{raw_token}",
            "expiresAt": link_exp,
            "channel": channel.value,
        }

    def get_public_pay_view(self, raw_token: str) -> dict[str, Any]:
        """Return strictly sanitized buyer payment view (no PII, no address, no email, no order list)."""
        if not raw_token or len(raw_token) < 20:
            raise DomainError("LINK_INVALID", "Enlace de pago inválido o expirado.", status_code=404)
        token_hash = hash_public_token(raw_token)
        link = self.repo.get_public_link(token_hash)
        if not link or link.revoked or _is_expired(link.expires_at):
            raise DomainError("LINK_EXPIRED", "El enlace de pago ha expirado. Solicita uno nuevo al comercio.", status_code=410)

        cfg = self.repo.get_shop_config(link.shop_domain)
        if not cfg or not cfg.installed or not cfg.public_pay_enabled:
            raise DomainError("LINK_UNAVAILABLE", "Enlace no disponible.", status_code=404)

        intent = self.repo.get_intent(link.shop_domain, link.intent_id)
        if not intent:
            raise DomainError("LINK_INVALID", "Enlace de pago no encontrado.", status_code=404)

        expired = _is_expired(intent.expires_at)
        effective_status = IntentStatus.EXPIRED.value if (expired and intent.status == IntentStatus.PENDING) else intent.status.value

        return {
            "storeName": link.shop_domain.replace(".myshopify.com", "").replace("-", " ").title(),
            "orderRef": intent.order_name,
            "numRef": intent.num_ref,
            "amountCents": intent.amount_cents,
            "currency": intent.currency,
            "intentStatus": effective_status,
            "reconciliationStatus": intent.reconciliation_status.value,
            "qrString": None if expired else intent.qr_string,
            "qrImage": None if expired else intent.qr_image,
            "expiresAt": intent.expires_at,
            "pushAvailable": not expired and intent.reconciliation_status == ReconciliationStatus.NOT_STARTED,
            "demoMode": cfg.demo_mode,
        }

    def request_public_push(
        self,
        raw_token: str,
        phone_number: str,
        consent_granted: bool,
        client_ip: str = "unknown",
    ) -> dict[str, Any]:
        if not consent_granted:
            raise DomainError(
                "CONSENT_REQUIRED",
                "Se requiere consentimiento explícito del comprador para enviar notificación Push CoDi.",
                status_code=400,
            )

        token_hash = hash_public_token(raw_token)
        # Rate limit by token (max 3 per 10 min) and by IP (max 10 per 10 min)
        if not self.repo.check_and_increment_rate_limit(f"push:tok:{token_hash[:16]}", max_requests=3, window_seconds=600):
            raise DomainError("RATE_LIMITED", "Demasiadas solicitudes Push para este enlace. Intenta más tarde.", status_code=429)
        if not self.repo.check_and_increment_rate_limit(f"push:ip:{client_ip}", max_requests=10, window_seconds=600):
            raise DomainError("RATE_LIMITED", "Demasiadas solicitudes desde esta red. Intenta más tarde.", status_code=429)

        link = self.repo.get_public_link(token_hash)
        if not link or link.revoked or _is_expired(link.expires_at):
            raise DomainError("LINK_EXPIRED", "El enlace de pago ha expirado.", status_code=410)

        cfg = self._require_installed_shop(link.shop_domain)
        if not cfg.public_pay_enabled:
            raise DomainError("PUBLIC_PAY_DISABLED", "Cobro público deshabilitado.", status_code=403)

        intent = self.repo.get_intent(link.shop_domain, link.intent_id)
        if not intent or _is_expired(intent.expires_at):
            raise DomainError("INTENT_EXPIRED", "La solicitud de cobro expiró.", status_code=409)
        if intent.reconciliation_status == ReconciliationStatus.RECONCILED:
            raise DomainError("ALREADY_RECONCILED", "Este pedido ya fue pagado.", status_code=409)

        try:
            clean_phone = validate_mx_phone(phone_number)
        except ValueError as exc:
            raise DomainError("INVALID_PHONE", str(exc), status_code=400) from exc

        try:
            push = self.pey.create_codi_push(
                amount_cents=intent.amount_cents,
                phone_number=clean_phone,
                concept=intent.concept,
                num_ref=intent.num_ref,
                expiration_seconds=600,
                bank_account_id=cfg.pey_bank_account_id or None,
                metadata={
                    "shopDomain": link.shop_domain,
                    "intentId": intent.intent_id,
                    "orderName": intent.order_name,
                },
            )
        except PeyProviderError as exc:
            raise DomainError("PROVIDER_ERROR", "No se pudo enviar la notificación Push CoDi.", status_code=502) from exc

        # Never persist raw phone number
        intent.push_transaction_id = push.transaction_id
        intent.push_codi_id = push.codi_id
        self.repo.save_intent(intent, set_active_for_order=False)
        if cfg.pey_api_key_id:
            self.repo.map_provider_intent(cfg.pey_api_key_id, push.transaction_id, link.shop_domain, intent.intent_id)
        self.repo.map_provider_intent("*", push.transaction_id, link.shop_domain, intent.intent_id)
        self._audit(
            link.shop_domain,
            "PUSH_SENT",
            f"Push CoDi enviado para {intent.order_name} ({mask_phone(clean_phone)})",
            {"intentId": intent.intent_id, "codiId": push.codi_id},
        )
        return {
            "sent": True,
            "maskedPhone": mask_phone(clean_phone),
            "codiId": push.codi_id,
        }

    # ------------------------------------------------------------------
    # 3. Pey Webhook Ingestion (Standard Webhooks + Durable Outbox)
    # ------------------------------------------------------------------
    def ingest_pey_webhook(
        self,
        raw_body: bytes,
        headers: dict[str, str],
        webhook_secret: str,
    ) -> dict[str, Any]:
        # Step 1: Verify cryptographic signature & timestamp BEFORE trusting body
        try:
            payload = verify_pey_webhook(raw_body, headers, webhook_secret)
        except WebhookSignatureError as exc:
            raise DomainError("INVALID_WEBHOOK_SIGNATURE", str(exc), status_code=401) from exc

        lowered = {k.lower(): v for k, v in headers.items()}
        event_id = lowered.get("webhook-id") or f"evt_{uuid.uuid4().hex}"
        event_type = str(payload.get("type", ""))

        if event_type not in {"codi.qr.payment_received", "codi.pn.payment_received"}:
            # Unknown event type: record durably for dedup/audit without side effects
            self.repo.record_webhook_and_outbox("pey", event_id, None, None)
            return {"accepted": True, "ignored": True, "reason": "UNKNOWN_EVENT_TYPE"}

        txn_id = str(payload.get("transactionId") or "").strip()
        api_key_id = str(payload.get("apiKeyId") or "").strip()
        bank_account_id = str(payload.get("bankAccountId") or "").strip()
        codi_qr_id = str(payload.get("codiQrId") or "").strip() or None
        num_ref = str(payload.get("numRef") or "")
        date_paid = int(payload.get("datePaid") or 0)
        currency = str(payload.get("currency") or SUPPORTED_CURRENCY).upper()

        if not txn_id:
            raise DomainError("INVALID_WEBHOOK_PAYLOAD", "Falta transactionId en webhook Pey.", status_code=400)

        try:
            amount_cents = parse_to_cents(payload.get("amount"), currency)
        except MoneyValidationError:
            # Keep invalid currency/amount as exception txn instead of dropping payment evidence
            amount_cents = -1

        # Correlate to (shop_domain, intent_id) via authoritative provider map (never trust metadata alone)
        mapping: tuple[str, str] | None = None
        if event_type == "codi.qr.payment_received" and codi_qr_id:
            mapping = self.repo.lookup_provider_intent(api_key_id, codi_qr_id) or self.repo.lookup_provider_intent("*", codi_qr_id)
        elif event_type == "codi.pn.payment_received":
            mapping = self.repo.lookup_provider_intent(api_key_id, txn_id) or self.repo.lookup_provider_intent("*", txn_id)

        shop_domain = mapping[0] if mapping else "uncorrelated"
        intent_id = mapping[1] if mapping else None
        order_gid: str | None = None
        if mapping:
            intent = self.repo.get_intent(shop_domain, intent_id)
            if intent:
                order_gid = intent.order_gid

        txn = BankTransaction(
            provider="pey",
            transaction_id=txn_id,
            shop_domain=shop_domain,
            intent_id=intent_id,
            order_gid=order_gid,
            amount_cents=amount_cents,
            currency=currency,
            event_type=event_type,
            codi_qr_id=codi_qr_id,
            api_key_id=api_key_id,
            bank_account_id=bank_account_id,
            num_ref=num_ref,
            date_paid=date_paid,
            status=TxnStatus.RECEIVED,
            reconciliation_status=ReconciliationStatus.NOT_STARTED,
        )

        outbox_id = f"obx_{uuid.uuid4().hex[:16]}"
        outbox = OutboxItem(
            outbox_id=outbox_id,
            action="RECONCILE_TXN",
            payload={"provider": "pey", "transactionId": txn_id, "outboxId": outbox_id},
            status="PENDING",
        )

        inserted = self.repo.record_webhook_and_outbox("pey", event_id, txn, outbox)
        if not inserted:
            return {"accepted": True, "duplicate": True, "transactionId": txn_id}

        # Best-effort immediate enqueue; if SQS fails, outbox remains PENDING for EventBridge recovery
        published = False
        try:
            self.queue.publish(outbox.payload)
            self.repo.mark_outbox_status(outbox_id, "PUBLISHED")
            published = True
        except QueuePublishError:
            published = False

        return {
            "accepted": True,
            "duplicate": False,
            "transactionId": txn_id,
            "enqueued": published,
            "outboxId": outbox_id,
        }

    # ------------------------------------------------------------------
    # 4. Critical Reconciliation Worker (Idempotent + Concurrency-Safe)
    # ------------------------------------------------------------------
    def reconcile_transaction(self, provider: str, transaction_id: str) -> BankTransaction:
        txn = self.repo.get_transaction(provider, transaction_id)
        if not txn:
            raise DomainError("TXN_NOT_FOUND", f"Transacción {transaction_id} no encontrada.", status_code=404)

        if txn.reconciliation_status == ReconciliationStatus.RECONCILED:
            return txn

        # 1. Correlation check
        if not txn.intent_id or txn.shop_domain == "uncorrelated":
            return self._mark_txn_exception(
                txn,
                None,
                ExceptionCode.UNCORRELATED_WEBHOOK,
                "Webhook recibido sin intención CoDi correlacionada.",
            )

        cfg = self.repo.get_shop_config(txn.shop_domain)
        if not cfg or not cfg.installed:
            return self._mark_txn_exception(
                txn,
                None,
                ExceptionCode.ORDER_NOT_ELIGIBLE,
                "La tienda fue desinstalada o revocada; se detuvo la conciliación.",
            )

        intent = self.repo.get_intent(txn.shop_domain, txn.intent_id)
        if not intent:
            return self._mark_txn_exception(
                txn,
                None,
                ExceptionCode.UNCORRELATED_WEBHOOK,
                "Intención vinculada no encontrada.",
            )

        # 2. Validate currency, account binding, and exact amount (centavos)
        if txn.currency != SUPPORTED_CURRENCY or txn.amount_cents <= 0:
            return self._mark_txn_exception(
                txn,
                intent,
                ExceptionCode.CURRENCY_UNSUPPORTED,
                f"Moneda o importe inválido ({txn.currency}).",
            )

        if cfg.pey_api_key_id and txn.api_key_id and txn.api_key_id != cfg.pey_api_key_id:
            return self._mark_txn_exception(
                txn,
                intent,
                ExceptionCode.ACCOUNT_MISMATCH,
                "La API Key del evento Pey no coincide con la tienda.",
            )

        if cfg.pey_bank_account_id and txn.bank_account_id and txn.bank_account_id != cfg.pey_bank_account_id:
            return self._mark_txn_exception(
                txn,
                intent,
                ExceptionCode.ACCOUNT_MISMATCH,
                "La cuenta bancaria destino no coincide con la configurada en la tienda.",
            )

        if txn.amount_cents != intent.amount_cents:
            return self._mark_txn_exception(
                txn,
                intent,
                ExceptionCode.AMOUNT_MISMATCH,
                f"Importe recibido ({txn.amount_cents} cts) distinto al saldo esperado ({intent.amount_cents} cts).",
            )

        # 3. Late payment check (record evidence, do NOT ignore or auto-credit)
        if intent.status == IntentStatus.EXPIRED or _is_expired(intent.expires_at):
            intent.status = IntentStatus.EXPIRED
            return self._mark_txn_exception(
                txn,
                intent,
                ExceptionCode.LATE_PAYMENT,
                "Pago recibido después de la expiración del QR CoDi; requiere revisión manual.",
            )

        # 4. Atomic Order Lock (exactly one winning transaction per order)
        lease_until = (utc_now() + timedelta(seconds=90)).isoformat()
        try:
            lock = self.repo.acquire_or_resume_order_lock(
                txn.shop_domain, intent.order_gid, txn.transaction_id, lease_until
            )
        except LockConflictError as exc:
            # Another transaction already won this order! Never overwrite winner.
            return self._mark_txn_exception(
                txn,
                None,  # Do NOT overwrite winning intent status
                ExceptionCode.DUPLICATE_PAYMENT,
                f"Pago duplicado detectado; el pedido ya está bloqueado por transacción {exc.winning_txn_id}.",
            )
        except LeaseActiveError as exc:
            # Same transaction already actively reconciling in another worker -> defer retry cleanly
            raise ShopifyTransientError("Conciliación en curso en otro worker; reintento diferido.") from exc

        if lock.status == ReconciliationStatus.RECONCILED:
            txn.status = TxnStatus.VERIFIED
            txn.reconciliation_status = ReconciliationStatus.RECONCILED
            self.repo.save_transaction(txn)
            return txn

        # 5. Re-query Shopify order right before mutating
        order = self.shopify.get_order(txn.shop_domain, intent.order_gid)
        if not order:
            lock.status = ReconciliationStatus.EXCEPTION
            self.repo.update_order_lock(lock)
            return self._mark_txn_exception(
                txn,
                intent,
                ExceptionCode.ORDER_NOT_ELIGIBLE,
                "Pedido no encontrado en Shopify al conciliar.",
            )

        # Special recovery case: previous attempt had timeout AFTER sending mutation
        if lock.status == ReconciliationStatus.UNKNOWN:
            if order.display_financial_status.upper() == "PAID":
                # Spec section 6: if PAID after uncertain timeout, mark exception (uncertain attribution)
                lock.status = ReconciliationStatus.EXCEPTION
                self.repo.update_order_lock(lock)
                return self._mark_txn_exception(
                    txn,
                    intent,
                    ExceptionCode.SHOPIFY_UNCERTAIN,
                    "El pedido aparece PAID tras timeout previo; verificar atribución manualmente antes de cerrar.",
                )

        if order.cancelled:
            lock.status = ReconciliationStatus.EXCEPTION
            self.repo.update_order_lock(lock)
            return self._mark_txn_exception(
                txn,
                intent,
                ExceptionCode.ORDER_CANCELLED,
                "El pedido fue cancelado en Shopify antes de conciliar.",
            )

        if order.display_financial_status.upper() == "PAID":
            lock.status = ReconciliationStatus.EXCEPTION
            self.repo.update_order_lock(lock)
            return self._mark_txn_exception(
                txn,
                intent,
                ExceptionCode.ORDER_ALREADY_PAID,
                "El pedido ya había sido marcado como PAID por otro medio.",
            )

        elig = evaluate_order_eligibility(order, cfg.allowed_manual_methods)
        if not elig.eligible:
            lock.status = ReconciliationStatus.EXCEPTION
            self.repo.update_order_lock(lock)
            return self._mark_txn_exception(
                txn,
                intent,
                ExceptionCode.ORDER_NOT_ELIGIBLE,
                elig.reason_message or "El pedido dejó de ser elegible en Shopify.",
            )

        if order.outstanding_cents != txn.amount_cents:
            lock.status = ReconciliationStatus.EXCEPTION
            self.repo.update_order_lock(lock)
            return self._mark_txn_exception(
                txn,
                intent,
                ExceptionCode.AMOUNT_MISMATCH,
                f"El saldo actual en Shopify ({order.outstanding_cents} cts) cambió respecto al pago ({txn.amount_cents} cts).",
            )

        # 6. Execute Shopify orderMarkAsPaid once under lock control
        try:
            res = self.shopify.mark_order_as_paid(txn.shop_domain, intent.order_gid)
        except ShopifyTransientError:
            txn.reconciliation_status = ReconciliationStatus.RETRYABLE
            lock.status = ReconciliationStatus.RETRYABLE
            self.repo.save_transaction(txn)
            self.repo.update_order_lock(lock)
            raise
        except ShopifyUncertainOutcomeError as exc:
            # Timeout AFTER sending mutation: keep winner lock, mark UNKNOWN, do NOT blind-retry
            txn.reconciliation_status = ReconciliationStatus.UNKNOWN
            txn.exception_code = ExceptionCode.SHOPIFY_UNCERTAIN.value
            txn.exception_detail = str(exc)
            lock.status = ReconciliationStatus.UNKNOWN
            intent.reconciliation_status = ReconciliationStatus.UNKNOWN
            intent.exception_code = ExceptionCode.SHOPIFY_UNCERTAIN.value
            intent.exception_detail = str(exc)
            self.repo.save_transaction(txn)
            self.repo.update_order_lock(lock)
            self.repo.save_intent(intent, set_active_for_order=False)
            self._audit(
                txn.shop_domain,
                "SHOPIFY_UNCERTAIN",
                f"Timeout incierto en orderMarkAsPaid para {intent.order_name}",
                {"transactionId": txn.transaction_id, "orderGid": intent.order_gid},
            )
            return txn

        if not res.success or res.user_errors:
            err_msg = "; ".join(str(e.get("message", "")) for e in (res.user_errors or [])) or "Error de Shopify"
            lock.status = ReconciliationStatus.EXCEPTION
            self.repo.update_order_lock(lock)
            return self._mark_txn_exception(
                txn,
                intent,
                ExceptionCode.SHOPIFY_USER_ERROR,
                f"Shopify devolvió userErrors: {err_msg}",
            )

        # 7. Persist reconciled state
        txn.status = TxnStatus.VERIFIED
        txn.reconciliation_status = ReconciliationStatus.RECONCILED
        txn.exception_code = None
        txn.exception_detail = None
        self.repo.save_transaction(txn)

        lock.status = ReconciliationStatus.RECONCILED
        self.repo.update_order_lock(lock)

        intent.reconciliation_status = ReconciliationStatus.RECONCILED
        intent.winning_txn_id = txn.transaction_id
        intent.exception_code = None
        intent.exception_detail = None
        self.repo.save_intent(intent, set_active_for_order=False)

        self._audit(
            txn.shop_domain,
            "ORDER_RECONCILED",
            f"Pedido {intent.order_name} conciliado con CoDi ({txn.transaction_id})",
            {
                "orderGid": intent.order_gid,
                "intentId": intent.intent_id,
                "transactionId": txn.transaction_id,
                "amountCents": txn.amount_cents,
                "channel": intent.channel.value,
            },
        )
        return txn

    # ------------------------------------------------------------------
    # 5. Outbox Recovery & Shopify Webhooks & Metrics
    # ------------------------------------------------------------------
    def dispatch_pending_outbox(self) -> int:
        pending = self.repo.list_pending_outbox(limit=25)
        dispatched = 0
        for item in pending:
            try:
                self.queue.publish(item.payload)
                self.repo.mark_outbox_status(item.outbox_id, "PUBLISHED")
                dispatched += 1
            except QueuePublishError:
                continue
        return dispatched

    def handle_shopify_webhook(
        self,
        topic: str,
        shop_domain: str,
        raw_body: bytes,
        hmac_header: str,
        client_secret: str,
    ) -> dict[str, Any]:
        if not verify_shopify_webhook_hmac(raw_body, hmac_header, client_secret):
            raise DomainError("INVALID_SHOPIFY_HMAC", "Firma HMAC de Shopify inválida.", status_code=401)

        if topic == "app/uninstalled":
            cfg = self.repo.get_shop_config(shop_domain)
            if cfg:
                cfg.installed = False
                cfg.public_pay_enabled = False
                self.repo.put_shop_config(cfg)
            self._audit(shop_domain, "APP_UNINSTALLED", "App desinstalada; acceso revocado.", {})
            return {"handled": True, "topic": topic}

        if topic == "orders/create":
            import json as _json

            payload = _json.loads(raw_body.decode("utf-8"))
            order_id = payload.get("admin_graphql_api_id") or (
                f"gid://shopify/Order/{payload['id']}" if payload.get("id") else ""
            )
            if not order_id:
                return {"handled": True, "topic": topic, "skipped": "MISSING_ORDER_ID"}
            try:
                intent = self.create_or_reuse_intent(
                    shop_domain=shop_domain,
                    order_gid=str(order_id),
                    channel=IntentChannel.COMMERCE,
                    idempotency_key=f"wh-order-create-{order_id}",
                )
                share = None
                cfg = self.repo.get_shop_config(shop_domain)
                if cfg and cfg.public_pay_enabled:
                    share = self.create_public_share_link(
                        shop_domain, intent.intent_id, channel=IntentChannel.COMMERCE
                    )
                return {
                    "handled": True,
                    "topic": topic,
                    "intentId": intent.intent_id,
                    "codiQrId": intent.codi_qr_id,
                    "payPath": share["path"] if share else None,
                }
            except DomainError as exc:
                # Non-eligible order (e.g. card payment) — audit cleanly and return 200 so Shopify doesn't retry
                self._audit(
                    shop_domain,
                    "ORDER_CREATE_SKIPPED",
                    f"Pedido {order_id} omitido en orders/create: {exc.code}",
                    {"orderGid": str(order_id), "reason": exc.message},
                )
                return {"handled": True, "topic": topic, "skipped": exc.code}

        self._audit(shop_domain, "SHOPIFY_WEBHOOK", f"Webhook Shopify recibido: {topic}", {})
        return {"handled": True, "topic": topic}

    def compute_metrics(self, shop_domain: str) -> dict[str, Any]:
        cfg = self._require_installed_shop(shop_domain)
        txns = self.repo.list_transactions_for_shop(shop_domain, limit=200)
        intents = self.repo.list_intents_for_shop(shop_domain, limit=200)
        intent_by_id = {i.intent_id: i for i in intents}

        verified_cents = sum(t.amount_cents for t in txns if t.status == TxnStatus.VERIFIED and t.amount_cents > 0)
        reconciled_txns = [t for t in txns if t.reconciliation_status == ReconciliationStatus.RECONCILED]
        reconciled_cents = sum(t.amount_cents for t in reconciled_txns if t.amount_cents > 0)
        exception_txns = [t for t in txns if t.status == TxnStatus.EXCEPTION or t.reconciliation_status == ReconciliationStatus.EXCEPTION]
        pending_intents = [
            i
            for i in intents
            if i.status == IntentStatus.PENDING
            and i.reconciliation_status == ReconciliationStatus.NOT_STARTED
            and not _is_expired(i.expires_at)
        ]
        recovered_count = sum(
            1
            for t in reconciled_txns
            if t.intent_id and intent_by_id.get(t.intent_id) and intent_by_id[t.intent_id].channel == IntentChannel.RECOVER
        )
        social_count = sum(
            1
            for t in reconciled_txns
            if t.intent_id and intent_by_id.get(t.intent_id) and intent_by_id[t.intent_id].channel == IntentChannel.SOCIAL
        )

        # Editable reference fee estimate (never promised as guaranteed savings)
        estimated_ref_fee_cents = (reconciled_cents * cfg.reference_fee_bps) // 10000

        return {
            "shopDomain": shop_domain,
            "demoMode": cfg.demo_mode,
            "verifiedAmountCents": verified_cents,
            "reconciledAmountCents": reconciled_cents,
            "reconciledOrdersCount": len(reconciled_txns),
            "pendingIntentsCount": len(pending_intents),
            "recoveredOrdersCount": recovered_count,
            "socialOrdersCount": social_count,
            "exceptionsCount": len(exception_txns),
            "referenceFeeBps": cfg.reference_fee_bps,
            "estimatedReferenceFeeCents": estimated_ref_fee_cents,
            "disclaimer": "Estimación basada en tasa de referencia editable; no sustituye costos de Shopify ni de tu banco.",
        }

    def list_exceptions(self, shop_domain: str) -> list[dict[str, Any]]:
        self._require_installed_shop(shop_domain)
        txns = self.repo.list_transactions_for_shop(shop_domain, limit=200)
        out = []
        for t in txns:
            if t.status == TxnStatus.EXCEPTION or t.reconciliation_status in {
                ReconciliationStatus.EXCEPTION,
                ReconciliationStatus.UNKNOWN,
            }:
                out.append(
                    {
                        "transactionId": t.transaction_id,
                        "intentId": t.intent_id,
                        "orderGid": t.order_gid,
                        "amountCents": t.amount_cents,
                        "currency": t.currency,
                        "eventType": t.event_type,
                        "exceptionCode": t.exception_code,
                        "exceptionDetail": t.exception_detail,
                        "createdAt": t.created_at,
                        "nextStep": "Revisar depósito bancario y estado en Shopify; resolver manualmente fuera de la app.",
                    }
                )
        return out

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _mark_txn_exception(
        self,
        txn: BankTransaction,
        intent: PaymentIntent | None,
        code: ExceptionCode,
        detail: str,
    ) -> BankTransaction:
        txn.status = TxnStatus.EXCEPTION
        txn.reconciliation_status = ReconciliationStatus.EXCEPTION
        txn.exception_code = code.value
        txn.exception_detail = detail
        self.repo.save_transaction(txn)

        if intent is not None:
            intent.reconciliation_status = ReconciliationStatus.EXCEPTION
            intent.exception_code = code.value
            intent.exception_detail = detail
            self.repo.save_intent(intent, set_active_for_order=False)

        if txn.shop_domain != "uncorrelated":
            self._audit(
                txn.shop_domain,
                code.value,
                detail,
                {
                    "transactionId": txn.transaction_id,
                    "intentId": txn.intent_id,
                    "orderGid": txn.order_gid,
                    "amountCents": txn.amount_cents,
                },
            )
        return txn

    def _audit(self, shop_domain: str, event_type: str, summary: str, details: dict[str, Any]) -> None:
        self.repo.append_audit(
            AuditEvent(
                shop_domain=shop_domain,
                event_id=uuid.uuid4().hex[:12],
                event_type=event_type,
                summary=summary,
                details=details,
            )
        )

    @staticmethod
    def _serialize_intent(intent: PaymentIntent) -> dict[str, Any]:
        return {
            "intentId": intent.intent_id,
            "orderGid": intent.order_gid,
            "orderName": intent.order_name,
            "amountCents": intent.amount_cents,
            "currency": intent.currency,
            "status": intent.status.value,
            "channel": intent.channel.value,
            "codiQrId": intent.codi_qr_id,
            "qrString": intent.qr_string,
            "numRef": intent.num_ref,
            "concept": intent.concept,
            "expiresAt": intent.expires_at,
            "reconciliationStatus": intent.reconciliation_status.value,
            "winningTxnId": intent.winning_txn_id,
            "exceptionCode": intent.exception_code,
            "exceptionDetail": intent.exception_detail,
            "createdAt": intent.created_at,
        }
