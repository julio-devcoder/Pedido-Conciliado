from __future__ import annotations

import base64
import copy
import hashlib
import hmac
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
import jwt

from domain.models import OrderSnapshot
from domain.money import parse_to_cents
from domain.security import is_valid_myshopify_domain


class ShopifyAuthError(Exception):
    """Raised when Shopify session JWT or webhook HMAC validation fails."""


class ShopifyTransientError(Exception):
    """Raised on transient network/5xx errors BEFORE remote mutation is sent."""


class ShopifyUncertainOutcomeError(Exception):
    """Raised on timeout AFTER sending a mutation (outcome on Shopify is uncertain)."""


@dataclass(frozen=True)
class MarkPaidResult:
    success: bool
    display_financial_status: str = ""
    user_errors: list[dict[str, Any]] | None = None


class ShopifyClient(Protocol):
    def list_orders(self, shop_domain: str, cursor: str | None = None, limit: int = 25) -> tuple[list[OrderSnapshot], str | None]: ...
    def get_order(self, shop_domain: str, order_gid: str) -> OrderSnapshot | None: ...
    def mark_order_as_paid(self, shop_domain: str, order_gid: str) -> MarkPaidResult: ...


_LIST_ORDERS_QUERY = """
query ListOrders($first: Int!, $after: String) {
  orders(first: $first, after: $after, sortKey: CREATED_AT, reverse: true) {
    edges {
      cursor
      node {
        id
        name
        createdAt
        cancelledAt
        displayFinancialStatus
        canMarkAsPaid
        paymentGatewayNames
        tags
        sourceName
        totalOutstandingSet {
          shopMoney {
            amount
            currencyCode
          }
        }
        transactions(first: 10) {
          kind
          status
        }
      }
    }
    pageInfo {
      hasNextPage
      endCursor
    }
  }
}
"""

_GET_ORDER_QUERY = """
query GetOrder($id: ID!) {
  order(id: $id) {
    id
    name
    createdAt
    cancelledAt
    displayFinancialStatus
    canMarkAsPaid
    paymentGatewayNames
    tags
    sourceName
    totalOutstandingSet {
      shopMoney {
        amount
        currencyCode
      }
    }
    transactions(first: 10) {
      kind
      status
    }
  }
}
"""

_MARK_ORDER_AS_PAID_MUTATION = """
mutation MarkPaid($input: OrderMarkAsPaidInput!) {
  orderMarkAsPaid(input: $input) {
    order {
      id
      displayFinancialStatus
    }
    userErrors {
      field
      message
    }
  }
}
"""


def _node_to_order_snapshot(shop_domain: str, node: dict[str, Any]) -> OrderSnapshot:
    shop_money = (node.get("totalOutstandingSet") or {}).get("shopMoney") or {}
    currency = str(shop_money.get("currencyCode") or "MXN").upper()
    raw_amount = shop_money.get("amount", "0.00")
    try:
        outstanding_cents = parse_to_cents(raw_amount, currency) if currency == "MXN" else 0
    except Exception:
        outstanding_cents = 0

    txns = node.get("transactions") or []
    has_pending_auth = any(
        (t.get("kind") == "AUTHORIZATION" and t.get("status") in {"PENDING", "SUCCESS"})
        for t in txns
    )

    tags = [str(t).strip().lower() for t in (node.get("tags") or [])]
    source_name = str(node.get("sourceName") or "").strip().lower()
    if any(t in {"social", "instagram", "whatsapp", "facebook"} for t in tags) or source_name in {
        "instagram",
        "facebook",
    }:
        channel_hint = "social"
    elif "recover" in tags:
        channel_hint = "recover"
    else:
        channel_hint = "commerce"

    return OrderSnapshot(
        shop_domain=shop_domain,
        order_gid=str(node["id"]),
        order_name=str(node.get("name", "")),
        outstanding_cents=outstanding_cents,
        currency=currency,
        display_financial_status=str(node.get("displayFinancialStatus", "PENDING")),
        cancelled=bool(node.get("cancelledAt")),
        payment_gateway_names=list(node.get("paymentGatewayNames") or []),
        has_pending_authorization=has_pending_auth,
        can_mark_as_paid=bool(node.get("canMarkAsPaid", False)),
        created_at=str(node.get("createdAt", "")),
        channel_hint=channel_hint,
    )


class LiveShopifyClient:
    """Official Shopify Admin GraphQL API client (version 2026-10)."""

    def __init__(
        self,
        access_token: str,
        api_version: str = "2026-10",
        timeout_seconds: float = 12.0,
    ) -> None:
        self._access_token = access_token
        self._api_version = api_version
        self._timeout = timeout_seconds

    def _graphql(
        self, shop_domain: str, query: str, variables: dict[str, Any], is_mutation: bool = False
    ) -> dict[str, Any]:
        if not is_valid_myshopify_domain(shop_domain):
            raise ShopifyAuthError("Dominio myshopify.com inválido.")

        url = f"https://{shop_domain}/admin/api/{self._api_version}/graphql.json"
        headers = {
            "X-Shopify-Access-Token": self._access_token,
            "Content-Type": "application/json",
        }
        try:
            with httpx.Client(timeout=self._timeout) as client:
                resp = client.post(url, headers=headers, json={"query": query, "variables": variables})
        except httpx.TimeoutException as exc:
            if is_mutation:
                raise ShopifyUncertainOutcomeError(
                    "Timeout tras enviar orderMarkAsPaid; requiere verificación antes de reintentar."
                ) from exc
            raise ShopifyTransientError("Timeout consultando Shopify GraphQL.") from exc
        except httpx.HTTPError as exc:
            raise ShopifyTransientError(f"Error de red con Shopify: {type(exc).__name__}") from exc

        if resp.status_code in (429, 500, 502, 503, 504):
            if is_mutation and resp.status_code >= 502:
                raise ShopifyUncertainOutcomeError(f"Respuesta incierta HTTP {resp.status_code} tras mutación.")
            raise ShopifyTransientError(f"Shopify respondió HTTP {resp.status_code}.")

        if resp.status_code in (401, 403):
            raise ShopifyAuthError("Token de Shopify inválido o revocado.")

        body = resp.json()
        if body.get("errors"):
            raise ShopifyTransientError(f"Errores GraphQL de Shopify: {body['errors']}")
        return body.get("data") or {}

    def list_orders(
        self, shop_domain: str, cursor: str | None = None, limit: int = 25
    ) -> tuple[list[OrderSnapshot], str | None]:
        data = self._graphql(
            shop_domain, _LIST_ORDERS_QUERY, {"first": min(limit, 50), "after": cursor}
        )
        orders_conn = data.get("orders") or {}
        edges = orders_conn.get("edges") or []
        orders = [_node_to_order_snapshot(shop_domain, e["node"]) for e in edges]
        page_info = orders_conn.get("pageInfo") or {}
        next_cursor = page_info.get("endCursor") if page_info.get("hasNextPage") else None
        return orders, next_cursor

    def get_order(self, shop_domain: str, order_gid: str) -> OrderSnapshot | None:
        data = self._graphql(shop_domain, _GET_ORDER_QUERY, {"id": order_gid})
        node = data.get("order")
        if not node:
            return None
        return _node_to_order_snapshot(shop_domain, node)

    def mark_order_as_paid(self, shop_domain: str, order_gid: str) -> MarkPaidResult:
        data = self._graphql(
            shop_domain,
            _MARK_ORDER_AS_PAID_MUTATION,
            {"input": {"id": order_gid}},
            is_mutation=True,
        )
        payload = data.get("orderMarkAsPaid") or {}
        user_errors = payload.get("userErrors") or []
        if user_errors:
            return MarkPaidResult(success=False, user_errors=user_errors)
        order = payload.get("order") or {}
        return MarkPaidResult(
            success=True,
            display_financial_status=str(order.get("displayFinancialStatus", "PAID")),
            user_errors=[],
        )


class MockShopifyClient:
    """Deterministic Shopify client for tests and demo mode with fault injection."""

    def __init__(self, initial_orders: list[OrderSnapshot] | None = None) -> None:
        self.orders: dict[tuple[str, str], OrderSnapshot] = {}
        for o in initial_orders or []:
            self.orders[(o.shop_domain, o.order_gid)] = copy.deepcopy(o)
        self.mark_paid_calls: list[tuple[str, str]] = []
        # Fault injection flags for adverse tests
        self.next_mark_paid_user_errors: list[dict[str, Any]] | None = None
        self.next_mark_paid_timeout_before_effect: bool = False
        self.next_mark_paid_timeout_after_effect: bool = False

    def add_order(self, order: OrderSnapshot) -> None:
        self.orders[(order.shop_domain, order.order_gid)] = copy.deepcopy(order)

    def list_orders(
        self, shop_domain: str, cursor: str | None = None, limit: int = 25
    ) -> tuple[list[OrderSnapshot], str | None]:
        items = [
            copy.deepcopy(o)
            for (sd, _), o in self.orders.items()
            if sd == shop_domain
        ]
        items.sort(key=lambda x: x.created_at, reverse=True)
        return items[:limit], None

    def get_order(self, shop_domain: str, order_gid: str) -> OrderSnapshot | None:
        o = self.orders.get((shop_domain, order_gid))
        return copy.deepcopy(o) if o else None

    def mark_order_as_paid(self, shop_domain: str, order_gid: str) -> MarkPaidResult:
        self.mark_paid_calls.append((shop_domain, order_gid))

        if self.next_mark_paid_timeout_before_effect:
            self.next_mark_paid_timeout_before_effect = False
            raise ShopifyTransientError("Simulated transient timeout before Shopify mutation")

        if self.next_mark_paid_user_errors is not None:
            errs = self.next_mark_paid_user_errors
            self.next_mark_paid_user_errors = None
            return MarkPaidResult(success=False, user_errors=errs)

        order = self.orders.get((shop_domain, order_gid))
        if not order:
            return MarkPaidResult(
                success=False,
                user_errors=[{"field": ["id"], "message": "Order not found"}],
            )

        if self.next_mark_paid_timeout_after_effect:
            self.next_mark_paid_timeout_after_effect = False
            # Mutate remote state AND then throw uncertain timeout!
            order.display_financial_status = "PAID"
            order.outstanding_cents = 0
            order.can_mark_as_paid = False
            raise ShopifyUncertainOutcomeError("Simulated timeout AFTER remote orderMarkAsPaid succeeded")

        order.display_financial_status = "PAID"
        order.outstanding_cents = 0
        order.can_mark_as_paid = False
        return MarkPaidResult(success=True, display_financial_status="PAID", user_errors=[])


def verify_shopify_session_jwt(token: str, client_secret: str, client_id: str) -> str:
    """Validate Shopify App Bridge session token JWT (HS256, exp, aud, iss/dest).

    Returns the verified shop_domain (e.g. 'mitienda.myshopify.com').
    Never trusts query parameter `shop` for authorization.
    """
    if not token or not client_secret or not client_id:
        raise ShopifyAuthError("Credenciales de sesión faltantes.")
    try:
        payload = jwt.decode(
            token,
            client_secret,
            algorithms=["HS256"],
            audience=client_id,
            options={"require": ["exp", "iss", "dest", "aud"]},
        )
    except jwt.PyJWTError as exc:
        raise ShopifyAuthError(f"JWT de sesión Shopify inválido: {type(exc).__name__}") from exc

    dest = str(payload.get("dest", "")).replace("https://", "").strip("/")
    iss = str(payload.get("iss", "")).replace("https://", "").strip("/")
    if not is_valid_myshopify_domain(dest):
        raise ShopifyAuthError("Dominio dest del JWT no es un dominio myshopify.com válido.")
    if not iss.startswith(dest):
        raise ShopifyAuthError("Inconsistencia entre iss y dest en JWT de sesión.")
    return dest


def verify_shopify_webhook_hmac(raw_body: bytes, hmac_header: str, client_secret: str) -> bool:
    """Verify Shopify X-Shopify-Hmac-Sha256 header against raw request body."""
    if not hmac_header or not client_secret:
        return False
    digest = hmac.new(client_secret.encode("utf-8"), raw_body, hashlib.sha256).digest()
    computed = base64.b64encode(digest).decode("utf-8")
    return hmac.compare_digest(computed, hmac_header.strip())
