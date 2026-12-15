from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any

import boto3

from adapters.pey import LivePeyClient, MockPeyClient, PeyClient
from adapters.queue import InMemoryQueuePublisher, QueuePublisher, SqsQueuePublisher
from adapters.shopify import LiveShopifyClient, MockShopifyClient, ShopifyClient
from domain.engine import PeyConnectEngine
from domain.models import OrderSnapshot, ShopConfig
from repositories.base import Repository
from repositories.dynamodb import DynamoDBRepository
from repositories.memory import InMemoryRepository

DEMO_SHOP_DOMAIN = "cafe-oaxaca-demo.myshopify.com"
DEMO_PEY_KEY_ID = "01DEMOKEYPEYCONNECT2026"
DEMO_BANK_ACCOUNT_ID = "01DEMOBANKACCTPEY2026"
DEMO_WEBHOOK_SECRET = "whsec_dGVzdF9wZXlfY29ubmVjdF9kZW1vX3NlY3JldF8yMDI2"


@dataclass
class AppRuntime:
    engine: PeyConnectEngine
    repo: Repository
    shopify: ShopifyClient
    pey: PeyClient
    queue: QueuePublisher
    shopify_client_id: str
    shopify_client_secret: str
    pey_webhook_secret: str
    demo_mode: bool
    active_shop_domain: str = DEMO_SHOP_DOMAIN
    admin_access_token: str = ""
    live_pey_enabled: bool = False
    live_shopify_enabled: bool = False


_CACHED_RUNTIME: AppRuntime | None = None


def _load_secret_json(secret_arn: str) -> dict[str, Any]:
    if not secret_arn:
        return {}
    try:
        client = boto3.client("secretsmanager")
        resp = client.get_secret_value(SecretId=secret_arn)
        raw = resp.get("SecretString") or "{}"
        return json.loads(raw)
    except Exception:
        return {}


def seed_demo_shop(repo: Repository, shopify: MockShopifyClient) -> None:
    """Populate clearly labeled demo data when running in DEMO_MODE without live credentials."""
    if not repo.get_shop_config(DEMO_SHOP_DOMAIN):
        repo.put_shop_config(
            ShopConfig(
                shop_domain=DEMO_SHOP_DOMAIN,
                installed=True,
                pey_api_key_id=DEMO_PEY_KEY_ID,
                pey_bank_account_id=DEMO_BANK_ACCOUNT_ID,
                allowed_manual_methods=["Transferencia bancaria", "CoDi", "Bank Deposit"],
                public_pay_enabled=True,
                demo_mode=True,
                reference_fee_bps=360,
            )
        )

    demo_orders = [
        OrderSnapshot(
            shop_domain=DEMO_SHOP_DOMAIN,
            order_gid="gid://shopify/Order/5001001",
            order_name="#1041",
            outstanding_cents=48500,
            currency="MXN",
            display_financial_status="PENDING",
            cancelled=False,
            payment_gateway_names=["CoDi"],
            has_pending_authorization=False,
            can_mark_as_paid=True,
            created_at="2026-12-15T16:10:00+00:00",
            channel_hint="commerce",
        ),
        OrderSnapshot(
            shop_domain=DEMO_SHOP_DOMAIN,
            order_gid="gid://shopify/Order/5001002",
            order_name="#1042",
            outstanding_cents=129900,
            currency="MXN",
            display_financial_status="PENDING",
            cancelled=False,
            payment_gateway_names=["Transferencia bancaria"],
            has_pending_authorization=False,
            can_mark_as_paid=True,
            created_at="2026-12-15T16:25:00+00:00",
            channel_hint="recover",
        ),
        OrderSnapshot(
            shop_domain=DEMO_SHOP_DOMAIN,
            order_gid="gid://shopify/Order/5001003",
            order_name="#1043",
            outstanding_cents=32000,
            currency="MXN",
            display_financial_status="PENDING",
            cancelled=False,
            payment_gateway_names=["Transferencia bancaria"],
            has_pending_authorization=False,
            can_mark_as_paid=True,
            created_at="2026-12-15T16:40:00+00:00",
            channel_hint="social",
        ),
        OrderSnapshot(
            shop_domain=DEMO_SHOP_DOMAIN,
            order_gid="gid://shopify/Order/5001004",
            order_name="#1044",
            outstanding_cents=89000,
            currency="MXN",
            display_financial_status="AUTHORIZED",
            cancelled=False,
            payment_gateway_names=["Shopify Payments"],
            has_pending_authorization=True,
            can_mark_as_paid=False,
            created_at="2026-12-15T16:45:00+00:00",
            channel_hint="commerce",
        ),
        OrderSnapshot(
            shop_domain=DEMO_SHOP_DOMAIN,
            order_gid="gid://shopify/Order/5001005",
            order_name="#1045",
            outstanding_cents=100,
            currency="MXN",
            display_financial_status="PENDING",
            cancelled=False,
            payment_gateway_names=["CoDi"],
            has_pending_authorization=False,
            can_mark_as_paid=True,
            created_at="2026-12-15T16:50:00+00:00",
            channel_hint="commerce",
        ),
    ]
    for o in demo_orders:
        if shopify.get_order(o.shop_domain, o.order_gid) is None:
            shopify.add_order(o)


def get_runtime(force_reset: bool = False) -> AppRuntime:
    global _CACHED_RUNTIME
    if _CACHED_RUNTIME is not None and not force_reset:
        return _CACHED_RUNTIME

    table_name = os.environ.get("TABLE_NAME", "")
    queue_url = os.environ.get("RECONCILIATION_QUEUE_URL", "")
    demo_mode = os.environ.get("DEMO_MODE", "true").lower() == "true"

    shopify_secrets = _load_secret_json(os.environ.get("SHOPIFY_SECRET_ARN", ""))
    pey_secrets = _load_secret_json(os.environ.get("PEY_SECRET_ARN", ""))

    shopify_client_id = shopify_secrets.get("clientId") or os.environ.get("SHOPIFY_CLIENT_ID", "demo-client-id")
    shopify_client_secret = shopify_secrets.get("clientSecret") or os.environ.get("SHOPIFY_CLIENT_SECRET", "demo-client-secret")
    shopify_access_token = shopify_secrets.get("offlineAccessToken") or os.environ.get("SHOPIFY_ACCESS_TOKEN", "")
    configured_shop_domain = (
        shopify_secrets.get("shopDomain") or os.environ.get("SHOPIFY_SHOP_DOMAIN", "")
    ).strip().lower()
    admin_access_token = shopify_secrets.get("adminAccessToken") or os.environ.get("ADMIN_ACCESS_TOKEN", "")
    allowed_methods_raw = shopify_secrets.get("allowedManualMethods") or os.environ.get(
        "SHOPIFY_ALLOWED_MANUAL_METHODS", "Transferencia bancaria,CoDi,Bank Deposit,Cash on Delivery (COD)"
    )
    allowed_methods = (
        list(allowed_methods_raw)
        if isinstance(allowed_methods_raw, list)
        else [m.strip() for m in str(allowed_methods_raw).split(",") if m.strip()]
    )

    pey_api_key = pey_secrets.get("apiKey") or os.environ.get("PEY_API_KEY", "")
    pey_api_key_id = pey_secrets.get("apiKeyId") or os.environ.get("PEY_API_KEY_ID", "")
    pey_bank_account_id = pey_secrets.get("bankAccountId") or os.environ.get("PEY_BANK_ACCOUNT_ID", "")
    pey_webhook_secret = pey_secrets.get("webhookSecret") or os.environ.get("PEY_WEBHOOK_SECRET", DEMO_WEBHOOK_SECRET)

    repo: Repository = DynamoDBRepository(table_name) if table_name else InMemoryRepository()
    queue: QueuePublisher = SqsQueuePublisher(queue_url) if queue_url else InMemoryQueuePublisher()

    live_pey = bool(pey_api_key)
    live_shopify = bool(shopify_access_token and configured_shop_domain)

    if live_pey:
        pey: PeyClient = LivePeyClient(
            api_key=pey_api_key,
            base_url=os.environ.get("PEY_API_BASE_URL", "https://api.pey.mx"),
        )
    else:
        pey = MockPeyClient()

    if live_shopify:
        shopify: ShopifyClient = LiveShopifyClient(
            access_token=shopify_access_token,
            api_version=os.environ.get("SHOPIFY_API_VERSION", "2026-10"),
        )
        active_shop = configured_shop_domain
        demo_mode = False
        # Ensure live shop config exists in DynamoDB (idempotent bootstrap)
        existing_cfg = repo.get_shop_config(active_shop)
        if not existing_cfg or existing_cfg.pey_api_key_id != pey_api_key_id:
            repo.put_shop_config(
                ShopConfig(
                    shop_domain=active_shop,
                    installed=True,
                    pey_api_key_id=pey_api_key_id,
                    pey_bank_account_id=pey_bank_account_id,
                    allowed_manual_methods=allowed_methods,
                    public_pay_enabled=os.environ.get("PUBLIC_PAY_ENABLED", "true").lower() == "true",
                    demo_mode=False,
                    reference_fee_bps=360,
                    shopify_api_version=os.environ.get("SHOPIFY_API_VERSION", "2026-10"),
                )
            )
    else:
        mock_shopify = MockShopifyClient()
        seed_demo_shop(repo, mock_shopify)
        shopify = mock_shopify
        active_shop = DEMO_SHOP_DOMAIN

    engine = PeyConnectEngine(repo=repo, shopify=shopify, pey=pey, queue=queue)
    _CACHED_RUNTIME = AppRuntime(
        engine=engine,
        repo=repo,
        shopify=shopify,
        pey=pey,
        queue=queue,
        shopify_client_id=shopify_client_id,
        shopify_client_secret=shopify_client_secret,
        pey_webhook_secret=pey_webhook_secret,
        demo_mode=demo_mode,
        active_shop_domain=active_shop,
        admin_access_token=admin_access_token,
        live_pey_enabled=live_pey,
        live_shopify_enabled=live_shopify,
    )
    return _CACHED_RUNTIME
