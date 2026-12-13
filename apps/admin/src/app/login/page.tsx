"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { motion, useReducedMotion } from "framer-motion";
import { AlertCircle, Bus, Lock, ShieldCheck, User } from "lucide-react";
import { AuthProvider, useAuth } from "@/context/AuthContext";
import { getApiOrigin } from "@/lib/api";

function LoginForm() {
  const router = useRouter();
  const { session, loading, isMockEnv, login } = useAuth();
  const prefersReduced = useReducedMotion();

  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [offerMockFallback, setOfferMockFallback] = useState(false);

  useEffect(() => {
    if (!loading && session) {
      router.replace("/");
    }
  }, [loading, session, router]);

  async function handleSubmit(e: React.FormEvent, forceMock = false) {
    e.preventDefault();
    setError(null);
    setOfferMockFallback(false);
    setSubmitting(true);
    try {
      await login(username, password, forceMock);
      router.replace("/");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Unable to sign in.";
      const isNetwork =
        msg.toLowerCase().includes("failed to fetch") ||
        msg.toLowerCase().includes("networkerror");
      if (isNetwork && !isMockEnv) {
        setError(`Cannot reach backend at ${getApiOrigin()}. Check that FastAPI is running or continue in offline mock mode.`);
        setOfferMockFallback(true);
      } else {
        setError(msg);
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen bg-bg flex flex-col justify-between px-4 py-8 sm:px-6">
      {/* Subtle top strip */}
      <div className="mx-auto w-full max-w-md flex items-center justify-between text-xs text-muted">
        <div className="flex items-center gap-2">
          <span className="inline-flex h-6 w-6 items-center justify-center rounded-md bg-accent text-white">
            <Bus className="h-3.5 w-3.5" />
          </span>
          <span className="font-semibold tracking-tight text-text">TransitPulse</span>
          <span>·</span>
          <span>BMTC Operations</span>
        </div>
        <span className="rounded-full border border-border bg-surface px-2.5 py-0.5 text-[11px] font-medium text-muted">
          {isMockEnv ? "Mock Mode (NEXT_PUBLIC_MOCK=1)" : "Live API"}
        </span>
      </div>

      <motion.main
        initial={prefersReduced ? false : { opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.22, ease: "easeOut" }}
        className="mx-auto w-full max-w-md my-auto"
      >
        <div className="rounded-card border border-border bg-surface p-7 shadow-card">
          <div className="mb-6">
            <div className="inline-flex items-center gap-1.5 rounded-full bg-accent-soft px-2.5 py-1 text-xs font-medium text-accent mb-3">
              <ShieldCheck className="h-3.5 w-3.5" />
              Admin Control Room
            </div>
            <h1 className="text-xl font-semibold tracking-tight text-text">
              Sign in to Fleet Operations
            </h1>
            <p className="mt-1 text-sm text-muted">
              Monitor network crowd pressure, approve bus reassignments, and inspect ticketing anomalies.
            </p>
          </div>

          <form onSubmit={(e) => handleSubmit(e, false)} className="space-y-4">
            <div>
              <label htmlFor="username" className="block text-xs font-medium text-text mb-1.5">
                Operator Username
              </label>
              <div className="relative">
                <User className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted" />
                <input
                  id="username"
                  type="text"
                  autoComplete="username"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="admin"
                  required
                  className="w-full rounded-lg border border-border bg-surface pl-9 pr-3 py-2 text-sm text-text placeholder:text-muted/70 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/15"
                />
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label htmlFor="password" className="block text-xs font-medium text-text">
                  Password
                </label>
                {isMockEnv && (
                  <button
                    type="button"
                    onClick={() => {
                      setUsername("admin");
                      setPassword("mock-demo");
                    }}
                    className="text-xs font-medium text-accent hover:underline"
                  >
                    Fill demo credentials
                  </button>
                )}
              </div>
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted" />
                <input
                  id="password"
                  type="password"
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter admin password"
                  required
                  className="w-full rounded-lg border border-border bg-surface pl-9 pr-3 py-2 text-sm text-text placeholder:text-muted/70 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/15"
                />
              </div>
            </div>

            {error && (
              <div
                role="alert"
                className="rounded-lg border border-severity-critical/30 bg-severity-critical/5 px-3 py-2.5 text-xs text-severity-critical flex items-start gap-2"
              >
                <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
                <div className="space-y-1.5">
                  <p>{error}</p>
                  {offerMockFallback && (
                    <button
                      type="button"
                      onClick={(e) => handleSubmit(e, true)}
                      className="inline-flex items-center rounded-md bg-surface border border-border px-2.5 py-1 text-xs font-medium text-text hover:bg-surface-subtle"
                    >
                      Continue in Mock Mode
                    </button>
                  )}
                </div>
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-lg bg-accent px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-accent-hover disabled:opacity-60"
            >
              {submitting ? "Signing in..." : "Sign in"}
            </button>
          </form>

          <div className="mt-5 border-t border-border pt-4 flex items-center justify-between text-xs text-muted">
            <span>API: <code className="text-text">{getApiOrigin()}</code></span>
            <span>{isMockEnv ? "Mock mode active" : "Live backend auth"}</span>
          </div>
        </div>
      </motion.main>

      <footer className="mx-auto w-full max-w-md text-center text-[11px] text-muted">
        Privacy invariant: passenger locations are transient stop-snapped IDs only; no PII stored.
      </footer>
    </div>
  );
}

export default function LoginPage() {
  return (
    <AuthProvider>
      <LoginForm />
    </AuthProvider>
  );
}
