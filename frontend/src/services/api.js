const SESSION_KEY = "eventflow.session.v1";
const API_BASE = (import.meta.env.VITE_API_BASE_URL || "/api").replace(/\/$/, "");

let refreshPromise;

export class ApiError extends Error {
  constructor(message, status, payload) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.payload = payload;
  }
}

function notifySessionChange() {
  window.dispatchEvent(new Event("eventflow:session-change"));
}

export function getSession() {
  try {
    const value = window.sessionStorage.getItem(SESSION_KEY);
    return value ? JSON.parse(value) : null;
  } catch {
    return null;
  }
}

export function saveSession(session) {
  window.sessionStorage.setItem(SESSION_KEY, JSON.stringify(session));
  notifySessionChange();
}

export function clearSession() {
  window.sessionStorage.removeItem(SESSION_KEY);
  notifySessionChange();
}

function apiUrl(path) {
  return `${API_BASE}${path.startsWith("/") ? path : `/${path}`}`;
}

async function readPayload(response) {
  if (response.status === 204) return null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("json")) {
    try {
      return await response.json();
    } catch {
      return null;
    }
  }
  return response.text();
}

function errorMessage(payload, statusCode) {
  if (payload && typeof payload === "object") {
    if (typeof payload.detail === "string") return payload.detail;
    const [field, value] = Object.entries(payload)[0] || [];
    if (Array.isArray(value) && value.length) return `${field}: ${value[0]}`;
    if (typeof value === "string") return `${field}: ${value}`;
  }
  return typeof payload === "string" && payload ? payload : `Request failed (${statusCode}).`;
}

async function refreshSession() {
  if (refreshPromise) return refreshPromise;

  refreshPromise = (async () => {
    const session = getSession();
    if (!session?.refresh) throw new ApiError("Your session has expired. Sign in again.", 401);

    const response = await fetch(apiUrl("/auth/token/refresh/"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh: session.refresh }),
    });
    const payload = await readPayload(response);
    if (!response.ok || !payload?.access) {
      clearSession();
      throw new ApiError(errorMessage(payload, response.status), response.status, payload);
    }

    const nextSession = {
      access: payload.access,
      refresh: payload.refresh || session.refresh,
      username: session.username,
    };
    saveSession(nextSession);
    return nextSession;
  })();

  try {
    return await refreshPromise;
  } finally {
    refreshPromise = undefined;
  }
}

export async function apiRequest(path, options = {}) {
  const {
    method = "GET",
    body,
    tenantId,
    headers: providedHeaders = {},
    authenticated = true,
    retryAfterRefresh = true,
  } = options;

  const send = (accessToken) => {
    const headers = new Headers(providedHeaders);
    if (body !== undefined && !(body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    if (authenticated && accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
    if (tenantId) headers.set("X-Tenant-ID", tenantId);

    return fetch(apiUrl(path), {
      method,
      headers,
      body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
    });
  };

  const session = getSession();
  let response = await send(authenticated ? session?.access : undefined);
  if (response.status === 401 && authenticated && retryAfterRefresh && session?.refresh) {
    const refreshed = await refreshSession();
    response = await send(refreshed.access);
  }

  const payload = await readPayload(response);
  if (!response.ok) throw new ApiError(errorMessage(payload, response.status), response.status, payload);
  return payload;
}

export const authApi = {
  register: (values) => apiRequest("/auth/register/", { method: "POST", body: values, authenticated: false }),
  obtainToken: (username, password) =>
    apiRequest("/auth/token/", {
      method: "POST",
      body: { username, password },
      authenticated: false,
    }),
  async logout() {
    const refreshed = await refreshSession();
    return apiRequest(
      "/auth/logout/",
      {
        method: "POST",
        body: { refresh: refreshed.refresh },
        retryAfterRefresh: false,
      },
    );
  },
};

export const tenantApi = {
  list: () => apiRequest("/tenants/"),
  create: (name) => apiRequest("/tenants/", { method: "POST", body: { name } }),
};

export const apiKeyApi = {
  list: (tenantId) => apiRequest(`/tenants/${tenantId}/api-keys/`),
  create: (tenantId, name) =>
    apiRequest(`/tenants/${tenantId}/api-keys/`, { method: "POST", body: { name } }),
  revoke: (tenantId, keyId) =>
    apiRequest(`/tenants/${tenantId}/api-keys/${keyId}/`, { method: "DELETE" }),
};

export const notificationApi = {
  summary: (tenantId) => apiRequest("/notifications/summary/", { tenantId }),
  list: ({ tenantId, status, page = 1 }) => {
    const query = new URLSearchParams({ page: String(page) });
    if (status && status !== "all") query.set("status", status);
    return apiRequest(`/notifications/?${query.toString()}`, { tenantId });
  },
  get: (tenantId, notificationId) => apiRequest(`/notifications/${notificationId}/`, { tenantId }),
  create: (tenantId, values) =>
    apiRequest("/notifications/", {
      method: "POST",
      tenantId,
      headers: { "Idempotency-Key": values.idempotencyKey },
      body: {
        recipient: values.recipient,
        subject: values.subject,
        message: values.message,
      },
    }),
};

export function describeApiError(error, fallback = "Something went wrong. Try again.") {
  return error instanceof Error && error.message ? error.message : fallback;
}
