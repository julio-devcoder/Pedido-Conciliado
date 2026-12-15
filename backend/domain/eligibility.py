from __future__ import annotations

from dataclasses import dataclass
from .models import OrderSnapshot
from .money import SUPPORTED_CURRENCY


@dataclass(frozen=True)
class EligibilityResult:
    eligible: bool
    reason_code: str | None = None
    reason_message: str | None = None


def evaluate_order_eligibility(
    order: OrderSnapshot,
    allowed_manual_methods: list[str],
) -> EligibilityResult:
    """Strictly determine whether a Shopify order is eligible for CoDi manual reconciliation.

    Rules (per spec section 4.2 & 6):
    - Currency must be MXN
    - Outstanding balance must be strictly positive (> 0 cents)
    - Must not be cancelled
    - Must not already be PAID or REFUNDED or VOIDED
    - Must not have a pending card/gateway authorization
    - Must have can_mark_as_paid = True
    - Must explicitly match a configured manual payment method (never assume any PENDING is CoDi)
    """
    if order.cancelled:
        return EligibilityResult(False, "ORDER_CANCELLED", "El pedido está cancelado.")

    if order.currency.strip().upper() != SUPPORTED_CURRENCY:
        return EligibilityResult(
            False,
            "CURRENCY_UNSUPPORTED",
            f"Moneda no soportada ({order.currency}). Solo MXN.",
        )

    status = order.display_financial_status.strip().upper()
    if status in {"PAID", "REFUNDED", "VOIDED"}:
        return EligibilityResult(
            False,
            "ORDER_ALREADY_PAID" if status == "PAID" else "ORDER_STATUS_INCOMPATIBLE",
            f"Estado financiero no elegible: {status}.",
        )

    if order.outstanding_cents <= 0:
        return EligibilityResult(
            False,
            "ZERO_OUTSTANDING_BALANCE",
            "El pedido no tiene saldo pendiente por cobrar.",
        )

    if order.has_pending_authorization:
        return EligibilityResult(
            False,
            "PENDING_AUTHORIZATION",
            "El pedido tiene una autorización de pago pendiente; no se puede conciliar como pago manual.",
        )

    if not order.can_mark_as_paid:
        return EligibilityResult(
            False,
            "CANNOT_MARK_AS_PAID",
            "Shopify indica que este pedido no puede marcarse como pagado manualmente.",
        )

    normalized_allowed = {m.strip().lower() for m in allowed_manual_methods if m.strip()}
    if not normalized_allowed:
        return EligibilityResult(
            False,
            "NO_MANUAL_METHODS_CONFIGURED",
            "No hay métodos de pago manuales configurados en la tienda.",
        )

    order_gateways = [g.strip().lower() for g in order.payment_gateway_names if g and g.strip()]
    if not order_gateways:
        return EligibilityResult(
            False,
            "PAYMENT_METHOD_AMBIGUOUS",
            "El pedido no reporta método de pago identificable; rechazado por ambigüedad.",
        )

    if not any(gw in normalized_allowed for gw in order_gateways):
        return EligibilityResult(
            False,
            "PAYMENT_METHOD_NOT_ALLOWED",
            f"Método de pago no permitido para CoDi ({', '.join(order.payment_gateway_names)}).",
        )

    return EligibilityResult(True)
