export const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export function formatMxn(cents: number): string {
  const pesos = cents / 100;
  return new Intl.NumberFormat("es-MX", {
    style: "currency",
    currency: "MXN",
    minimumFractionDigits: 2,
  }).format(pesos);
}

export interface ShopConfigDto {
  shopDomain: string;
  installed: boolean;
  peyApiKeyId: string;
  peyBankAccountId: string;
  allowedManualMethods: string[];
  publicPayEnabled: boolean;
  demoMode: boolean;
  referenceFeeBps: number;
  shopifyApiVersion: string;
}

export interface PaymentIntentDto {
  intentId: string;
  orderGid: string;
  orderName: string;
  amountCents: number;
  currency: string;
  status: string;
  channel: string;
  codiQrId: string | null;
  qrString: string | null;
  numRef: string;
  concept: string;
  expiresAt: string;
  reconciliationStatus: string;
  winningTxnId: string | null;
  exceptionCode: string | null;
  exceptionDetail: string | null;
  createdAt: string;
}

export interface OrderRowDto {
  orderGid: string;
  orderName: string;
  outstandingCents: number;
  currency: string;
  displayFinancialStatus: string;
  cancelled: boolean;
  paymentGatewayNames: string[];
  hasPendingAuthorization: boolean;
  canMarkAsPaid: boolean;
  createdAt: string;
  channelHint: string;
  eligible: boolean;
  ineligibleCode: string | null;
  ineligibleReason: string | null;
  activeIntent: PaymentIntentDto | null;
}

export interface MetricsDto {
  shopDomain: string;
  demoMode: boolean;
  verifiedAmountCents: number;
  reconciledAmountCents: number;
  reconciledOrdersCount: number;
  pendingIntentsCount: number;
  recoveredOrdersCount: number;
  socialOrdersCount: number;
  exceptionsCount: number;
  referenceFeeBps: number;
  estimatedReferenceFeeCents: number;
  disclaimer: string;
}

export interface ExceptionDto {
  transactionId: string;
  intentId: string | null;
  orderGid: string | null;
  amountCents: number;
  currency: string;
  eventType: string;
  exceptionCode: string | null;
  exceptionDetail: string | null;
  createdAt: string;
  nextStep: string;
}

export interface PublicPayDto {
  storeName: string;
  orderRef: string;
  numRef: string;
  amountCents: number;
  currency: string;
  intentStatus: string;
  reconciliationStatus: string;
  qrString: string | null;
  qrImage: string | null;
  expiresAt: string;
  pushAvailable: boolean;
  demoMode: boolean;
}

function getSessionToken(): string {
  // In Shopify Admin embedded context, App Bridge provides the JWT session token.
  // In standalone demo mode, fall back to explicit demo token.
  const win = window as unknown as { __SHOPIFY_SESSION_TOKEN__?: string };
  return win.__SHOPIFY_SESSION_TOKEN__ || "demo-session-token";
}

async function request<T>(path: string, init?: RequestInit, auth = true): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init?.headers as Record<string, string> | undefined),
  };
  if (auth) {
    headers["Authorization"] = `Bearer ${getSessionToken()}`;
  }
  const resp = await fetch(`${API_BASE}${path}`, { ...init, headers });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.message || `Error HTTP ${resp.status}`);
  }
  return data as T;
}

export const api = {
  getConfig: () => request<ShopConfigDto>("/api/config"),
  getOrders: () => request<{ orders: OrderRowDto[]; nextCursor: string | null }>("/api/orders"),
  createIntent: (orderGid: string, channel: string) =>
    request<PaymentIntentDto>(
      `/api/orders/${encodeURIComponent(orderGid)}/intents`,
      {
        method: "POST",
        headers: { "Idempotency-Key": `idem-${orderGid}-${Date.now()}` },
        body: JSON.stringify({ channel }),
      }
    ),
  shareIntent: (intentId: string, channel: string) =>
    request<{ token: string; path: string; url?: string; expiresAt: string; channel: string }>(
      `/api/intents/${encodeURIComponent(intentId)}/share`,
      {
        method: "POST",
        body: JSON.stringify({ channel }),
      }
    ),
  getExceptions: () => request<{ exceptions: ExceptionDto[] }>("/api/exceptions"),
  getMetrics: () => request<MetricsDto>("/api/metrics"),
  simulateDemoPayment: (intentId: string, amountCents?: number) =>
    request<{
      demoSimulated: boolean;
      transactionId: string;
      txnStatus: string;
      reconciliationStatus: string;
      exceptionCode: string | null;
      exceptionDetail: string | null;
    }>("/api/demo/simulate-payment", {
      method: "POST",
      body: JSON.stringify(amountCents !== undefined ? { intentId, amountCents } : { intentId }),
    }),
  getPublicPay: (token: string) =>
    request<PublicPayDto>(`/api/public/pay/${encodeURIComponent(token)}`, undefined, false),
  sendPublicPush: (token: string, phoneNumber: string, consentGranted: boolean) =>
    request<{ sent: boolean; maskedPhone: string; codiId: string }>(
      `/api/public/pay/${encodeURIComponent(token)}/push`,
      {
        method: "POST",
        body: JSON.stringify({ phoneNumber, consentGranted }),
      },
      false
    ),
};
