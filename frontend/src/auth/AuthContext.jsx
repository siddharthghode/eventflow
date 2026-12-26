import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { authApi, clearSession, getSession, saveSession } from "../services/api.js";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [session, setSession] = useState(getSession);

  useEffect(() => {
    const syncSession = () => setSession(getSession());
    window.addEventListener("eventflow:session-change", syncSession);
    return () => window.removeEventListener("eventflow:session-change", syncSession);
  }, []);

  const signIn = useCallback(async ({ username, password }) => {
    const tokens = await authApi.obtainToken(username.trim(), password);
    const nextSession = { ...tokens, username: username.trim() };
    saveSession(nextSession);
    return nextSession;
  }, []);

  const register = useCallback(async (values) => {
    const user = await authApi.register({
      username: values.username.trim(),
      email: values.email.trim(),
      password: values.password,
    });
    await signIn({ username: user.username, password: values.password });
    return user;
  }, [signIn]);

  const signOut = useCallback(async () => {
    try {
      await authApi.logout();
    } finally {
      clearSession();
    }
  }, []);

  const value = useMemo(
    () => ({ session, signIn, register, signOut, isAuthenticated: Boolean(session?.access && session?.refresh) }),
    [session, signIn, register, signOut],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider.");
  return value;
}
