from __future__ import annotations

import json
from typing import Any

from adapters.shopify import ShopifyTransientError
from handlers.runtime import AppRuntime, get_runtime


def process_sqs_batch(event: dict[str, Any], rt: AppRuntime) -> dict[str, Any]:
    """Process SQS reconciliation messages with partial batch failure reporting."""
    failures: list[dict[str, str]] = []
    for record in event.get("Records") or []:
        msg_id = record.get("messageId", "")
        try:
            body = json.loads(record.get("body") or "{}")
            provider = str(body.get("provider") or "pey")
            txn_id = str(body.get("transactionId") or "")
            outbox_id = body.get("outboxId")
            if not txn_id:
                continue
            rt.engine.reconcile_transaction(provider, txn_id)
            if outbox_id:
                rt.repo.mark_outbox_status(str(outbox_id), "DONE")
        except ShopifyTransientError:
            # Retryable transient failure before Shopify mutation -> let SQS retry
            if msg_id:
                failures.append({"itemIdentifier": msg_id})
        except Exception:
            if msg_id:
                failures.append({"itemIdentifier": msg_id})
    return {"batchItemFailures": failures}


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    rt = get_runtime()
    return process_sqs_batch(event, rt)
