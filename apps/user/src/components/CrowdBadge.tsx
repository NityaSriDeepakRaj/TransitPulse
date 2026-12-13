"use client";

import { AlertTriangle, CheckCircle2, TrendingUp, Users } from "lucide-react";
import { cpiToBand, getCrowdStyle } from "@/lib/severity";
import type { CrowdBand } from "@/lib/contracts";

interface CrowdBadgeProps {
  cpi?: number | null;
  band?: CrowdBand;
  size?: "sm" | "md" | "lg";
  showDescription?: boolean;
}

export function CrowdBadge({
  cpi,
  band,
  size = "md",
  showDescription = false,
}: CrowdBadgeProps) {
  const resolvedBand = band ?? cpiToBand(cpi);
  const style = getCrowdStyle(resolvedBand);

  const Icon =
    resolvedBand === "low"
      ? CheckCircle2
      : resolvedBand === "moderate"
        ? TrendingUp
        : resolvedBand === "high"
          ? Users
          : AlertTriangle;

  const sizeClasses =
    size === "sm"
      ? "px-2.5 py-1 text-xs gap-1.5"
      : size === "lg"
        ? "px-3.5 py-2 text-sm gap-2 font-semibold"
        : "px-3 py-1.5 text-xs gap-1.5 font-medium";

  const iconSize = size === "lg" ? 16 : 14;

  return (
    <span
      className={`inline-flex items-center rounded-full border leading-none ${sizeClasses}`}
      style={{
        backgroundColor: style.bgTint,
        borderColor: style.borderTint,
        color: style.textColor,
      }}
      aria-label={`Crowd level: ${style.word}`}
    >
      <span
        className="h-2 w-2 rounded-full shrink-0"
        style={{ backgroundColor: style.dotColor }}
        aria-hidden="true"
      />
      <Icon size={iconSize} strokeWidth={2} aria-hidden="true" />
      <span>{style.word}</span>
      {showDescription ? (
        <span className="font-normal opacity-85">· {style.description}</span>
      ) : null}
    </span>
  );
}
