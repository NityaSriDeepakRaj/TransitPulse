"use client";

import React, { useEffect, useMemo, useRef } from "react";
import L from "leaflet";
import { Bus, Crosshair, Layers, MapPin, X } from "lucide-react";
import {
  BULL_TEMPLE_COORDS,
  formatDurationSec,
  getCpiSeverity,
  SEVERITY_BADGE_CLASSES,
  SEVERITY_COLORS,
  SEVERITY_LABELS,
} from "@/lib/theme";
import type { BusLiveState, Route, RouteDetail, StopWithCrowd } from "@/types/contracts";

interface PilotNetworkMapProps {
  stops: StopWithCrowd[];
  routes: Route[];
  buses: BusLiveState[];
  selectedStopId: string | null;
  selectedRouteId: string | null;
  selectedRouteDetail: RouteDetail | null;
  fairActive: boolean;
  onSelectStop: (stopId: string | null) => void;
  onSelectRoute: (routeId: string | null) => void;
}

export default function PilotNetworkMap({
  stops,
  routes,
  buses,
  selectedStopId,
  selectedRouteId,
  selectedRouteDetail,
  fairActive,
  onSelectStop,
  onSelectRoute,
}: PilotNetworkMapProps) {
  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const stopsLayerRef = useRef<L.LayerGroup | null>(null);
  const routeLayerRef = useRef<L.LayerGroup | null>(null);
  const busesLayerRef = useRef<L.LayerGroup | null>(null);
  const fairZoneLayerRef = useRef<L.LayerGroup | null>(null);

  const selectedStop = useMemo(
    () => stops.find((s) => s.stop_id === selectedStopId) || null,
    [stops, selectedStopId]
  );

  const routeMap = useMemo(
    () => new Map(routes.map((r) => [r.route_id, r])),
    [routes]
  );

  const highlightedStopIds = useMemo(() => {
    if (!selectedRouteDetail) return null;
    return new Set(selectedRouteDetail.stops.map((s) => s.stop_id));
  }, [selectedRouteDetail]);

  // Initialize Leaflet map once
  useEffect(() => {
    if (!mapContainerRef.current || mapRef.current) return;

    const map = L.map(mapContainerRef.current, {
      center: [12.961, 77.578],
      zoom: 12,
      zoomControl: true,
      preferCanvas: true,
    });

    const tileLayer = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 18,
    });
    tileLayer.on("add", () => {
      const pane = map.getPane("tilePane");
      if (pane) {
        pane.style.filter = "saturate(0.45) contrast(0.95) brightness(1.04)";
      }
    });
    tileLayer.addTo(map);

    fairZoneLayerRef.current = L.layerGroup().addTo(map);
    routeLayerRef.current = L.layerGroup().addTo(map);
    stopsLayerRef.current = L.layerGroup().addTo(map);
    busesLayerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Draw Basavanagudi fair perimeter ring when fair is active
  useEffect(() => {
    const layer = fairZoneLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    if (fairActive) {
      L.circle([BULL_TEMPLE_COORDS.lat, BULL_TEMPLE_COORDS.lon], {
        radius: 2000,
        color: "#C6713F",
        weight: 1.5,
        dashArray: "6 5",
        fillColor: "#C6713F",
        fillOpacity: 0.06,
      })
        .bindTooltip("Basavanagudi Fair Zone (2 km Bull Temple radius)", {
          direction: "top",
          sticky: true,
        })
        .addTo(layer);
    }
  }, [fairActive]);

  // Draw selected route polyline
  useEffect(() => {
    const layer = routeLayerRef.current;
    const map = mapRef.current;
    if (!layer || !map) return;
    layer.clearLayers();

    if (!selectedRouteDetail || !selectedRouteDetail.stops.length) return;

    // Group by primary pattern (lowest pattern_id or first pattern)
    const firstPat =
      selectedRouteDetail.patterns[0]?.pattern_id || selectedRouteDetail.stops[0]?.pattern_id;
    const orderedStops = selectedRouteDetail.stops
      .filter((s) => !firstPat || s.pattern_id === firstPat)
      .sort((a, b) => a.stop_sequence - b.stop_sequence);

    const coords: [number, number][] = orderedStops.map((s) => [s.stop_lat, s.stop_lon]);
    if (coords.length >= 2) {
      const poly = L.polyline(coords, {
        color: "#2F5D62",
        weight: 3.5,
        opacity: 0.82,
      }).addTo(layer);
      map.fitBounds(poly.getBounds(), { padding: [36, 36], maxZoom: 14 });
    }
  }, [selectedRouteDetail]);

  // Render pilot stops coloured by CPI
  useEffect(() => {
    const layer = stopsLayerRef.current;
    if (!layer) return;
    layer.clearLayers();

    for (const stop of stops) {
      const cpi = stop.latest_crowd?.cpi ?? 0;
      const waiting = stop.latest_crowd?.waiting ?? 0;
      const growth = stop.latest_crowd?.growth_rate ?? 0;
      const sev = getCpiSeverity(cpi);
      const color = SEVERITY_COLORS[sev];
      const isSelected = stop.stop_id === selectedStopId;
      const isDimmed = highlightedStopIds !== null && !highlightedStopIds.has(stop.stop_id);

      const baseRadius = Math.min(9.5, Math.max(4, 3.8 + Math.sqrt(waiting) * 0.65));

      // Slow 2s pulse ring for fast-growing stops (CSS respects prefers-reduced-motion)
      if (growth >= 1.4 && !isDimmed) {
        const pulseIcon = L.divIcon({
          className: "",
          iconSize: [24, 24],
          iconAnchor: [12, 12],
          html: `<div class="tp-pulse-ring" style="width:24px;height:24px;border-radius:9999px;border:1.5px solid ${color};background:${color}18;"></div>`,
        });
        L.marker([stop.stop_lat, stop.stop_lon], {
          icon: pulseIcon,
          interactive: false,
        }).addTo(layer);
      }

      const marker = L.circleMarker([stop.stop_lat, stop.stop_lon], {
        radius: isSelected ? baseRadius + 3 : baseRadius,
        color: isSelected ? "#1F2933" : "#FFFFFF",
        weight: isSelected ? 2.5 : 1,
        fillColor: color,
        fillOpacity: isDimmed ? 0.18 : 0.88,
        opacity: isDimmed ? 0.25 : 0.9,
      });

      marker.bindTooltip(
        `<div style="font-size:12px;line-height:1.35">
          <strong>${stop.stop_name}</strong><br/>
          CPI <strong>${cpi.toFixed(1)}</strong> (${SEVERITY_LABELS[sev]}) · ${waiting} waiting
        </div>`,
        { direction: "top", offset: [0, -4] }
      );

      marker.on("click", () => {
        onSelectStop(stop.stop_id);
      });

      marker.addTo(layer);
    }
  }, [stops, selectedStopId, highlightedStopIds, onSelectStop]);

  // Render live buses
  useEffect(() => {
    const layer = busesLayerRef.current;
    if (!layer) return;
    layer.clearLayers();

    for (const bus of buses) {
      if (bus.lat === null || bus.lat === undefined || bus.lon === null || bus.lon === undefined) {
        continue;
      }
      if (selectedRouteId && bus.current_route_id !== selectedRouteId) {
        continue;
      }
      const routeShort =
        (bus.current_route_id && routeMap.get(bus.current_route_id)?.route_short_name) ||
        bus.current_route_id ||
        "—";
      const isReassigned = bus.status === "reassigned";
      const icon = L.divIcon({
        className: "",
        iconSize: [18, 18],
        iconAnchor: [9, 9],
        html: `<div style="width:18px;height:18px;border-radius:6px;background:${
          isReassigned ? "#2F5D62" : "#4A6FA5"
        };border:2px solid #FFFFFF;box-shadow:0 1px 4px rgba(31,41,51,0.28);display:flex;align-items:center;justify-content:center;color:#fff;font-size:9px;font-weight:700;">B</div>`,
      });
      const marker = L.marker([bus.lat, bus.lon], { icon });
      marker.bindTooltip(
        `<div style="font-size:12px;line-height:1.35">
          <strong>${bus.bus_id}</strong> · Route ${routeShort}<br/>
          Load ${bus.onboard_count}/${bus.capacity} (${bus.load_factor_pct.toFixed(0)}%) · ${bus.status}
        </div>`,
        { direction: "top", offset: [0, -6] }
      );
      marker.on("click", () => {
        if (bus.current_route_id) {
          onSelectRoute(bus.current_route_id);
        }
      });
      marker.addTo(layer);
    }
  }, [buses, selectedRouteId, routeMap, onSelectRoute]);

  // Pan gently when a stop is selected
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !selectedStop) return;
    map.panTo([selectedStop.stop_lat, selectedStop.stop_lon], { animate: true, duration: 0.4 });
  }, [selectedStop]);

  function handleResetView() {
    onSelectRoute(null);
    onSelectStop(null);
    mapRef.current?.setView([12.961, 77.578], 12, { animate: true });
  }

  return (
    <section
      aria-label="Pilot network crowd pressure map"
      className="rounded-card border border-border bg-surface shadow-card overflow-hidden flex flex-col"
    >
      {/* Map Header & Route Filter */}
      <div className="border-b border-border px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-accent" />
            <h2 className="text-sm font-semibold text-text">
              Bengaluru Pilot Network · Crowd Pressure Map
            </h2>
            <span className="rounded-full bg-surface-subtle px-2 py-0.5 text-[11px] font-medium text-muted">
              {stops.length} stops · {buses.length} buses
            </span>
          </div>
          <p className="text-xs text-muted mt-0.5">
            Click any stop or bus to inspect local queue pressure, wait times, and route assignment.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter by route"
            value={selectedRouteId || ""}
            onChange={(e) => onSelectRoute(e.target.value || null)}
            className="rounded-lg border border-border bg-surface px-2.5 py-1.5 text-xs font-medium text-text focus:border-accent focus:outline-none max-w-[230px]"
          >
            <option value="">All 24 pilot routes</option>
            {routes.map((r) => (
              <option key={r.route_id} value={r.route_id}>
                Route {r.route_short_name} — {r.route_long_name}
              </option>
            ))}
          </select>

          {(selectedRouteId || selectedStopId) && (
            <button
              type="button"
              onClick={handleResetView}
              className="inline-flex items-center gap-1 rounded-lg border border-border bg-surface-subtle px-2.5 py-1.5 text-xs font-medium text-text hover:bg-border/60"
            >
              <Crosshair className="h-3.5 w-3.5" />
              Reset view
            </button>
          )}
        </div>
      </div>

      {/* Map Canvas + Floating Stop Inspector */}
      <div className="relative h-[400px] sm:h-[440px] w-full">
        <div ref={mapContainerRef} className="h-full w-full z-0" />

        {/* Selected Stop Inspector Card */}
        {selectedStop && (
          <div className="absolute right-3 top-3 z-[400] w-72 max-w-[calc(100%-24px)] rounded-card border border-border bg-surface/95 backdrop-blur-sm p-3.5 shadow-elevated">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="flex items-center gap-1.5 text-[11px] text-muted">
                  <MapPin className="h-3 w-3 shrink-0" />
                  <span className="truncate">{selectedStop.ward || "Bengaluru Pilot"}</span>
                </div>
                <h3 className="text-sm font-semibold text-text truncate mt-0.5">
                  {selectedStop.stop_name}
                </h3>
              </div>
              <button
                type="button"
                aria-label="Close stop inspector"
                onClick={() => onSelectStop(null)}
                className="rounded-md p-1 text-muted hover:bg-surface-subtle hover:text-text"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>

            {selectedStop.latest_crowd ? (
              <div className="mt-3 space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs text-muted">Crowd Pressure Index</span>
                  <span
                    className={`inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-semibold ${
                      SEVERITY_BADGE_CLASSES[getCpiSeverity(selectedStop.latest_crowd.cpi)]
                    }`}
                  >
                    {selectedStop.latest_crowd.cpi.toFixed(1)} ·{" "}
                    {SEVERITY_LABELS[getCpiSeverity(selectedStop.latest_crowd.cpi)]}
                  </span>
                </div>

                <div className="grid grid-cols-3 gap-2 rounded-lg bg-surface-subtle p-2 text-center">
                  <div>
                    <div className="text-[10px] text-muted">Waiting</div>
                    <div className="text-xs font-semibold text-text tabular-nums">
                      {selectedStop.latest_crowd.waiting}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-muted">Unserved</div>
                    <div className="text-xs font-semibold text-text tabular-nums">
                      {selectedStop.latest_crowd.unserved}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-muted">Wait p95</div>
                    <div className="text-xs font-semibold text-text tabular-nums">
                      {formatDurationSec(selectedStop.latest_crowd.wait_p95)}
                    </div>
                  </div>
                </div>

                <div className="flex items-center justify-between text-[11px] text-muted">
                  <span>
                    Growth:{" "}
                    <strong className="text-text">
                      {selectedStop.latest_crowd.growth_rate >= 0 ? "+" : ""}
                      {selectedStop.latest_crowd.growth_rate.toFixed(1)} pax/min
                    </strong>
                  </span>
                  <span>
                    Routes: <strong className="text-text">{selectedStop.n_routes ?? 1}</strong>
                  </span>
                </div>
              </div>
            ) : (
              <p className="mt-2 text-xs text-muted">No active crowd telemetry yet for this stop.</p>
            )}
          </div>
        )}

        {/* Selected Route Banner */}
        {selectedRouteDetail && (
          <div className="absolute left-3 bottom-3 z-[400] max-w-sm rounded-lg border border-border bg-surface/95 px-3 py-2 shadow-card text-xs flex items-center justify-between gap-3">
            <div className="min-w-0">
              <div className="font-semibold text-text flex items-center gap-1.5">
                <Bus className="h-3.5 w-3.5 text-accent shrink-0" />
                <span>Route {selectedRouteDetail.route_short_name}</span>
              </div>
              <div className="text-[11px] text-muted truncate">
                {selectedRouteDetail.route_long_name}
              </div>
            </div>
            <button
              type="button"
              onClick={() => onSelectRoute(null)}
              className="text-[11px] font-medium text-accent hover:underline shrink-0"
            >
              Clear
            </button>
          </div>
        )}
      </div>

      {/* Muted Severity Legend */}
      <div className="border-t border-border bg-surface-subtle/60 px-4 py-2.5 flex flex-wrap items-center justify-between gap-3 text-[11px] text-muted">
        <div className="flex flex-wrap items-center gap-4">
          <span className="font-medium text-text">CPI Legend:</span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-severity-low" />
            Calm (&lt;30)
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-severity-moderate" />
            Rising (30–59)
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-severity-high" />
            Crowded (60–79)
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-severity-critical" />
            Overcrowded (80+)
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-4">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full border border-severity-high bg-severity-high/20" />
            Pulsing ring = fast growth
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-flex h-3.5 w-3.5 items-center justify-center rounded bg-info text-[8px] font-bold text-white">
              B
            </span>
            Active bus
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-flex h-3.5 w-3.5 items-center justify-center rounded bg-accent text-[8px] font-bold text-white">
              B
            </span>
            Reassigned bus
          </span>
        </div>
      </div>
    </section>
  );
}
