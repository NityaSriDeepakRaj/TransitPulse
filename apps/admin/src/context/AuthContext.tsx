"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, isEnvMockEnabled } from "@/lib/api";
import type { Role } from "@/types/contracts";

export interface AuthSession {
  token: string;
  role: Role;
  subject_id: string;
  display_name: string;
  isMock: boolean;
}

interface AuthContextValue {
  session: AuthSession | null;
  loading: boolean;
  isMockEnv: boolean;
  login: (username: string, password: string, forceMock?: boolean) => Promise<void>;
  logout: () => void;
}

const STORAGE_KEY = "tp_admin_session_v1";

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<AuthSession | null>(null);
  const [loading, setLoading] = useState(true);
  const isMockEnv = isEnvMockEnabled();

  useEffect(() => {
    let active = true;
    async function restore() {
      try {
        const raw = typeof window !== "undefined" ? localStorage.getItem(STORAGE_KEY) : null;
        if (!raw) {
          if (active) setLoading(false);
          return;
        }
        const parsed = JSON.parse(raw) as AuthSession;
        if (parsed.isMock || isMockEnv) {
          if (active) setSession({ ...parsed, isMock: true });
          if (active) setLoading(false);
          return;
        }
        const me = await api.me(parsed.token);
        if (me.role !== "admin") {
          localStorage.removeItem(STORAGE_KEY);
          if (active) setSession(null);
        } else if (active) {
          setSession({
            token: parsed.token,
            role: me.role,
            subject_id: me.subject_id,
            display_name: me.display_name || "BMTC Operations Admin",
            isMock: false,
          });
        }
      } catch {
        localStorage.removeItem(STORAGE_KEY);
        if (active) setSession(null);
      } finally {
        if (active) setLoading(false);
      }
    }
    restore();
    return () => {
      active = false;
    };
  }, [isMockEnv]);

  const login = useCallback(
    async (username: string, password: string, forceMock = false) => {
      const useMock = forceMock || isMockEnv;
      if (useMock) {
        if (!username.trim() || !password.trim()) {
          throw new Error("Please enter both username and password.");
        }
        if (username.trim() !== "admin") {
          throw new Error("Invalid admin username for mock mode.");
        }
        const mockSession: AuthSession = {
          token: "mock-admin-jwt-token",
          role: "admin",
          subject_id: "admin-mock-01",
          display_name: "BMTC Operations Admin",
          isMock: true,
        };
        localStorage.setItem(STORAGE_KEY, JSON.stringify(mockSession));
        setSession(mockSession);
        return;
      }

      const res = await api.login(username.trim(), password);
      if (res.role !== "admin") {
        throw new Error("This dashboard requires an administrator account.");
      }
      const next: AuthSession = {
        token: res.access_token,
        role: res.role,
        subject_id: res.subject_id,
        display_name: res.display_name || "BMTC Operations Admin",
        isMock: false,
      };
      localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      setSession(next);
    },
    [isMockEnv]
  );

  const logout = useCallback(() => {
    localStorage.removeItem(STORAGE_KEY);
    setSession(null);
  }, []);

  return (
    <AuthContext.Provider value={{ session, loading, isMockEnv, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
