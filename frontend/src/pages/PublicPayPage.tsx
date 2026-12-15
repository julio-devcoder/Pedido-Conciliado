import { useCallback, useEffect, useState } from "react";
import { api, formatMxn, PublicPayDto } from "../api";
import { QrCodeCanvas } from "../components/QrCodeCanvas";

interface Props {
  token: string;
}

export function PublicPayPage({ token }: Props) {
  const [data, setData] = useState<PublicPayDto | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const [phone, setPhone] = useState("");
  const [consent, setConsent] = useState(false);
  const [pushLoading, setPushLoading] = useState(false);
  const [pushStatus, setPushStatus] = useState<string | null>(null);
  const [pushError, setPushError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.getPublicPay(token);
      setData(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo cargar el enlace de pago.");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    load();
  }, [load]);

  // Bounded polling with backoff (3s -> 5s, stops after 40 polls or terminal status)
  useEffect(() => {
    if (!data) return;
    if (data.reconciliationStatus === "RECONCILED" || data.intentStatus === "EXPIRED") {
      return;
    }
    let count = 0;
    let timer: number;
    const schedule = () => {
      if (count >= 40) return;
      const delay = count < 10 ? 3000 : 5000;
      timer = window.setTimeout(async () => {
        count += 1;
        await load();
        schedule();
      }, delay);
    };
    schedule();
    return () => window.clearTimeout(timer);
  }, [data?.reconciliationStatus, data?.intentStatus, load]);

  async function handlePush(e: React.FormEvent) {
    e.preventDefault();
    setPushError(null);
    setPushStatus(null);
    setPushLoading(true);
    try {
      const res = await api.sendPublicPush(token, phone, consent);
      setPushStatus(`Notificación Push CoDi enviada a ${res.maskedPhone} (Folio: ${res.codiId.slice(-6)}). Revisa tu app bancaria.`);
    } catch (err) {
      setPushError(err instanceof Error ? err.message : "No se pudo enviar la notificación Push.");
    } finally {
      setPushLoading(false);
    }
  }

  return (
    <main className="pay-shell">
      <div className="card">
        {loading && <p>Cargando solicitud de cobro CoDi...</p>}

        {!loading && error && (
          <div>
            <h1 style={{ fontSize: "1.2rem", marginTop: 0 }}>Enlace no disponible</h1>
            <div className="error-box" role="alert">
              {error}
            </div>
            <p className="muted">Solicita al comercio un nuevo enlace de cobro para tu pedido.</p>
          </div>
        )}

        {!loading && data && (
          <>
            {data.demoMode && (
              <div className="demo-banner">
                <strong>Modo Demo:</strong> Esta es una solicitud de prueba de Pedido Conciliado.
              </div>
            )}

            <div className="row" style={{ justifyContent: "space-between" }}>
              <span className="muted">{data.storeName}</span>
              <span className="badge badge-info">Pedido {data.orderRef}</span>
            </div>

            <div className="amount-hero" aria-label="Importe a pagar">
              {formatMxn(data.amountCents)} <span style={{ fontSize: "1rem", fontWeight: 500 }}>MXN</span>
            </div>
            <p className="muted" style={{ marginTop: 0 }}>
              Referencia numérica CoDi: <strong>{data.numRef}</strong>
            </p>

            {data.reconciliationStatus === "RECONCILED" ? (
              <div
                style={{
                  background: "var(--success-bg)",
                  color: "var(--success-text)",
                  padding: 16,
                  borderRadius: 10,
                  marginTop: 12,
                }}
                role="status"
              >
                <strong>Pago verificado y conciliado</strong>
                <p style={{ margin: "6px 0 0" }}>
                  Tu transferencia CoDi fue confirmada por el banco y el pedido {data.orderRef} quedó registrado como pagado.
                </p>
              </div>
            ) : data.intentStatus === "EXPIRED" ? (
              <div className="error-box" role="alert">
                Esta solicitud de cobro CoDi expiró. Por favor solicita un nuevo enlace al comercio.
              </div>
            ) : (
              <>
                {data.qrString && <QrCodeCanvas value={data.qrString} />}

                <ol className="muted" style={{ paddingLeft: 18, marginTop: 14 }}>
                  <li>Abre la app de tu banco en México y entra a <strong>CoDi</strong>.</li>
                  <li>Selecciona <strong>Pagar con QR</strong> y escanea el código de arriba.</li>
                  <li>Verifica el monto exacto ({formatMxn(data.amountCents)}) y autoriza el pago.</li>
                  <li>Esta pantalla se actualizará automáticamente al recibir confirmación bancaria.</li>
                </ol>

                {data.pushAvailable && (
                  <form onSubmit={handlePush} style={{ marginTop: 18, borderTop: "1px solid var(--border)", paddingTop: 14 }}>
                    <h2 style={{ fontSize: "1rem", margin: "0 0 8px" }}>
                      ¿Estás en tu celular? Recibe notificación Push CoDi
                    </h2>
                    <label htmlFor="codi-phone" className="muted">
                      Número celular registrado en CoDi (10 dígitos)
                    </label>
                    <input
                      id="codi-phone"
                      className="input"
                      type="tel"
                      inputMode="numeric"
                      maxLength={10}
                      placeholder="Ej. 5512345678"
                      value={phone}
                      onChange={(e) => setPhone(e.target.value.replace(/\D/g, ""))}
                      required
                      style={{ marginTop: 4, marginBottom: 10 }}
                    />
                    <label className="row" style={{ alignItems: "flex-start", gap: 8, marginBottom: 10, fontSize: "0.85rem" }}>
                      <input
                        type="checkbox"
                        checked={consent}
                        onChange={(e) => setConsent(e.target.checked)}
                      />
                      <span>
                        Autorizo recibir una solicitud de cobro CoDi por {formatMxn(data.amountCents)} en mi app bancaria. No guardamos tu número.
                      </span>
                    </label>

                    {pushError && <div className="error-box" role="alert">{pushError}</div>}
                    {pushStatus && (
                      <div
                        style={{
                          background: "var(--info-bg)",
                          color: "var(--info-text)",
                          padding: 10,
                          borderRadius: 8,
                          marginBottom: 10,
                          fontSize: "0.88rem",
                        }}
                        role="status"
                      >
                        {pushStatus}
                      </div>
                    )}

                    <button
                      type="submit"
                      className="btn btn-primary"
                      style={{ width: "100%" }}
                      disabled={pushLoading || phone.length !== 10 || !consent}
                    >
                      {pushLoading ? "Enviando Push CoDi..." : "Enviar cobro Push CoDi"}
                    </button>
                  </form>
                )}
              </>
            )}

            <p className="muted" style={{ marginTop: 16, fontSize: "0.78rem", textAlign: "center" }}>
              Verificación bancaria CoDi® mediante la API de pey. Aplicación independiente; nunca compartas capturas como comprobante único.
            </p>
          </>
        )}
      </div>
    </main>
  );
}
