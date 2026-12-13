"use client";

import { AlertTriangle, CheckCircle2, TrendingUp, Users } from "lucide-react";
import { getCrowdBand, getCrowdLabel, type CrowdBand } from "@/lib/types";

interface CrowdBadgeProps {
  cpi: number;
  compact?: boolean;
}

const BAND_STYLES: Record<
  CrowdBand,
  { bg: string; text: string; border: string; Icon: typeof CheckCircle2 }
> = {
  low: {
    bg: "bg-severity-low/10",
    text: "text-severity-low",
    border: "border-severity-low/30",
    Icon: CheckCircle2,
  },
  moderate: {
    bg: "bg-severity-moderate/15",
    text: "text-severity-moderate",
    border: "border-severity-moderate/35",
    Icon: TrendingUp,
  },
  high: {
    bg: "bg-severity-high/15",
    text: "text-severity-high",
    border: "border-severity-high/35",
    Icon: Users,
  },
  critical: {
    bg: "bg-severity-critical/15",
    text: "text-severity-critical",
    border: "border-severity-critical/35",
    Icon: AlertTriangle,
  },
};

export function CrowdBadge({ cpi, compact = false }: CrowdBadgeProps) {
  const band = getCrowdBand(cpi);
  const label = getCrowdLabel(band);
  const { bg, text, border, Icon } = BAND_STYLES[band];

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold tabular-nums ${bg} ${text} ${border}`}
      aria-label={`Crowd level ${label}, CPI ${Math.round(cpi)}`}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{label}</span>
      {!compact && <span className="opacity-80">· {Math.round(cpi)}</span>}
    </span>
  );
}

