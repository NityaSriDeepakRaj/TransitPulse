"use client";

import { useEffect, useState } from "react";
import { Check, Minus, Plus, Users } from "lucide-react";
import type { BusLiveState, DriverStopQueueSummary } from "@/lib/types";

interface BoardingPanelProps {
  bus: BusLiveState;
  upcomingStops: DriverStopQueueSummary[];
  submitting: boolean;
  lastLoggedMsg: string | null;
  error: string | null;
  onSubmitBoarding: (stopId: string, boarded: number, alighted: number) => Promise<boolean>;
}

function getLoadColorClass(pct: number): string {
  if (pct < 60) return "bg-severity-low";
  if (pct < 80) return "bg-severity-moderate";
  if (pct < 95) return "bg-severity-high";
  return "bg-severity-critical";
}

export function BoardingPanel({
  bus,
  upcomingStops,
  submitting,
  lastLoggedMsg,
  error,
  onSubmitBoarding,
}: BoardingPanelProps) {
  const defaultStopId =
    (bus.next_stop_id && upcomingStops.some((s) => s.stop_id === bus.next_stop_id)
      ? bus.next_stop_id
      : upcomingStops[0]?.stop_id) || "";

  const [selectedStopId, setSelectedStopId] = useState<string>(defaultStopId);
  const [boarded, setBoarded] = useState(0);
  const [alighted, setAlighted] = useState(0);

  useEffect(() => {
    if (!upcomingStops.some((s) => s.stop_id === selectedStopId)) {
      setSelectedStopId(defaultStopId);
    }
  }, [defaultStopId, selectedStopId, upcomingStops]);

  const capacity = Math.max(1, bus.capacity || 50);
  const currentOnboard = Math.max(0, bus.onboard_count);
  const projectedOnboard = Math.max(0, Math.min(capacity, currentOnboard - alighted + boarded));
  const displayPct = Math.min(100, Math.round((projectedOnboard / capacity) * 100));
  const activeStop = upcomingStops.find((s) => s.stop_id === selectedStopId) || upcomingStops[0];
  const hasDelta = boarded > 0 || alighted > 0;

  async function handleConfirm() {
    if (!activeStop || !hasDelta) return;
    const ok = await onSubmitBoarding(activeStop.stop_id, boarded, alighted);
    if (ok) {
      setBoarded(0);
      setAlighted(0);
    }
  }

  return (
    <section
      aria-label="Onboard load and boarding count"
      className="rounded-card border border-border bg-surface p-4 shadow-card"
    >
      {/* Live Onboard Load */}
      <div className="flex items-end justify-between gap-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-wider text-muted">
            Onboard Load
          </p>
          <div className="mt-1 flex items-baseline gap-2">
            <span className="text-3xl font-bold tracking-tight text-text tabular-nums">
              {projectedOnboard}
            </span>
            <span className="text-base font-medium text-muted tabular-nums">
              / {capacity}
            </span>
            {hasDelta && (
              <span className="rounded-md bg-accent-soft px-2 py-0.5 text-xs font-semibold text-accent tabular-nums">
                was {currentOnboard}
              </span>
            )}
          </div>
        </div>
        <div className="text-right">
          <span className="inline-flex items-center gap-1 text-sm font-semibold text-text tabular-nums">
            <Users className="h-4 w-4 text-muted" aria-hidden="true" />
            {displayPct}% full
          </span>
          {bus.speed_kmh !== null && bus.speed_kmh !== undefined && (
            <p className="text-xs text-muted tabular-nums">
              {Math.round(bus.speed_kmh)} km/h
            </p>
          )}
        </div>
      </div>

      {/* Calm Load Bar */}
      <div className="mt-3 h-2.5 w-full overflow-hidden rounded-full bg-surface-subtle">
        <div
          className={`h-full rounded-full transition-all duration-200 ${getLoadColorClass(displayPct)}`}
          style={{ width: `${displayPct}%` }}
        />
      </div>

      {/* Stop selector for boarding count */}
      {upcomingStops.length > 0 && (
        <div className="mt-4 border-t border-border pt-4">
          <div className="mb-3 flex items-center justify-between gap-2">
            <label
              htmlFor="boarding-stop-select"
              className="text-xs font-medium uppercase tracking-wider text-muted"
            >
              Log Boarding at Stop
            </label>
            <select
              id="boarding-stop-select"
              value={activeStop?.stop_id || ""}
              onChange={(e) => setSelectedStopId(e.target.value)}
              className="max-w-[62%] truncate rounded-lg border border-border bg-surface-subtle px-2.5 py-1.5 text-xs font-medium text-text focus:border-accent focus:outline-none"
            >
              {upcomingStops.map((st, idx) => (
                <option key={st.stop_id} value={st.stop_id}>
                  {idx === 0 ? "Next: " : `#${st.stop_sequence} `}
                  {st.stop_name}
                </option>
              ))}
            </select>
          </div>

          {/* Two large touch counters: Boarded / Alighted */}
          <div className="grid grid-cols-2 gap-3">
            {/* Boarded */}
            <div className="rounded-xl border border-border bg-surface-subtle p-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wide text-muted">
                  Boarded
                </span>
                <span className="text-xl font-bold text-accent tabular-nums">
                  +{boarded}
                </span>
              </div>
              <div className="mt-2.5 flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setBoarded((v) => Math.max(0, v - 1))}
                  disabled={boarded === 0 || submitting}
                  className="flex h-12 flex-1 items-center justify-center rounded-lg border border-border bg-surface text-text transition-colors hover:bg-bg disabled:opacity-40"
                  aria-label="Decrease boarded count by 1"
                >
                  <Minus className="h-4 w-4" />
                </button>
                <button
                  type="button"
                  onClick={() => setBoarded((v) => Math.min(capacity, v + 1))}
                  disabled={submitting}
                  className="flex h-12 flex-1 items-center justify-center rounded-lg bg-accent text-sm font-semibold text-white transition-colors hover:bg-accent-hover disabled:opacity-50"
                  aria-label="Increase boarded count by 1"
                >
                  <Plus className="h-4 w-4" />
                  <span className="ml-0.5">1</span>
                </button>
                <button
                  type="button"
                  onClick={() => setBoarded((v) => Math.min(capacity, v + 5))}
                  disabled={submitting}
                  className="flex h-12 flex-1 items-center justify-center rounded-lg border border-accent/30 bg-accent-soft text-sm font-semibold text-accent transition-colors hover:bg-accent/15 disabled:opacity-50"
                  aria-label="Increase boarded count by 5"
                >
                  +5
                </button>
              </div>
            </div>

            {/* Alighted */}
            <div className="rounded-xl border border-border bg-surface-subtle p-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wide text-muted">
                  Alighted
                </span>
                <span className="text-xl font-bold text-text tabular-nums">
                  -{alighted}
                </span>
              </div>
              <div className="mt-2.5 flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setAlighted((v) => Math.max(0, v - 1))}
                  disabled={alighted === 0 || submitting}
                  className="flex h-12 flex-1 items-center justify-center rounded-lg border border-border bg-surface text-text transition-colors hover:bg-bg disabled:opacity-40"
                  aria-label="Decrease alighted count by 1"
                >
                  <Minus className="h-4 w-4" />
                </button>
                <button
                  type="button"
                  onClick={() => setAlighted((v) => Math.min(currentOnboard + boarded, v + 1))}
                  disabled={submitting}
                  className="flex h-12 flex-1 items-center justify-center rounded-lg border border-border bg-surface text-sm font-semibold text-text transition-colors hover:bg-bg disabled:opacity-50"
                  aria-label="Increase alighted count by 1"
                >
                  <Plus className="h-4 w-4" />
                  <span className="ml-0.5">1</span>
                </button>
                <button
                  type="button"
                  onClick={() => setAlighted((v) => Math.min(currentOnboard + boarded, v + 5))}
                  disabled={submitting}
                  className="flex h-12 flex-1 items-center justify-center rounded-lg border border-border bg-surface text-sm font-semibold text-text transition-colors hover:bg-bg disabled:opacity-50"
                  aria-label="Increase alighted count by 5"
                >
                  +5
                </button>
              </div>
            </div>
          </div>

          {error && (
            <p className="mt-3 rounded-lg border border-severity-critical/30 bg-severity-critical/10 px-3 py-2 text-xs text-severity-critical">
              {error}
            </p>
          )}

          <div className="mt-3 flex items-center gap-2">
            <button
              type="button"
              disabled={!hasDelta || submitting}
              onClick={handleConfirm}
              className="flex min-h-[48px] flex-1 items-center justify-center gap-2 rounded-xl bg-accent px-4 text-sm font-semibold text-white transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:bg-surface-subtle disabled:text-muted"
            >
              <Check className="h-4 w-4" aria-hidden="true" />
              <span>
                {submitting
                  ? "Sending count..."
                  : hasDelta
                  ? `Confirm (+${boarded} / -${alighted})`
                  : "Tap +1 / +5 to log boarding"}
              </span>
            </button>
            {hasDelta && (
              <button
                type="button"
                disabled={submitting}
                onClick={() => {
                  setBoarded(0);
                  setAlighted(0);
                }}
                className="min-h-[48px] rounded-xl border border-border bg-surface px-3.5 text-sm font-medium text-muted hover:text-text"
              >
                Clear
              </button>
            )}
          </div>

          {lastLoggedMsg && !hasDelta && (
            <p className="mt-2.5 text-xs font-medium text-severity-low">{lastLoggedMsg}</p>
          )}
        </div>
      )}
    </section>
  );
}

