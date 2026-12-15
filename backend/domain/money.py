from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

SUPPORTED_CURRENCY = "MXN"


class MoneyValidationError(ValueError):
    """Raised when an amount or currency fails strict monetary validation."""


def parse_to_cents(value: str | int | float | Decimal, currency: str = SUPPORTED_CURRENCY) -> int:
    """Parse a monetary value to integer centavos using Decimal(str(value)).

    Rejects:
    - unsupported currencies (only MXN allowed)
    - NaN, Infinity, non-numeric values
    - negative values
    - values with more than 2 decimal places
    """
    if not isinstance(currency, str) or currency.strip().upper() != SUPPORTED_CURRENCY:
        raise MoneyValidationError(f"Unsupported currency: {currency!r}. Only MXN is supported.")

    if isinstance(value, bool):
        raise MoneyValidationError("Boolean is not a valid monetary amount.")

    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, AttributeError) as exc:
        raise MoneyValidationError(f"Invalid monetary amount: {value!r}") from exc

    if not dec.is_finite():
        raise MoneyValidationError(f"Non-finite monetary amount: {value!r}")

    if dec < Decimal("0"):
        raise MoneyValidationError(f"Negative monetary amount not allowed: {value!r}")

    # Validate maximum 2 decimal places without silently truncating
    scaled = dec * Decimal("100")
    if scaled != scaled.to_integral_value(rounding=ROUND_HALF_UP):
        raise MoneyValidationError(f"Amount has more than 2 decimal places: {value!r}")

    return int(scaled)


def cents_to_mxn_str(cents: int) -> str:
    """Format integer centavos as a 2-decimal string (e.g., 15050 -> '150.50')."""
    if not isinstance(cents, int) or isinstance(cents, bool) or cents < 0:
        raise MoneyValidationError(f"Invalid cents value: {cents!r}")
    pesos, rem = divmod(cents, 100)
    return f"{pesos}.{rem:02d}"


def cents_to_pey_amount(cents: int) -> float:
    """Convert integer centavos to numeric MXN value for Pey JSON API payload.

    NOTE: Only used at the serialization boundary for Pey API JSON. Never used
    for internal comparisons or equality checks.
    """
    if not isinstance(cents, int) or isinstance(cents, bool) or cents <= 0:
        raise MoneyValidationError(f"Pey amount must be positive integer cents, got {cents!r}")
    return float(Decimal(cents) / Decimal("100"))
