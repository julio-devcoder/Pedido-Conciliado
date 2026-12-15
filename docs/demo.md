# Guía de Demo y Envío — Hackatón México 2026 (Shopify Bounty)

## Instrucciones de prueba para el jurado (<= 950 caracteres)
1. Abrir la URL pública de demo (modo demo claramente rotulado con pedidos de ejemplo de una tienda Shopify mexicana en MXN).
2. En **Pedidos y cobros**, elegir un pedido elegible con método manual (`#1041`, `#1042` o `#1043`) y pulsar **Generar QR CoDi**.
3. Observar el QR CoDi dinámico con monto exacto y referencia numérica; generar un **Enlace Recover** o **Enlace Social** y abrir la vista móvil del comprador (`/pay/{token}`), donde también puede solicitar Push CoDi con consentimiento explícito.
4. Para verificar el motor real de conciliación sin realizar un cargo bancario, pulsar **Simular pago CoDi exacto (Demo)**: esto firma un evento real con `Standard Webhooks`, lo valida criptográficamente, adquiere el bloqueo atómico del pedido y marca el pedido como `PAID`.
5. Probar **Simular monto distinto (Excepción)** en otro pedido y verificar en la pestaña **Excepciones** que el pedido NO se acredita automáticamente.

## Guion de Video (<= 180 segundos)
- **0:00–0:20:** Problema real en México: tiendas Shopify con transferencias/pagos manuales pierden horas revisando capturas por WhatsApp.
- **0:20–0:45:** Mostrar **Pedido Conciliado**: un solo motor con 3 experiencias (**Commerce**, **Recover**, **Social**) y pedidos manuales elegibles vs no elegibles (ej. `#1044` con autorización de tarjeta bloqueado automáticamente).
- **0:45–1:40:** Generar QR CoDi, abrir vista móvil del comprador (`/pay/{token}`), mostrar opción Push CoDi con consentimiento, ejecutar cobro CoDi (real $0.01 MXN si accesos activos, o webhook firmado en demo etiquetado honestamente) y ver conciliación automática a `PAID`.
- **1:40–2:15:** Mostrar flujo Recover/Social con enlace temporal y mensaje editable para WhatsApp (sin spam automatizado).
- **2:15–2:40:** Mostrar manejo de excepciones (monto distinto / pago duplicado controlado) y arquitectura 100% AWS CDK (API Gateway + Lambda Python + DynamoDB + SQS/DLQ + Outbox).
- **2:40–3:00:** Cierre: valor para el comercio mexicano y candidatura al **Shopify Bounty**.

## Descripción de candidatura (<= 500 palabras)
**Pedido Conciliado** es una aplicación independiente para Shopify orientada a comercios mexicanos que reciben pagos manuales e integra **CoDi®** mediante el API de **pey**. Participa por el **Shopify Bounty** del Hackatón México 2026.

Sobre un único motor serverless de conciliación, Pedido Conciliado ofrece tres experiencias: **Commerce** (generación de QR CoDi de monto exacto y conciliación automática para pedidos con método manual), **Recover** (enlaces opacos temporales y mensaje editable de WhatsApp para recuperar pedidos ya creados pendientes de pago) y **Social** (el mismo flujo seguro para pedidos originados en canales sociales y registrados en Shopify).

El sistema implementa estrictas garantías financieras: todos los importes se procesan en centavos enteros (`MXN`), valida firmas y ventana temporal con **Standard Webhooks**, utiliza un patrón **Outbox** durable en **DynamoDB** con **SQS + DLQ** y **EventBridge**, y aplica un bloqueo atómico por pedido (`LOCK#orderGid`) que impide acreditar dos veces una orden ante pagos paralelos o reenvíos. Toda discrepancia (monto distinto, pago duplicado, pago tardío tras expiración o pedido cancelado) se registra en la bandeja de **Excepciones** sin acreditar ni reembolsar automáticamente.

Toda la infraestructura está definida con **AWS CDK (Python)** desplegando **API Gateway HTTP API**, **AWS Lambda (Python 3.12)**, **DynamoDB on-demand**, **SQS/DLQ**, **Secrets Manager** y **S3 privado + CloudFront OAC**.
