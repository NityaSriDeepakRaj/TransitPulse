"use client";

import React from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { TrendingUp } from "lucide-react";
import type { CpiChartPoint, ZoneOption } from "@/lib/mockEngine";

interface CpiForecastChartProps {
  zones: ZoneOption[];
  selectedZoneId: string;
  onSelectZone: (zoneId: string) => void;
  selectedStopName?: string | null;
  onClearSelectedStop?: () => void;
  data: CpiChartPoint[];
  modelName?: string | null;
  topDrivers?: string[];
  loading?: boolean;
}

export function CpiForecastChart({
  zones,
  selectedZoneId,
  onSelectZone,
  selectedStopName,
  onClearSelectedStop,
  data,
  modelName,
  topDrivers,
  loading,
}: CpiForecastChartProps) {
  const activeZone = zones.find((z) => z.id === selectedZoneId) || zones[0];

  return (
    <section
      aria-label="CPI trend and forecast"
      className="rounded-card border border-border bg-surface p-4 shadow-card flex flex-col h-full"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 mb-3">
        <div>
          <div className="flex items-center gap-2">
            <TrendingUp className="h-4 w-4 text-accent" />
            <h2 className="text-sm font-semibold text-text">
              CPI Trend &amp; Forecast (5 / 10 / 15 / 30 min)
            </h2>
          </div>
          <p className="mt-0.5 text-xs text-muted">
            {selectedStopName ? (
              <>
                Focused stop: <span className="font-medium text-text">{selectedStopName}</span>{" "}
                {onClearSelectedStop && (
                  <button
                    type="button"
                    onClick={onClearSelectedStop}
                    className="ml-1 text-accent hover:underline"
                  >
                    (back to zone)
                  </button>
                )}
              </>
            ) : (
              activeZone?.subtitle
            )}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <label htmlFor="zone-select" className="sr-only">
            Select zone
          </label>
          <select
            id="zone-select"
            value={selectedZoneId}
            onChange={(e) => onSelectZone(e.target.value)}
            className="rounded-lg border border-border bg-surface px-2.5 py-1.5 text-xs font-medium text-text focus:border-accent focus:outline-none"
          >
            {zones.map((z) => (
              <option key={z.id} value={z.id}>
                {z.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-4 text-[11px] text-muted mb-2">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 bg-[#1F2933] inline-block" />
          Observed CPI
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 bg-accent inline-block" />
          Forecast (with active dispatch)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 border-t-2 border-dashed border-[#C6713F] inline-block" />
          No-action baseline
        </span>
      </div>

      {loading ? (
        <div className="h-52 w-full animate-pulse rounded-lg bg-surface-subtle" />
      ) : (
        <div className="h-64 flex-1 min-h-[240px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
              <CartesianGrid stroke="#E3E6EB" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="label"
                tick={{ fontSize: 11, fill: "#6B7683" }}
                axisLine={{ stroke: "#E3E6EB" }}
                tickLine={false}
              />
              <YAxis
                domain={[0, 100]}
                ticks={[0, 30, 60, 80, 100]}
                tick={{ fontSize: 11, fill: "#6B7683" }}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#FFFFFF",
                  border: "1px solid #E3E6EB",
                  borderRadius: "10px",
                  fontSize: "12px",
                  boxShadow: "0 4px 12px rgba(31,41,51,0.06)",
                }}
              />
              <ReferenceLine y={80} stroke="#B0443C" strokeOpacity={0.35} strokeDasharray="4 4" />
              <ReferenceLine y={60} stroke="#C6713F" strokeOpacity={0.35} strokeDasharray="4 4" />
              <ReferenceLine y={30} stroke="#5B8C6E" strokeOpacity={0.35} strokeDasharray="4 4" />
              <ReferenceLine x="Now" stroke="#6B7683" strokeOpacity={0.35} />
              <Line
                type="monotone"
                dataKey="historicalCpi"
                name="Observed CPI"
                stroke="#1F2933"
                strokeWidth={2}
                dot={{ r: 2.5, fill: "#1F2933" }}
                connectNulls={false}
                isAnimationActive={false}
              />
              <Line
                type="monotone"
                dataKey="baselineCpi"
                name="Baseline (no dispatch)"
                stroke="#C6713F"
                strokeWidth={1.75}
                strokeDasharray="5 4"
                dot={{ r: 2.5, fill: "#C6713F" }}
                connectNulls={false}
                isAnimationActive={false}
              />
              <Line
                type="monotone"
                dataKey="forecastCpi"
                name="Projected (with dispatch)"
                stroke="#2F5D62"
                strokeWidth={2.25}
                dot={{ r: 3, fill: "#2F5D62" }}
                connectNulls={false}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
      {(modelName || (topDrivers && topDrivers.length > 0)) && (
        <div className="mt-2.5 pt-2 border-t border-border/70 flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
          {modelName && (
            <span className="rounded bg-surface-subtle border border-border px-1.5 py-0.5 font-medium text-text">
              Model: {modelName}
            </span>
          )}
          {topDrivers?.slice(0, 3).map((drv, i) => (
            <span key={i} className="rounded bg-surface-subtle px-1.5 py-0.5">
              {drv}
            </span>
          ))}
        </div>
      )}
    </section>
  );
}
