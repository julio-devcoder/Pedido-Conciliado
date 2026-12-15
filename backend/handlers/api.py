from __future__ import annotations

import base64
import hmac
import json
import os
import time
import urllib.parse
import uuid
from datetime import datetime, timezone
from typing import Any

from standardwebhooks.webhooks import Webhook

from adapters.shopify import ShopifyAuthError, verify_shopify_session_jwt
from domain.engine import DomainError
from domain.models import IntentChannel
from domain.money import cents_to_pey_amount
from handlers.runtime import AppRuntime, DEMO_SHOP_DOMAIN, get_runtime


def _json_response(
    status_code: int,
    body: dict[str, Any],
    *,
    is_public_pay: bool = False,
) -> dict[str, Any]:
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store, no-cache, must-revalidate",
        "X-Content-Type-Options": "nosniff",
    }
    if is_public_pay:
        headers["Referrer-Policy"] = "no-referrer"
    return {
        "statusCode": status_code,
        "headers": headers,
        "body": json.dumps(body, ensure_ascii=False),
    }


def _error_response(status_code: int, code: str, message: str, request_id: str) -> dict[str, Any]:
    return _json_response(
        status_code,
        {"code": code, "message": message, "requestId": request_id},
    )


def _parse_json_body(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    if not raw.strip():
        return {}
    return json.loads(raw)


def _authenticate_admin(event: dict[str, Any], rt: AppRuntime) -> str:
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    auth = headers.get("authorization", "")
    if auth.startswith("Bearer "):
        token = auth[7:].strip()
        # Allow explicit demo token ONLY when DEMO_MODE is active
        if rt.demo_mode and token == "demo-session-token":
            return DEMO_SHOP_DOMAIN
        # Allow configured standalone admin access token (for live CloudFront dashboard / jury demo)
        if rt.admin_access_token and hmac.compare_digest(token, rt.admin_access_token):
            return rt.active_shop_domain
        return verify_shopify_session_jwt(token, rt.shopify_client_secret, rt.shopify_client_id)
    raise ShopifyAuthError("Falta token de sesión Shopify (Authorization: Bearer <jwt>).")


def handle_api_request(event: dict[str, Any], rt: AppRuntime) -> dict[str, Any]:
    request_id = (event.get("requestContext") or {}).get("requestId") or uuid.uuid4().hex[:12]
    http_ctx = (event.get("requestContext") or {}).get("http") or {}
    method = str(http_ctx.get("method") or event.get("httpMethod") or "GET").upper()
    raw_path = str(event.get("rawPath") or event.get("path") or "/")
    path_params = event.get("pathParameters") or {}
    query_params = event.get("queryStringParameters") or {}
    client_ip = str(http_ctx.get("sourceIp") or "unknown")

    try:
        # 1. Public health check (no internal details)
        if method == "GET" and raw_path == "/health":
            return _json_response(200, {"status": "ok", "service": "pey-connect"})

        # 2. Public buyer payment view (limited opaque token)
        if method == "GET" and raw_path.startswith("/api/public/pay/"):
            token = path_params.get("token") or raw_path.split("/api/public/pay/", 1)[1].split("/")[0]
            data = rt.engine.get_public_pay_view(token)
            return _json_response(200, data, is_public_pay=True)

        # 3. Public buyer Push request (token + rate limit + explicit consent)
        if method == "POST" and raw_path.startswith("/api/public/pay/") and raw_path.endswith("/push"):
            token = path_params.get("token") or raw_path.split("/api/public/pay/", 1)[1].rsplit("/push", 1)[0]
            body = _parse_json_body(event)
            data = rt.engine.request_public_push(
                raw_token=token,
                phone_number=str(body.get("phoneNumber") or ""),
                consent_granted=bool(body.get("consentGranted", False)),
                client_ip=client_ip,
            )
            return _json_response(200, data, is_public_pay=True)

        # 4. Authenticated Admin Routes
        shop_domain = _authenticate_admin(event, rt)

        if method == "GET" and raw_path == "/api/config":
            cfg = rt.repo.get_shop_config(shop_domain)
            if not cfg:
                return _error_response(404, "SHOP_NOT_FOUND", "Tienda no configurada.", request_id)
            return _json_response(
                200,
                {
                    "shopDomain": cfg.shop_domain,
                    "installed": cfg.installed,
                    "peyApiKeyId": cfg.pey_api_key_id[:8] + "..." if cfg.pey_api_key_id else "",
                    "peyBankAccountId": cfg.pey_bank_account_id[:8] + "..." if cfg.pey_bank_account_id else "",
                    "allowedManualMethods": cfg.allowed_manual_methods,
                    "publicPayEnabled": cfg.public_pay_enabled,
                    "demoMode": cfg.demo_mode,
                    "livePeyEnabled": rt.live_pey_enabled,
                    "liveShopifyEnabled": rt.live_shopify_enabled,
                    "referenceFeeBps": cfg.reference_fee_bps,
                    "shopifyApiVersion": cfg.shopify_api_version,
                },
            )

        if method == "GET" and raw_path == "/api/orders":
            cursor = query_params.get("cursor")
            limit = min(50, max(1, int(query_params.get("limit", "25"))))
            data = rt.engine.list_orders_with_eligibility(shop_domain, cursor=cursor, limit=limit)
            return _json_response(200, data)

        if method == "POST" and raw_path.startswith("/api/orders/") and raw_path.endswith("/intents"):
            raw_id = path_params.get("id") or raw_path.split("/api/orders/", 1)[1].rsplit("/intents", 1)[0]
            order_gid = urllib.parse.unquote(raw_id)
            if order_gid.isdigit():
                order_gid = f"gid://shopify/Order/{order_gid}"
            body = _parse_json_body(event)
            channel_val = str(body.get("channel") or "commerce").lower()
            try:
                channel = IntentChannel(channel_val)
            except ValueError:
                channel = IntentChannel.COMMERCE
            headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
            idem_key = headers.get("idempotency-key", "")
            intent = rt.engine.create_or_reuse_intent(
                shop_domain=shop_domain,
                order_gid=order_gid,
                channel=channel,
                idempotency_key=idem_key,
            )
            return _json_response(201, rt.engine._serialize_intent(intent))

        if method == "GET" and raw_path.startswith("/api/intents/") and not raw_path.endswith("/share"):
            intent_id = path_params.get("id") or raw_path.split("/api/intents/", 1)[1]
            intent = rt.repo.get_intent(shop_domain, intent_id)
            if not intent:
                return _error_response(404, "INTENT_NOT_FOUND", "Intención no encontrada.", request_id)
            return _json_response(200, rt.engine._serialize_intent(intent))

        if method == "POST" and raw_path.startswith("/api/intents/") and raw_path.endswith("/share"):
            intent_id = path_params.get("id") or raw_path.split("/api/intents/", 1)[1].rsplit("/share", 1)[0]
            body = _parse_json_body(event)
            channel_val = str(body.get("channel") or "recover").lower()
            try:
                channel = IntentChannel(channel_val)
            except ValueError:
                channel = IntentChannel.RECOVER
            data = rt.engine.create_public_share_link(shop_domain, intent_id, channel=channel)
            public_base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
            if public_base:
                data["url"] = f"{public_base}{data['path']}"
            return _json_response(201, data)

        if method == "GET" and raw_path == "/api/exceptions":
            return _json_response(200, {"exceptions": rt.engine.list_exceptions(shop_domain)})

        if method == "GET" and raw_path == "/api/metrics":
            return _json_response(200, rt.engine.compute_metrics(shop_domain))

        # Strictly demo-only endpoint to trigger a cryptographically signed Standard Webhook end-to-end
        if method == "POST" and raw_path == "/api/demo/simulate-payment":
            if not rt.demo_mode:
                return _error_response(403, "DEMO_DISABLED", "Simulación deshabilitada en producción.", request_id)
            body = _parse_json_body(event)
            intent_id = str(body.get("intentId") or "")
            intent = rt.repo.get_intent(shop_domain, intent_id)
            if not intent or not intent.codi_qr_id:
                return _error_response(404, "INTENT_NOT_FOUND", "Intención demo no encontrada.", request_id)
            override_cents = body.get("amountCents")
            amount_cents = int(override_cents) if override_cents is not None else intent.amount_cents
            txn_id = f"01DEMO{uuid.uuid4().hex[:20].upper()}"
            wh_payload = json.dumps(
                {
                    "amount": cents_to_pey_amount(amount_cents),
                    "apiKeyId": intent.pey_api_key_id,
                    "bankAccountId": intent.pey_bank_account_id,
                    "codiQrId": intent.codi_qr_id,
                    "concept": intent.concept,
                    "datePaid": int(time.time()),
                    "numRef": intent.num_ref,
                    "transactionId": txn_id,
                    "type": "codi.qr.payment_received",
                }
            ).encode("utf-8")
            msg_id = f"msg_demo_{uuid.uuid4().hex[:12]}"
            ts = int(time.time())
            wh = Webhook(rt.pey_webhook_secret)
            sig = wh.sign(msg_id, datetime.fromtimestamp(ts, tz=timezone.utc), wh_payload.decode("utf-8"))
            wh_headers = {
                "webhook-id": msg_id,
                "webhook-timestamp": str(ts),
                "webhook-signature": sig,
            }
            ingest_res = rt.engine.ingest_pey_webhook(wh_payload, wh_headers, rt.pey_webhook_secret)
            # Run reconciliation immediately in demo mode when using in-memory queue
            reconciled = rt.engine.reconcile_transaction("pey", txn_id)
            return _json_response(
                200,
                {
                    "demoSimulated": True,
                    "ingest": ingest_res,
                    "transactionId": reconciled.transaction_id,
                    "txnStatus": reconciled.status.value,
                    "reconciliationStatus": reconciled.reconciliation_status.value,
                    "exceptionCode": reconciled.exception_code,
                    "exceptionDetail": reconciled.exception_detail,
                },
            )

        return _error_response(404, "NOT_FOUND", "Ruta no encontrada.", request_id)

    except ShopifyAuthError as exc:
        return _error_response(401, "UNAUTHORIZED", str(exc), request_id)
    except DomainError as exc:
        return _error_response(exc.status_code, exc.code, exc.message, request_id)
    except json.JSONDecodeError:
        return _error_response(400, "INVALID_JSON", "Cuerpo JSON inválido.", request_id)
    except Exception:
        return _error_response(500, "INTERNAL_ERROR", "Error interno procesando la solicitud.", request_id)


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    rt = get_runtime()
    return handle_api_request(event, rt)
