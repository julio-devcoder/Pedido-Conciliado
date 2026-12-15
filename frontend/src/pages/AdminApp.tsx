import { useCallback, useEffect, useState } from "react";
import {
  api,
  clearStoredAdminToken,
  ExceptionDto,
  formatMxn,
  MetricsDto,
  OrderRowDto,
  PaymentIntentDto,
  setStoredAdminToken,
  ShopConfigDto,
} from "../api";
import { QrCodeCanvas } from "../components/QrCodeCanvas";

type Tab = "resumen" | "pedidos" | "excepciones" | "config";

function StatusBadge({ status }: { status: string }) {
  const s = status.toUpperCase();
  if (s === "RECONCILED" || s === "PAID" || s === "VERIFIED") {
    return <span className="badge badge-success">{s}</span>;
  }
  if (s.includes("EXCEPTION") || s === "CANCELLED" || s === "UNKNOWN") {
    return <span className="badge badge-danger">{s}</span>;
  }
  if (s === "PENDING" || s === "RECONCILING" || s === "EXPIRED") {
    return <span className="badge badge-warn">{s}</span>;
  }
  return <span className="badge badge-neutral">{s}</span>;
}

export function AdminApp() {
  const [tab, setTab] = useState<Tab>("resumen");
  const [config, setConfig] = useState<ShopConfigDto | null>(null);
  const [metrics, setMetrics] = useState<MetricsDto | null>(null);
  const [orders, setOrders] = useState<OrderRowDto[]>([]);
  const [exceptions, setExceptions] = useState<ExceptionDto[]>([]);
  const [search, setSearch] = useState("");
  const [filterEligible, setFilterEligible] = useState<"all" | "eligible" | "reconciled">("all");

  const [selectedOrder, setSelectedOrder] = useState<OrderRowDto | null>(null);
  const [activeIntent, setActiveIntent] = useState<PaymentIntentDto | null>(null);
  const [shareUrl, setShareUrl] = useState<string | null>(null);
  const [waMessage, setWaMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tokenInput, setTokenInput] = useState("");

  const refreshAll = useCallback(async () => {
    try {
      const [cfg, met, ord, exc] = await Promise.all([
        api.getConfig(),
        api.getMetrics(),
        api.getOrders(),
        api.getExceptions(),
      ]);
      setConfig(cfg);
      setMetrics(met);
      setOrders(ord.orders);
      setExceptions(exc.exceptions);
      setError(null);
      if (selectedOrder) {
        const updated = ord.orders.find((o) => o.orderGid === selectedOrder.orderGid);
        if (updated) {
          setSelectedOrder(updated);
          if (updated.activeIntent) setActiveIntent(updated.activeIntent);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error cargando datos de Pey Connect.");
    }
  }, [selectedOrder?.orderGid]);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  // Auto-poll every 3s while an active CoDi QR intent is awaiting payment
  useEffect(() => {
    if (!activeIntent) return;
    if (
      activeIntent.reconciliationStatus === "RECONCILED" ||
      activeIntent.reconciliationStatus === "EXCEPTION" ||
      activeIntent.status === "EXPIRED"
    ) {
      return;
    }
    let polls = 0;
    const id = window.setInterval(() => {
      polls += 1;
      if (polls > 100) {
        window.clearInterval(id);
        return;
      }
      refreshAll();
    }, 3000);
    return () => window.clearInterval(id);
  }, [activeIntent?.intentId, activeIntent?.reconciliationStatus, activeIntent?.status, refreshAll]);

  async function handleGenerateQr(order: OrderRowDto, channel: string) {
    setBusy(true);
    setError(null);
    setBanner(null);
    setShareUrl(null);
    try {
      const intent = await api.createIntent(order.orderGid, channel);
      setSelectedOrder(order);
      setActiveIntent(intent);
      setBanner(`QR CoDi listo para el pedido ${order.orderName} (Ref: ${intent.numRef}).`);
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo crear la intención CoDi.");
    } finally {
      setBusy(false);
    }
  }

  async function handleShareLink(intent: PaymentIntentDto, channel: "recover" | "social") {
    setBusy(true);
    setError(null);
    try {
      const res = await api.shareIntent(intent.intentId, channel);
      const fullUrl = res.url || `${window.location.origin}${res.path}`;
      setShareUrl(fullUrl);
      setWaMessage(
        `Hola, te compartimos tu enlace seguro de pago CoDi para el pedido ${intent.orderName} por ${formatMxn(
          intent.amountCents
        )} MXN: ${fullUrl}`
      );
      setBanner(`Enlace temporal (${channel}) generado. Expira: ${new Date(res.expiresAt).toLocaleTimeString("es-MX")}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo generar enlace público.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDemoSimulate(intent: PaymentIntentDto, mismatch = false) {
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      const amountCents = mismatch ? Math.max(100, intent.amountCents - 500) : undefined;
      const res = await api.simulateDemoPayment(intent.intentId, amountCents);
      if (res.reconciliationStatus === "RECONCILED") {
        setBanner(
          `[DEMO] Webhook firmado verificado (${res.transactionId.slice(0, 12)}...) y pedido marcado PAID en Shopify.`
        );
      } else {
        setBanner(
          `[DEMO] Excepción registrada correctamente: ${res.exceptionCode} — ${res.exceptionDetail}`
        );
      }
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error simulando pago demo.");
    } finally {
      setBusy(false);
    }
  }

  const filteredOrders = orders.filter((o) => {
    const q = search.trim().toLowerCase();
    const matchesSearch =
      !q ||
      o.orderName.toLowerCase().includes(q) ||
      o.paymentGatewayNames.join(" ").toLowerCase().includes(q);
    if (!matchesSearch) return false;
    if (filterEligible === "eligible") return o.eligible;
    if (filterEligible === "reconciled") return o.displayFinancialStatus === "PAID";
    return true;
  });

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <h1>Pedido Conciliado</h1>
          <span className="badge badge-info">CoDi para Shopify · vía API de pey</span>
          {config?.demoMode && <span className="badge badge-warn">MODO DEMO</span>}
        </div>
        <div className="row">
          <span className="muted">{config?.shopDomain || "Conectando..."}</span>
          <button className="btn" onClick={refreshAll} disabled={busy}>
            Actualizar
          </button>
        </div>
      </header>

      {config?.demoMode && (
        <div className="demo-banner" role="status">
          <strong>Modo Demo activo:</strong> Estás viendo pedidos de prueba de <code>{config.shopDomain}</code>.
          Los pagos simulados ejecutan verificación criptográfica real de <code>Standard Webhooks</code> y el motor de conciliación completo.
        </div>
      )}

      {error && (
        <div className="error-box" role="alert">
          <div>{error}</div>
          {(error.includes("JWT") || error.includes("token") || error.includes("401")) && (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!tokenInput.trim()) return;
                setStoredAdminToken(tokenInput);
                setTokenInput("");
                await refreshAll();
              }}
              className="row"
              style={{ marginTop: 10 }}
            >
              <input
                className="input"
                type="password"
                style={{ maxWidth: 360 }}
                placeholder="Pega tu ADMIN_ACCESS_TOKEN (línea 23 de .env)"
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
                aria-label="Token de acceso administrador"
              />
              <button type="submit" className="btn btn-primary">
                Conectar panel
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => {
                  clearStoredAdminToken();
                  setError("Sesión limpiada. Ingresa tu ADMIN_ACCESS_TOKEN.");
                }}
              >
                Limpiar sesión
              </button>
            </form>
          )}
        </div>
      )}
      {banner && (
        <div
          style={{
            background: "var(--success-bg)",
            color: "var(--success-text)",
            padding: "10px 14px",
            borderRadius: 8,
            marginBottom: 12,
          }}
          role="status"
        >
          {banner}
        </div>
      )}

      <nav className="nav-tabs" aria-label="Navegación principal">
        <button className={`tab-btn ${tab === "resumen" ? "active" : ""}`} onClick={() => setTab("resumen")}>
          Resumen
        </button>
        <button className={`tab-btn ${tab === "pedidos" ? "active" : ""}`} onClick={() => setTab("pedidos")}>
          Pedidos y cobros ({orders.length})
        </button>
        <button className={`tab-btn ${tab === "excepciones" ? "active" : ""}`} onClick={() => setTab("excepciones")}>
          Excepciones ({exceptions.length})
        </button>
        <button className={`tab-btn ${tab === "config" ? "active" : ""}`} onClick={() => setTab("config")}>
          Configuración
        </button>
      </nav>

      {tab === "resumen" && metrics && (
        <section>
          <div className="kpi-grid">
            <div className="kpi-card">
              <div className="kpi-label">Importe conciliado (MXN)</div>
              <div className="kpi-value">{formatMxn(metrics.reconciledAmountCents)}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Pedidos conciliados</div>
              <div className="kpi-value">{metrics.reconciledOrdersCount}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Cobros CoDi pendientes</div>
              <div className="kpi-value">{metrics.pendingIntentsCount}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Recuperados (Recover)</div>
              <div className="kpi-value">{metrics.recoveredOrdersCount}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Excepciones abiertas</div>
              <div className="kpi-value">{metrics.exceptionsCount}</div>
            </div>
          </div>

          <div className="card">
            <h2 style={{ marginTop: 0, fontSize: "1.05rem" }}>Un solo motor, tres experiencias</h2>
            <div className="split-grid">
              <div>
                <strong>1. Commerce (Cobro y conciliación)</strong>
                <p className="muted">
                  Genera QR CoDi de monto exacto para pedidos con método manual en Shopify y concilia automáticamente vía webhook firmado de Pey.
                </p>
              </div>
              <div>
                <strong>2. Recover (Recuperación de pedidos)</strong>
                <p className="muted">
                  Crea enlaces opacos temporales para pedidos impagados existentes y compártelos manualmente por WhatsApp sin automatizaciones masivas.
                </p>
              </div>
              <div>
                <strong>3. Social (Canal social)</strong>
                <p className="muted">
                  Reutiliza el mismo motor de verificación bancaria para pedidos originados en redes sociales y registrados en Shopify.
                </p>
              </div>
            </div>
            <p className="muted" style={{ marginBottom: 0, borderTop: "1px solid var(--border)", paddingTop: 10 }}>
              Referencia editable ({(metrics.referenceFeeBps / 100).toFixed(2)}%):{" "}
              <strong>{formatMxn(metrics.estimatedReferenceFeeCents)}</strong>. {metrics.disclaimer}
            </p>
          </div>
        </section>
      )}

      {tab === "pedidos" && (
        <section>
          <div className="card">
            <div className="row" style={{ marginBottom: 12 }}>
              <input
                className="input"
                style={{ maxWidth: 280 }}
                placeholder="Buscar por #pedido o método..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                aria-label="Buscar pedidos"
              />
              <select
                className="input"
                style={{ maxWidth: 200 }}
                value={filterEligible}
                onChange={(e) => setFilterEligible(e.target.value as "all" | "eligible" | "reconciled")}
                aria-label="Filtrar pedidos"
              >
                <option value="all">Todos los pedidos</option>
                <option value="eligible">Solo elegibles CoDi</option>
                <option value="reconciled">Ya pagados</option>
              </select>
            </div>

            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Pedido</th>
                    <th>Saldo MXN</th>
                    <th>Método</th>
                    <th>Estado Shopify</th>
                    <th>Estado CoDi</th>
                    <th>Acción</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredOrders.map((order) => (
                    <tr key={order.orderGid}>
                      <td>
                        <strong>{order.orderName}</strong>
                        <div className="muted" style={{ fontSize: "0.75rem" }}>
                          {order.channelHint}
                        </div>
                      </td>
                      <td>{formatMxn(order.outstandingCents)}</td>
                      <td>{order.paymentGatewayNames.join(", ") || "—"}</td>
                      <td>
                        <StatusBadge status={order.displayFinancialStatus} />
                      </td>
                      <td>
                        {order.activeIntent ? (
                          <StatusBadge
                            status={
                              order.activeIntent.reconciliationStatus !== "NOT_STARTED"
                                ? order.activeIntent.reconciliationStatus
                                : order.activeIntent.status
                            }
                          />
                        ) : order.eligible ? (
                          <span className="muted">Sin solicitud</span>
                        ) : (
                          <span className="muted" title={order.ineligibleReason || ""}>
                            No elegible
                          </span>
                        )}
                      </td>
                      <td>
                        {order.eligible ? (
                          <button
                            className="btn btn-primary"
                            disabled={busy}
                            onClick={() => handleGenerateQr(order, order.channelHint || "commerce")}
                          >
                            {order.activeIntent ? "Ver QR CoDi" : "Generar QR CoDi"}
                          </button>
                        ) : (
                          <span className="muted" style={{ fontSize: "0.8rem" }}>
                            {order.ineligibleReason || "Pagado"}
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                  {filteredOrders.length === 0 && (
                    <tr>
                      <td colSpan={6} className="muted" style={{ textAlign: "center", padding: 24 }}>
                        No se encontraron pedidos con los filtros actuales.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {selectedOrder && activeIntent && (
            <div className="card">
              <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
                <h2 style={{ margin: 0, fontSize: "1.1rem" }}>
                  Detalle de cobro CoDi — Pedido {activeIntent.orderName}
                </h2>
                <StatusBadge status={activeIntent.reconciliationStatus !== "NOT_STARTED" ? activeIntent.reconciliationStatus : activeIntent.status} />
              </div>

              <div className="split-grid">
                <div>
                  {activeIntent.reconciliationStatus === "RECONCILED" ? (
                    <div
                      style={{
                        background: "var(--success-bg)",
                        color: "var(--success-text)",
                        padding: 20,
                        borderRadius: 10,
                        textAlign: "center",
                      }}
                      role="status"
                    >
                      <strong style={{ fontSize: "1.1rem" }}>Pago CoDi confirmado y conciliado</strong>
                      <p style={{ margin: "8px 0 0" }}>
                        El pedido <strong>{activeIntent.orderName}</strong> quedó marcado como <strong>PAID</strong> en Shopify automáticamente.
                      </p>
                      {activeIntent.winningTxnId && (
                        <p className="muted" style={{ margin: "6px 0 0" }}>
                          Transacción Pey: <code>{activeIntent.winningTxnId}</code>
                        </p>
                      )}
                    </div>
                  ) : activeIntent.qrString ? (
                    <QrCodeCanvas value={activeIntent.qrString} />
                  ) : (
                    <p className="muted">QR no disponible.</p>
                  )}
                </div>

                <div>
                  <p>
                    <strong>Monto exacto:</strong> {formatMxn(activeIntent.amountCents)} MXN
                  </p>
                  <p>
                    <strong>Referencia numérica:</strong> <code>{activeIntent.numRef}</code>
                  </p>
                  <p>
                    <strong>ID CoDi Pey:</strong> <code>{activeIntent.codiQrId || "—"}</code>
                  </p>
                  <p>
                    <strong>Expira:</strong>{" "}
                    {new Date(activeIntent.expiresAt).toLocaleString("es-MX")}
                  </p>

                  <div className="row" style={{ marginTop: 12 }}>
                    <button
                      className="btn"
                      disabled={busy || activeIntent.reconciliationStatus === "RECONCILED"}
                      onClick={() => handleShareLink(activeIntent, "recover")}
                    >
                      Enlace Recover
                    </button>
                    <button
                      className="btn"
                      disabled={busy || activeIntent.reconciliationStatus === "RECONCILED"}
                      onClick={() => handleShareLink(activeIntent, "social")}
                    >
                      Enlace Social
                    </button>
                  </div>

                  {shareUrl && (
                    <div style={{ marginTop: 12, padding: 12, background: "#f8fafc", borderRadius: 8, border: "1px solid var(--border)" }}>
                      <label className="muted" htmlFor="wa-msg">
                        Mensaje editable para WhatsApp (envío manual por operador):
                      </label>
                      <textarea
                        id="wa-msg"
                        className="input"
                        rows={3}
                        value={waMessage}
                        onChange={(e) => setWaMessage(e.target.value)}
                        style={{ marginTop: 4, marginBottom: 8 }}
                      />
                      <div className="row">
                        <a
                          className="btn btn-primary"
                          href={shareUrl}
                          target="_blank"
                          rel="noreferrer"
                        >
                          Abrir vista comprador
                        </a>
                        <a
                          className="btn"
                          href={`https://wa.me/?text=${encodeURIComponent(waMessage)}`}
                          target="_blank"
                          rel="noreferrer"
                        >
                          Abrir WhatsApp
                        </a>
                        <button
                          className="btn"
                          onClick={() => {
                            navigator.clipboard?.writeText(shareUrl);
                            setBanner("Enlace copiado al portapapeles.");
                          }}
                        >
                          Copiar liga
                        </button>
                      </div>
                    </div>
                  )}

                  {config?.demoMode && activeIntent.reconciliationStatus !== "RECONCILED" && (
                    <div style={{ marginTop: 14, paddingTop: 12, borderTop: "1px solid var(--border)" }}>
                      <p className="muted" style={{ margin: "0 0 8px" }}>
                        Controles de demostración (disparan webhook firmado Standard Webhooks):
                      </p>
                      <div className="row">
                        <button
                          className="btn btn-primary"
                          disabled={busy}
                          onClick={() => handleDemoSimulate(activeIntent, false)}
                        >
                          Simular pago CoDi exacto (Demo)
                        </button>
                        <button
                          className="btn btn-danger"
                          disabled={busy}
                          onClick={() => handleDemoSimulate(activeIntent, true)}
                        >
                          Simular monto distinto (Excepción)
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
        </section>
      )}

      {tab === "excepciones" && (
        <section className="card">
          <h2 style={{ marginTop: 0, fontSize: "1.05rem" }}>Excepciones de conciliación</h2>
          <p className="muted">
            Pey Connect nunca acredita automáticamente un pago con discrepancia ni devuelve fondos automáticamente.
            Cada excepción requiere verificación humana en tu banco y en Shopify.
          </p>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Transacción Pey</th>
                  <th>Código</th>
                  <th>Importe</th>
                  <th>Detalle</th>
                  <th>Siguiente paso</th>
                </tr>
              </thead>
              <tbody>
                {exceptions.map((ex) => (
                  <tr key={ex.transactionId}>
                    <td><code>{ex.transactionId.slice(0, 14)}...</code></td>
                    <td><StatusBadge status={ex.exceptionCode || "EXCEPTION"} /></td>
                    <td>{ex.amountCents >= 0 ? formatMxn(ex.amountCents) : "Inválido"}</td>
                    <td>{ex.exceptionDetail}</td>
                    <td className="muted">{ex.nextStep}</td>
                  </tr>
                ))}
                {exceptions.length === 0 && (
                  <tr>
                    <td colSpan={5} className="muted" style={{ textAlign: "center", padding: 24 }}>
                      No hay excepciones registradas.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {tab === "config" && config && (
        <section className="card">
          <h2 style={{ marginTop: 0, fontSize: "1.05rem" }}>Configuración de la tienda</h2>
          <div className="split-grid">
            <div>
              <p><strong>Tienda Shopify:</strong> {config.shopDomain}</p>
              <p><strong>Estado instalación:</strong> {config.installed ? "Activa" : "Revocada"}</p>
              <p><strong>Shopify Admin GraphQL:</strong> <code>{config.shopifyApiVersion}</code></p>
              <p><strong>Enlaces públicos (Puerta G0):</strong> {config.publicPayEnabled ? "Habilitados" : "Deshabilitados"}</p>
            </div>
            <div>
              <p><strong>Pey API Key ID:</strong> <code>{config.peyApiKeyId || "No configurada"}</code></p>
              <p><strong>Cuenta bancaria Pey:</strong> <code>{config.peyBankAccountId || "Cuenta por defecto"}</code></p>
              <p><strong>Métodos manuales permitidos:</strong> {config.allowedManualMethods.join(", ")}</p>
              <p><strong>Modo:</strong> {config.demoMode ? "Demo (datos sintéticos)" : "Producción"}</p>
            </div>
          </div>
        </section>
      )}
    </div>
  );
}
