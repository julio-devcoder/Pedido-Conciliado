from __future__ import annotations

import json
from handlers.api import handle_api_request
from handlers.runtime import get_runtime


def test_full_demo_api_lifecycle_and_public_pay_flow():
    rt = get_runtime(force_reset=True)
    auth_hdr = {"authorization": "Bearer demo-session-token"}

    # 1. Health
    r_health = handle_api_request(
        {"requestContext": {"http": {"method": "GET"}}, "rawPath": "/health"}, rt
    )
    assert r_health["statusCode"] == 200

    # 2. Config
    r_cfg = handle_api_request(
        {"requestContext": {"http": {"method": "GET"}}, "rawPath": "/api/config", "headers": auth_hdr},
        rt,
    )
    assert r_cfg["statusCode"] == 200
    assert json.loads(r_cfg["body"])["demoMode"] is True

    # 3. List orders -> #1041 eligible, #1044 ineligible (pending card auth)
    r_ord = handle_api_request(
        {"requestContext": {"http": {"method": "GET"}}, "rawPath": "/api/orders", "headers": auth_hdr},
        rt,
    )
    assert r_ord["statusCode"] == 200
    orders = json.loads(r_ord["body"])["orders"]
    by_name = {o["orderName"]: o for o in orders}
    assert by_name["#1041"]["eligible"] is True
    assert by_name["#1044"]["eligible"] is False
    assert by_name["#1044"]["ineligibleCode"] == "PENDING_AUTHORIZATION"

    # 4. Create QR CoDi intent for #1041
    r_int = handle_api_request(
        {
            "requestContext": {"http": {"method": "POST"}},
            "rawPath": "/api/orders/5001001/intents",
            "headers": {**auth_hdr, "idempotency-key": "idem-1"},
            "body": json.dumps({"channel": "recover"}),
        },
        rt,
    )
    assert r_int["statusCode"] == 201
    intent = json.loads(r_int["body"])
    assert intent["amountCents"] == 48500
    assert intent["qrString"]

    # 5. Create public Recover share link & read buyer view (no PII)
    r_share = handle_api_request(
        {
            "requestContext": {"http": {"method": "POST"}},
            "rawPath": f"/api/intents/{intent['intentId']}/share",
            "headers": auth_hdr,
            "body": json.dumps({"channel": "recover"}),
        },
        rt,
    )
    assert r_share["statusCode"] == 201
    token = json.loads(r_share["body"])["token"]

    r_pub = handle_api_request(
        {
            "requestContext": {"http": {"method": "GET"}},
            "rawPath": f"/api/public/pay/{token}",
        },
        rt,
    )
    assert r_pub["statusCode"] == 200
    assert r_pub["headers"]["Referrer-Policy"] == "no-referrer"
    pub = json.loads(r_pub["body"])
    assert pub["amountCents"] == 48500
    assert pub["reconciliationStatus"] == "NOT_STARTED"

    # 6. Simulate signed Standard Webhook payment in demo mode
    r_sim = handle_api_request(
        {
            "requestContext": {"http": {"method": "POST"}},
            "rawPath": "/api/demo/simulate-payment",
            "headers": auth_hdr,
            "body": json.dumps({"intentId": intent["intentId"]}),
        },
        rt,
    )
    assert r_sim["statusCode"] == 200
    sim = json.loads(r_sim["body"])
    assert sim["reconciliationStatus"] == "RECONCILED"

    # 7. Buyer view now reflects RECONCILED
    r_pub2 = handle_api_request(
        {
            "requestContext": {"http": {"method": "GET"}},
            "rawPath": f"/api/public/pay/{token}",
        },
        rt,
    )
    assert json.loads(r_pub2["body"])["reconciliationStatus"] == "RECONCILED"

    # 8. Metrics reflect 1 reconciled + 1 recovered order
    r_met = handle_api_request(
        {"requestContext": {"http": {"method": "GET"}}, "rawPath": "/api/metrics", "headers": auth_hdr},
        rt,
    )
    met = json.loads(r_met["body"])
    assert met["reconciledOrdersCount"] == 1
    assert met["recoveredOrdersCount"] == 1
    assert met["reconciledAmountCents"] == 48500
