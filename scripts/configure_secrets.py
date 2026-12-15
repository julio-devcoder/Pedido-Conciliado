#!/usr/bin/env python3
"""Interactive helper to store Shopify & Pey credentials securely in AWS Secrets Manager.

Never prints or commits secrets. Run locally after `cdk deploy --context stage=dev`.
"""
from __future__ import annotations

import argparse
import getpass
import json
import secrets
import sys
import boto3


def main() -> int:
    parser = argparse.ArgumentParser(description="Configure Pey Connect AWS Secrets Manager secrets")
    parser.add_argument("--stage", default="dev")
    parser.add_argument("--region", default="us-east-2")
    args = parser.parse_args()

    sm = boto3.client("secretsmanager", region_name=args.region)
    shopify_secret_id = f"pey-connect/{args.stage}/shopify"
    pey_secret_id = f"pey-connect/{args.stage}/pey"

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

    print("\n=== Configurar Pey CoDi API (API Key nueva dedicada, NO la de Imprime Libre) ===")
    pey_api_key = getpass.getpass("Pey API Key Bearer (oculto): ").strip()
    pey_api_key_id = input("Pey API Key ID (ULID, ej. 01...): ").strip()
    pey_bank_account_id = input("Pey Bank Account ID (ULID, Enter si usas cuenta por defecto): ").strip()
    pey_webhook_secret = getpass.getpass("Pey Webhook Secret whsec_... (oculto): ").strip()

    if pey_api_key or pey_webhook_secret:
        pey_payload = {
            "apiKey": pey_api_key,
            "apiKeyId": pey_api_key_id,
            "bankAccountId": pey_bank_account_id,
            "webhookSecret": pey_webhook_secret,
        }
        sm.put_secret_value(SecretId=pey_secret_id, SecretString=json.dumps(pey_payload))
        print(f"[OK] Secreto actualizado: {pey_secret_id}")

    print("\nListo. Nota: si las Lambdas ya estaban calientes, espera ~1 min o actualiza la env var FORCE_REFRESH para recargar secretos en frío.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
