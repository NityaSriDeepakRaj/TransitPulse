"use client";

import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight, CheckCircle2, Radio, X } from "lucide-react";
import type { DispatchRecommendation } from "@/lib/types";

export interface ReassignmentNotice {
  recommendationId: string | null;
  fromRouteLabel: string | null;
  toRouteLabel: string;
  zoneName: string | null;
  summary: string | null;
  reason: string | null;
  status: "pending_ack" | "executed";
}

interface DispatchBannerProps {
  notice: ReassignmentNotice | null;
  ackLoading: boolean;
  ackError: string | null;
  onAcknowledge: (recommendationId: string) => Promise<void>;
  onDismiss: () => void;
}

export function buildNoticeFromDispatch(
  rec: DispatchRecommendation,
  resolveRouteName: (routeId: string | null | undefined) => string
): ReassignmentNotice {
  return {
    recommendationId: rec.recommendation_id,
    fromRouteLabel: rec.from_route_id ? resolveRouteName(rec.from_route_id) : null,
    toRouteLabel: resolveRouteName(rec.route_id),
    zoneName: rec.zone_name,
    summary: rec.summary,
    reason: rec.reason,
    status: rec.status === "executed" ? "executed" : "pending_ack",
  };
}

export function DispatchBanner({
  notice,
  ackLoading,
  ackError,
  onAcknowledge,
  onDismiss,
}: DispatchBannerProps) {
  return (
    <AnimatePresence initial={false}>
      {notice && (
        <motion.section
          key={notice.recommendationId || notice.toRouteLabel}
          initial={{ opacity: 0, y: -8 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -8 }}
          transition={{ duration: 0.2, ease: "easeOut" }}
          aria-live="polite"
          className={`rounded-card border p-4 shadow-card ${
            notice.status === "executed"
              ? "border-severity-low/40 bg-severity-low/10"
              : "border-severity-moderate/50 bg-surface"
          }`}
        >
          {notice.status === "executed" ? (
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <CheckCircle2 className="h-5 w-5 shrink-0 text-severity-low" aria-hidden="true" />
                <div>
                  <p className="text-sm font-semibold text-text">
                    Dispatch acknowledged · Route {notice.toRouteLabel}
                  </p>
                  <p className="text-xs text-muted">
                    Assignment active on your trip console.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={onDismiss}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-muted hover:bg-surface-subtle hover:text-text"
                aria-label="Dismiss acknowledgement notice"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-severity-moderate/15 text-severity-moderate">
                    <Radio className="h-4 w-4" aria-hidden="true" />
                  </div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-severity-moderate">
                    Admin Dispatch Order
                  </p>
                </div>
                {notice.zoneName && (
                  <span className="rounded-full border border-border bg-surface-subtle px-2.5 py-0.5 text-xs font-medium text-text">
                    {notice.zoneName}
                  </span>
                )}
              </div>

              <h2 className="flex flex-wrap items-center gap-1.5 text-lg font-bold tracking-tight text-text">
                {notice.fromRouteLabel ? (
                  <>
                    <span className="whitespace-nowrap">Route {notice.fromRouteLabel}</span>
                    <ArrowRight className="h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
                    <span className="whitespace-nowrap text-accent">Route {notice.toRouteLabel}</span>
                  </>
                ) : (
                  <span className="text-accent">Assigned to Route {notice.toRouteLabel}</span>
                )}
              </h2>

              {(notice.summary || notice.reason) && (
                <p className="text-sm leading-snug text-muted">
                  {notice.reason || notice.summary}
                </p>
              )}

              {ackError && (
                <p className="rounded-lg border border-severity-critical/30 bg-severity-critical/10 px-3 py-2 text-xs text-severity-critical">
                  {ackError}
                </p>
              )}

              {notice.recommendationId ? (
                <button
                  type="button"
                  disabled={ackLoading}
                  onClick={() => onAcknowledge(notice.recommendationId!)}
                  className="flex min-h-[48px] w-full items-center justify-center gap-2 rounded-xl bg-accent px-4 py-3 text-base font-semibold text-white transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-60"
                >
                  <CheckCircle2 className="h-5 w-5" aria-hidden="true" />
                  <span>{ackLoading ? "Confirming move..." : "Acknowledge Move"}</span>
                </button>
              ) : (
                <button
                  type="button"
                  onClick={onDismiss}
                  className="flex min-h-[48px] w-full items-center justify-center gap-2 rounded-xl bg-accent px-4 py-3 text-base font-semibold text-white transition-colors hover:bg-accent-hover"
                >
                  <CheckCircle2 className="h-5 w-5" aria-hidden="true" />
                  <span>Confirm Route Update</span>
                </button>
              )}
            </div>
          )}
        </motion.section>
      )}
    </AnimatePresence>
  );
}

