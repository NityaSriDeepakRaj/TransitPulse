"use client";

import React, { useMemo, useState } from "react";
import {
  AlertOctagon,
  AlertTriangle,
  Check,
  Clock,
  Cpu,
  Navigation,
  TicketX,
} from "lucide-react";
import {
  ANOMALY_TYPE_LABELS,
  formatRelativeTime,
  getAnomalyBadgeClass,
} from "@/lib/theme";
import type { Anomaly, AnomalyType, Route, StopWithCrowd } from "@/types/contracts";

interface AnomaliesFeedProps {
  anomalies: Anomaly[];
  routes: Route[];
  stops: StopWithCrowd[];
  loading: boolean;
  onResolve: (anomalyId: string) => Promise<void>;
  onSelectStop: (stopId: string) => void;
}

const TYPE_FILTERS: Array<{ value: "all" | AnomalyType; label: string }> = [
  { value: "all", label: "All types" },
  { value: "missing_tickets", label: "Missing tickets" },
  { value: "slow_ticketing", label: "Slow ticketing" },
  { value: "over_travel", label: "Over-travel" },
  { value: "sensor_fault", label: "Sensor fault" },
];

function anomalyIcon(type: AnomalyType) {
  switch (type) {
    case "missing_tickets":
      return TicketX;
    case "slow_ticketing":
      return Clock;
    case "over_travel":
      return Navigation;
    case "sensor_fault":
      return Cpu;
    default:
      return AlertTriangle;
  }
}

function summarizeDetails(anom: Anomaly): string {
  const d = anom.details || {};
  if (typeof d.note === "string" && d.note.trim()) return d.note;
  if (anom.type === "missing_tickets") {
    return `Sensor boarded ${d.sensor_boarded ?? "?"} vs ${d.ticketed_boarded ?? "?"} issued tickets.`;
  }
  if (anom.type === "slow_ticketing") {
    return `Median ticketing lag ${d.median_issue_lag_sec ?? "?"}s across ${d.boarded_count ?? "?"} boardings.`;
  }
  if (anom.type === "over_travel") {
    return `${d.alighted_beyond_ticket_dest ?? "?"} riders alighted beyond ticketed destination.`;
  }
  if (anom.type === "sensor_fault") {
    return `Sensor fault (${String(d.fault_mode || "anomaly")}) across ${d.zero_stops_with_tickets ?? d.sensor_events ?? "?"} stops.`;
  }
  return Object.entries(d)
    .slice(0, 3)
    .map(([k, v]) => `${k}: ${String(v)}`)
    .join(" · ");
}

export function AnomaliesFeed({
  anomalies,
  routes,
  stops,
  loading,
  onResolve,
  onSelectStop,
}: AnomaliesFeedProps) {
  const [typeFilter, setTypeFilter] = useState<"all" | AnomalyType>("all");
  const [showResolved, setShowResolved] = useState(false);
  const [resolvingId, setResolvingId] = useState<string | null>(null);

  const routeMap = useMemo(() => new Map(routes.map((r) => [r.route_id, r])), [routes]);
  const stopMap = useMemo(() => new Map(stops.map((s) => [s.stop_id, s])), [stops]);

  const filtered = useMemo(() => {
    return anomalies.filter((a) => {
      if (!showResolved && a.resolved_at) return false;
      if (typeFilter !== "all" && a.type !== typeFilter) return false;
      return true;
    });
  }, [anomalies, showResolved, typeFilter]);

  async function handleResolve(anomalyId: string) {
    setResolvingId(anomalyId);
    try {
      await onResolve(anomalyId);
    } finally {
      setResolvingId(null);
    }
  }

  return (
    <section
      aria-label="Ticket and sensor anomalies feed"
      className="rounded-card border border-border bg-surface shadow-card flex flex-col"
    >
      <div className="border-b border-border px-4 py-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <AlertOctagon className="h-4 w-4 text-severity-high" />
            <h2 className="text-sm font-semibold text-text">
              Ticket &amp; Sensor Reconciliation Feed
            </h2>
          </div>
          <p className="text-xs text-muted mt-0.5">
            Flags missing tickets, slow conductors, over-travel, and door-sensor faults.
          </p>
        </div>

        <label className="inline-flex items-center gap-1.5 text-xs text-muted cursor-pointer select-none">
          <input
            type="checkbox"
            checked={showResolved}
            onChange={(e) => setShowResolved(e.target.checked)}
            className="rounded border-border text-accent focus:ring-accent"
          />
          Show resolved
        </label>
      </div>

      {/* Filter Pills */}
      <div className="border-b border-border/70 bg-surface-subtle/50 px-4 py-2 flex flex-wrap items-center gap-1.5">
        {TYPE_FILTERS.map((f) => {
          const active = typeFilter === f.value;
          return (
            <button
              key={f.value}
              type="button"
              onClick={() => setTypeFilter(f.value)}
              className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition-colors ${
                active
                  ? "bg-accent text-white"
                  : "border border-border bg-surface text-muted hover:text-text"
              }`}
            >
              {f.label}
            </button>
          );
        })}
      </div>

      <div className="p-4 space-y-2.5 max-h-[430px] overflow-y-auto">
        {loading ? (
          Array.from({ length: 3 }).map((_, i) => (
            <div
              key={i}
              className="h-20 animate-pulse rounded-xl border border-border bg-surface-subtle/60"
            />
          ))
        ) : filtered.length === 0 ? (
          <div className="rounded-xl border border-dashed border-border bg-surface-subtle/40 px-4 py-8 text-center">
            <p className="text-sm font-medium text-text">No anomalies matching filter</p>
            <p className="mt-1 text-xs text-muted">
              Door sensors and ticket issuance counts are aligned for this filter.
            </p>
          </div>
        ) : (
          filtered.map((anom) => {
            const Icon = anomalyIcon(anom.type);
            const routeShort = anom.route_id
              ? routeMap.get(anom.route_id)?.route_short_name || anom.route_id
              : null;
            const stopName = anom.stop_id
              ? stopMap.get(anom.stop_id)?.stop_name ||
                (typeof anom.details?.stop_name === "string" ? anom.details.stop_name : anom.stop_id)
              : null;
            const confidencePct = Math.round((anom.confidence ?? 0.75) * 100);

            return (
              <div
                key={anom.anomaly_id}
                className={`rounded-xl border p-3.5 transition-colors ${
                  anom.resolved_at
                    ? "border-border bg-surface-subtle/50 opacity-70"
                    : "border-border bg-surface"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-start gap-2 min-w-0 flex-1">
                    <span className="inline-flex h-7 w-7 items-center justify-center rounded-lg bg-surface-subtle text-text shrink-0">
                      <Icon className="h-4 w-4" />
                    </span>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-xs font-semibold text-text">
                          {ANOMALY_TYPE_LABELS[anom.type] || anom.type}
                        </span>
                        <span
                          className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-medium capitalize ${getAnomalyBadgeClass(
                            anom.severity
                          )}`}
                        >
                          {anom.severity}
                        </span>
                        <span className="rounded-full border border-border bg-surface-subtle px-2 py-0.5 text-[10px] font-medium text-text tabular-nums">
                          {confidencePct}% confidence
                        </span>
                      </div>

                      <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11px] text-muted">
                        {anom.bus_id && <code className="font-mono text-text">{anom.bus_id}</code>}
                        {routeShort && <span>Route {routeShort}</span>}
                        {stopName && anom.stop_id && (
                          <button
                            type="button"
                            onClick={() => onSelectStop(anom.stop_id!)}
                            className="text-accent hover:underline truncate max-w-[190px]"
                          >
                            {stopName}
                          </button>
                        )}
                        <span>· {formatRelativeTime(anom.detected_at)}</span>
                      </div>
                    </div>
                  </div>

                  {!anom.resolved_at ? (
                    <button
                      type="button"
                      disabled={resolvingId === anom.anomaly_id}
                      onClick={() => handleResolve(anom.anomaly_id)}
                      className="inline-flex items-center gap-1 rounded-lg border border-border bg-surface px-2.5 py-1 text-[11px] font-medium text-text hover:bg-surface-subtle disabled:opacity-60 shrink-0"
                    >
                      <Check className="h-3 w-3 text-accent" />
                      {resolvingId === anom.anomaly_id ? "Resolving..." : "Resolve"}
                    </button>
                  ) : (
                    <span className="text-[11px] font-medium text-severity-low">Resolved</span>
                  )}
                </div>

                <p className="mt-2 text-xs text-muted leading-relaxed">
                  {summarizeDetails(anom)}
                </p>
              </div>
            );
          })
        )}
      </div>
    </section>
  );
}
