from __future__ import annotations

import base64
import json
import uuid
from typing import Any

from domain.engine import DomainError
from handlers.runtime import AppRuntime, get_runtime


def _raw_bytes(event: dict[str, Any]) -> bytes:
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        return base64.b64decode(body)
    if isinstance(body, bytes):
        return body
    return body.encode("utf-8")


def _resp(status: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(payload, ensure_ascii=False),
    }


def handle_webhook_request(event: dict[str, Any], rt: AppRuntime) -> dict[str, Any]:
    request_id = (event.get("requestContext") or {}).get("requestId") or uuid.uuid4().hex[:12]
    raw_path = str(event.get("rawPath") or event.get("path") or "")
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    raw_body = _raw_bytes(event)

    try:
        if raw_path == "/webhooks/pey":
            result = rt.engine.ingest_pey_webhook(
                raw_body=raw_body,
                headers=headers,
                webhook_secret=rt.pey_webhook_secret,
            )
            return _resp(200, result)

        if raw_path == "/webhooks/shopify":
            topic = headers.get("x-shopify-topic", "")
            shop_domain = headers.get("x-shopify-shop-domain", "")
            hmac_header = headers.get("x-shopify-hmac-sha256", "")
            result = rt.engine.handle_shopify_webhook(
                topic=topic,
                shop_domain=shop_domain,
                raw_body=raw_body,
                hmac_header=hmac_header,
                client_secret=rt.shopify_client_secret,
            )
            return _resp(200, result)

        return _resp(404, {"code": "NOT_FOUND", "message": "Webhook route not found.", "requestId": request_id})

    except DomainError as exc:
        return _resp(exc.status_code, {"code": exc.code, "message": exc.message, "requestId": request_id})
    except Exception:
        # Return 500 so provider retries if durable persistence failed
        return _resp(500, {"code": "INTERNAL_ERROR", "message": "Failed to persist webhook.", "requestId": request_id})


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    rt = get_runtime()
    return handle_webhook_request(event, rt)
