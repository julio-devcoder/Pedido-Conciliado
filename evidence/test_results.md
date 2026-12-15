# Evidencia de Pruebas y Verificación — Pey Connect

**Fecha:** 2026-12-15 (CDMX)

## 1. Pruebas Unitarias, Concurrencia y Adversas (`pytest backend/tests -v`)
- **Resultado:** `18 passed in 0.75s` (0 fallos, 0 omitidos).
- **Casos verificados (Tabla de Aceptación Sección 10):**
  - `test_money_strict_cents_parsing`: centavos enteros, rechazo de >2 decimales, negativos y monedas ≠ MXN.
  - `test_invalid_pey_signature_and_stale_timestamp`: firma `standardwebhooks` inválida y timestamp fuera de ventana -> 401, cero efectos.
  - `test_happy_path_qr_and_webhook_replay`: firma válida + monto exacto -> 1 conciliación; reenvío idéntico -> sin doble efecto; métricas verificadas.
  - `test_parallel_duplicate_transactions_single_winner`: 2 transacciones distintas en paralelo sobre el mismo QR/pedido -> 1 ganadora (`RECONCILED`), 1 `EXCEPTION_DUPLICATE`, `orderMarkAsPaid` invocado exactamente 1 vez.
  - `test_amount_and_account_mismatch_rejected`: importe distinto (`149.99` vs `150.00`) y `bankAccountId` incorrecto -> excepción, cero mutaciones.
  - `test_late_payment_after_qr_expiration`: QR expirado + pago tardío -> `EXCEPTION_LATE_PAYMENT` registrado, no ignorado, no acreditado automáticamente.
  - `test_cancelled_order_before_reconciliation`: pedido cancelado antes de conciliar -> `EXCEPTION_ORDER_CANCELLED`, cero mutaciones.
  - `test_shopify_timeout_before_and_after_effect`: timeout previo (`RETRYABLE`), timeout posterior al efecto remoto (`UNKNOWN` manteniendo lock ganador, y al re-verificar estado `PAID` -> `EXCEPTION_SHOPIFY_UNCERTAIN` sin reintento ciego).
  - `test_outbox_recovers_after_sqs_publish_failure`: fallo al publicar en SQS tras persistir en DB -> outbox permanece `PENDING` y `dispatch_pending_outbox()` lo recupera y publica.
  - `test_graphql_user_errors_not_false_success`: HTTP 200 con `userErrors` -> `EXCEPTION_SHOPIFY_USER_ERROR`, sin falso éxito.
  - `test_jwt_auth_and_tenant_isolation`: JWT inválido -> 401; Tenant A solicitando recurso de Tenant B -> 404 sin filtración.
  - `test_public_link_security_and_push_rate_limit`: token público sin PII, consentimiento Push obligatorio (400), rate limit por token (429 al 4.º intento), token adivinado (404).
  - `test_shopify_uninstall_revokes_shop`: webhook HMAC `app/uninstalled` revoca tienda y bloquea nuevas acciones (403).
  - `test_intent_reuse_unknown_event_and_base64_webhook`: recarga reutiliza intento activo sin llamar dos veces a Pey; evento desconocido base64 auditado sin efectos indebidos.
  - `test_full_demo_api_lifecycle_and_public_pay_flow`: ciclo completo HTTP API (`/health`, `/api/config`, `/api/orders`, `/api/orders/{id}/intents`, `/api/intents/{id}/share`, `/api/public/pay/{token}` con `Referrer-Policy: no-referrer`, `/api/demo/simulate-payment`, `/api/metrics`).
  - `test_shopify_orders_create_webhook_auto_creates_intent`: webhook HMAC `orders/create` genera automáticamente QR CoDi + enlace `/pay/{token}` para pedidos manuales y omite limpiamente pedidos con tarjeta.
  - `test_webhook_correlates_when_shop_pey_api_key_id_is_empty`: correlación automática por comodín `*` cuando `PEY_API_KEY_ID` no está configurado en tienda.
  - `test_same_transaction_parallel_workers_single_mark_paid`: dos workers ejecutando simultáneamente el mismo `transactionId` ejecutan `orderMarkAsPaid` **estrictamente una vez** mediante bloqueo condicional con lease.

## 2. Infraestructura AWS CDK 100% Reproducible (`cd infra; cdk synth` y `cdk deploy`)
- **Resultado:** Síntesis limpia sin carpetas preconstruidas (`infra/layer` y `frontend/dist` eliminados previamente) y despliegue completo (`96.68s`) exclusivamente mediante AWS CDK (`ILocalBundling` para `BackendDepsLayer` desde `backend/requirements-lambda.txt` y `s3_deployment.BucketDeployment` para el frontend React + `config.json` + invalidación CloudFront).
- **Recursos verificados en plantilla:** DynamoDB (`PeyConnectTable` + `GSI1`), Secrets Manager (`ShopifyCredentialsSecret`, `PeyCredentialsSecret`), SQS + DLQ (`ReconciliationQueue`, `ReconciliationDLQ`), 4 Lambdas Python 3.12 (`ApiHandler`, `WebhookHandler`, `ReconciliationWorker`, `OutboxDispatcher`), EventBridge (`OutboxScheduleRule`), API Gateway HTTP API (`PeyConnectHttpApi`), S3 privado + CloudFront OAC (`FrontendBucket`, `FrontendDistribution`), CloudWatch Alarms (`ReconciliationDLQAlarm`, `WebhookErrorAlarm`).

## 3. Compilación Frontend (`cd frontend; npm run build`)
- **Resultado:** `tsc && vite build` exitoso (`0` errores de TypeScript, bundle `dist/assets/index-CmXHxmfC.js` 62.50 kB gzip en 916ms).

## 4. Higiene de Secretos
- Escaneo de patrones (`AKIA...`, `shpat_`, `shpss_`) sobre todos los archivos del repositorio: **0 coincidencias**.

## 5. Despliegue AWS (`PeyConnect-dev` en `us-east-2`) y Smoke Remoto
- **Stack:** `PeyConnect-dev` (`CREATE_COMPLETE`, 0 colisión con `ImprimeLibreStack`).
- **FrontendUrl:** `https://d5hqpo34lt85t.cloudfront.net` (HTTP 200 verificado).
- **HttpApiUrl:** `https://hxeqr3wqwg.execute-api.us-east-2.amazonaws.com`
- **DynamoDB Table:** `pey-connect-dev`
- **Smoke Remoto (`scripts/smoke.py --base-url https://hxeqr3wqwg.execute-api.us-east-2.amazonaws.com`):**
  - `GET /health` -> `200 {'status': 'ok', 'service': 'pey-connect'}`
  - `POST /webhooks/pey` (sin firma) -> `401` rechazado
  - `GET /api/config` -> `200 shopDomain='pey-connect-demo.myshopify.com', demoMode=False, livePeyEnabled=True, liveShopifyEnabled=True, shopifyApiVersion='2026-10'`
  - `GET /api/orders` -> `200` (`count=0` inicial antes de crear pedido de prueba)
  - Rebranding público aplicado conforme a Regla 6.8: **Pedido Conciliado** (`frontend` actualizado en S3 + CloudFront).

## 6. Prueba E2E Real en Vivo ($0.01 MXN CoDi + Shopify) — 15/12/2026
- **Tienda:** `pey-connect-demo.myshopify.com` (México, MXN, método manual `CoDi`, Protected Customer Data Nivel 1 concedido).
- **Pedido de prueba:** `#1001` (`gid://shopify/Order/19074815000736`, `$0.01 MXN`).
- **QR CoDi generado en vivo vía `https://api.pey.mx/codi/qr`:** `codiQrId: 35ad3d16e1` (`intentId: int_c8ced5b052b744de`).
- **Pago real ejecutado:** `$0.01 MXN` desde app bancaria mexicana (`transactionId: 01M9XTFHHS3DNJTGG9SB77MB14`, `trackingKey: 2026121540014CODI0000493239840`).
- **Resultado en AWS (`21:42:05Z -> 21:42:09Z`):**
  - `WebhookHandler` validó firma `Standard Webhooks` (`codi.qr.payment_received`) y persistió `EVENT#`, `TXN#` y `OUTBOX#`.
  - `ReconciliationWorker` adquirió `LOCK#`, validó importe exacto (`1` centavo), ejecutó `orderMarkAsPaid` en Shopify GraphQL `2026-10` y marcó `OUTBOX#` como `DONE`.
  - Estado final verificado en Shopify (`GET /api/orders`): `displayFinancialStatus: PAID`, `outstandingCents: 0`.
- **Verificación post-despliegue CDK (`BucketDeployment`):**
  - `GET https://d5hqpo34lt85t.cloudfront.net/config.json` -> `200 {"apiBaseUrl":"https://hxeqr3wqwg.execute-api.us-east-2.amazonaws.com"}`
  - `GET https://d5hqpo34lt85t.cloudfront.net/` -> `200`
  - `GET https://hxeqr3wqwg.execute-api.us-east-2.amazonaws.com/health` -> `200`
  - `GET https://hxeqr3wqwg.execute-api.us-east-2.amazonaws.com/api/orders` -> `200` (`#1001 PAID commerce RECONCILED`)



