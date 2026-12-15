# Registro de Decisiones de Arquitectura (ADR) — Pey Connect

## ADR-001: Stack AWS 100% Serverless en Python + CDK
- **Decisión:** Usar AWS CDK (Python) para desplegar API Gateway HTTP API, AWS Lambda (Python 3.12), DynamoDB on-demand (single-table), SQS + DLQ, Secrets Manager, S3 privado + CloudFront OAC.
- **Justificación:** Requisito obligatorio del Shopify Bounty; sin NAT Gateway ni RDS para mantener costos mínimos.

## ADR-002: Dominio Puro Separado de Adaptadores
- **Decisión:** Estructurar `backend/` en `domain/` (modelos, dinero en centavos, máquinas de estado, motor de conciliación), `repositories/` (interfaz + implementación DynamoDB + implementación en memoria para tests rápidos), `adapters/` (Pey API real, Shopify Admin GraphQL real, Standard Webhooks, Shopify HMAC/JWT) y `handlers/` (API Lambda, Webhook Lambda, SQS Worker Lambda, Outbox Dispatcher Lambda).
- **Justificación:** Permite pruebas unitarias y adversas deterministas offline al 100% sin mockear internos frágiles, y garantiza que la lógica de negocio es idéntica en tests y en AWS.

## ADR-003: Consistencia Monetaria y Concurrencia
- **Decisión:** Todo importe se representa en centavos enteros (`int`) parseado estrictamente vía `Decimal(str(val))` con máximo 2 decimales y moneda `MXN`. Nunca se usa `float` para comparaciones ni decisiones.
- **Bloqueo por pedido:** Escritura condicional en `PK=SHOP#<domain>, SK=LOCK#<orderGid>` garantiza que solo una transacción bancaria (`winningTxnId`) puede conciliar un pedido. Pagos paralelos o duplicados con distinto `transactionId` se marcan como `EXCEPTION_DUPLICATE` sin mutar Shopify.

## ADR-004: Patrón Outbox Durable para Webhooks
- **Decisión:** El Webhook Lambda verifica firma (`standardwebhooks` / HMAC Shopify), persiste evento + transacción + registro `OUTBOX#<id>` atómicamente en DynamoDB (`transact_write_items`), e intenta publicar a SQS inmediatamente. Si SQS falla, el evento ya es durable en `OUTBOX#` y un despachador programado (EventBridge cada 1 min) lo reenvía a SQS.
- **Justificación:** Elimina pérdida de pagos por fallos transitorios entre DynamoDB y SQS.

## ADR-005: Generación de QR Client-Side desde `qrString`
- **Decisión:** Invocar `POST /codi/qr` con `generateImage: false` por defecto (según recomendación oficial de OpenAPI Pey para menor latencia) y renderizar el QR CoDi en el frontend con librería estándar `qrcode` a partir de `qrString` (con fallback a `qrImage` si está presente).
- **Justificación:** Menor latencia en Lambda y QR nítido SVG/Canvas en móvil.
