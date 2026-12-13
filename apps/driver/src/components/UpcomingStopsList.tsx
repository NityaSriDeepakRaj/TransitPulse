"use client";

import { Clock, MapPin } from "lucide-react";
import { CrowdBadge } from "./CrowdBadge";
import { formatEtaSec, type DriverStopQueueSummary } from "@/lib/types";

interface UpcomingStopsListProps {
  stops: DriverStopQueueSummary[];
  nextStopId: string | null;
  etaNextStopSec: number | null;
}

export function UpcomingStopsList({
  stops,
  nextStopId,
  etaNextStopSec,
}: UpcomingStopsListProps) {
  if (stops.length === 0) {
    return (
      <section className="rounded-card border border-border bg-surface p-6 text-center shadow-card">
        <MapPin className="mx-auto h-6 w-6 text-muted" aria-hidden="true" />
        <p className="mt-2 text-sm font-medium text-text">No upcoming stops queued</p>
        <p className="mt-1 text-xs text-muted">
          Stops for your assigned route will appear here as soon as telemetry starts.
        </p>
      </section>
    );
  }

  const nextIdx = nextStopId ? stops.findIndex((s) => s.stop_id === nextStopId) : 0;
  const spotlightIndex = nextIdx >= 0 ? nextIdx : 0;
  const nextStop = stops[spotlightIndex];
  const remainingStops = stops.filter((_, i) => i !== spotlightIndex);

  const pb = nextStop.priority_breakdown;
  const priorityTags = [
    pb.disabled > 0 ? `${pb.disabled} Wheelchair/Disabled` : null,
    pb.senior > 0 ? `${pb.senior} Senior` : null,
    pb.student > 0 ? `${pb.student} Student` : null,
  ].filter(Boolean) as string[];

  return (
    <section aria-label="Upcoming stops" className="space-y-3">
      {/* Spotlight Next Stop */}
      <div className="rounded-card border-2 border-accent/40 bg-surface p-4 shadow-card">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="rounded-md bg-accent px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-white">
                Next Stop
              </span>
              <span className="text-xs font-medium text-muted tabular-nums">
                Seq #{nextStop.stop_sequence}
              </span>
              {etaNextStopSec !== null && etaNextStopSec !== undefined && (
                <span className="inline-flex items-center gap-1 text-xs font-medium text-info tabular-nums">
                  <Clock className="h-3 w-3" aria-hidden="true" />
                  {formatEtaSec(etaNextStopSec)}
                </span>
              )}
            </div>
            <h2 className="mt-1.5 text-xl font-bold leading-tight text-text">
              {nextStop.stop_name}
            </h2>
          </div>

          <div className="shrink-0 text-right">
            <p className="text-2xl font-bold text-text tabular-nums">{nextStop.waiting}</p>
            <p className="text-xs text-muted">waiting</p>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
          <CrowdBadge cpi={nextStop.cpi} />
          {priorityTags.length > 0 ? (
            <div className="flex flex-wrap gap-1.5">
              {priorityTags.map((tag) => (
                <span
                  key={tag}
                  className="rounded-md border border-border bg-surface-subtle px-2 py-0.5 text-xs font-medium text-text"
                >
                  {tag}
                </span>
              ))}
            </div>
          ) : (
            <span className="text-xs text-muted">General queue</span>
          )}
        </div>
      </div>

      {/* Following Stops */}
      {remainingStops.length > 0 && (
        <div className="rounded-card border border-border bg-surface shadow-card">
          <div className="border-b border-border px-4 py-2.5">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">
              Following Stops ({remainingStops.length})
            </h3>
          </div>
          <ul className="divide-y divide-border">
            {remainingStops.map((stop) => (
              <li
                key={stop.stop_id}
                className="flex items-center justify-between gap-3 px-4 py-3"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-medium text-muted tabular-nums">
                      #{stop.stop_sequence}
                    </span>
                    <p className="truncate text-base font-semibold text-text">
                      {stop.stop_name}
                    </p>
                  </div>
                  {(stop.priority_breakdown.senior > 0 ||
                    stop.priority_breakdown.disabled > 0) && (
                    <p className="mt-0.5 text-xs text-muted">
                      {[
                        stop.priority_breakdown.disabled > 0
                          ? `${stop.priority_breakdown.disabled} disabled`
                          : null,
                        stop.priority_breakdown.senior > 0
                          ? `${stop.priority_breakdown.senior} senior`
                          : null,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </p>
                  )}
                </div>

                <div className="flex shrink-0 items-center gap-3">
                  <div className="text-right">
                    <span className="text-base font-bold text-text tabular-nums">
                      {stop.waiting}
                    </span>
                    <span className="ml-1 text-xs text-muted">pax</span>
                  </div>
                  <CrowdBadge cpi={stop.cpi} compact />
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

