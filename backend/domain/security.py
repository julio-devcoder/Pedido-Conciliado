from __future__ import annotations

import hashlib
import re
import secrets


_SHOPIFY_DOMAIN_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{0,61}[a-z0-9]\.myshopify\.com$")
_MX_PHONE_RE = re.compile(r"^[0-9]{10}$")


def generate_public_token() -> tuple[str, str]:
    """Generate a high-entropy opaque URL token and its SHA-256 hex digest.

    Never persist the plaintext token in DynamoDB or logs; only persist token_hash.
    """
    raw_token = secrets.token_urlsafe(32)
    return raw_token, hash_public_token(raw_token)


def hash_public_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def is_valid_myshopify_domain(domain: str) -> bool:
    if not isinstance(domain, str):
        return False
    return bool(_SHOPIFY_DOMAIN_RE.match(domain.strip().lower()))


def validate_mx_phone(phone: str) -> str:
    cleaned = re.sub(r"[\s\-\(\)]", "", phone or "")
    if cleaned.startswith("+52") and len(cleaned) == 13:
        cleaned = cleaned[3:]
    if not _MX_PHONE_RE.match(cleaned):
        raise ValueError("El teléfono debe tener exactamente 10 dígitos numéricos de México.")
    return cleaned


def mask_phone(phone: str) -> str:
    """Redact phone number for safe logging/audit."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) < 4:
        return "****"
    return f"******{digits[-4:]}"


def sanitize_num_ref(order_name: str) -> str:
    """Extract 1 to 7 numeric digits for Pey CoDi numRef (^[0-9]{1,7}$)."""
    digits = re.sub(r"\D", "", order_name or "")
    if not digits:
        return "0"
    return digits[-7:]


def sanitize_concept(shop_label: str, order_name: str) -> str:
    """Build a CoDi concept <= 40 characters."""
    raw = f"{shop_label} {order_name}".strip()
    return raw[:40]
