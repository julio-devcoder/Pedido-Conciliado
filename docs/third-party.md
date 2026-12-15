# Declaración de Dependencias de Terceros y Componentes Previos

**Proyecto:** Pedido Conciliado (nombre interno del repositorio `pey_connect`, creado desde cero de forma 100% independiente para Hackatón México 2026 — Shopify Bounty, cumpliendo Regla 6.8 de marca).  
**Componentes previos incorporados:** Ninguno. No se reutilizó código de Imprime Libre ni de otros proyectos previos.  
**Activos de marca:** No se incorporaron logotipos registrados de Shopify, Banxico, CoDi ni Pey sin autorización.

## Dependencias Backend (Python)
| Paquete | Versión | Licencia | Origen |
|---|---|---|---|
| `boto3` | 1.35.99 | Apache-2.0 | PyPI (AWS SDK for Python) |
| `httpx` | 0.27.2 | BSD-3-Clause | PyPI |
| `PyJWT` | 2.10.1 | MIT | PyPI |
| `standardwebhooks` | 1.0.0 | MIT | PyPI (Standard Webhooks official SDK) |
| `pytest` | 8.3.4 | MIT | PyPI (solo pruebas) |

## Dependencias Infraestructura (AWS CDK)
| Paquete | Versión | Licencia | Origen |
|---|---|---|---|
| `aws-cdk-lib` | >=2.170.0,<3.0.0 | Apache-2.0 | PyPI (AWS CDK) |
| `constructs` | >=10.0.0,<11.0.0 | Apache-2.0 | PyPI |

## Dependencias Frontend (React / TypeScript)
| Paquete | Versión | Licencia | Origen |
|---|---|---|---|
| `react` / `react-dom` | ^18.3.1 | MIT | npm |
| `qrcode` | ^1.5.4 | MIT | npm |
| `vite` / `@vitejs/plugin-react` | ^6.0.3 / ^4.3.4 | MIT | npm (build tooling) |
| `typescript` | ^5.6.3 | Apache-2.0 | npm (build tooling) |
