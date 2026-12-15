# Pey Connect — contexto, especificación y orden de ejecución
**Versión 1.0 · 15 de diciembre de 2026 · Documento maestro para Codex / Antigravity**

## 0. Mandato al agente
Actúa como ingeniero responsable de entregar un MVP funcional al Shopify Bounty del Hackatón México 2026. No te limites a proponer código: inspecciona el workspace, implementa, ejecuta pruebas, despliega cuando existan credenciales y documenta evidencia. Prioriza el recorrido real de extremo a extremo frente a funcionalidades accesorias. No inventes resultados ni endpoints. No publiques secretos, no hagas compras ni habilites servicios de pago sin autorización. No uses datos reales de terceros. No modifiques Imprime Libre ni otros proyectos. Mantén este producto en un repositorio independiente. Si falta un acceso humano, registra exactamente qué falta y continúa las tareas independientes. No solicites credenciales en texto plano por chat. No declares la app elegible ni lista para producción hasta contar con evidencia suficiente.

## 1. Contexto del concurso
- Shopify Bounty patrocinado por Pey: $60,000 MXN y 12 meses del plan MAX; un ganador, posible premio desierto. Fuente oficial: https://pey.build/prizes (consultada el 15/12/2026).
- Stack obligatorio confirmado en premios: todo el proyecto desplegado mediante AWS CDK; APIs con API Gateway y Lambda Python; DynamoDB si se guardan datos.
- Según documento de referencia del equipo SHOPIFY_BOUNTY_Y_RECOMENDACIONES.md: cierre 15/12/2026 23:59 CDMX, entrega con demo pública, video <=3 min, descripción <=500 palabras, código revisable, instrucciones, integrantes y declaración de componentes previos. Indicar expresamente Shopify Bounty. Repositorio privado: acceso de lectura a pey-review (verificar identidad exacta). Instrucciones de prueba preferentemente <=950 caracteres por limitación reportada del formulario. El documento reporta anuncio de bounties 15/01/2027; la página de premios anuncia ganadores el 19/12 sin distinguir en ese texto; verificar calendario y mantener recursos disponibles hasta resolución. Revisar reglamento antes de enviar: https://hackatonmexico.com/reglas.
- Criterios reportados en documento: CoDi/Pey 30%, impacto 25%, ejecución 15%, UX 15%, originalidad 15%. Confirmar texto vigente. Si se acepta premio del bounty, el documento indica cesión de derechos patrimoniales del entregable: declarar componentes previos y terceros; no incorporar activos incompatibles.
- FAQ https://pey.build/faq no accesible en la consulta realizada. No existe confirmación obtenida de que el flujo de cobros manuales/externos sea elegible específicamente. Este es un riesgo de concurso, no un motivo para fingir que todo está aprobado. Registrar consulta al organizador y respuesta si existe.

## 2. Producto y objetivos
Nombre provisional Pey Connect (marca de trabajo, no implica afiliación oficial; revisar autorización de uso de marca). App embebida de Shopify para comercios mexicanos que reciben transferencias/pagos manuales y necesitan identificar qué pedido se pagó sin revisar capturas. Tres experiencias sobre un solo motor: Commerce (cobro y conciliación), Recover (recuperación de pedidos ya creados pendientes de pago), Social (compartir enlace del mismo pedido por WhatsApp u otros canales). No son tres aplicaciones ni tres motores. No es recuperación de carritos abandonados sin pedido, ni una pasarela nativa, ni un checkout alternativo. No prometer ahorro total de comisiones Shopify o del banco.

Usuarios: administrador de tienda instala/configura y concilia; comprador recibe solicitud legítima de pago y verifica estado. México, MXN, español, diseño mobile-first, acceso por teclado y estados explícitos. Propuesta: identificar cobros, disminuir revisión manual y facilitar seguimiento de pedidos pendientes. Métricas demostrables: importe conciliado, número de pedidos pagados por el sistema, recuperados (enlace de recuperación seguido de pago verificado), excepciones, tiempo de conciliación. No inventar estadísticas ni atribuir causalidad comercial sin datos.

## 3. Alcance y guardas
P0: instalación autenticada, conexión Pey, listado de pedidos elegibles, QR de monto exacto, Push si API y cuenta lo permiten, webhook firmado, conciliación segura con Shopify, historial y excepciones, página de pago autorizada o instrucciones de pago, pruebas y demo. P1: enlace de recuperación compartible, botón WhatsApp sin envío automatizado, métricas y filtros. P2 excluido: IA, POS, pagos parciales, múltiples divisas, recuperación de carritos, automatización masiva de mensajes, reembolsos automáticos, app store pública, integración nativa de payments extension sin autorización.

### Puerta de decisión G0
En paralelo al motor común, revisar Shopify API Terms https://www.shopify.com/legal/api-terms, reglas de distribución, manual payments y el bounty. Confirmar con Pey si acepta conciliación de pedidos de método manual sin Payments App Extension; confirmar con Shopify el uso permitido de enlaces/QR/Push dentro de esta app. La existencia de una mutación no constituye autorización contractual. No insertar una nueva opción en checkout ni redirigir para eludir mecanismos de pago o tarifas. Si el cobro iniciado desde app no está autorizado, limitar integración Shopify a conciliación de pagos externos legítimos ya recibidos, usar demo CoDi separada claramente identificada, registrar limitación y solicitar confirmación de elegibilidad. Si patrocinador exige pasarela nativa, detener esa ruta y reportar bloqueo, no simular aprobación. No hacer pasar demo separada por pago real integrado.

## 4. Experiencias y reglas de negocio
1. Admin abre app embebida, sesión Shopify validada en backend. Vista configuración muestra tienda, estado API Pey, cuenta de destino identificada sin exponer secretos, modo de pruebas y webhook. Una API key Pey por entorno/tenant preferentemente; cada key tiene un webhook, no sobrescribir el de otro proyecto sin aprobación.
2. Listar pedidos existentes con saldo positivo MXN, método manual explícitamente permitido/configurado, no cancelados ni pagados, sin autorización de tarjeta pendiente. Filtrar por ID, fecha, estado; paginación por cursor. No asumir que cualquier PENDING es CoDi. Identificar método con información real de API, registrar evidencia y rechazar ambiguos.
3. Admin selecciona pedido; backend vuelve a consultar saldo, moneda, estado y autorización; crea intención vinculada a tienda/pedido/cuenta/monto. No aceptar monto arbitrario desde navegador. Generar QR dinámico con expiración; Push solicita teléfono y consentimiento explícito. Un intento activo por pedido, no regenerar al recargar. Un timeout de creación remoto es estado incierto, no repetir ciegamente.
4. Comprador visita enlace opaco de alta entropía y vigencia limitada (solo si G0 lo permite). Muestra nombre de tienda, referencia, saldo, moneda, QR y alternativa Push, instrucciones bancarias y estado. No mostrar dirección, email, teléfono ni lista de pedidos. Si vence, solicitar nueva liga al comerciante. Polling con backoff (2–5 s inicialmente, límite temporal), nunca confiar en redirect o captura como confirmación. No confundir QR CoDi con un QR que solo abre una URL.
5. Pey entrega evento firmado; backend confirma proveedor, identifica intento y valida monto exacto, moneda MXN según contrato, cuenta y key; registra transacción única. Worker concilia pedido en Shopify si todavía cumple condiciones; registra resultado y actualiza UI. No enviar mercancía desde nuestra app ni marcar fulfillment automáticamente.
6. Recover: desde pedido existente impagado, generar enlace o reutilizar intención vigente, copiar o abrir WhatsApp con mensaje editable por operador. No iniciar cobro por teléfono sin autorización del destinatario. Sin campañas automáticas. Social usa el mismo flujo para pedido originado en canal social y creado legítimamente en Shopify; creación de draft orders solo P1 si se confirma flujo permitido y stock/impuestos correctos. No construir checkout propio ni manipular precios.
7. Excepciones visibles: importe distinto, moneda no soportada, pago duplicado, pago tardío, pedido cancelado/modificado/pagado por otro medio, webhook no correlacionable, respuesta incierta de Shopify. Nunca acreditar automáticamente una excepción ni devolver dinero automáticamente. Registrar acción manual fuera del MVP; no habilitar botón que marque pagado sin prueba bancaria.

## 5. Arquitectura técnica obligatoria
CDK (preferentemente Python, puede usar TypeScript solo para IaC si está justificado), API Gateway HTTP API, Lambdas Python 3.12 o runtime soportado verificado, DynamoDB on-demand, SQS + DLQ para procesamiento confiable, EventBridge para reintentos/recuperación periódica si hace falta, S3 privado + CloudFront OAC para frontend React/TypeScript con componentes Shopify Polaris/App Bridge soportados. AWS Secrets Manager para secretos, KMS según necesidad, CloudWatch logs y alarmas. No introducir servidor Node como backend productivo; Node solo tooling/frontend/extensiones. Todo recurso AWS del producto en CDK; instalación y configuración de Shopify/Pey son pasos externos inevitables, documentar CLI/config y no afirmar que CDK gestiona plataformas SaaS. HTTPS obligatorio. Sin NAT Gateway, RDS ni infraestructura fija costosa. AWS presupuesto/alerta si permisos disponibles; alertas no son tope de gasto. Proponer límite de $200 MXN para pruebas, no garantizar costo cero. Etiquetas proyecto/entorno. Entornos demo y producción separados; no tocar recursos de otro proyecto.

```mermaid
flowchart LR
 A[Shopify Admin App] --> G[API Gateway]
 B[Comprador autorizado] --> G
 G --> L[Lambda Python]
 L --> D[(DynamoDB)]
 L --> P[Pey API CoDi]
 P --> W[Webhook Lambda]
 W --> D
 W --> Q[SQS + DLQ]
 Q --> C[Worker conciliacion]
 C --> S[Shopify Admin GraphQL]
 C --> D
 F[CloudFront + S3] --> A
 F --> B
```

### Estructura sugerida
```
pey-connect/
  AGENTS.md
  README.md
  docs/{architecture,api,security,eligibility,deploy,demo,third-party,decisions}.md
  infra/{app.py,stacks/,cdk.json,requirements.txt}
  backend/{handlers/,domain/,adapters/,repositories/,workers/,tests/,requirements.txt}
  frontend/{src/,package.json,tests/}
  shopify/{shopify.app.toml,extensions/} # solo si aplica y G0 permite
  scripts/{smoke,deploy,seed_demo,redact_evidence}
  evidence/ # resultados saneados, nunca secretos
  .env.example
  .gitignore
```
Separar dominio puro de SDKs y adaptadores. Dependencias fijadas y licencias verificadas. No adoptar una plantilla Node full-stack incompatible con Lambda Python. Usar versión estable explícita de Admin GraphQL (2026-10 si compatible, verificar esquema; 2026-07 alternativa documentada). Registrar versión real, scopes y comandos ejecutados.

## 6. Contratos de integración
### Shopify
Usar mecanismo oficial de instalación/token exchange para apps embebidas según tipo de distribución escogido y CLI actual; si OAuth authorization code aplica, validar state de un solo uso, HMAC callback según contrato, dominio myshopify.com estricto y redirect exacto. Validar JWT de sesión App Bridge (firma, exp, aud, iss/dest, tienda), no usar query shop como autorización. Token offline para worker, cifrado/secretos, revocación al desinstalar. Permisos mínimos read_orders/write_orders y permiso del usuario mark_orders_as_paid; no pedir scopes de clientes si no necesarios. No asumir acceso a pedidos antiguos/protegidos. GraphQL query de pedido: ID, nombre, moneda, saldo outstanding, estado financiero, cancelación y método/transacciones según schema; comprobar canMarkAsPaid si existe en versión fijada. Mutación confirmada:
```graphql
mutation MarkPaid($input: OrderMarkAsPaidInput!) {
  orderMarkAsPaid(input: $input) {
    order { id displayFinancialStatus }
    userErrors { field message }
  }
}
```
Variables input.id = GID real. Verificar esquema y permisos. Solo marca el saldo total pendiente, no usar para anticipos ni pedidos con autorización existente. Comprobar HTTP, errores GraphQL y userErrors. Releer pedido antes y después. Si timeout después de enviar mutación, verificar estado/transacciones y no repetir sin diagnóstico; si PAID pero atribución incierta, excepción, no afirmar conciliación propia. Mantener correlación interna con transactionId Pey; metadata en Shopify solo si API y permisos lo soportan. Suscribir app/uninstalled y temas de pedidos necesarios; webhooks de privacidad obligatorios según distribución. Validar HMAC sobre cuerpo crudo y tópico/tienda, deduplicar; borrado/revocación conforme contrato.

### Pey
Base documentada https://api.pey.mx. QR POST /codi/qr y Push POST /codi/pn confirmados; usar campos exactos, autenticación, formato imagen y expiración de docs, no inventar payload. Consultar transacciones y QR por los endpoints vigentes en https://docs.pey.mx/docs/api/codi-api/. Links alojados POST /payment-link/create documentado, pueden incluir otros medios; si se usan, verificar selección CoDi exclusiva y autorización G0; alternativa página propia autorizada con token opaco. No asumir que un link genérico siempre cobra CoDi. Webhooks: codi.qr.payment_received y codi.pn.payment_received; usar SDK Python standardwebhooks y raw bytes (decodificar base64 cuando API Gateway indique), verificar timestamp y encabezados conforme SDK. QR puede recibir varios pagos con transactionId distinto. Payload QR documentado contiene amount, apiKeyId, bankAccountId cuando aplica, codiQrId, transactionId, metadata, datePaid, concept, numRef, type. Para Push comprobar esquema real y correlación; no confiar solo en metadata. Una key tiene un webhook. Validar cuenta de destino con contrato del proveedor; si campo opcional no viene, usar binding verificable por key/configuración o consultar proveedor; si no se puede comprobar, excepción. Separar test/prod. No reutilizar key de Imprime Libre si implica cambiar su webhook. No guardar números telefónicos salvo necesidad estricta y TTL; en logs siempre redactados.

## 7. API interna propuesta (no son endpoints de proveedores)
| Método/ruta | Autorización | Resultado |
|---|---|---|
| GET /health | pública, sin detalles internos | disponibilidad |
| GET /api/config | sesión admin | estado conexión saneado |
| GET /api/orders?cursor=... | sesión admin | pedidos y elegibilidad |
| POST /api/orders/{id}/intents | sesión admin, Idempotency-Key | intención vigente/creada |
| GET /api/intents/{id} | sesión admin | estado y excepciones |
| POST /api/intents/{id}/share | sesión admin | URL opaca temporal si autorizada |
| GET /pay/{token} | token limitado | página SPA o datos mínimos |
| GET /api/public/pay/{token} | token limitado | estado saneado |
| POST /api/public/pay/{token}/push | token + rate limit + consentimiento | solicitud Push si autorizada |
| POST /webhooks/pey | firma Standard Webhooks | recepción durable |
| POST /webhooks/shopify | HMAC Shopify | recepción durable |
| GET /api/metrics | sesión admin | indicadores calculados |
Errores estructurados: code, message seguro, requestId. 400 validación, 401/403 autenticación/permisos, 404 para recursos ajenos o inexistentes, 409 estado incompatible, 429 límite, 502/503 proveedor no disponible. No devolver raw errores externos ni credenciales. CORS allowlist estricta, CSP frame-ancestors según Shopify, Referrer-Policy no-referrer en página de pago, no cache de respuestas privadas. Rate limit por tienda/token/IP para Push y creación. No almacenar token público plano: guardar hash y expiración, generar token con secrets.token_urlsafe(32); protegerlo de logs y analytics. No usar ID de pedido como token.

## 8. Datos y consistencia
DynamoDB single table sugerida (PK/SK), claves globales para correlación y unicidad. Importes en centavos enteros, conversión Decimal(str(valor)) validando máximo dos decimales y moneda; nunca float para decisiones. Timestamps UTC ISO/epoch y presentación CDMX. TTL para sesiones/links/eventos temporales según política; verificar expiración en código, TTL no elimina inmediatamente. No aplicar TTL a locks de pago o transacciones mientras exista riesgo de repetición. No guardar payload completo con PII por defecto.
| PK | SK | Datos principales |
|---|---|---|
| SHOP#domain | CONFIG | estado, secretRef, cuenta, keyId, versión |
| SHOP#domain | ORDER#gid | saldo snapshot, intent activo, estado conciliación |
| SHOP#domain | INTENT#uuid | monto, moneda, QR/Push IDs, origen, expiración, estado |
| PEY#keyId#providerIntentId | MAP | shop, intentId |
| TXN#provider#transactionId | RECORD | shop, intent, amount, estado, timestamps |
| SHOP#domain | LOCK#orderGid | txn ganadora, estado, versión |
| LINK#sha256 | RECORD | shop, intent, expiración, revocado |
| EVENT#provider#eventId | RECORD | dedup y estado de procesamiento |
| SHOP#domain | AUDIT#time#uuid | evento saneado |
| OUTBOX#uuid | RECORD | acción pendiente y lease |
GSI solo para consultas reales (intenciones/estado por tienda, outbox pendiente), nunca escaneo global desde API. Para dedup usar claves base y conditional writes/transact_write_items, no GSI eventualmente consistente como garantía. Usar outbox durable y publicación vía stream/eventbridge o despachador programado: si falla SQS después de persistir webhook, debe poder recuperarse. Si no se persiste recepción, responder 5xx para retry; duplicado ya durable devuelve 2xx. SQS al menos una vez; worker idempotente, visibility timeout adecuado, DLQ + alarma + procedimiento replay seguro.

### Estados (separar intención, transacción y conciliación)
Intent: CREATING, PENDING, EXPIRED, CREATE_UNKNOWN, CANCELLED. Txn: RECEIVED, VERIFIED, EXCEPTION. Conciliación: NOT_STARTED, RECONCILING, RECONCILED, RETRYABLE, UNKNOWN, EXCEPTION. UI combina estados para distinguir pago bancario confirmado de pedido sincronizado. Un pago tardío se registra aunque la intención haya expirado; no se pierde dinero por ignorarlo. No confundir expiry con cancelación efectiva del QR en proveedor. No afirmar que un QR fue revocado si API no confirma.

### Algoritmo crítico
1. Verificar firma antes de confiar en cuerpo. Identificar proveedor/evento y binding tienda/intención. Persistir evento/transacción con condición de inexistencia; guardar outbox en misma operación si procede.
2. Verificar monto/cuenta/moneda/identidad y consultar proveedor si contrato lo requiere. Si no coincide, excepción visible. No acreditar.
3. Adquirir lock por tienda/pedido mediante condición atómica. Si otro txn ganó, registrar segundo pago como EXCEPTION_DUPLICATE; no sobrescribir ganador. Si mismo txn, reanudar estado durable. Lease de worker para ejecución; no liberar ganador automáticamente ante timeout remoto.
4. Consultar pedido actualizado, validar mismo saldo exacto, método manual, no cancelado, sin autorización existente. Si estado cambió, excepción. Ejecutar mutación una vez bajo control de estado. Ante error transitorio anterior al envío, retry con backoff; ante resultado incierto, consultar antes de cualquier reintento; intervención manual si atribución incierta.
5. Confirmar resultado, persistir conciliación/auditoría. Actualizar métricas mediante agregación idempotente o consulta, no sumar dos veces. Un crash después del efecto remoto pero antes de commit local se resuelve por reconciliación, no por repetición ciega. No prometer atomicidad distribuida exactamente una vez.

## 9. UX y diseño
App embebida coherente con Shopify, español MX. Navegación: Resumen, Pedidos y cobros, Excepciones, Configuración. Resumen: importe verificado, importe conciliado, pendientes, recuperados, discrepancias; etiquetas periodo y modo demo. Tabla: pedido, saldo, método, estado bancario, estado Shopify, último evento, acción. Detalle: timeline, QR/Push, copiar enlace autorizado, referencia corta, caducidad, reintentar solo operación segura. Excepciones: causa, evidencia saneada, siguiente paso humano. Pago móvil: monto dominante, QR nítido, opción Push, estado accesible, sin temporizador engañoso. Estados vacíos, error, carga, desconexión, expiración. No logos oficiales sin permiso, no datos ficticios presentados como reales. Demo seed claramente rotulado. Medir ahorro solo con comisión de referencia editable y advertencia de costos Shopify/banco.

## 10. Pruebas y criterios de aceptación
Ejecutar unit tests offline con pytest y adaptadores mock, integración AWS/Shopify/Pey reales por separado, E2E cuando accesos y autorización permitan. Fixtures sintéticas sanitizadas, nunca secretos. Tabla mínima:
| Caso | Resultado obligatorio |
|---|---|
| Firma Pey inválida o timestamp fuera de ventana | rechazo, cero efectos |
| Firma válida + monto exacto + pedido elegible | una conciliación |
| Reenvío del mismo webhook | sin doble efecto |
| Dos txn distintas para mismo QR/pedido en paralelo | una ganadora, otra excepción |
| Monto inferior/superior, moneda o cuenta incorrecta | excepción, no mutación |
| QR expirado y pago tardío | registrar y revisar, no ignorar |
| Pedido ya pagado, cancelado, editado o autorizado | no mutar, excepción |
| Timeout Shopify antes/después de efecto | estado durable, verificación, sin retry ciego |
| Crash entre persistencia y cola / entre Shopify y commit | recuperar outbox y reconciliar |
| GraphQL 200 con userErrors | no éxito falso |
| JWT inválido o tenant A pide orden B | 401/404, sin filtración |
| Token público vencido/adivinado y abuso Push | rechazo/rate limit |
| Desinstalación o token revocado | revocación y detener acciones |
| Recarga/repetición de creación | reutilizar intento, no cobro duplicado |
| Webhook fuera de orden o evento desconocido | auditado, sin efecto indebido |
| UI móvil y teclado | recorrido claro, estados distinguibles |
Criterio P0: infraestructura sintetiza y despliega, app instalada en tienda de desarrollo, pedido manual consultado, cobro CoDi real de monto permitido y autorizado confirmado con evidencia, estado Shopify actualizado si G0 y entorno lo permiten, duplicados y discrepancias probados, demo accesible. Si no se puede realizar E2E real, documentar cuáles pasos son reales y cuáles simulados; no dar por cumplido P0 completo. Tienda dev puede restringir transacciones reales; probar pedido de prueba y pago Pey por separado si es lo permitido. Confirmar monto mínimo en cuenta de pruebas, el documento reporta $0.01 MXN no reembolsable. No usar un cliente real ni cuenta bancaria ajena.

## 11. Plan de ejecución por puertas (deadline hoy)
Reservar al menos las últimas 2 horas para entrega. Recalcular tiempo al iniciar con reloj CDMX. Estimaciones de esfuerzo, no promesas. Si queda poco tiempo, cortar P1 antes de seguridad o demo.
- G0 (30–60 min): inventario workspace/herramientas/git/AWS CLI/CDK/Shopify CLI, documentación y elegibilidad; registrar estado. Pedir solo accesos bloqueantes: login Shopify y dev store, AWS identidad/region/bootstrap, API key y cuenta test Pey, autorización consulta. No asumir que cuentas existentes están accesibles. Probar lectura de pedido y mutación solo con pedido de prueba autorizado; no marcar pagado un pedido real sin cobro. Evidencia: docs/eligibility.md y evidence/preflight.md.
- G1 (1–2 h): scaffold, CDK, tabla, cola, secretos referencias, health, dominio y tests básicos. `cdk synth`, `cdk diff`; revisar cambios antes de deploy, sin recursos destructivos. `cdk bootstrap` solo cuenta/región autorizadas. Evidencia stack outputs saneados.
- G2 (2–3 h): adaptadores Shopify/Pey, instalación, QR/Push, webhook, outbox, worker, pruebas de concurrencia. Probar transacción real permitida y correlación. Prioridad QR antes de Push.
- G3 (1–2 h): UI admin y pago autorizado, estados y excepciones; enlaces Recover/Social si G0 habilita. No dedicar tiempo a animaciones o branding complejo.
- G4 (1–2 h): pruebas adversas, smoke remoto, seguridad, costos, logs, documentación instalación y limitaciones. Eliminar secretos de historial, no solo último commit.
- G5 (2 h reservadas): demo <=3 minutos, instrucciones, descripción, evidencia, licencia y declaración terceros, revisión final y envío humano. No enviar sin autorización explícita. Congelar versión, tag `hackathon-submission`, mantener demo y repositorio disponibles según reglas; cambios posteriores solo permitidos por organizador.

## 12. Entregables, evidencia y definición de terminado
README reproducible desde cero (prerrequisitos, comandos exactos, configuración externa, rollback y cleanup tras concurso). `.env.example` solo nombres/placeholders: AWS_REGION, SHOPIFY_CLIENT_ID, secret refs Shopify/Pey, API_VERSION, PUBLIC_BASE_URL; no valores reales. Scripts smoke no cobran por defecto, requieren flag explícito para prueba real. Pipeline CI lint/typecheck/test/synth, lockfiles. Guardar logs saneados, capturas, IDs truncados, fechas, commit hash, resultados tests, URL real de demo y estado de cada prueba. `docs/third-party.md` lista nombre/version/licencia/origen de dependencias, componentes previos y activos; revisar cesión antes de aceptar. `docs/eligibility.md` registra fuentes, respuesta del organizador, decisiones G0 y limitaciones. `docs/demo.md` incluye instrucciones público/credenciales de prueba de bajo privilegio, no admin de cuenta personal; si acceso privado, explicar limitación. No compartir tokens ni claves con jurado. Repositorio accesible según bases.

### Guion de video (<=180 s)
0–20 s: problema de identificar pagos y pedidos pendientes. 20–45 s: app instalada y pedido real de prueba. 45–100 s: mostrar cobro CoDi, confirmación bancaria y reacción del backend/Shopify con evidencia honesta. 100–130 s: recuperación/social si implementados y autorizados. 130–155 s: excepción o duplicado controlado y arquitectura AWS. 155–180 s: valor para comercio mexicano y cierre Shopify Bounty. Si integración incompleta, etiquetar partes simuladas, no editar para ocultar falla.

### Descripción de candidatura (borrador, ajustar a lo realmente construido)
Pey Connect es una aplicación para Shopify orientada a comercios mexicanos que reciben pagos mediante CoDi. Vincula solicitudes de cobro con pedidos existentes, verifica la confirmación bancaria de Pey y facilita la conciliación, el seguimiento de pedidos pendientes y la distribución de enlaces de cobro autorizados. Su motor de conciliación valida importes y transacciones, detecta discrepancias y evita acreditar dos veces un pedido. La solución utiliza AWS CDK, API Gateway, Lambda Python y DynamoDB. Participa por el Shopify Bounty. [Sustituir por funcionalidades efectivamente demostradas y aclarar limitaciones.]

## 13. Fuentes técnicas verificadas y pendientes
- https://pey.build/prizes — premio y stack confirmados.
- https://pey.build/faq — inaccesible en revisión; consultar sesión autenticada.
- https://hackatonmexico.com/reglas y https://hackatonmexico.com/ideas — referencias del documento original, volver a confirmar fechas y reglas.
- https://docs.pey.mx/docs/api/codi-api/ — catálogo.
- https://docs.pey.mx/docs/api/create-qr/ y https://docs.pey.mx/docs/api/create-push-notification/ — endpoints.
- https://docs.pey.mx/docs/webhooks/codi/qr/ y https://docs.pey.mx/docs/webhooks/codi/pn/ — eventos.
- https://docs.pey.mx/docs/tutorials/getting-started/set-up-webhooks/ y https://docs.pey.mx/docs/webhooks/introduction/ — firma y una key/un webhook.
- https://docs.pey.mx/docs/api/create-payment-link/ — enlaces, comprobar modalidad CoDi.
- https://shopify.dev/docs/api/admin-graphql/latest/mutations/orderMarkAsPaid — mutación de registro pago externo, no autorización contractual.
- https://shopify.dev/docs/apps/build/authentication-authorization — autenticación, validar flujo vigente.
- https://shopify.dev/docs/apps/build/payments — integración nativa, fuera de alcance inicial.
- https://www.shopify.com/legal/api-terms — verificar condiciones actuales antes de habilitar cobro.
- https://shopify.dev/docs/api/shopify-cli — tooling.

## 14. Primer mensaje de ejecución al agente
Lee este documento completo y el documento original del bounty si está disponible. Inicia G0 inmediatamente, inspecciona el repositorio y registra accesos/limitaciones. Después construye G1 y el motor común sin esperar por tareas que no dependan de accesos. Mantén una tabla P0/P1 con estado NO INICIADO / EN CURSO / PROBADO / BLOQUEADO y evidencia; no uses PROBADO sin ejecutar pruebas. Prioriza QR y conciliación; añade Push y los módulos Recover/Social solo conforme a criterios y tiempo. No reemplaces el stack obligatorio. Antes de terminar devuelve resumen de archivos modificados, comandos y resultados reales, URLs verificadas, costos/recursos desplegados, riesgos, pasos manuales exactos y decisión GO/NO-GO para presentar. No solicites aprobaciones para cada cambio local reversible; sí para gastos, acciones externas no autorizadas, publicación, cambios destructivos o pruebas con dinero real. La meta es un entregable verificable, no una maqueta ni una lista de ideas.
