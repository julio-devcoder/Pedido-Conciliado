#!/usr/bin/env python3
"""Interactive helper to store Shopify & Pey credentials securely in AWS Secrets Manager.

Never prints or commits secrets. Run locally after `cdk deploy --context stage=dev`.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import secrets
import sys
from pathlib import Path
import boto3
import httpx


def _exchange_client_credentials(shop_domain: str, client_id: str, client_secret: str) -> str:
    url = f"https://{shop_domain}/admin/oauth/access_token"
    with httpx.Client(timeout=15.0) as client:
        resp = client.post(
            url,
            json={
                "client_id": client_id,
                "client_secret": client_secret,
                "grant_type": "client_credentials",
            },
        )
    if resp.status_code != 200:
        print(
            f"[ERROR] Shopify client_credentials exchange failed (HTTP {resp.status_code}): {resp.text[:300]}",
            file=sys.stderr,
        )
        sys.exit(1)
    token = resp.json().get("access_token", "").strip()
    if not token:
        print("[ERROR] Shopify response did not include access_token.", file=sys.stderr)
        sys.exit(1)
    return token


def _save_admin_token_to_dotenv(dotenv_path: Path, admin_token: str) -> None:
    if not dotenv_path.exists():
        return
    lines = dotenv_path.read_text(encoding="utf-8").splitlines()
    updated = False
    new_lines = []
    for line in lines:
        if line.strip().startswith("ADMIN_ACCESS_TOKEN="):
            new_lines.append(f"ADMIN_ACCESS_TOKEN={admin_token}")
            updated = True
        else:
            new_lines.append(line)
    if not updated:
        new_lines.append(f"ADMIN_ACCESS_TOKEN={admin_token}")
    dotenv_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def _load_dotenv(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if not path.exists():
        return env
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def main() -> int:
    parser = argparse.ArgumentParser(description="Configure Pey Connect AWS Secrets Manager secrets")
    parser.add_argument("--stage", default="dev")
    parser.add_argument("--region", default="us-east-2")
    parser.add_argument("--from-env", action="store_true", help="Read values from local .env file without prompting")
    args = parser.parse_args()

    sm = boto3.client("secretsmanager", region_name=args.region)
    shopify_secret_id = f"pey-connect/{args.stage}/shopify"
    pey_secret_id = f"pey-connect/{args.stage}/pey"

    if args.from_env:
        dotenv_path = Path(__file__).resolve().parents[1] / ".env"
        dotenv = _load_dotenv(dotenv_path)
        shop_domain = dotenv.get("SHOPIFY_SHOP_DOMAIN", "").strip().lower()
        client_id = dotenv.get("SHOPIFY_CLIENT_ID", "").strip()
        client_secret = dotenv.get("SHOPIFY_CLIENT_SECRET", "").strip()
        offline_token = dotenv.get("SHOPIFY_ACCESS_TOKEN", "").strip()
        manual_methods = dotenv.get(
            "SHOPIFY_ALLOWED_MANUAL_METHODS",
            "Transferencia bancaria,CoDi,Bank Deposit,Cash on Delivery (COD)",
        )
        admin_token = dotenv.get("ADMIN_ACCESS_TOKEN", "").strip()
        if not admin_token:
            admin_token = secrets.token_urlsafe(24)
            _save_admin_token_to_dotenv(dotenv_path, admin_token)
            print("[OK] ADMIN_ACCESS_TOKEN generado y guardado en .env local.")
        pey_api_key = dotenv.get("PEY_API_KEY", "").strip()
        pey_api_key_id = dotenv.get("PEY_API_KEY_ID", "").strip()
        pey_bank_account_id = dotenv.get("PEY_BANK_ACCOUNT_ID", "").strip()
        pey_webhook_secret = dotenv.get("PEY_WEBHOOK_SECRET", "").strip()
    else:
        dotenv_path = None
        dotenv = {}
        print("=== Configurar Shopify (presiona Enter para omitir un campo si aún no lo tienes) ===")
        shop_domain = input("Dominio Shopify Dev Store (ej. mi-tienda.myshopify.com): ").strip().lower()
        client_id = input("Shopify App Client ID: ").strip()
        client_secret = getpass.getpass("Shopify App Client Secret / Webhook Secret (oculto): ").strip()
        offline_token = getpass.getpass("Shopify Admin API Access Token shpat_... (oculto): ").strip()
        manual_methods = input(
            "Métodos manuales permitidos [Transferencia bancaria,CoDi,Bank Deposit,Cash on Delivery (COD)]: "
        ).strip() or "Transferencia bancaria,CoDi,Bank Deposit,Cash on Delivery (COD)"

        admin_token = getpass.getpass(
            "Token admin standalone para abrir el dashboard fuera de Shopify (Enter para autogenerar uno seguro): "
        ).strip()
        if not admin_token:
            admin_token = secrets.token_urlsafe(24)
            print(f"Token admin generado (guárdalo para abrir ?adminToken=... en CloudFront): {admin_token}")

        print("\n=== Configurar Pey CoDi API (API Key nueva dedicada, NO la de Imprime Libre) ===")
        pey_api_key = getpass.getpass("Pey API Key Bearer (oculto): ").strip()
        pey_api_key_id = input("Pey API Key ID (ULID, ej. 01...): ").strip()
        pey_bank_account_id = input("Pey Bank Account ID (ULID, Enter si usas cuenta por defecto): ").strip()
        pey_webhook_secret = getpass.getpass("Pey Webhook Secret whsec_... (oculto): ").strip()

    if offline_token.startswith("shpss_") and shop_domain and client_id:
        print(f"[INFO] Intercambiando client_credentials con {shop_domain} para obtener access_token...")
        offline_token = _exchange_client_credentials(shop_domain, client_id, offline_token)
        print(f"[OK] Access token obtenido correctamente (prefijo: {offline_token[:6]}...).")

    if shop_domain or client_id or client_secret or offline_token:
        shopify_payload = {
            "shopDomain": shop_domain,
            "clientId": client_id,
            "clientSecret": client_secret,
            "offlineAccessToken": offline_token,
            "adminAccessToken": admin_token,
            "allowedManualMethods": [m.strip() for m in manual_methods.split(",") if m.strip()],
        }
        sm.put_secret_value(SecretId=shopify_secret_id, SecretString=json.dumps(shopify_payload))
        print(f"[OK] Secreto actualizado: {shopify_secret_id}")

    if pey_api_key or pey_webhook_secret:
        pey_payload = {
            "apiKey": pey_api_key,
            "apiKeyId": pey_api_key_id,
            "bankAccountId": pey_bank_account_id,
            "webhookSecret": pey_webhook_secret,
        }
        sm.put_secret_value(SecretId=pey_secret_id, SecretString=json.dumps(pey_payload))
        print(f"[OK] Secreto actualizado: {pey_secret_id}")

    print("\nListo. Si las Lambdas estaban calientes, espera ~1 min o fuerza recarga en frío.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
