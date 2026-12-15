# Evidencia de Pruebas y Verificación — Pey Connect

**Fecha:** 2026-12-15 (CDMX)

## 1. Pruebas Unitarias, Concurrencia y Adversas (`pytest backend/tests -v`)
- **Resultado:** `15 passed in 1.00s` (0 fallos, 0 omitidos).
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

## 2. Infraestructura AWS CDK (`cd infra; cdk synth --no-notices`)
- **Resultado:** Síntesis CloudFormation exitosa (`PeyConnect-dev`).
- **Recursos verificados en plantilla:** DynamoDB (`PeyConnectTable` + `GSI1`), Secrets Manager (`ShopifyCredentialsSecret`, `PeyCredentialsSecret`), SQS + DLQ (`ReconciliationQueue`, `ReconciliationDLQ`), 4 Lambdas Python 3.12 (`ApiHandler`, `WebhookHandler`, `ReconciliationWorker`, `OutboxDispatcher`), EventBridge (`OutboxScheduleRule`), API Gateway HTTP API (`PeyConnectHttpApi`), S3 privado + CloudFront OAC (`FrontendBucket`, `FrontendDistribution`), CloudWatch Alarms (`ReconciliationDLQAlarm`, `WebhookErrorAlarm`).

## 3. Compilación Frontend (`cd frontend; npm run build`)
- **Resultado:** `tsc && vite build` exitoso (`0` errores de TypeScript, bundle `dist/assets/index-CmXHxmfC.js` 62.50 kB gzip en 916ms).

## 4. Higiene de Secretos
- Escaneo de patrones (`AKIA...`, `shpat_`, `shpss_`) sobre todos los archivos del repositorio: **0 coincidencias**.

