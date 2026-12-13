"use client";

import React from "react";
import { motion, useReducedMotion } from "framer-motion";
import {
  Activity,
  AlertTriangle,
  ArrowRightLeft,
  Clock,
  UserX,
} from "lucide-react";
import { formatDurationSec, getCpiSeverity, SEVERITY_BADGE_CLASSES, SEVERITY_LABELS } from "@/lib/theme";
import type { AdminOverviewMetrics } from "@/types/contracts";

interface KpiStripProps {
  overview: AdminOverviewMetrics | null;
  busesMoved: number;
  loading: boolean;
}

export function KpiStrip({ overview, busesMoved, loading }: KpiStripProps) {
  const prefersReduced = useReducedMotion();

  if (loading || !overview) {
    return (
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {Array.from({ length: 5 }).map((_, i) => (
          <div
            key={i}
            className="h-24 animate-pulse rounded-card border border-border bg-surface p-4"
          >
            <div className="h-3 w-24 rounded bg-surface-subtle" />
            <div className="mt-3 h-6 w-16 rounded bg-surface-subtle" />
            <div className="mt-2 h-2.5 w-28 rounded bg-surface-subtle" />
          </div>
        ))}
      </div>
    );
  }

  const healthScore = Math.max(0, Math.round(100 - overview.avg_cpi));
  const cpiSev = getCpiSeverity(overview.avg_cpi);
  const unservedPct =
    overview.total_waiting > 0
      ? ((overview.total_unserved / overview.total_waiting) * 100).toFixed(1)
      : "0.0";

  const cards = [
    {
      id: "health",
      label: "Network Health",
      value: `${healthScore}/100`,
      sub: `Avg CPI ${overview.avg_cpi.toFixed(1)} · ${SEVERITY_LABELS[cpiSev]}`,
      badge: SEVERITY_LABELS[cpiSev],
      badgeClass: SEVERITY_BADGE_CLASSES[cpiSev],
      icon: Activity,
    },
    {
      id: "wait",
      label: "Avg Wait",
      value: formatDurationSec(overview.avg_wait),
      sub: `p95 ${formatDurationSec(overview.wait_p95)} · Gini ${overview.wait_gini.toFixed(2)}`,
      icon: Clock,
    },
    {
      id: "unserved",
      label: "Unserved %",
      value: `${unservedPct}%`,
      sub: `${overview.total_unserved} bypassed of ${overview.total_waiting} waiting`,
      badge: Number(unservedPct) >= 15 ? "Elevated" : undefined,
      badgeClass:
        Number(unservedPct) >= 15 ? SEVERITY_BADGE_CLASSES.high : undefined,
      icon: UserX,
    },
    {
      id: "anomalies",
      label: "Active Anomalies",
      value: String(overview.active_anomalies),
      sub: "Ticket vs sensor reconciliation",
      badge: overview.active_anomalies > 0 ? "Review" : "Clear",
      badgeClass:
        overview.active_anomalies > 0
          ? SEVERITY_BADGE_CLASSES.moderate
          : SEVERITY_BADGE_CLASSES.low,
      icon: AlertTriangle,
    },
    {
      id: "moved",
      label: "Buses Moved",
      value: String(busesMoved),
      sub: `${overview.active_buses}/${overview.total_buses} active · ${overview.fleet_utilization_cap_pct.toFixed(0)}% load`,
      icon: ArrowRightLeft,
    },
  ];

  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
      {cards.map((card, idx) => {
        const Icon = card.icon;
        return (
          <motion.div
            key={card.id}
            initial={prefersReduced ? false : { opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.18, delay: idx * 0.03, ease: "easeOut" }}
            className="rounded-card border border-border bg-surface p-4 shadow-card flex flex-col justify-between"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-muted">{card.label}</span>
              <Icon className="h-4 w-4 text-muted shrink-0" />
            </div>

            <div className="mt-2 flex items-baseline justify-between gap-2">
              <span className="text-2xl font-semibold tracking-tight text-text tabular-nums">
                {card.value}
              </span>
              {card.badge && (
                <span
                  className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${card.badgeClass}`}
                >
                  {card.badge}
                </span>
              )}
            </div>

            <p className="mt-1.5 text-[11px] text-muted truncate" title={card.sub}>
              {card.sub}
            </p>
          </motion.div>
        );
      })}
    </div>
  );
}
