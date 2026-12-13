"use client";

import React, { useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import {
  ArrowRight,
  Bus,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Eye,
  Info,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatDurationSec, formatRelativeTime } from "@/lib/theme";
import type { DispatchRecommendation, PreviewImpactResponse, Route } from "@/types/contracts";

interface RecommendationsPanelProps {
  recommendations: DispatchRecommendation[];
  routes: Route[];
  loading: boolean;
  previews: Record<string, PreviewImpactResponse>;
  previewLoadingId: string | null;
  previewErrors: Record<string, string>;
  onPreview: (rec: DispatchRecommendation) => Promise<void>;
  onAccept: (rec: DispatchRecommendation) => Promise<void>;
  onDecline: (rec: DispatchRecommendation, reason: string) => Promise<void>;
  onHighlightRoute: (routeId: string) => void;
}

const DECLINE_REASONS = [
  "Hold donor headway",
  "Driver shift break",
  "Roadwork on corridor",
  "Monitor 5 more min",
];

function StatusPill({ status }: { status: DispatchRecommendation["status"] }) {
  if (status === "approved") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-accent/30 bg-accent-soft px-2.5 py-0.5 text-[11px] font-medium text-accent">
        <CheckCircle2 className="h-3 w-3" />
        Approved · Dispatched to Driver
      </span>
    );
  }
  if (status === "executed") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-severity-low/35 bg-severity-low/12 px-2.5 py-0.5 text-[11px] font-medium text-[#3F684F]">
        <Check className="h-3 w-3" />
        Executed by Driver
      </span>
    );
  }
  if (status === "rejected") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-border bg-surface-subtle px-2.5 py-0.5 text-[11px] font-medium text-muted">
        <XCircle className="h-3 w-3" />
        Declined
      </span>
    );
  }
  if (status === "expired") {
    return (
      <span className="inline-flex items-center rounded-full border border-border bg-surface-subtle px-2.5 py-0.5 text-[11px] font-medium text-muted">
        Expired
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-full border border-severity-moderate/40 bg-severity-moderate/12 px-2.5 py-0.5 text-[11px] font-medium text-[#8B6B1E]">
      Awaiting Admin Approval
    </span>
  );
}

export function RecommendationsPanel({
  recommendations,
  routes,
  loading,
  previews,
  previewLoadingId,
  previewErrors,
  onPreview,
  onAccept,
  onDecline,
  onHighlightRoute,
}: RecommendationsPanelProps) {
  const prefersReduced = useReducedMotion();
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [openPreviewIds, setOpenPreviewIds] = useState<Record<string, boolean>>({});
  const [previewMetric, setPreviewMetric] = useState<"cpi" | "wait">("cpi");
  const [decliningId, setDecliningId] = useState<string | null>(null);
  const [declineReason, setDeclineReason] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  async function handlePreviewClick(rec: DispatchRecommendation) {
    const rid = rec.recommendation_id;
    const currentlyOpen = Boolean(openPreviewIds[rid]);
    if (currentlyOpen && previews[rid]) {
      setOpenPreviewIds((prev) => ({ ...prev, [rid]: false }));
      return;
    }
    setOpenPreviewIds((prev) => ({ ...prev, [rid]: true }));
    await onPreview(rec);
  }

  const routeShortName = (routeId: string | null | undefined) => {
    if (!routeId) return "—";
    return routes.find((r) => r.route_id === routeId)?.route_short_name || routeId;
  };

  async function handleAccept(rec: DispatchRecommendation) {
    setBusyId(rec.recommendation_id);
    try {
      await onAccept(rec);
    } finally {
      setBusyId(null);
    }
  }

  async function handleDeclineSubmit(rec: DispatchRecommendation) {
    setBusyId(rec.recommendation_id);
    try {
      await onDecline(rec, declineReason.trim() || "Declined by operator");
      setDecliningId(null);
      setDeclineReason("");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section
      aria-label="AI dispatch recommendations"
      className="rounded-card border border-border bg-surface shadow-card flex flex-col h-full"
    >
      <div className="border-b border-border px-4 py-3 flex items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-text">
            Fleet Rebalancing Recommendations
          </h2>
          <p className="text-xs text-muted mt-0.5">
            Human-in-the-loop approvals. Nothing moves until you accept.
          </p>
        </div>
        <span className="rounded-full border border-border bg-surface-subtle px-2.5 py-0.5 text-[11px] font-medium text-muted">
          {recommendations.filter((r) => r.status === "pending").length} pending
        </span>
      </div>

      <div className="p-4 space-y-3 xl:max-h-[495px] xl:overflow-y-auto">
        {loading ? (
          Array.from({ length: 2 }).map((_, i) => (
            <div
              key={i}
              className="h-36 animate-pulse rounded-xl border border-border bg-surface-subtle/60 p-4"
            />
          ))
        ) : recommendations.length === 0 ? (
          <div className="rounded-xl border border-dashed border-border bg-surface-subtle/40 px-4 py-8 text-center">
            <p className="text-sm font-medium text-text">No active rebalancing recommendations</p>
            <p className="mt-1 text-xs text-muted">
              Network demand is balanced across pilot corridors. Trigger a fair surge or wait for new telemetry.
            </p>
          </div>
        ) : (
          <AnimatePresence initial={false}>
            {recommendations.map((rec) => {
              const isExpanded = expandedId === rec.recommendation_id;
              const isDeclining = decliningId === rec.recommendation_id;
              const isBusy = busyId === rec.recommendation_id;
              const constraints = rec.constraints_checked || {};
              const headline =
                rec.summary ||
                `Move ${rec.bus_count} bus${rec.bus_count === 1 ? "" : "es"} from route ${routeShortName(
                  rec.from_route_id
                )} to ${rec.zone_name || routeShortName(rec.route_id)}`;

              return (
                <motion.article
                  key={rec.recommendation_id}
                  layout={!prefersReduced}
                  initial={prefersReduced ? false : { opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.18, ease: "easeOut" }}
                  className={`rounded-xl border p-4 transition-colors ${
                    rec.status === "approved" || rec.status === "executed"
                      ? "border-accent/35 bg-accent-soft/30"
                      : rec.status === "rejected"
                      ? "border-border bg-surface-subtle/50 opacity-75"
                      : "border-border bg-surface"
                  }`}
                >
                  {/* Top row: status + score + time */}
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <StatusPill status={rec.status} />
                    <div className="flex items-center gap-2 text-[11px] text-muted">
                      <span className="font-medium text-text">
                        Score {rec.score.toFixed(1)}
                      </span>
                      <span>·</span>
                      <span>{formatRelativeTime(rec.created_at)}</span>
                    </div>
                  </div>

                  {/* Grouped Action Headline */}
                  <div className="mt-2.5 flex flex-wrap items-start justify-between gap-2">
                    <h3 className="text-sm font-semibold text-text leading-snug">
                      {headline}
                    </h3>
                    <button
                      type="button"
                      onClick={() => onHighlightRoute(rec.route_id)}
                      className="inline-flex items-center gap-1 rounded-md border border-border bg-surface px-2 py-0.5 text-[11px] font-medium text-accent hover:bg-accent-soft shrink-0"
                    >
                      <span>Route {routeShortName(rec.route_id)}</span>
                      <ArrowRight className="h-3 w-3" />
                    </button>
                  </div>

                  {/* Reason */}
                  {rec.reason && (
                    <p className="mt-1.5 text-xs text-muted leading-relaxed">
                      {rec.reason}
                    </p>
                  )}

                  {/* Expected Effect */}
                  <div className="mt-3 grid grid-cols-2 sm:grid-cols-4 gap-2 rounded-lg border border-border/80 bg-surface-subtle/60 p-2.5">
                    <div>
                      <div className="text-[10px] text-muted">Expected CPI</div>
                      <div className="text-xs font-semibold text-[#3F684F] tabular-nums">
                        {rec.expected_impact.expected_cpi_delta.toFixed(1)} pts
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-muted">Crowd Reduction</div>
                      <div className="text-xs font-semibold text-text tabular-nums">
                        {rec.expected_impact.expected_crowd_reduction_pct.toFixed(0)}%
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-muted">Wait Saved</div>
                      <div className="text-xs font-semibold text-text tabular-nums">
                        {formatDurationSec(rec.expected_impact.expected_wait_reduction_sec)}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-muted">Pax Relieved</div>
                      <div className="text-xs font-semibold text-text tabular-nums">
                        {rec.expected_impact.passengers_relieved}
                      </div>
                    </div>
                  </div>

                  {/* Constraints Checked */}
                  <div className="mt-3 flex flex-wrap items-center gap-1.5">
                    <span className="inline-flex items-center gap-1 text-[11px] font-medium text-muted mr-1">
                      <ShieldCheck className="h-3.5 w-3.5 text-accent" />
                      Constraints:
                    </span>
                    {constraints.min_service !== false && (
                      <span className="rounded-md border border-border bg-surface px-2 py-0.5 text-[11px] text-text">
                        ✓ Min service (
                        {typeof constraints.min_buses_remaining_on_donor === "number"
                          ? `${constraints.min_buses_remaining_on_donor} left on ${routeShortName(rec.from_route_id)}`
                          : "≥1 bus"}
                        )
                      </span>
                    )}
                    {constraints.max_headway !== false && (
                      <span className="rounded-md border border-border bg-surface px-2 py-0.5 text-[11px] text-text">
                        ✓ Max headway ≤30m
                      </span>
                    )}
                    {constraints.deadhead !== false && (
                      <span className="rounded-md border border-border bg-surface px-2 py-0.5 text-[11px] text-text">
                        ✓ Deadhead{" "}
                        {typeof constraints.avg_deadhead_sec === "number"
                          ? formatDurationSec(constraints.avg_deadhead_sec)
                          : "OK"}
                      </span>
                    )}
                    {constraints.cooldown !== false && (
                      <span className="rounded-md border border-border bg-surface px-2 py-0.5 text-[11px] text-text">
                        ✓ Cooldown clear
                      </span>
                    )}
                  </div>

                  {/* Bus IDs + Why this toggle */}
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                    <div className="flex flex-wrap items-center gap-1.5 text-muted">
                      <Bus className="h-3.5 w-3.5" />
                      <span>Buses:</span>
                      {(rec.bus_ids?.length ? rec.bus_ids : [rec.bus_id]).map((bid) => (
                        <code
                          key={bid}
                          className="rounded bg-surface-subtle px-1.5 py-0.5 font-mono text-[10px] text-text"
                        >
                          {bid}
                        </code>
                      ))}
                    </div>

                    <button
                      type="button"
                      onClick={() => setExpandedId(isExpanded ? null : rec.recommendation_id)}
                      className="inline-flex items-center gap-1 font-medium text-accent hover:underline"
                    >
                      <Info className="h-3.5 w-3.5" />
                      <span>Why this?</span>
                      {isExpanded ? (
                        <ChevronUp className="h-3.5 w-3.5" />
                      ) : (
                        <ChevronDown className="h-3.5 w-3.5" />
                      )}
                    </button>
                  </div>

                  {/* Explainable Score Breakdown */}
                  {isExpanded && (
                    <div className="mt-3 rounded-lg border border-border bg-surface-subtle/50 p-3 space-y-2">
                      <div className="flex items-center justify-between text-[11px]">
                        <span className="font-semibold text-text">Additive Score Breakdown</span>
                        <span className="text-muted">
                          Hook: <code>{rec.forecast_hook_used || "current_cpi_trend"}</code>
                        </span>
                      </div>
                      {[
                        { label: "Target CPI pressure (45%)", val: rec.score_breakdown.target_cpi_norm },
                        { label: "Wait & headway gap (30%)", val: rec.score_breakdown.headway_gap_norm },
                        { label: "Deadhead proximity (15%)", val: rec.score_breakdown.eta_proximity_norm },
                        { label: "Donor route slack (10%)", val: rec.score_breakdown.donor_slack_norm },
                      ].map((row) => (
                        <div key={row.label} className="space-y-1">
                          <div className="flex justify-between text-[11px]">
                            <span className="text-muted">{row.label}</span>
                            <span className="font-medium text-text tabular-nums">
                              {(row.val * 100).toFixed(0)}%
                            </span>
                          </div>
                          <div className="h-1.5 w-full rounded-full bg-border overflow-hidden">
                            <div
                              className="h-full rounded-full bg-accent"
                              style={{ width: `${Math.min(100, Math.max(4, row.val * 100))}%` }}
                            />
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {/* Digital Twin "Preview impact" Panel */}
                  {(previewLoadingId === rec.recommendation_id ||
                    (openPreviewIds[rec.recommendation_id] &&
                      (previews[rec.recommendation_id] || previewErrors[rec.recommendation_id]))) && (
                    <div className="mt-3 rounded-lg border border-border bg-surface-subtle/50 p-3 space-y-2.5">
                      {previewLoadingId === rec.recommendation_id ? (
                        <div className="space-y-2 animate-pulse" aria-label="Loading impact preview">
                          <div className="h-3 w-48 rounded bg-border/80" />
                          <div className="grid grid-cols-3 gap-2">
                            <div className="h-10 rounded bg-border/70" />
                            <div className="h-10 rounded bg-border/70" />
                            <div className="h-10 rounded bg-border/70" />
                          </div>
                          <div className="h-28 rounded bg-border/70" />
                        </div>
                      ) : previewErrors[rec.recommendation_id] ? (
                        <div className="text-xs text-severity-critical flex items-center justify-between gap-2">
                          <span>{previewErrors[rec.recommendation_id]}</span>
                          <button
                            type="button"
                            onClick={() => onPreview(rec)}
                            className="rounded border border-border bg-surface px-2 py-0.5 text-[11px] font-medium text-text hover:bg-surface-subtle shrink-0"
                          >
                            Retry
                          </button>
                        </div>
                      ) : previews[rec.recommendation_id] ? (
                        (() => {
                          const pv = previews[rec.recommendation_id];
                          const s = pv.summary;
                          const fmtSigned = (v: number, suffix = "") =>
                            `${v > 0 ? "+" : ""}${v}${suffix}`;
                          return (
                            <>
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-2 py-0.5 text-[10px] font-medium text-text">
                                  {pv.estimate_label}
                                </span>
                                <div className="inline-flex items-center rounded-md border border-border bg-surface p-0.5 text-[10px]">
                                  <button
                                    type="button"
                                    onClick={() => setPreviewMetric("cpi")}
                                    className={`rounded px-1.5 py-0.5 font-medium ${
                                      previewMetric === "cpi"
                                        ? "bg-accent text-white"
                                        : "text-muted hover:text-text"
                                    }`}
                                  >
                                    CPI
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => setPreviewMetric("wait")}
                                    className={`rounded px-1.5 py-0.5 font-medium ${
                                      previewMetric === "wait"
                                        ? "bg-accent text-white"
                                        : "text-muted hover:text-text"
                                    }`}
                                  >
                                    Avg Wait
                                  </button>
                                </div>
                              </div>

                              <div className="grid grid-cols-3 gap-2">
                                <div className="rounded-md border border-border bg-surface px-2 py-1.5 text-center">
                                  <div className="text-[10px] text-muted">avg wait</div>
                                  <div
                                    className={`text-xs font-semibold tabular-nums ${
                                      s.avg_wait_delta_pct <= 0 ? "text-[#3F684F]" : "text-severity-high"
                                    }`}
                                  >
                                    {fmtSigned(s.avg_wait_delta_pct, "%")}
                                  </div>
                                </div>
                                <div className="rounded-md border border-border bg-surface px-2 py-1.5 text-center">
                                  <div className="text-[10px] text-muted">waiting now</div>
                                  <div
                                    className={`text-xs font-semibold tabular-nums ${
                                      s.waiting_now_delta <= 0 ? "text-[#3F684F]" : "text-severity-high"
                                    }`}
                                  >
                                    {fmtSigned(s.waiting_now_delta)}
                                  </div>
                                </div>
                                <div className="rounded-md border border-border bg-surface px-2 py-1.5 text-center">
                                  <div className="text-[10px] text-muted">unserved</div>
                                  <div
                                    className={`text-xs font-semibold tabular-nums ${
                                      s.unserved_delta <= 0 ? "text-[#3F684F]" : "text-severity-high"
                                    }`}
                                  >
                                    {fmtSigned(s.unserved_delta)}
                                  </div>
                                </div>
                              </div>

                              <div className="flex items-center justify-between text-[10px] text-muted">
                                <div className="flex items-center gap-3">
                                  <span className="inline-flex items-center gap-1">
                                    <span className="h-0.5 w-3 border-t-2 border-dashed border-[#C6713F] inline-block" />
                                    No action
                                  </span>
                                  <span className="inline-flex items-center gap-1">
                                    <span className="h-0.5 w-3 bg-accent inline-block" />
                                    With move
                                  </span>
                                </div>
                                <span>
                                  Fleet conserved ({pv.conservation.with_move_buses}/{pv.conservation.no_action_buses})
                                </span>
                              </div>

                              <div className="h-28 w-full">
                                <ResponsiveContainer width="100%" height="100%">
                                  <LineChart
                                    data={pv.series}
                                    margin={{ top: 4, right: 6, left: -24, bottom: 0 }}
                                  >
                                    <CartesianGrid stroke="#E3E6EB" strokeDasharray="3 3" vertical={false} />
                                    <XAxis
                                      dataKey="offset_min"
                                      tickFormatter={(v) => `+${v}m`}
                                      tick={{ fontSize: 10, fill: "#6B7683" }}
                                      axisLine={{ stroke: "#E3E6EB" }}
                                      tickLine={false}
                                    />
                                    <YAxis
                                      tick={{ fontSize: 10, fill: "#6B7683" }}
                                      axisLine={false}
                                      tickLine={false}
                                    />
                                    <Tooltip
                                      labelFormatter={(v) => `+${v} min`}
                                      contentStyle={{
                                        backgroundColor: "#FFFFFF",
                                        border: "1px solid #E3E6EB",
                                        borderRadius: "8px",
                                        fontSize: "11px",
                                      }}
                                    />
                                    <Line
                                      type="monotone"
                                      dataKey={previewMetric === "cpi" ? "no_action_cpi" : "no_action_wait_sec"}
                                      name={previewMetric === "cpi" ? "No action CPI" : "No action wait (s)"}
                                      stroke="#C6713F"
                                      strokeWidth={1.75}
                                      strokeDasharray="4 3"
                                      dot={false}
                                      isAnimationActive={false}
                                    />
                                    <Line
                                      type="monotone"
                                      dataKey={previewMetric === "cpi" ? "with_move_cpi" : "with_move_wait_sec"}
                                      name={previewMetric === "cpi" ? "With move CPI" : "With move wait (s)"}
                                      stroke="#2F5D62"
                                      strokeWidth={2}
                                      dot={false}
                                      isAnimationActive={false}
                                    />
                                  </LineChart>
                                </ResponsiveContainer>
                              </div>

                              {pv.warning && (
                                <p className="text-[10px] text-muted">{pv.warning}</p>
                              )}
                            </>
                          );
                        })()
                      ) : null}
                    </div>
                  )}

                  {/* Actions for Pending Recommendations */}
                  {rec.status === "pending" && (
                    <div className="mt-3 pt-3 border-t border-border/80">
                      {!isDeclining ? (
                        <div className="flex flex-wrap items-center gap-2">
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleAccept(rec)}
                            className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3.5 py-1.5 text-xs font-medium text-white transition-colors hover:bg-accent-hover disabled:opacity-60"
                          >
                            <Check className="h-3.5 w-3.5" />
                            {isBusy ? "Dispatching..." : "Accept & Dispatch"}
                          </button>

                          <button
                            type="button"
                            disabled={isBusy || previewLoadingId === rec.recommendation_id}
                            onClick={() => handlePreviewClick(rec)}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-accent/40 bg-accent-soft/60 px-3 py-1.5 text-xs font-medium text-accent transition-colors hover:bg-accent-soft disabled:opacity-60"
                          >
                            <Eye className="h-3.5 w-3.5" />
                            {previewLoadingId === rec.recommendation_id
                              ? "Simulating..."
                              : openPreviewIds[rec.recommendation_id] && previews[rec.recommendation_id]
                              ? "Hide preview"
                              : "Preview impact"}
                          </button>

                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => {
                              setDecliningId(rec.recommendation_id);
                              setDeclineReason("");
                            }}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text transition-colors hover:bg-surface-subtle disabled:opacity-60"
                          >
                            <X className="h-3.5 w-3.5" />
                            Decline
                          </button>
                        </div>
                      ) : (
                        <div className="space-y-2">
                          <div className="flex flex-wrap gap-1.5">
                            {DECLINE_REASONS.map((preset) => (
                              <button
                                key={preset}
                                type="button"
                                onClick={() => setDeclineReason(preset)}
                                className={`rounded-full border px-2.5 py-0.5 text-[11px] transition-colors ${
                                  declineReason === preset
                                    ? "border-accent bg-accent-soft text-accent font-medium"
                                    : "border-border bg-surface text-muted hover:text-text"
                                }`}
                              >
                                {preset}
                              </button>
                            ))}
                          </div>
                          <div className="flex flex-wrap items-center gap-2">
                            <input
                              type="text"
                              value={declineReason}
                              onChange={(e) => setDeclineReason(e.target.value)}
                              placeholder="Reason for declining (optional)..."
                              className="flex-1 min-w-[180px] rounded-lg border border-border bg-surface px-2.5 py-1.5 text-xs text-text focus:border-accent focus:outline-none"
                            />
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => handleDeclineSubmit(rec)}
                              className="rounded-lg bg-text px-3 py-1.5 text-xs font-medium text-white hover:opacity-90 disabled:opacity-60"
                            >
                              {isBusy ? "Saving..." : "Confirm Decline"}
                            </button>
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => setDecliningId(null)}
                              className="rounded-lg border border-border bg-surface px-2.5 py-1.5 text-xs text-muted hover:text-text"
                            >
                              Cancel
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </motion.article>
              );
            })}
          </AnimatePresence>
        )}
      </div>
    </section>
  );
}
