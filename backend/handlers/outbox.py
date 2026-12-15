from __future__ import annotations

from typing import Any
from handlers.runtime import get_runtime


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """EventBridge scheduled outbox dispatcher to recover from SQS publish failures."""
    rt = get_runtime()
    dispatched = rt.engine.dispatch_pending_outbox()
    return {"dispatched": dispatched}
