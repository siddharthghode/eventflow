import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiKeyApi, apiRequest, clearSession, getSession, notificationApi, saveSession } from "./api.js";

function jsonResponse(payload, status = 200) {
  return new Response(payload === null ? null : JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("API client", () => {
  beforeEach(() => {
    sessionStorage.clear();
    vi.stubGlobal("fetch", vi.fn());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("refreshes JWT once and retries a tenant request", async () => {
    saveSession({ access: "expired-access", refresh: "old-refresh", username: "alice" });
    fetch
      .mockResolvedValueOnce(jsonResponse({ detail: "token expired" }, 401))
      .mockResolvedValueOnce(jsonResponse({ access: "new-access", refresh: "new-refresh" }))
      .mockResolvedValueOnce(jsonResponse({ count: 0, next: null, previous: null, results: [] }));

    const result = await apiRequest("/notifications/?page=1", { tenantId: "tenant-1" });

    expect(result.count).toBe(0);
    expect(fetch).toHaveBeenCalledTimes(3);
    expect(fetch.mock.calls[1][0]).toBe("/api/auth/token/refresh/");
    const retryHeaders = fetch.mock.calls[2][1].headers;
    expect(retryHeaders.get("Authorization")).toBe("Bearer new-access");
    expect(retryHeaders.get("X-Tenant-ID")).toBe("tenant-1");
    expect(getSession()).toEqual({ access: "new-access", refresh: "new-refresh", username: "alice" });
  });

  it("does not persist a generated plaintext API key", async () => {
    saveSession({ access: "access", refresh: "refresh", username: "alice" });
    fetch.mockResolvedValueOnce(jsonResponse({ id: "key-1", name: "client", key: "ef_private-secret" }, 201));

    const key = await apiKeyApi.create("tenant-1", "client");

    expect(key.key).toBe("ef_private-secret");
    expect(sessionStorage.getItem("eventflow.session.v1")).not.toContain("ef_private-secret");
  });

  it("requests summary counts with the selected tenant header", async () => {
    saveSession({ access: "access", refresh: "refresh", username: "alice" });
    fetch.mockResolvedValueOnce(jsonResponse({ total: 4, pending: 3, processing: 0, delivered: 1, failed: 0 }));

    const result = await notificationApi.summary("tenant-1");

    expect(result.total).toBe(4);
    expect(fetch.mock.calls[0][0]).toBe("/api/notifications/summary/");
    expect(fetch.mock.calls[0][1].headers.get("X-Tenant-ID")).toBe("tenant-1");
  });

  it("clears the stored session", () => {
    saveSession({ access: "access", refresh: "refresh", username: "alice" });
    clearSession();
    expect(getSession()).toBeNull();
  });
});
