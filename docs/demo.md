# Guía de Demo y Envío — Hackatón México 2026 (Shopify Bounty)

## Recursos en Vivo Desplegados
- **Panel Admin (Pedido Conciliado):** `https://d5hqpo34lt85t.cloudfront.net/`
- **API Backend (API Gateway + Lambda Python 3.12):** `https://hxeqr3wqwg.execute-api.us-east-2.amazonaws.com`
- **Tienda Shopify de desarrollo:** `https://pey-connect-demo.myshopify.com` (*Café Monte Albán*, contraseña de escaparate: `tighao`, moneda `MXN`, método manual `CoDi` activo)
- **Credencial de acceso al panel para jurado:** Se entrega en el formulario de postulación (`ADMIN_ACCESS_TOKEN` de bajo privilegio solo lectura/conciliación de la tienda demo; nunca en Git).

## Instrucciones de prueba para el jurado (<= 950 caracteres)
1. Abrir `https://d5hqpo34lt85t.cloudfront.net/` e ingresar el token de jurado proporcionado en el formulario en **"Conectar panel"**.
2. En **Pedidos y cobros**, verificar el pedido `#1001` ($0.01 MXN) ya conciliado en vivo (`PAID` / `RECONCILED`) con evidencia bancaria real de pey (`01M9XTFHHS3DNJTGG9SB77MB14`).
3. Para probar un cobro nuevo: entrar a `https://pey-connect-demo.myshopify.com` (clave `tighao`), agregar **Prueba CoDi $0.01 MXN — Postal Digital** y completar el checkout con método **CoDi**.
4. El webhook `orders/create` genera automáticamente el QR CoDi y su enlace `/pay/{token}`. Abrir **Ver QR CoDi** (o **Enlace Recover / Social -> Vista comprador**) y escanear con app bancaria en México: en ~3s el panel y Shopify pasan a `PAID`.
5. Para pruebas offline sin dinero real, ejecutar `scripts/local_dev_server.py` (Modo Demo con botones simulados y webhooks firmados).

## Guion de Video (<= 180 segundos — grabar antes de las 23:59 CDMX)
- **0:00–0:20:** Problema real en México: comercios en Shopify que aceptan transferencias/pagos manuales pierden horas validando capturas de pantalla.
- **0:20–0:45:** Mostrar tienda real en Shopify (*Café Monte Albán*, `pey-connect-demo.myshopify.com`), catálogo en MXN y checkout eligiendo método manual **CoDi**.
- **0:45–1:40:** Mostrar **Pedido Conciliado** (`https://d5hqpo34lt85t.cloudfront.net/`): el webhook `orders/create` crea el QR CoDi real vía `api.pey.mx/codi/qr`, abrir vista móvil `/pay/{token}` (y opción Push CoDi), pagar `$0.01 MXN` desde app bancaria y ver en vivo cómo el panel y Shopify cambian automáticamente a `PAID` en ~3 segundos.
- **1:40–2:10:** Mostrar los tres flujos sobre el motor común (**Commerce**, **Recover** y **Social**, clasificados por etiquetas `recover`/`social` del pedido en Shopify) compartiendo el enlace opaco temporal `/pay/{token}` y plantilla manual de WhatsApp.
- **2:10–2:40:** Mostrar manejo de excepciones/concurrencia (18/18 pruebas automatizadas: firmas `Standard Webhooks`, bloqueo atómico contra duplicados y carreras, Outbox + SQS/DLQ) y arquitectura 100% **AWS CDK**.
- **2:40–3:00:** Cierre: valor para comercios mexicanos y candidatura al **Shopify Bounty**.

## Descripción de candidatura (<= 500 palabras)
**Pedido Conciliado** es una aplicación independiente para Shopify orientada a comercios mexicanos que reciben pagos manuales e integra **CoDi®** mediante el API de **pey**. Participa por el **Shopify Bounty** del Hackatón México 2026.

Sobre un único motor serverless de conciliación, Pedido Conciliado soporta tres flujos operativos (**Commerce**, **Recover** y **Social**): cuando un pedido elegible se crea con método manual en Shopify (`orders/create`), genera un código QR CoDi de monto exacto vía `POST /codi/qr` (y enlace opaco temporal `/pay/{token}` con opción Push CoDi `POST /codi/pn` y consentimiento explícito). Al recibir confirmación bancaria firmada con **Standard Webhooks** (`codi.qr.payment_received` / `codi.pn.payment_received`), verifica importe exacto en centavos MXN, adquiere un bloqueo atómico con lease en **DynamoDB** y concilia el pedido en Shopify mediante `orderMarkAsPaid`.

Toda discrepancia (importe distinto, pago duplicado o paralelo, pago tardío tras expiración o pedido cancelado) se registra en **Excepciones** sin acreditar ni reembolsar automáticamente. Todo el proyecto —incluyendo DynamoDB, SQS/DLQ, Outbox con EventBridge, API Gateway HTTP API, Lambdas Python 3.12, Secrets Manager, S3 privado y CloudFront OAC— se despliega de forma reproducible únicamente mediante **AWS CDK**.
