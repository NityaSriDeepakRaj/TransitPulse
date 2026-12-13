"use client";

import { useState } from "react";
import { motion } from "framer-motion";
import { Bus, ChevronDown, ChevronUp, ShieldCheck, ArrowRight } from "lucide-react";
import { PRIORITY_OPTIONS, type PriorityClass } from "@/lib/contracts";

interface WelcomeScreenProps {
  loading: boolean;
  error: string | null;
  mockMode: boolean;
  onGuestStart: () => void;
  onLogin: (passengerId: string, priorityClass: PriorityClass) => void;
  onEnableMockMode: () => void;
}

export function WelcomeScreen({
  loading,
  error,
  mockMode,
  onGuestStart,
  onLogin,
  onEnableMockMode,
}: WelcomeScreenProps) {
  const [showLogin, setShowLogin] = useState(false);
  const [passengerId, setPassengerId] = useState("");
  const [priority, setPriority] = useState<PriorityClass>("general");

  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -8 }}
      transition={{ duration: 0.2, ease: "easeOut" }}
      className="flex flex-1 flex-col justify-between px-4 py-6"
    >
      <div className="space-y-6 pt-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="flex h-10 w-10 items-center justify-center rounded-control bg-accent text-white shadow-soft">
              <Bus size={20} strokeWidth={2} aria-hidden="true" />
            </div>
            <div>
              <p className="text-base font-semibold tracking-tight text-text">TransitPulse</p>
              <p className="text-xs text-muted">Bengaluru Bus Queue</p>
            </div>
          </div>
          {mockMode ? (
            <span className="rounded-full border border-border bg-surface px-2.5 py-1 text-xs font-medium text-muted">
              Demo data
            </span>
          ) : null}
        </div>

        <div className="space-y-3 pt-2">
          <h1 className="text-2xl font-semibold leading-tight tracking-tight text-text">
            Calm, fair bus boarding at your stop.
          </h1>
          <p className="text-sm leading-relaxed text-muted">
            Pick your stop, join the live queue, and see your wait position, next-bus arrival, and
            stop crowd level in real time.
          </p>
        </div>

        <div className="rounded-card border border-border bg-surface p-4 shadow-soft space-y-3">
          <div className="flex items-start gap-3">
            <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-control bg-accent-soft text-accent">
              <ShieldCheck size={18} strokeWidth={2} aria-hidden="true" />
            </div>
            <div className="space-y-1">
              <p className="text-sm font-medium text-text">Anonymous by design</p>
              <p className="text-xs leading-relaxed text-muted">
                No phone number or account needed. Only an anonymous ID and your priority class are
                used to keep boarding fair.
              </p>
            </div>
          </div>
        </div>

        {error ? (
          <div
            role="alert"
            className="rounded-card border border-[#E4BEB9] bg-[#FAEEED] p-4 text-sm text-[#852D27] space-y-2.5"
          >
            <p className="font-medium">Unable to reach the TransitPulse server</p>
            <p className="text-xs leading-relaxed opacity-90">{error}</p>
            {!mockMode ? (
              <button
                type="button"
                onClick={onEnableMockMode}
                className="inline-flex min-h-[40px] items-center rounded-control border border-[#D8A59E] bg-white px-3.5 text-xs font-medium text-[#852D27] transition-colors hover:bg-[#FDF8F7]"
              >
                Continue with demo data instead
              </button>
            ) : null}
          </div>
        ) : null}
      </div>

      <div className="space-y-4 pt-8">
        <button
          type="button"
          onClick={onGuestStart}
          disabled={loading}
          className="flex min-h-[54px] w-full items-center justify-center gap-2 rounded-control bg-accent px-5 text-base font-medium text-white shadow-soft transition-colors hover:bg-accent-hover disabled:opacity-60"
        >
          <span>{loading ? "Starting session..." : "Start as guest"}</span>
          <ArrowRight size={18} strokeWidth={2} aria-hidden="true" />
        </button>

        <div className="border-t border-border pt-3">
          <button
            type="button"
            onClick={() => setShowLogin((prev) => !prev)}
            aria-expanded={showLogin}
            className="flex min-h-[44px] w-full items-center justify-between rounded-control px-2 text-sm font-medium text-muted transition-colors hover:text-text"
          >
            <span>Have an anonymous Passenger ID? Sign in</span>
            {showLogin ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
          </button>

          {showLogin ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                onLogin(passengerId, priority);
              }}
              className="mt-2 space-y-3 rounded-card border border-border bg-surface p-4 shadow-soft"
            >
              <div className="space-y-1.5">
                <label htmlFor="passenger-id-input" className="block text-xs font-medium text-text">
                  Passenger ID (optional)
                </label>
                <input
                  id="passenger-id-input"
                  type="text"
                  value={passengerId}
                  onChange={(e) => setPassengerId(e.target.value)}
                  placeholder="Leave blank for a new anonymous ID"
                  className="min-h-[46px] w-full rounded-control border border-border bg-bg px-3 text-sm text-text placeholder:text-muted"
                />
              </div>

              <div className="space-y-1.5">
                <label htmlFor="login-priority-select" className="block text-xs font-medium text-text">
                  Default priority class
                </label>
                <select
                  id="login-priority-select"
                  value={priority}
                  onChange={(e) => setPriority(e.target.value as PriorityClass)}
                  className="min-h-[46px] w-full rounded-control border border-border bg-bg px-3 text-sm text-text"
                >
                  {PRIORITY_OPTIONS.map((opt) => (
                    <option key={opt.id} value={opt.id}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>

              <button
                type="submit"
                disabled={loading}
                className="min-h-[46px] w-full rounded-control border border-accent bg-accent-soft px-4 text-sm font-medium text-accent transition-colors hover:bg-[#DFEAEC] disabled:opacity-60"
              >
                {loading ? "Signing in..." : "Sign in"}
              </button>
            </form>
          ) : null}
        </div>
      </div>
    </motion.div>
  );
}
