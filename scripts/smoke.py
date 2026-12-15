#!/usr/bin/env python3
"""Safe smoke test script for Pey Connect.

NEVER executes real CoDi charges by default. Requires --live-payment explicitly for live tests.
"""
from __future__ import annotations

import argparse
import sys
import httpx


def main() -> int:
    parser = argparse.ArgumentParser(description="Pey Connect safe smoke test")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="API Gateway or local bridge URL")
    parser.add_argument("--token", default="demo-session-token", help="Bearer session token")
    parser.add_argument(
        "--live-payment",
        action="store_true",
        help="Explicit opt-in for live provider tests (never enabled by default)",
    )
    args = parser.parse_args()
    base = args.base_url.rstrip("/")

    with httpx.Client(timeout=10.0) as client:
        # 1. Health
        r_health = client.get(f"{base}/health")
        assert r_health.status_code == 200, f"/health failed: {r_health.status_code}"
        print("[OK] GET /health ->", r_health.json())

        # 2. Unsigned webhook MUST be rejected (401)
        r_wh = client.post(f"{base}/webhooks/pey", content=b'{"type":"codi.qr.payment_received"}')
        assert r_wh.status_code == 401, f"Unsigned webhook was not rejected! Got {r_wh.status_code}"
        print("[OK] POST /webhooks/pey (unsigned) -> 401 rejected")

        # 3. Authenticated config & orders
        hdrs = {"Authorization": f"Bearer {args.token}"}
        r_cfg = client.get(f"{base}/api/config", headers=hdrs)
        assert r_cfg.status_code == 200, f"/api/config failed: {r_cfg.status_code} {r_cfg.text}"
        print("[OK] GET /api/config ->", r_cfg.json().get("shopDomain"))

        r_ord = client.get(f"{base}/api/orders", headers=hdrs)
        assert r_ord.status_code == 200, f"/api/orders failed: {r_ord.status_code}"
        print(f"[OK] GET /api/orders -> {len(r_ord.json().get('orders', []))} orders")

        if args.live_payment:
            print("[INFO] --live-payment enabled: ready for manual $0.01 MXN CoDi verification.")

    print("Smoke test PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
