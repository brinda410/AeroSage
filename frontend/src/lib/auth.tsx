import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, setUnauthorizedHandler } from "./api";

interface AuthState {
  email: string | null;
  ready: boolean;
  signIn: (email: string, password: string, create: boolean) => Promise<void>;
  signOut: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [email, setEmail] = useState<string | null>(null);
  const [ready, setReady] = useState(false);

  const dropSession = useCallback(() => setEmail(null), []);

  const signOut = useCallback(() => {
    // Ends the session on the server (revoking it) and clears the cookies; the UI signs out either way.
    api.logout().catch(() => undefined).finally(() => setEmail(null));
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(dropSession);
    api.session().then((u) => setEmail(u?.email ?? null)).catch(() => setEmail(null)).finally(() => setReady(true));
  }, [dropSession]);

  const signIn = useCallback(async (address: string, password: string, create: boolean) => {
    const user = create ? await api.register(address, password) : await api.login(address, password);
    setEmail(user.email);
  }, []);

  const value = useMemo(() => ({ email, ready, signIn, signOut }), [email, ready, signIn, signOut]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
