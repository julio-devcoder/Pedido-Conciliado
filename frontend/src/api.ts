export let API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export async function loadRuntimeConfig(): Promise<void> {
  if (API_BASE) return;
  try {
    const resp = await fetch("/config.json", { cache: "no-store" });
    if (resp.ok) {
      const cfg = (await resp.json()) as { apiBaseUrl?: string };
      if (cfg.apiBaseUrl) {
        API_BASE = cfg.apiBaseUrl.replace(/\/$/, "");
      }
    }
  } catch {
    // Local Vite dev server proxies /api directly when config.json is absent
  }
}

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

const TOKEN_STORAGE_KEY = "pey_connect_admin_token";

function normalizeToken(raw: string): string {
  let t = raw.trim();
  if (t.startsWith("ADMIN_ACCESS_TOKEN=")) {
    t = t.slice("ADMIN_ACCESS_TOKEN=".length).trim();
  }
  return t.replace(/^["']|["']$/g, "");
}

export function setStoredAdminToken(raw: string): void {
  const clean = normalizeToken(raw);
  if (clean) {
    window.sessionStorage.setItem(TOKEN_STORAGE_KEY, clean);
    window.localStorage.setItem(TOKEN_STORAGE_KEY, clean);
  }
}

export function clearStoredAdminToken(): void {
  window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  window.localStorage.removeItem(TOKEN_STORAGE_KEY);
}

function getSessionToken(): string {
  // 1. Shopify Admin App Bridge JWT if embedded
  const win = window as unknown as { __SHOPIFY_SESSION_TOKEN__?: string };
  if (win.__SHOPIFY_SESSION_TOKEN__) {
    return win.__SHOPIFY_SESSION_TOKEN__;
  }
  // 2. Standalone admin token passed via ?adminToken=... (case-insensitive)
  const params = new URLSearchParams(window.location.search);
  let urlToken: string | null = null;
  let matchedKey: string | null = null;
  for (const [k, v] of params.entries()) {
    if (["admintoken", "token"].includes(k.toLowerCase()) && v.trim()) {
      urlToken = normalizeToken(v);
      matchedKey = k;
      break;
    }
  }
  if (urlToken && matchedKey) {
    setStoredAdminToken(urlToken);
    params.delete(matchedKey);
    const cleanSearch = params.toString();
    const cleanUrl = `${window.location.pathname}${cleanSearch ? `?${cleanSearch}` : ""}${window.location.hash}`;
    window.history.replaceState({}, "", cleanUrl);
    return urlToken;
  }
  const stored =
    window.sessionStorage.getItem(TOKEN_STORAGE_KEY) ||
    window.localStorage.getItem(TOKEN_STORAGE_KEY);
  if (stored) {
    return normalizeToken(stored);
  }
  // 3. Fallback to explicit demo token when backend is in DEMO_MODE
  return "demo-session-token";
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
  createIntent: (orderGid: string, channel: string) => {
    const shortId = orderGid.startsWith("gid://shopify/Order/")
      ? orderGid.slice("gid://shopify/Order/".length)
      : orderGid;
    return request<PaymentIntentDto>(
      `/api/orders/${encodeURIComponent(shortId)}/intents`,
      {
        method: "POST",
        headers: { "Idempotency-Key": `idem-${shortId}-${Date.now()}` },
        body: JSON.stringify({ channel }),
      }
    );
  },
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
