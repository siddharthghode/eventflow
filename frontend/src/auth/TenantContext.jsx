import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useAuth } from "./AuthContext.jsx";
import { tenantApi } from "../services/api.js";

const TenantContext = createContext(null);
const ACTIVE_TENANT_KEY = "eventflow.active-tenant.v1";

export function TenantProvider({ children }) {
  const { session } = useAuth();
  const [tenants, setTenants] = useState([]);
  const [activeTenantId, setActiveTenantId] = useState(() => sessionStorage.getItem(ACTIVE_TENANT_KEY));
  const [loading, setLoading] = useState(Boolean(session));
  const [loadedUsername, setLoadedUsername] = useState(null);
  const [error, setError] = useState("");

  const refreshTenants = useCallback(async () => {
    if (!session?.username) {
      setTenants([]);
      setActiveTenantId(null);
      setLoading(false);
      setLoadedUsername(null);
      return [];
    }

    setLoading(true);
    setError("");
    try {
      const result = await tenantApi.list();
      const savedId = sessionStorage.getItem(ACTIVE_TENANT_KEY);
      const selected = result.some((tenant) => String(tenant.id) === savedId)
        ? savedId
        : result[0]?.id == null ? null : String(result[0].id);
      setTenants(result);
      setActiveTenantId(selected);
      setLoadedUsername(session.username);
      if (selected) sessionStorage.setItem(ACTIVE_TENANT_KEY, selected);
      else sessionStorage.removeItem(ACTIVE_TENANT_KEY);
      return result;
    } catch (requestError) {
      setError(requestError.message || "Could not load tenants.");
      setLoadedUsername(session.username);
      throw requestError;
    } finally {
      setLoading(false);
    }
  }, [session?.username]);

  useEffect(() => {
    refreshTenants().catch(() => {});
  }, [refreshTenants]);

  const selectTenant = useCallback((tenantId) => {
    setActiveTenantId(tenantId || null);
    if (tenantId) sessionStorage.setItem(ACTIVE_TENANT_KEY, tenantId);
    else sessionStorage.removeItem(ACTIVE_TENANT_KEY);
  }, []);

  const createTenant = useCallback(async (name) => {
    const tenant = await tenantApi.create(name);
    setTenants((current) => [...current, tenant]);
    selectTenant(tenant.id);
    return tenant;
  }, [selectTenant]);

  const activeTenant = tenants.find((tenant) => String(tenant.id) === String(activeTenantId)) || null;
  const isLoading = Boolean(session?.username && (loading || loadedUsername !== session.username));
  const value = useMemo(
    () => ({ tenants, activeTenant, activeTenantId, loading: isLoading, error, selectTenant, createTenant, refreshTenants }),
    [tenants, activeTenant, activeTenantId, isLoading, error, selectTenant, createTenant, refreshTenants],
  );

  return <TenantContext.Provider value={value}>{children}</TenantContext.Provider>;
}

export function useTenants() {
  const value = useContext(TenantContext);
  if (!value) throw new Error("useTenants must be used inside TenantProvider.");
  return value;
}
