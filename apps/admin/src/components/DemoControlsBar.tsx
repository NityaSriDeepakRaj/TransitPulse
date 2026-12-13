"use client";

import React, { useState } from "react";
import { Flame, Gauge, Play, RotateCcw } from "lucide-react";
import type { DemoStatusResponse } from "@/types/contracts";

interface DemoControlsBarProps {
  status: DemoStatusResponse | null;
  busyAction: string | null;
  onStart: (scenarioName: string, speedFactor: number) => Promise<void>;
  onTriggerFair: () => Promise<void>;
  onSpeedChange: (speedFactor: number) => Promise<void>;
  onReset: () => Promise<void>;
}

const SCENARIOS = [
  { value: "basavanagudi_fair", label: "Basavanagudi Fair (4× surge)" },
  { value: "normal_weekday", label: "Normal Weekday" },
  { value: "route_failure_401k", label: "Route Failure (401-K)" },
  { value: "route_failure_500d", label: "Route Failure (500-D)" },
  { value: "test_itpl_surge", label: "ITPL Surge (Held-out)" },
];

const SPEEDS = [1, 10, 30, 60, 120];

export function DemoControlsBar({
  status,
  busyAction,
  onStart,
  onTriggerFair,
  onSpeedChange,
  onReset,
}: DemoControlsBarProps) {
  const [scenario, setScenario] = useState(status?.scenario_name || "basavanagudi_fair");
  const currentSpeed = status?.speed_factor || 60;

  return (
    <section
      aria-label="Simulation demo controls"
      className="rounded-card border border-border bg-surface px-4 py-3 shadow-card flex flex-wrap items-center justify-between gap-3"
    >
      <div className="flex flex-wrap items-center gap-2.5">
        <div className="flex items-center gap-2 pr-2 border-r border-border">
          <span
            className={`h-2 w-2 rounded-full ${
              status?.running ? "bg-severity-low" : "bg-muted/40"
            }`}
          />
          <div className="text-xs">
            <span className="font-semibold text-text">
              {status?.running ? "Simulator Running" : "Simulator Idle"}
            </span>
            {status?.sim_ts && (
              <span className="ml-2 font-mono text-[11px] text-muted">
                {status.sim_ts.slice(11, 19)} UTC
              </span>
            )}
          </div>
        </div>

        <label htmlFor="demo-scenario" className="sr-only">
          Scenario
        </label>
        <select
          id="demo-scenario"
          value={scenario}
          onChange={(e) => setScenario(e.target.value)}
          className="rounded-lg border border-border bg-surface px-2.5 py-1.5 text-xs font-medium text-text focus:border-accent focus:outline-none"
        >
          {SCENARIOS.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </select>

        <button
          type="button"
          disabled={busyAction !== null}
          onClick={() => onStart(scenario, currentSpeed)}
          className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-accent-hover disabled:opacity-60"
        >
          <Play className="h-3.5 w-3.5" />
          {busyAction === "start" ? "Starting..." : "Start Scenario"}
        </button>

        <button
          type="button"
          disabled={busyAction !== null}
          onClick={onTriggerFair}
          className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-60 ${
            status?.fair_triggered
              ? "border-severity-high/40 bg-severity-high/10 text-[#964D24]"
              : "border-border bg-surface text-text hover:bg-surface-subtle"
          }`}
        >
          <Flame className="h-3.5 w-3.5" />
          {busyAction === "fair"
            ? "Triggering..."
            : status?.fair_triggered
            ? "Fair Surge Active"
            : "Trigger Fair"}
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface-subtle px-2 py-1">
          <Gauge className="h-3.5 w-3.5 text-muted" />
          <span className="text-[11px] font-medium text-muted mr-1">Speed</span>
          {SPEEDS.map((spd) => {
            const active = Math.abs(currentSpeed - spd) < 0.5;
            return (
              <button
                key={spd}
                type="button"
                disabled={busyAction !== null}
                onClick={() => onSpeedChange(spd)}
                className={`rounded-md px-2 py-0.5 text-[11px] font-medium transition-colors ${
                  active
                    ? "bg-accent text-white"
                    : "text-muted hover:bg-surface hover:text-text"
                }`}
              >
                {spd}×
              </button>
            );
          })}
        </div>

        <button
          type="button"
          disabled={busyAction !== null}
          onClick={onReset}
          className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-muted transition-colors hover:bg-surface-subtle hover:text-text disabled:opacity-60"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          {busyAction === "reset" ? "Resetting..." : "Reset"}
        </button>
      </div>
    </section>
  );
}
