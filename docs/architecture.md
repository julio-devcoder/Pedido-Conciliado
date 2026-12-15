# Arquitectura Técnica — Pey Connect

## 1. Diagrama de Componentes (AWS Serverless + CDK)
```mermaid
flowchart LR
  A[Shopify Admin App] --> F[CloudFront OAC + S3]
  B[Comprador /pay/token] --> F
  A --> G[API Gateway HTTP API]
  B --> G
  G --> L[ApiHandler Lambda Python 3.12]
  L --> D[(DynamoDB Single Table)]
  L --> P[Pey CoDi API https://api.pey.mx]
  P -->|Standard Webhooks| W[WebhookHandler Lambda]
  W -->|TransactWrite + Outbox| D
  W --> Q[SQS + DLQ]
  E[EventBridge 1m] --> O[OutboxDispatcher Lambda]
  O --> D
  O --> Q
  Q --> C[ReconciliationWorker Lambda]
  C --> S[Shopify Admin GraphQL 2026-10]
  C --> D
```

## 2. Diseño Single-Table en DynamoDB (`pey-connect-{stage}`)
- `PK=SHOP#<domain>, SK=CONFIG`: configuración de tienda (sin secretos).
- `PK=SHOP#<domain>, SK=ORDER#<gid>`: puntero a `active_intent_id` vigente.
- `PK=SHOP#<domain>, SK=INTENT#<uuid>`: intención de cobro CoDi (centavos enteros, `codiQrId`, `qrString`, canal `commerce|recover|social`, expiración).
- `PK=PEY#<apiKeyId>#<providerId>, SK=MAP`: correlación autoritativa desde eventos Pey hacia `(shop_domain, intent_id)`.
- `PK=EVENT#pey#<webhookId>, SK=RECORD`: deduplicación atómica de webhooks.
- `PK=TXN#pey#<transactionId>, SK=RECORD`: registro único de transacción bancaria.
- `PK=SHOP#<domain>, SK=LOCK#<orderGid>`: bloqueo atómico por pedido (garantiza exactamente 1 transacción ganadora; pagos paralelos pasan a `EXCEPTION_DUPLICATE`).
- `PK=LINK#<sha256>, SK=RECORD`: enlace público temporal (solo hash SHA-256, nunca token plano).
- `PK=OUTBOX#<uuid>, SK=RECORD` (`GSI1PK=OUTBOX#PENDING`): patrón Outbox para recuperación automática ante fallos de publicación SQS.
- `PK=SHOP#<domain>, SK=AUDIT#<ts>#<id>`: bitácora saneada sin PII ni secretos.

## 3. Seguridad
- Secretos de Shopify y Pey aislados en **AWS Secrets Manager** (nunca en código ni en DynamoDB).
- Verificación criptográfica de webhooks Pey con SDK oficial `standardwebhooks` sobre bytes crudos (decodificando base64 de API Gateway).
- Validación de JWT de sesión Shopify (`HS256`, `exp`, `aud`, `iss`, `dest`, dominio `.myshopify.com` estricto) y HMAC-SHA256 en webhooks Shopify (`app/uninstalled`).
- Rate limiting por token y por IP para solicitudes Push CoDi; teléfonos redactados en logs y nunca persistidos.
