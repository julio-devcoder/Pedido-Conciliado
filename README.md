# Pedido Conciliado — Conciliación CoDi para Shopify (Hackatón México 2026 — Shopify Bounty)

**Pedido Conciliado** (aplicación independiente conforme a la Regla 6.8 del Hackatón México 2026; nombre interno del repositorio: `pey_connect`) vincula pedidos elegibles de pago manual en **Shopify** con cobros **CoDi®** mediante el API de **pey** (`https://api.pey.mx`), verifica confirmaciones bancarias firmadas con **Standard Webhooks** y concilia pedidos de forma segura e idempotente sobre infraestructura 100% **AWS CDK + API Gateway + Lambda Python + DynamoDB + SQS/DLQ**.

> **Nota de transparencia (Puerta G0 y Regla 6.8):** Pedido Conciliado no es un producto oficial de pey ni de Shopify; integra CoDi® mediante el API público de pey y opera sobre pedidos existentes con método de pago manual configurado (`orderMarkAsPaid`), sin inyectar opciones en el checkout nativo de Shopify ni eludir tarifas. Ver análisis completo en [docs/eligibility.md](docs/eligibility.md).

## Estructura del Proyecto
- `infra/`: Stack AWS CDK en Python (`PeyConnectStack`).
- `backend/`: Dominio puro (`domain/`), adaptadores oficiales (`adapters/pey.py`, `adapters/shopify.py`), repositorios (`repositories/dynamodb.py`, `memory.py`), handlers AWS Lambda (`handlers/`) y pruebas (`tests/`).
- `frontend/`: SPA React + TypeScript (vista Admin embebida y vista móvil del comprador `/pay/:token`).
- `scripts/`: Puente local Lambda (`local_dev_server.py`) y prueba smoke segura (`smoke.py`).
- `docs/` y `evidence/`: Elegibilidad G0, arquitectura, ADRs, dependencias de terceros y evidencia preflight.

## Prerrequisitos
- Python 3.11+ (runtime Lambda: Python 3.12)
- Node.js 20+ y npm
- AWS CLI configurado + AWS CDK CLI (`npm i -g aws-cdk`)

## 1. Ejecutar pruebas automatizadas (offline, 0 costo)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\pytest.exe backend\tests -v
```

## 2. Validar infraestructura AWS CDK (`cdk synth`)
```powershell
cd infra
cdk synth --no-notices
```

## 3. Correr Demo Local completa (Backend Lambda Bridge + Frontend React)
En una terminal (backend):
```powershell
.\.venv\Scripts\python.exe scripts\local_dev_server.py
```
En otra terminal (frontend):
```powershell
cd frontend
npm install
npm run dev
```
Abrir `http://localhost:5173`. Para smoke test seguro (sin cargos reales):
```powershell
.\.venv\Scripts\python.exe scripts\smoke.py --base-url http://127.0.0.1:8000
```

## 4. Despliegue en AWS (requiere autorización explícita)
1. Verificar identidad y región: `aws sts get-caller-identity` (`us-east-2` con `CDKToolkit` listo).
2. Revisar cambios: `cd infra; cdk diff`
3. Desplegar: `cdk deploy --context stage=dev`
4. Configurar secretos en AWS Secrets Manager (nunca en el repositorio):
   - `pey-connect/dev/shopify`: `{"clientId":"...","clientSecret":"...","offlineAccessToken":"..."}`
   - `pey-connect/dev/pey`: `{"apiKey":"...","webhookSecret":"whsec_..."}`
5. Construir y subir frontend a S3 + invalidar CloudFront:
   ```powershell
   cd frontend
   $env:VITE_API_BASE_URL="<HttpApiUrl_del_output_CDK>"
   npm run build
   aws s3 sync dist/ s3://<FrontendBucketName>/ --delete
   ```
6. Registrar `<HttpApiUrl>/webhooks/pey` en el Portal de Pey (con una API Key dedicada exclusivamente a Pey Connect) y `<HttpApiUrl>/webhooks/shopify` en Shopify Partners (`app/uninstalled`).

## 5. Rollback y Limpieza tras el concurso
```powershell
cd infra
cdk destroy --context stage=dev
```
