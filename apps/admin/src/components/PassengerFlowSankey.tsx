"use client";

import React, { useMemo, useState } from "react";
import { ArrowRightLeft } from "lucide-react";
import { ResponsiveContainer, Sankey, Tooltip } from "recharts";
import type { AdminFlowsResponse, FlowNode, FlowSeverity } from "@/types/contracts";

interface PassengerFlowSankeyProps {
  flows: AdminFlowsResponse | null;
  windowMin: 15 | 30 | 60;
  onWindowChange: (win: 15 | 30 | 60) => void;
  fairActive?: boolean;
  loading?: boolean;
}

const FLOW_SEVERITY_COLORS: Record<FlowSeverity, string> = {
  calm: "#5B8C6E",
  rising: "#C9A24B",
  crowded: "#C6713F",
  overcrowded: "#B0443C",
};

interface DagNodeItem {
  name: string;
  zoneId: string;
  role: "origin" | "destination";
  cpi: number;
  severity: FlowSeverity;
  passengerCount: number;
}

interface DagLinkItem {
  source: number;
  target: number;
  value: number;
  originZone: string;
  destinationZone: string;
  destSeverity: FlowSeverity;
}

function getZoneNodeColor(name: string, severity: FlowSeverity): string {
  if (name === "Other") return "#6B7683";
  return FLOW_SEVERITY_COLORS[severity] || "#4A6FA5";
}

function getSeverityLabel(sev: FlowSeverity): string {
  if (sev === "overcrowded") return "Overcrowded";
  if (sev === "crowded") return "Crowded";
  if (sev === "rising") return "Rising";
  return "Calm";
}

function FlowTooltip({
  active,
  payload,
  totalPassengers,
}: {
  active?: boolean;
  payload?: Array<{ payload?: Record<string, unknown> }>;
  totalPassengers: number;
}) {
  if (!active || !payload || !payload.length) return null;
  const raw = (payload[0]?.payload || {}) as Record<string, unknown>;
  // Recharts Sankey nests custom properties under payload.payload when present
  const inner = ((raw.payload as Record<string, unknown> | undefined) || raw) as Record<
    string,
    unknown
  >;

  const originZone = inner.originZone as string | undefined;
  const destinationZone = inner.destinationZone as string | undefined;
  const linkVal = Number(raw.value ?? inner.value ?? 0);

  if (originZone && destinationZone) {
    const share =
      totalPassengers > 0 ? ((linkVal / totalPassengers) * 100).toFixed(1) : "0.0";
    return (
      <div className="rounded-lg border border-border bg-surface px-3 py-2 text-xs shadow-card">
        <div className="font-semibold text-text">
          {originZone} → {destinationZone}
        </div>
        <div className="mt-0.5 text-muted">
          <span className="font-semibold text-text">{linkVal.toLocaleString()}</span> passengers ({share}%
          of window)
        </div>
      </div>
    );
  }

  const nodeName = String(inner.name || raw.name || "Zone");
  const role = inner.role as "origin" | "destination" | undefined;
  const cpi = Number(inner.cpi ?? 0);
  const severity = (inner.severity as FlowSeverity) || "calm";
  const count = Number(raw.value ?? inner.passengerCount ?? 0);

  return (
    <div className="rounded-lg border border-border bg-surface px-3 py-2 text-xs shadow-card">
      <div className="font-semibold text-text">
        {nodeName} ({role === "origin" ? "Origin" : "Destination"})
      </div>
      <div className="mt-0.5 text-muted">
        <span className="font-semibold text-text">{count.toLocaleString()}</span> passengers · Zone CPI{" "}
        <span className="font-medium text-text">{cpi.toFixed(1)}</span> ({getSeverityLabel(severity)})
      </div>
    </div>
  );
}

export function PassengerFlowSankey({
  flows,
  windowMin,
  onWindowChange,
  fairActive,
  loading,
}: PassengerFlowSankeyProps) {
  const [hoveredLinkIdx, setHoveredLinkIdx] = useState<number | null>(null);

  const dagData = useMemo(() => {
    if (!flows || !flows.links.length) {
      return { nodes: [] as DagNodeItem[], links: [] as DagLinkItem[] };
    }

    const nodeMap = new Map<string, FlowNode>(flows.nodes.map((n) => [n.id, n]));
    const originZones = new Map<string, number>();
    const destZones = new Map<string, number>();

    for (const l of flows.links) {
      originZones.set(l.origin_zone, (originZones.get(l.origin_zone) ?? 0) + l.count);
      destZones.set(l.destination_zone, (destZones.get(l.destination_zone) ?? 0) + l.count);
    }

    const originList = Array.from(originZones.entries()).sort((a, b) => {
      if (a[0] === "Other") return 1;
      if (b[0] === "Other") return -1;
      return b[1] - a[1];
    });
    const destList = Array.from(destZones.entries()).sort((a, b) => {
      if (a[0] === "Other") return 1;
      if (b[0] === "Other") return -1;
      return b[1] - a[1];
    });

    // Bipartite DAG (origins -> destinations) prevents cycle overflow in Recharts Sankey
    const nodes: DagNodeItem[] = [];
    const originIndex = new Map<string, number>();
    const destIndex = new Map<string, number>();

    for (const [zName, cnt] of originList) {
      const meta = nodeMap.get(zName);
      originIndex.set(zName, nodes.length);
      nodes.push({
        name: zName,
        zoneId: zName,
        role: "origin",
        cpi: meta?.cpi ?? 0,
        severity: meta?.severity ?? "calm",
        passengerCount: cnt,
      });
    }

    for (const [zName, cnt] of destList) {
      const meta = nodeMap.get(zName);
      destIndex.set(zName, nodes.length);
      nodes.push({
        name: zName,
        zoneId: zName,
        role: "destination",
        cpi: meta?.cpi ?? 0,
        severity: meta?.severity ?? "calm",
        passengerCount: cnt,
      });
    }

    const links: DagLinkItem[] = flows.links.map((l) => {
      const destMeta = nodeMap.get(l.destination_zone);
      return {
        source: originIndex.get(l.origin_zone) ?? 0,
        target: destIndex.get(l.destination_zone) ?? 0,
        value: Math.max(1, l.count),
        originZone: l.origin_zone,
        destinationZone: l.destination_zone,
        destSeverity: destMeta?.severity ?? "calm",
      };
    });

    return { nodes, links };
  }, [flows]);

  const basavanagudiInflow = useMemo(() => {
    if (!flows) return 0;
    return flows.links
      .filter((l) => l.destination_zone === "Basavanagudi" && l.origin_zone !== "Basavanagudi")
      .reduce((acc, l) => acc + l.count, 0);
  }, [flows]);

  const renderNode = (props: {
    x?: number;
    y?: number;
    width?: number;
    height?: number;
    index?: number;
    payload?: DagNodeItem;
  }) => {
    const x = props.x ?? 0;
    const y = props.y ?? 0;
    const width = props.width ?? 12;
    const height = Math.max(4, props.height ?? 10);
    const payload = props.payload;
    if (!payload) return <g />;

    const isOrigin = payload.role === "origin";
    const fill = getZoneNodeColor(payload.name, payload.severity);

    return (
      <g>
        <rect
          x={x}
          y={y}
          width={width}
          height={height}
          rx={3}
          fill={fill}
          fillOpacity={0.9}
          stroke="#FFFFFF"
          strokeWidth={1}
        />
        {height >= 10 && (
          <text
            x={isOrigin ? x - 8 : x + width + 8}
            y={y + height / 2}
            textAnchor={isOrigin ? "end" : "start"}
            dominantBaseline="central"
            fill="#1F2933"
            fontSize={11}
            fontWeight={500}
          >
            {payload.name} ({payload.passengerCount})
          </text>
        )}
      </g>
    );
  };

  const renderLink = (props: {
    sourceX?: number;
    targetX?: number;
    sourceY?: number;
    targetY?: number;
    sourceControlX?: number;
    targetControlX?: number;
    linkWidth?: number;
    index?: number;
    payload?: { destSeverity?: FlowSeverity; destinationZone?: string };
  }) => {
    const sx = props.sourceX ?? 0;
    const sy = props.sourceY ?? 0;
    const tx = props.targetX ?? 0;
    const ty = props.targetY ?? 0;
    const scx = props.sourceControlX ?? (sx + tx) / 2;
    const tcx = props.targetControlX ?? (sx + tx) / 2;
    const linkWidth = Math.max(1.5, props.linkWidth ?? 2);
    const idx = props.index ?? -1;
    const destZone = props.payload?.destinationZone;
    const destSev = props.payload?.destSeverity || "calm";

    let stroke = "#6B7683";
    if (destZone === "Basavanagudi" || destSev === "crowded" || destSev === "overcrowded") {
      stroke = FLOW_SEVERITY_COLORS[destSev] === "#5B8C6E" ? "#2F5D62" : FLOW_SEVERITY_COLORS[destSev];
    } else if (destSev === "rising") {
      stroke = "#4A6FA5";
    }

    const isHovered = hoveredLinkIdx === idx;
    const pathD = `M${sx},${sy} C${scx},${sy} ${tcx},${ty} ${tx},${ty}`;

    return (
      <path
        d={pathD}
        fill="none"
        stroke={stroke}
        strokeWidth={linkWidth}
        strokeOpacity={hoveredLinkIdx === null ? 0.28 : isHovered ? 0.62 : 0.14}
        onMouseEnter={() => setHoveredLinkIdx(idx)}
        onMouseLeave={() => setHoveredLinkIdx(null)}
        style={{ transition: "stroke-opacity 150ms ease", cursor: "pointer" }}
      />
    );
  };

  return (
    <section
      aria-label="Passenger flow Sankey"
      className="rounded-card border border-border bg-surface p-4 shadow-card flex flex-col"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 mb-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <ArrowRightLeft className="h-4 w-4 text-accent" />
            <h2 className="text-sm font-semibold text-text">Passenger flow</h2>
            {flows && flows.total_passengers > 0 && (
              <span className="rounded-full border border-border bg-surface-subtle px-2 py-0.5 text-[11px] font-medium text-text">
                {flows.total_passengers.toLocaleString()} pax · last {windowMin}m
              </span>
            )}
            {(fairActive || basavanagudiInflow > 0) && basavanagudiInflow > 0 && (
              <span className="rounded-full border border-[#C6713F]/30 bg-[#C6713F]/10 px-2 py-0.5 text-[11px] font-medium text-[#964D24]">
                Basavanagudi inflow: {basavanagudiInflow.toLocaleString()}
              </span>
            )}
          </div>
          <p className="mt-0.5 text-xs text-muted">
            Origin → destination zone flows from live queue &amp; boarding intent (top 12 corridors + Other)
          </p>
        </div>

        <div
          role="group"
          aria-label="Flow time window"
          className="inline-flex items-center rounded-lg border border-border bg-surface-subtle p-0.5 text-xs"
        >
          {([15, 30, 60] as const).map((w) => {
            const active = windowMin === w;
            return (
              <button
                key={w}
                type="button"
                onClick={() => onWindowChange(w)}
                className={`rounded-md px-2.5 py-1 font-medium transition-colors ${
                  active
                    ? "bg-accent text-white"
                    : "text-muted hover:text-text"
                }`}
              >
                {w}m
              </button>
            );
          })}
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted mb-2">
        <div className="flex flex-wrap items-center gap-3">
          <span>Node colour by zone CPI:</span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-sm bg-[#5B8C6E] inline-block" />
            Calm (&lt;30)
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-sm bg-[#C9A24B] inline-block" />
            Rising (30–59)
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-sm bg-[#C6713F] inline-block" />
            Crowded (60–79)
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-sm bg-[#B0443C] inline-block" />
            Overcrowded (80+)
          </span>
        </div>
        <span className="hidden sm:inline">Origin zones → Destination zones</span>
      </div>

      {loading && !flows ? (
        <div className="h-64 w-full animate-pulse rounded-lg bg-surface-subtle" />
      ) : dagData.nodes.length === 0 || dagData.links.length === 0 ? (
        <div className="h-56 w-full rounded-lg border border-dashed border-border bg-surface-subtle/40 flex items-center justify-center text-xs text-muted px-4 text-center">
          Waiting for origin → destination passenger flow events in the last {windowMin} minutes.
        </div>
      ) : (
        <div className="h-[320px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <Sankey
              data={dagData}
              nodeWidth={14}
              nodePadding={12}
              linkCurvature={0.45}
              sort={false}
              margin={{ top: 10, right: 158, bottom: 10, left: 158 }}
              node={renderNode as never}
              link={renderLink as never}
            >
              <Tooltip
                content={
                  <FlowTooltip totalPassengers={flows?.total_passengers ?? 0} />
                }
              />
            </Sankey>
          </ResponsiveContainer>
        </div>
      )}
    </section>
  );
}
