"use client";

import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { ArrowLeft, Bus, Check, Clock, MapPin } from "lucide-react";
import { getStopEtas } from "@/lib/apiClient";
import {
  PRIORITY_OPTIONS,
  type BusArrivalEta,
  type PriorityClass,
  type StopWithCrowd,
} from "@/lib/contracts";
import { formatEtaLabel } from "@/lib/severity";
import { CrowdBadge } from "./CrowdBadge";

interface PriorityJoinScreenProps {
  token: string;
  mockMode: boolean;
  stop: StopWithCrowd;
  priorityClass: PriorityClass;
  joining: boolean;
  error: string | null;
  onChangePriority: (priority: PriorityClass) => void;
  onBack: () => void;
  onJoinQueue: () => void;
}

export function PriorityJoinScreen({
  token,
  mockMode,
  stop,
  priorityClass,
  joining,
  error,
  onChangePriority,
  onBack,
  onJoinQueue,
}: PriorityJoinScreenProps) {
  const [nextBus, setNextBus] = useState<BusArrivalEta | null>(null);
  const [etaLoading, setEtaLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setEtaLoading(true);
    getStopEtas(stop.stop_id, token, mockMode)
      .then((arrivals) => {
        if (!active) return;
        setNextBus(arrivals[0] ?? null);
      })
      .catch(() => {
        if (!active) return;
        setNextBus(null);
      })
      .finally(() => {
        if (active) setEtaLoading(false);
      });

    return () => {
      active = false;
    };
  }, [stop.stop_id, token, mockMode]);

  const waiting = stop.latest_crowd?.waiting ?? 0;
  const cpi = stop.latest_crowd?.cpi ?? 0;

  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -8 }}
      transition={{ duration: 0.2, ease: "easeOut" }}
      className="flex flex-1 flex-col"
    >
      <header className="border-b border-border bg-bg px-4 pb-3 pt-4">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex min-h-[40px] items-center gap-1.5 rounded-control px-1 text-sm font-medium text-accent hover:underline"
        >
          <ArrowLeft size={16} aria-hidden="true" />
          <span>Change stop</span>
        </button>
        <p className="mt-1 text-xs font-medium uppercase tracking-wide text-muted">
          Step 2 of 2 · Priority &amp; confirm
        </p>
        <h1 className="text-xl font-semibold text-text">Confirm stop &amp; priority</h1>
      </header>

      <div className="flex-1 space-y-5 px-4 py-4 pb-28">
        <section
          aria-label="Selected stop summary"
          className="rounded-card border border-border bg-surface p-4 shadow-soft space-y-3"
        >
          <div className="flex items-start justify-between gap-3">
            <div className="space-y-1">
              <div className="flex items-center gap-1.5 text-xs font-medium text-muted">
                <MapPin size={14} aria-hidden="true" />
                <span>Selected stop</span>
              </div>
              <h2 className="text-base font-semibold text-text">{stop.stop_name}</h2>
              <p className="text-xs text-muted">
                {stop.ward || "Bengaluru"} · {waiting} people currently waiting
              </p>
            </div>
            <CrowdBadge cpi={cpi} size="md" />
          </div>

          <div className="flex items-center justify-between border-t border-border pt-3 text-xs">
            <div className="flex items-center gap-1.5 text-muted">
              <Bus size={14} aria-hidden="true" />
              <span>Next bus estimate</span>
            </div>
            {etaLoading ? (
              <span className="h-4 w-24 animate-pulse rounded bg-border" />
            ) : nextBus ? (
              <span className="font-medium text-text">
                Route {nextBus.route_short_name} · {formatEtaLabel(nextBus.eta_sec)}
              </span>
            ) : (
              <span className="text-muted">Checking arrivals</span>
            )}
          </div>
        </section>

        <section aria-label="Priority class selection" className="space-y-2.5">
          <div>
            <h2 className="text-sm font-semibold text-text">Choose your priority class</h2>
            <p className="mt-0.5 text-xs text-muted">
              Priority and wait time together decide boarding order.
            </p>
          </div>

          <div className="space-y-2" role="radiogroup" aria-label="Priority class">
            {PRIORITY_OPTIONS.map((opt) => {
              const selected = priorityClass === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  onClick={() => onChangePriority(opt.id)}
                  className={`flex min-h-[64px] w-full items-center justify-between gap-3 rounded-card border p-4 text-left transition-colors ${
                    selected
                      ? "border-accent bg-accent-soft shadow-soft"
                      : "border-border bg-surface shadow-soft hover:border-[#C5CDD6]"
                  }`}
                >
                  <div>
                    <p className="text-sm font-semibold text-text">{opt.label}</p>
                    <p className="mt-0.5 text-xs text-muted">{opt.subtitle}</p>
                  </div>
                  <div
                    className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full border ${
                      selected
                        ? "border-accent bg-accent text-white"
                        : "border-border bg-bg text-transparent"
                    }`}
                    aria-hidden="true"
                  >
                    <Check size={14} strokeWidth={2.5} />
                  </div>
                </button>
              );
            })}
          </div>

          <div className="flex items-start gap-2 rounded-control border border-border bg-surface px-3.5 py-2.5 text-xs text-muted">
            <Clock size={14} className="mt-0.5 shrink-0 text-info" aria-hidden="true" />
            <span>
              Fairness aging: every 5 minutes in the queue adds +1.0 priority, so long-waiting
              commuters never stay behind indefinitely.
            </span>
          </div>
        </section>

        {error ? (
          <div
            role="alert"
            className="rounded-card border border-[#E4BEB9] bg-[#FAEEED] p-4 text-sm text-[#852D27]"
          >
            {error}
          </div>
        ) : null}
      </div>

      <div className="sticky bottom-0 border-t border-border bg-bg/95 px-4 py-3 backdrop-blur-sm">
        <button
          type="button"
          disabled={joining}
          onClick={onJoinQueue}
          className="flex min-h-[54px] w-full items-center justify-center rounded-control bg-accent px-5 text-base font-medium text-white shadow-soft transition-colors hover:bg-accent-hover disabled:opacity-60"
        >
          {joining ? "Joining queue..." : "Join queue at this stop"}
        </button>
      </div>
    </motion.div>
  );
}
