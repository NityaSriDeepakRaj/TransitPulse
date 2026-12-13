"use client";

import { useState, type FormEvent } from "react";
import { motion } from "framer-motion";
import { Bus, Eye, EyeOff, Lock, Moon, Sun, UserCheck } from "lucide-react";
import { IS_MOCK_MODE } from "@/lib/config";

interface DriverLoginProps {
  onSubmit: (username: string, password: string) => Promise<void>;
  error: string | null;
  loading: boolean;
  darkMode: boolean;
  onToggleTheme: () => void;
}

const DEMO_ROSTER = [
  { username: "driver1", route: "500-D" },
  { username: "driver2", route: "401-K" },
  { username: "driver3", route: "143" },
  { username: "driver4", route: "215" },
  { username: "driver5", route: "12" },
];

export function DriverLogin({
  onSubmit,
  error,
  loading,
  darkMode,
  onToggleTheme,
}: DriverLoginProps) {
  const [username, setUsername] = useState("driver1");
  const [password, setPassword] = useState(IS_MOCK_MODE ? "demo-driver" : "");
  const [showPassword, setShowPassword] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!username.trim()) return;
    await onSubmit(username.trim(), password);
  }

  return (
    <div className="flex min-h-screen flex-col justify-center bg-bg px-4 py-8">
      <motion.div
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2, ease: "easeOut" }}
        className="mx-auto w-full max-w-md"
      >
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-accent text-white shadow-card">
              <Bus className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-lg font-semibold tracking-tight text-text">
                TransitPulse Driver
              </h1>
              <p className="text-xs text-muted">BMTC Route &amp; Trip Console</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onToggleTheme}
            className="flex h-10 w-10 items-center justify-center rounded-xl border border-border bg-surface text-muted transition-colors hover:text-text"
            aria-label={darkMode ? "Switch to light theme" : "Switch to soft dark theme"}
            title={darkMode ? "Light mode" : "Night shift mode"}
          >
            {darkMode ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
        </div>

        <div className="rounded-card border border-border bg-surface p-6 shadow-card">
          {IS_MOCK_MODE && (
            <div className="mb-4 flex items-center justify-between rounded-xl border border-info/30 bg-info/10 px-3 py-2 text-xs font-medium text-info">
              <span>Demo Offline Mode (NEXT_PUBLIC_MOCK=1)</span>
              <span>No backend needed</span>
            </div>
          )}

          <div className="mb-4">
            <p className="mb-2 text-xs font-medium uppercase tracking-wider text-muted">
              Quick Driver Select
            </p>
            <div className="flex flex-wrap gap-1.5">
              {DEMO_ROSTER.map((d) => {
                const selected = username.trim().toLowerCase() === d.username;
                return (
                  <button
                    key={d.username}
                    type="button"
                    onClick={() => setUsername(d.username)}
                    className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                      selected
                        ? "border-accent bg-accent text-white"
                        : "border-border bg-surface-subtle text-text hover:border-accent/50"
                    }`}
                  >
                    {d.username} · {d.route}
                  </button>
                );
              })}
            </div>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="driver-username" className="mb-1.5 block text-sm font-medium text-text">
                Driver ID / Username
              </label>
              <div className="relative">
                <UserCheck
                  className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
                  aria-hidden="true"
                />
                <input
                  id="driver-username"
                  type="text"
                  autoComplete="username"
                  required
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="e.g. driver1"
                  className="h-12 w-full rounded-xl border border-border bg-surface pl-10 pr-3 text-base text-text placeholder:text-muted/70 focus:border-accent focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label htmlFor="driver-password" className="mb-1.5 block text-sm font-medium text-text">
                Password
              </label>
              <div className="relative">
                <Lock
                  className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
                  aria-hidden="true"
                />
                <input
                  id="driver-password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  required={!IS_MOCK_MODE}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={IS_MOCK_MODE ? "Any value in mock mode" : "Enter driver password"}
                  className="h-12 w-full rounded-xl border border-border bg-surface pl-10 pr-11 text-base text-text placeholder:text-muted/70 focus:border-accent focus:outline-none"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  className="absolute right-2 top-1/2 flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-lg text-muted hover:text-text"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            {error && (
              <div
                role="alert"
                className="rounded-xl border border-severity-critical/35 bg-severity-critical/10 px-3.5 py-2.5 text-sm text-severity-critical"
              >
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="flex h-12 w-full items-center justify-center rounded-xl bg-accent px-4 text-base font-semibold text-white transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-60"
            >
              {loading ? "Signing in..." : "Sign In to Assigned Bus"}
            </button>
          </form>
        </div>

        <p className="mt-4 text-center text-xs text-muted">
          Shows only your assigned bus, route, upcoming stop queues, and dispatch orders.
        </p>
      </motion.div>
    </div>
  );
}

