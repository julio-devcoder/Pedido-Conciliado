from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from standardwebhooks.webhooks import Webhook, WebhookVerificationError

from domain.money import cents_to_pey_amount


class PeyProviderError(Exception):
    """Raised when Pey API returns an error or unexpected response."""


class PeyTimeoutError(PeyProviderError):
    """Raised on network timeout when remote creation outcome is uncertain."""


class WebhookSignatureError(Exception):
    """Raised when a Pey Standard Webhooks signature or timestamp is invalid."""


@dataclass(frozen=True)
class PeyQrResult:
    codi_qr_id: str
    qr_string: str
    qr_image: str | None = None


@dataclass(frozen=True)
class PeyPushResult:
    transaction_id: str
    codi_id: str


class PeyClient(Protocol):
    def create_codi_qr(
        self,
        *,
        amount_cents: int,
        concept: str,
        num_ref: str,
        expiration_seconds: int = 900,
        bank_account_id: str | None = None,
        metadata: dict[str, str | int | float | bool | None] | None = None,
        generate_image: bool = False,
    ) -> PeyQrResult: ...

    def create_codi_push(
        self,
        *,
        amount_cents: int,
        phone_number: str,
        concept: str,
        num_ref: str,
        expiration_seconds: int = 600,
        bank_account_id: str | None = None,
        metadata: dict[str, str | int | float | bool | None] | None = None,
    ) -> PeyPushResult: ...

    def get_transaction(self, transaction_id: str) -> dict[str, Any] | None: ...


class LivePeyClient:
    """Official Pey CoDi API client verified against https://docs.pey.mx/openapi.json (2026-10-20)."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.pey.mx",
        timeout_seconds: float = 12.0,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def create_codi_qr(
        self,
        *,
        amount_cents: int,
        concept: str,
        num_ref: str,
        expiration_seconds: int = 900,
        bank_account_id: str | None = None,
        metadata: dict[str, str | int | float | bool | None] | None = None,
        generate_image: bool = False,
    ) -> PeyQrResult:
        # OpenAPI spec: expiration=0 (no expiration) or >= 360 seconds
        exp = 0 if expiration_seconds == 0 else max(360, int(expiration_seconds))
        payload: dict[str, Any] = {
            "amount": cents_to_pey_amount(amount_cents),
            "concept": concept[:40],
            "expiration": exp,
            "numRef": num_ref[:7],
            "generateImage": generate_image,
        }
        if bank_account_id:
            payload["bankAccountId"] = bank_account_id
        if metadata:
            payload["metadata"] = metadata

        try:
            with httpx.Client(timeout=self._timeout) as client:
                resp = client.post(
                    f"{self._base_url}/codi/qr",
                    headers=self._headers(),
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            raise PeyTimeoutError("Timeout al crear QR CoDi en Pey; estado remoto incierto.") from exc
        except httpx.HTTPError as exc:
            raise PeyProviderError(f"Error de red al conectar con Pey: {type(exc).__name__}") from exc

        if resp.status_code not in (200, 201):
            raise PeyProviderError(f"Pey /codi/qr rechazó la solicitud (HTTP {resp.status_code}).")

        data = resp.json()
        codi_qr_id = data.get("id")
        qr_string = data.get("qrString")
        if not codi_qr_id or not qr_string:
            raise PeyProviderError("Respuesta inesperada de Pey /codi/qr sin id o qrString.")

        return PeyQrResult(
            codi_qr_id=str(codi_qr_id),
            qr_string=str(qr_string),
            qr_image=data.get("qrImage"),
        )

    def create_codi_push(
        self,
        *,
        amount_cents: int,
        phone_number: str,
        concept: str,
        num_ref: str,
        expiration_seconds: int = 600,
        bank_account_id: str | None = None,
        metadata: dict[str, str | int | float | bool | None] | None = None,
    ) -> PeyPushResult:
        exp = max(360, int(expiration_seconds))
        payload: dict[str, Any] = {
            "amount": cents_to_pey_amount(amount_cents),
            "phoneNumber": phone_number,
            "concept": concept[:40],
            "expiration": exp,
            "numRef": num_ref[:7],
        }
        if bank_account_id:
            payload["bankAccountId"] = bank_account_id
        if metadata:
            payload["metadata"] = metadata

        try:
            with httpx.Client(timeout=self._timeout) as client:
                resp = client.post(
                    f"{self._base_url}/codi/pn",
                    headers=self._headers(),
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            raise PeyTimeoutError("Timeout al enviar notificación Push CoDi en Pey.") from exc
        except httpx.HTTPError as exc:
            raise PeyProviderError(f"Error de red al conectar con Pey: {type(exc).__name__}") from exc

        if resp.status_code not in (200, 201):
            raise PeyProviderError(f"Pey /codi/pn rechazó la solicitud (HTTP {resp.status_code}).")

        data = resp.json()
        txn_id = data.get("transactionId")
        codi_id = data.get("codiId")
        if not txn_id or not codi_id:
            raise PeyProviderError("Respuesta inesperada de Pey /codi/pn sin transactionId o codiId.")

        return PeyPushResult(transaction_id=str(txn_id), codi_id=str(codi_id))

    def get_transaction(self, transaction_id: str) -> dict[str, Any] | None:
        try:
            with httpx.Client(timeout=self._timeout) as client:
                resp = client.get(
                    f"{self._base_url}/transaction/{transaction_id}",
                    headers=self._headers(),
                )
        except httpx.HTTPError:
            return None
        if resp.status_code != 200:
            return None
        return resp.json()


class MockPeyClient:
    """Deterministic mock Pey client for offline unit tests and local demo mode."""

    def __init__(self, fail_with_timeout: bool = False) -> None:
        self.fail_with_timeout = fail_with_timeout
        self.qr_calls: list[dict[str, Any]] = []
        self.push_calls: list[dict[str, Any]] = []
        self.transactions: dict[str, dict[str, Any]] = {}

    def create_codi_qr(
        self,
        *,
        amount_cents: int,
        concept: str,
        num_ref: str,
        expiration_seconds: int = 900,
        bank_account_id: str | None = None,
        metadata: dict[str, str | int | float | bool | None] | None = None,
        generate_image: bool = False,
    ) -> PeyQrResult:
        self.qr_calls.append(
            {
                "amount_cents": amount_cents,
                "concept": concept,
                "num_ref": num_ref,
                "expiration_seconds": expiration_seconds,
                "bank_account_id": bank_account_id,
                "metadata": metadata,
            }
        )
        if self.fail_with_timeout:
            raise PeyTimeoutError("Simulated timeout creating CoDi QR")
        qr_id = f"qr_{uuid.uuid4().hex[:10]}"
        # Banxico CoDi QR payload structure (synthetic for demo/testing)
        qr_payload = json.dumps(
            {
                "TYP": 20,
                "v": {"DEV": "PEY_CONNECT_DEMO", "IDC": qr_id},
                "ic": {"AMT": cents_to_pey_amount(amount_cents), "REF": num_ref, "DES": concept[:40]},
            },
            separators=(",", ":"),
        )
        return PeyQrResult(codi_qr_id=qr_id, qr_string=qr_payload, qr_image=None)

    def create_codi_push(
        self,
        *,
        amount_cents: int,
        phone_number: str,
        concept: str,
        num_ref: str,
        expiration_seconds: int = 600,
        bank_account_id: str | None = None,
        metadata: dict[str, str | int | float | bool | None] | None = None,
    ) -> PeyPushResult:
        self.push_calls.append(
            {
                "amount_cents": amount_cents,
                "phone_last4": phone_number[-4:],
                "concept": concept,
                "num_ref": num_ref,
            }
        )
        if self.fail_with_timeout:
            raise PeyTimeoutError("Simulated timeout creating CoDi Push")
        txn_id = f"01MOCK{uuid.uuid4().hex[:20].upper()}"
        codi_id = f"{uuid.uuid4().int % (10**20):020d}"
        return PeyPushResult(transaction_id=txn_id, codi_id=codi_id)

    def get_transaction(self, transaction_id: str) -> dict[str, Any] | None:
        return self.transactions.get(transaction_id)


def verify_pey_webhook(
    raw_body: bytes,
    headers: dict[str, str],
    webhook_secret: str,
) -> dict[str, Any]:
    """Verify Pey Standard Webhooks signature & timestamp using official standardwebhooks SDK.

    Expects raw bytes (decoded from base64 if API Gateway set isBase64Encoded=True).
    """
    if not webhook_secret:
        raise WebhookSignatureError("Webhook secret is not configured.")

    lowered = {k.lower(): v for k, v in headers.items() if v is not None}
    std_headers = {
        "webhook-id": lowered.get("webhook-id", ""),
        "webhook-timestamp": lowered.get("webhook-timestamp", ""),
        "webhook-signature": lowered.get("webhook-signature", ""),
    }
    if not all(std_headers.values()):
        raise WebhookSignatureError("Missing required Standard Webhooks headers.")

    try:
        wh = Webhook(webhook_secret)
        verified = wh.verify(raw_body, std_headers)
    except WebhookVerificationError as exc:
        raise WebhookSignatureError("Invalid Pey webhook signature or expired timestamp.") from exc
    except Exception as exc:
        raise WebhookSignatureError(f"Webhook verification failed: {type(exc).__name__}") from exc

    if isinstance(verified, (bytes, str)):
        return json.loads(verified)
    return dict(verified)
