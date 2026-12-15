# G0 — Evaluación, Validación de Idea y Elegibilidad (Shopify Bounty — Hackatón México 2026)

**Fecha de evaluación:** 15 de diciembre de 2026 (12:00 CDMX)  
**Plazo límite reportado:** 15 de diciembre de 2026, 23:59 CDMX (~12 horas restantes; 2 horas reservadas para G5).

## 1. Validación frente al Shopify Bounty
- **Premio confirmado (`pey.build/prizes`):** $60,000 MXN + 12 meses de plan MAX de Pey (un ganador, puede quedar desierto).
- **Stack obligatorio confirmado:**
  - Infraestructura desplegada 100% mediante **AWS CDK** (Python).
  - APIs en **Amazon API Gateway** (HTTP API) + **AWS Lambda (Python)**.
  - Persistencia en **Amazon DynamoDB** (on-demand, single-table design).
  - Procesamiento confiable asíncrono con **Amazon SQS + DLQ** y patrón **Outbox**.
  - Frontend React + TypeScript servido en **S3 privado + CloudFront OAC**.
- **Criterios de evaluación:** CoDi/Pey (30%), Impacto (25%), Ejecución técnica (15%), UX (15%), Originalidad (15%).

## 2. Análisis de la Idea (Fortalezas y Riesgos)
### Fortalezas competitivas
1. **Problema real en México:** Los comercios mexicanos en Shopify que habilitan transferencias/pagos manuales pierden horas validando capturas de pantalla por WhatsApp y conciliando pedidos manualmente.
2. **Integración CoDi real vía Pey (30% del puntaje):** Usa `POST /codi/qr` (QR dinámico con monto exacto) y `POST /codi/pn` (Notificación Push CoDi a teléfono de 10 dígitos con consentimiento), webhooks firmados con **Standard Webhooks** (`codi.qr.payment_received` y `codi.pn.payment_received`), y verificación contra `GET /transaction/{id}` / `GET /transaction/codi/qr/{id}` (verificado en OpenAPI `https://docs.pey.mx/openapi.json` v2026-10-20).
3. **Un solo motor, tres experiencias cohesivas (Originalidad + Impacto):**
   - **Commerce:** Cobro CoDi y conciliación automática para pedidos manuales pendientes.
   - **Recover:** Enlace opaco de pago de vigencia limitada para pedidos impagados existentes + compartir por WhatsApp (operador humano, sin spam automatizado).
   - **Social:** Mismo flujo para pedidos creados en Shopify provenientes de canales sociales.
4. **Rigor de ingeniería (Ejecución):** Consistencia estricta en centavos (`int` / `Decimal`), idempotencia en webhooks y creación de intenciones, bloqueo atómico por pedido (`LOCK#orderGid`), detección explícita de excepciones (monto distinto, pago duplicado, pago tardío, pedido cancelado/modificado), sin marcar fulfillment automáticamente.

### Riesgos y Puerta de Decisión G0 (Compliance Shopify y Pey)
| Riesgo | Evaluación | Mitigación / Guarda aplicada |
|---|---|---|
| **Elegibilidad sin Payments App Extension nativa** | Shopify restringe las *Payments App Extensions* nativas a socios aprobados (proceso fuera del alcance de un hackatón de 1 día). `pey.build/faq` no estuvo accesible para confirmar si el patrocinador acepta flujo de pagos manuales + `orderMarkAsPaid`. | **No** insertamos opciones en el checkout de Shopify ni creamos un checkout alternativo ni eludimos tarifas. Operamos exclusivamente sobre pedidos existentes con método de pago manual explícitamente configurado (`orderMarkAsPaid` con scope `write_orders` y permiso `mark_orders_as_paid`). Dejar constancia honesta y consultar al organizador. |
| **Uso de enlaces de cobro desde app (Shopify API Terms)** | La mutación `orderMarkAsPaid` existe técnicamente, pero su uso debe respetar los Términos de API de Shopify (no desviar checkout). | La página `/pay/{token}` opera bajo bandera de política (`PUBLIC_PAY_ENABLED`) y vincula únicamente pedidos ya creados con método manual. Si G0 restringe enlaces públicos, la app sigue operando en modo **conciliación pura** de cobros CoDi generados desde el Admin. |
| **Pruebas en producción de Pey ($0.01 MXN)** | La documentación OpenAPI oficial de Pey (`2026-10-20`) confirma que actualmente solo existe entorno `https://api.pey.mx` y recomienda probar en producción con `$0.01 MXN`. | Nunca ejecutar cobros reales automáticamente. Los scripts de smoke requieren bandera explícita `--live-payment` y autorización humana. |
| **Propiedad intelectual y marca (Regla 6.8)** | Si se gana el bounty, las bases contemplan cesión de derechos patrimoniales del entregable y la Regla 6.8 exige que el nombre público no parezca un producto oficial del patrocinador. | Nombre público actualizado a **Pedido Conciliado** (declarando en la descripción que integra CoDi® mediante el API de pey). Repositorio 100% independiente (`pey_connect`), sin código de otros proyectos (ej. Imprime Libre), sin logos oficiales sin permiso, y registro completo de terceros en `docs/third-party.md`. |

## 3. Veredicto G0
- **Estado de viabilidad técnica:** **GO para construir G1–G4 en modo completo (con adaptadores reales + mocks deterministas para pruebas offline).**
- **Estado de elegibilidad comercial/concurso:** **PENDIENTE DE CONFIRMACIÓN DEL ORGANIZADOR** sobre el uso de pagos manuales + `orderMarkAsPaid` frente a pasarela nativa (y obtención de accesos humanos para pruebas E2E en vivo). No se declara elegible ni listo para producción hasta contar con evidencia E2E y confirmación.

## 4. Fuentes verificadas (15/12/2026)
- `https://pey.build/prizes` — Premio $60,000 MXN + 12 meses MAX, stack obligatorio CDK/API Gateway/Lambda Python/DynamoDB.
- `https://docs.pey.mx/openapi.json` (versión `2026-10-20`) — Contratos exactos de `POST /codi/qr`, `POST /codi/pn`, `GET /transaction/{id}`, `GET /transaction/codi/qr/{id}`, `GET /bank-account/{id}`.
- `https://docs.pey.mx/docs/webhooks/codi/qr/` y `/pn/` — Eventos `codi.qr.payment_received`, `codi.pn.payment_received` y verificación `standardwebhooks`.
- `https://shopify.dev/docs/api/admin-graphql/latest/mutations/orderMarkAsPaid` — Mutación `orderMarkAsPaid`, scopes `write_orders` + `mark_orders_as_paid`.
