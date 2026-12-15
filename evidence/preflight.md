# Evidencia Preflight (G0)

**Fecha/Hora:** 2026-12-15 12:00:09 CDMX  
**Workspace:** `d:\julito\1MIO\pey_connect`

## 1. Inventario de Herramientas Locales
| Herramienta | Estado | Versión / Detalle |
|---|---|---|
| Git | DISPONIBLE | `git version 2.45.2.windows.1` (repo independiente inicializado en rama `main`) |
| Python | DISPONIBLE | `Python 3.11.9`, `pip 25.3`, `pytest 9.1.1` |
| Node / npm | DISPONIBLE | `v22.15.0` / `10.9.2` |
| AWS CLI | DISPONIBLE + AUTENTICADO | `aws-cli/2.43.7`, Cuenta `998106020802` (`user/cdk-deployer`), Región `us-east-2` |
| AWS CDK | DISPONIBLE + BOOTSTRAPPED | `2.1150.0 (build 5e0ae89)`, Stack `CDKToolkit`: `CREATE_COMPLETE` en `us-east-2` |
| Shopify CLI | NO INSTALADO GLOBALMENTE | Se puede invocar vía `npx @shopify/cli` cuando se configure la app en Shopify Partners |
| Paquetes Python globales | PARCIAL | `aws_cdk`, `constructs`, `httpx`, `requests`, `pydantic` instalados; `boto3`, `standardwebhooks`, `PyJWT` se instalarán en `.venv` del proyecto |

## 2. Verificación de API Oficial de Pey (`https://docs.pey.mx/openapi.json`)
- **Versión OpenAPI:** `2026-10-20`
- **Base URL:** `https://api.pey.mx`
- **Auth:** `Authorization: Bearer <api-key>`
- **Endpoints confirmados:**
  - `POST /codi/qr` (HTTP 201) -> retorna `{ id, qrString, qrImage }`
  - `POST /codi/pn` (HTTP 200) -> retorna `{ transactionId, codiId }`
  - `GET /transaction/{id}`, `GET /transaction/codi/qr/{id}`, `GET /transaction/api-key`, `GET /bank-account/{id}`
  - Webhooks: `codi.qr.payment_received` y `codi.pn.payment_received` firmados con `standardwebhooks`

## 3. Accesos Humanos Pendientes (Bloqueantes SOLO para E2E en vivo / deploy final)
1. **Shopify Partners + Tienda de Desarrollo:** Client ID, Client Secret (para almacenar en AWS Secrets Manager), dominio `.myshopify.com` de la tienda de desarrollo y autorización de instalación.
2. **Pey Portal:** API Key dedicada para Pey Connect (no reutilizar la de otros proyectos para no sobrescribir su webhook), `apiKeyId`, `bankAccountId` (si aplica) y Webhook Secret (`whsec_...`) tras registrar el endpoint desplegado.
3. **Confirmación de gastos/despliegue AWS:** Autorización para ejecutar `cdk deploy` en la cuenta `998106020802` (`us-east-2`) y autorización explícita antes de cualquier prueba CoDi con dinero real ($0.01 MXN no reembolsable).
4. **Confirmación con organizadores del hackatón:** Validar elegibilidad del flujo de pagos manuales + `orderMarkAsPaid` y acceso al FAQ (`pey.build/faq`).
