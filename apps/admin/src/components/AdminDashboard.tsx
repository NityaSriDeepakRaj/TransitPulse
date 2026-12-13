"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import {
  Activity,
  AlertOctagon,
  ArrowRightLeft,
  Bus,
  CheckCircle2,
  LayoutDashboard,
  LogOut,
  Map as MapIcon,
  Radio,
  Sparkles,
} from "lucide-react";
import { AnomaliesFeed } from "@/components/AnomaliesFeed";
import { CpiForecastChart } from "@/components/CpiForecastChart";
import { DemoControlsBar } from "@/components/DemoControlsBar";
import { KpiStrip } from "@/components/KpiStrip";
import { PassengerFlowSankey } from "@/components/PassengerFlowSankey";
import { RecommendationsPanel } from "@/components/RecommendationsPanel";
import { useAuth } from "@/context/AuthContext";
import { api } from "@/lib/api";
import { CpiChartPoint, MockAdminEngine, PILOT_ZONES } from "@/lib/mockEngine";
import { AdminWsClient, WsConnectionStatus } from "@/lib/ws";
import type {
  AdminFlowsResponse,
  AdminOverviewMetrics,
  Anomaly,
  BusLiveState,
  CrowdSnapshot,
  DemoStatusResponse,
  DispatchRecommendation,
  ForecastResponse,
  PreviewImpactResponse,
  Route,
  RouteDetail,
  StopWithCrowd,
  WsEnvelope,
} from "@/types/contracts";

const PilotNetworkMap = dynamic(() => import("@/components/PilotNetworkMap"), {
  ssr: false,
  loading: () => (
    <div className="h-[510px] w-full animate-pulse rounded-card border border-border bg-surface p-4">
      <div className="h-5 w-64 rounded bg-surface-subtle" />
      <div className="mt-4 h-[420px] rounded-lg bg-surface-subtle" />
    </div>
  ),
});

function buildLiveForecastSeries(
  stops: StopWithCrowd[],
  zoneId: string,
  selectedStopId: string | null,
  stopHistory: CrowdSnapshot[],
  busesMoved: number
): CpiChartPoint[] {
  const zone = PILOT_ZONES.find((z) => z.id === zoneId) || PILOT_ZONES[0];
  let currentCpi = 0;
  let avgGrowth = 0;

  if (selectedStopId) {
    const st = stops.find((s) => s.stop_id === selectedStopId);
    currentCpi = st?.latest_crowd?.cpi ?? 0;
    avgGrowth = st?.latest_crowd?.growth_rate ?? 0;
  } else {
    const set = new Set(zone.stopIds);
    const zSnaps = stops
      .filter((s) => set.has(s.stop_id) && s.latest_crowd)
      .map((s) => s.latest_crowd!);
    if (zSnaps.length) {
      currentCpi = zSnaps.reduce((a, b) => a + b.cpi, 0) / zSnaps.length;
      avgGrowth = zSnaps.reduce((a, b) => a + b.growth_rate, 0) / zSnaps.length;
    }
  }

  const points: CpiChartPoint[] = [];
  if (selectedStopId && stopHistory.length >= 2) {
    const tail = stopHistory.slice(-7);
    tail.forEach((snap, idx) => {
      const isLast = idx === tail.length - 1;
      const offsetMin = (idx - (tail.length - 1)) * 5;
      points.push({
        label: isLast ? "Now" : `${offsetMin}m`,
        offsetMin,
        historicalCpi: Number(snap.cpi.toFixed(1)),
        forecastCpi: isLast ? Number(snap.cpi.toFixed(1)) : null,
        baselineCpi: isLast ? Number(snap.cpi.toFixed(1)) : null,
      });
    });
  } else {
    const histOffsets = [-30, -25, -20, -15, -10, -5, 0];
    for (const off of histOffsets) {
      const val = Number(
        Math.max(0, Math.min(100, currentCpi + (off / 5) * Math.max(0.25, avgGrowth * 1.5))).toFixed(1)
      );
      points.push({
        label: off === 0 ? "Now" : `${off}m`,
        offsetMin: off,
        historicalCpi: val,
        forecastCpi: off === 0 ? val : null,
        baselineCpi: off === 0 ? val : null,
      });
    }
  }

  // Match CurrentTrendForecastHook slope from backend/services/recommender.py
  const reliefBoost = Math.min(18, busesMoved * 4.2);
  for (const off of [5, 10, 15, 30]) {
    const projected = Math.min(100, Math.max(0, currentCpi + Math.max(0, avgGrowth) * (off / 1.5)));
    const withDispatch = Math.min(100, Math.max(0, projected - reliefBoost * (off / 15)));
    points.push({
      label: `+${off}m`,
      offsetMin: off,
      historicalCpi: null,
      forecastCpi: Number(withDispatch.toFixed(1)),
      baselineCpi: Number(projected.toFixed(1)),
    });
  }
  return points;
}

type NavSection = "overview" | "map" | "recommendations" | "anomalies" | "flows";

export function AdminDashboard() {
  const router = useRouter();
  const { session, loading: authLoading, logout } = useAuth();
  const mockEngineRef = useRef<MockAdminEngine | null>(null);
  const wsRef = useRef<AdminWsClient | null>(null);

  const [activeNav, setActiveNav] = useState<NavSection>("overview");
  const [wsStatus, setWsStatus] = useState<WsConnectionStatus>("disconnected");
  const [initialLoading, setInitialLoading] = useState(true);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [toastMsg, setToastMsg] = useState<string | null>(null);

  const [overview, setOverview] = useState<AdminOverviewMetrics | null>(null);
  const [stops, setStops] = useState<StopWithCrowd[]>([]);
  const [routes, setRoutes] = useState<Route[]>([]);
  const [buses, setBuses] = useState<BusLiveState[]>([]);
  const [recommendations, setRecommendations] = useState<DispatchRecommendation[]>([]);
  const [anomalies, setAnomalies] = useState<Anomaly[]>([]);
  const [demoStatus, setDemoStatus] = useState<DemoStatusResponse | null>(null);
  const [busesMoved, setBusesMoved] = useState(0);

  const [selectedStopId, setSelectedStopId] = useState<string | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState<string | null>(null);
  const [selectedRouteDetail, setSelectedRouteDetail] = useState<RouteDetail | null>(null);
  const [selectedZoneId, setSelectedZoneId] = useState<string>("zone:basavanagudi");
  const [stopHistory, setStopHistory] = useState<CrowdSnapshot[]>([]);
  const [liveForecast, setLiveForecast] = useState<ForecastResponse | null>(null);
  const [flowWindowMin, setFlowWindowMin] = useState<15 | 30 | 60>(30);
  const flowWindowRef = useRef<15 | 30 | 60>(30);
  const [flows, setFlows] = useState<AdminFlowsResponse | null>(null);
  const [previews, setPreviews] = useState<Record<string, PreviewImpactResponse>>({});
  const [previewLoadingId, setPreviewLoadingId] = useState<string | null>(null);
  const [previewErrors, setPreviewErrors] = useState<Record<string, string>>({});
  const [demoBusy, setDemoBusy] = useState<string | null>(null);

  const showToast = useCallback((msg: string) => {
    setToastMsg(msg);
    setTimeout(() => {
      setToastMsg((prev) => (prev === msg ? null : prev));
    }, 3500);
  }, []);

  // Redirect unauthenticated users to /login
  useEffect(() => {
    if (!authLoading && !session) {
      router.replace("/login");
    }
  }, [authLoading, session, router]);

  // Sync helper for mock engine state
  const syncFromMock = useCallback(() => {
    const eng = mockEngineRef.current;
    if (!eng) return;
    setOverview(eng.getOverview());
    setStops([...eng.listStops()]);
    setRoutes(eng.listRoutes());
    setBuses([...eng.listBuses()]);
    setRecommendations([...eng.listDispatches()]);
    setAnomalies([...eng.listAnomalies()]);
    setDemoStatus(eng.getDemoStatus());
    setBusesMoved(eng.getBusesMoved());
    setFlows(eng.getFlows(flowWindowRef.current));
  }, []);

  // Load initial data (mock or real backend)
  const loadLiveSnapshot = useCallback(async (token: string) => {
    const [ov, st, rt, bs, rec, an, dm, fl] = await Promise.all([
      api.getOverview(token),
      api.listStops(token),
      api.listRoutes(token),
      api.listBuses(token),
      api.listDispatches(token, undefined, true),
      api.listAnomalies(token),
      api.demoStatus(token).catch(() => ({
        running: false,
        paused: false,
        scenario_name: null,
        speed_factor: 60,
        sim_time_sec: null,
        sim_ts: null,
        fair_triggered: false,
        connected: false,
      })),
      api.getAdminFlows(token, flowWindowRef.current).catch(() => null),
    ]);
    setOverview(ov);
    setStops(st.items);
    setRoutes(rt.items);
    setBuses(bs.items);
    setRecommendations(rec.items);
    setAnomalies(an.items);
    setDemoStatus(dm);
    if (fl) setFlows(fl);
    const movedFromRecs = rec.items
      .filter((r) => r.status === "approved" || r.status === "executed")
      .reduce((acc, r) => acc + (r.bus_count || r.bus_ids?.length || 1), 0);
    setBusesMoved((prev) => Math.max(prev, movedFromRecs));
  }, []);

  // Handle WebSocket domain events in live mode
  const handleWsEvent = useCallback((env: WsEnvelope) => {
    const p = env.payload || {};
    switch (env.event_type) {
      case "stop.crowd.updated": {
        const stopId = String(p.stop_id || "");
        if (!stopId) return;
        const snap: CrowdSnapshot = {
          stop_id: stopId,
          ts: String(p.ts || env.ts),
          waiting: Number(p.waiting ?? 0),
          unserved: Number(p.unserved ?? 0),
          growth_rate: Number(p.growth_rate ?? 0),
          cpi: Number(p.cpi ?? 0),
          wait_p95: Number(p.wait_p95 ?? 0),
          avg_wait: p.avg_wait !== undefined ? Number(p.avg_wait) : null,
          max_wait: p.max_wait !== undefined ? Number(p.max_wait) : null,
          wait_gini: p.wait_gini !== undefined ? Number(p.wait_gini) : null,
        };
        setStops((prev) =>
          prev.map((s) => (s.stop_id === stopId ? { ...s, latest_crowd: snap } : s))
        );
        break;
      }
      case "bus.position.updated": {
        const busId = String(p.bus_id || "");
        if (!busId) return;
        const cap = Number(p.capacity ?? 50) || 50;
        const onboard = Number(p.onboard_count ?? 0);
        setBuses((prev) => {
          const idx = prev.findIndex((b) => b.bus_id === busId);
          const updated: BusLiveState = {
            bus_id: busId,
            current_route_id: (p.route_id as string) ?? null,
            current_trip_id: (p.trip_id as string) ?? null,
            capacity: cap,
            status: idx >= 0 ? prev[idx].status : "active",
            lat: Number(p.lat),
            lon: Number(p.lon),
            speed_kmh: p.speed_kmh !== undefined ? Number(p.speed_kmh) : null,
            heading_deg: p.heading_deg !== undefined ? Number(p.heading_deg) : null,
            next_stop_id: (p.next_stop_id as string) ?? null,
            onboard_count: onboard,
            load_factor_pct: Number(((onboard / cap) * 100).toFixed(1)),
            ts: env.ts,
          };
          if (idx === -1) return [...prev, updated];
          const copy = [...prev];
          copy[idx] = { ...copy[idx], ...updated };
          return copy;
        });
        break;
      }
      case "dispatch.recommended": {
        const rec = p as unknown as DispatchRecommendation;
        if (!rec.recommendation_id) return;
        setRecommendations((prev) => {
          const exists = prev.some((r) => r.recommendation_id === rec.recommendation_id);
          if (exists) {
            return prev.map((r) =>
              r.recommendation_id === rec.recommendation_id ? rec : r
            );
          }
          return [rec, ...prev];
        });
        break;
      }
      case "dispatch.decided": {
        const recId = String(p.recommendation_id || "");
        const action = String(p.action || "");
        if (!recId) return;
        setRecommendations((prev) =>
          prev.map((r) =>
            r.recommendation_id === recId
              ? { ...r, status: action === "reject" ? "rejected" : "approved" }
              : r
          )
        );
        break;
      }
      case "driver.assignment.updated": {
        const busId = String(p.bus_id || "");
        const routeId = String(p.route_id || "");
        if (busId) {
          setBuses((prev) =>
            prev.map((b) =>
              b.bus_id === busId
                ? { ...b, current_route_id: routeId, status: "reassigned" }
                : b
            )
          );
        }
        break;
      }
      case "anomaly.detected": {
        const anom = p as unknown as Anomaly;
        if (!anom.anomaly_id) return;
        setAnomalies((prev) => {
          if (prev.some((a) => a.anomaly_id === anom.anomaly_id)) return prev;
          return [anom, ...prev];
        });
        break;
      }
      case "anomaly.resolved": {
        const anomId = String(p.anomaly_id || "");
        if (!anomId) return;
        setAnomalies((prev) =>
          prev.map((a) =>
            a.anomaly_id === anomId ? { ...a, resolved_at: String(p.resolved_at || env.ts) } : a
          )
        );
        break;
      }
      default:
        break;
    }
  }, []);

  // Main session initialization effect
  useEffect(() => {
    if (authLoading || !session) return;

    if (session.isMock) {
      if (!mockEngineRef.current) {
        mockEngineRef.current = new MockAdminEngine();
      }
      syncFromMock();
      setWsStatus("connected");
      setInitialLoading(false);

      const timer = setInterval(() => {
        mockEngineRef.current?.tick();
        syncFromMock();
      }, 2800);
      return () => clearInterval(timer);
    }

    let cancelled = false;
    (async () => {
      try {
        await loadLiveSnapshot(session.token);
        if (!cancelled) {
          setErrorBanner(null);
          setInitialLoading(false);
        }
      } catch (err) {
        if (!cancelled) {
          setErrorBanner(
            err instanceof Error ? err.message : "Failed to load data from backend."
          );
          setInitialLoading(false);
        }
      }
    })();

    const ws = new AdminWsClient({
      token: session.token,
      onEvent: handleWsEvent,
      onStatusChange: setWsStatus,
    });
    ws.connect();
    wsRef.current = ws;

    const pollTimer = setInterval(async () => {
      try {
        const [ov, dm, recs, fl] = await Promise.all([
          api.getOverview(session.token),
          api.demoStatus(session.token).catch(() => null),
          api.listDispatches(session.token, undefined, true),
          api.getAdminFlows(session.token, flowWindowRef.current).catch(() => null),
        ]);
        if (!cancelled) {
          setOverview(ov);
          if (dm) setDemoStatus(dm);
          setRecommendations(recs.items);
          if (fl) setFlows(fl);
        }
      } catch {
        // silent background sync
      }
    }, 8000);

    return () => {
      cancelled = true;
      clearInterval(pollTimer);
      ws.disconnect();
      wsRef.current = null;
    };
  }, [authLoading, session, syncFromMock, loadLiveSnapshot, handleWsEvent]);

  // Load route detail on click-through
  useEffect(() => {
    if (!selectedRouteId || !session) {
      setSelectedRouteDetail(null);
      return;
    }
    if (session.isMock) {
      setSelectedRouteDetail(mockEngineRef.current?.getRouteDetail(selectedRouteId) || null);
      return;
    }
    let active = true;
    api
      .getRouteDetail(session.token, selectedRouteId)
      .then((d) => {
        if (active) setSelectedRouteDetail(d);
      })
      .catch(() => {
        if (active) setSelectedRouteDetail(null);
      });
    return () => {
      active = false;
    };
  }, [selectedRouteId, session]);

  // Load stop crowd history on stop click-through (live mode)
  useEffect(() => {
    if (!selectedStopId || !session || session.isMock) {
      setStopHistory([]);
      return;
    }
    let active = true;
    api
      .getStopCrowd(session.token, selectedStopId, 60)
      .then((res) => {
        if (active) setStopHistory(res.history || []);
      })
      .catch(() => {
        if (active) setStopHistory([]);
      });
    return () => {
      active = false;
    };
  }, [selectedStopId, session]);

  // Load backend ML forecast for selected stop or zone (live mode)
  const fetchLiveForecast = useCallback(async (token: string, stopId: string | null, zoneId: string) => {
    try {
      const zone = PILOT_ZONES.find((z) => z.id === zoneId) || PILOT_ZONES[0];
      const fc = await api.getAdminForecast(token, {
        stop_id: stopId || undefined,
        zone_id: stopId ? undefined : zone.id,
        stop_ids: stopId ? undefined : zone.stopIds,
        window_minutes: 30,
      });
      setLiveForecast(fc);
    } catch {
      // keep previous or local fallback if temporarily unavailable
    }
  }, []);

  useEffect(() => {
    if (!session || session.isMock) {
      setLiveForecast(null);
      return;
    }
    void fetchLiveForecast(session.token, selectedStopId, selectedZoneId);
    const timer = setInterval(() => {
      void fetchLiveForecast(session.token, selectedStopId, selectedZoneId);
    }, 8000);
    return () => clearInterval(timer);
  }, [session, selectedStopId, selectedZoneId, fetchLiveForecast]);

  useEffect(() => {
    flowWindowRef.current = flowWindowMin;
    if (!session) return;
    if (session.isMock) {
      if (mockEngineRef.current) {
        setFlows(mockEngineRef.current.getFlows(flowWindowMin));
      }
      return;
    }
    let active = true;
    api
      .getAdminFlows(session.token, flowWindowMin)
      .then((fl) => {
        if (active) setFlows(fl);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [session, flowWindowMin]);

  const selectedStop = useMemo(
    () => stops.find((s) => s.stop_id === selectedStopId) || null,
    [stops, selectedStopId]
  );

  const chartData = useMemo(() => {
    if (session?.isMock && mockEngineRef.current) {
      return mockEngineRef.current.getZoneForecastSeries(selectedZoneId, selectedStopId);
    }
    if (liveForecast) {
      const points: CpiChartPoint[] = [];
      const hist = liveForecast.history.length
        ? liveForecast.history
        : [{ ts: liveForecast.generated_at, offset_min: 0, cpi: liveForecast.current_cpi }];
      hist.forEach((h, idx) => {
        const isLast = idx === hist.length - 1;
        const val = Number(h.cpi.toFixed(1));
        points.push({
          label: isLast || h.offset_min === 0 ? "Now" : `${h.offset_min}m`,
          offsetMin: h.offset_min,
          historicalCpi: val,
          forecastCpi: isLast ? val : null,
          baselineCpi: isLast ? val : null,
        });
      });
      for (const hz of liveForecast.horizons) {
        points.push({
          label: `+${hz.horizon_min}m`,
          offsetMin: hz.horizon_min,
          historicalCpi: null,
          forecastCpi: Number(hz.with_dispatch_cpi.toFixed(1)),
          baselineCpi: Number(hz.baseline_cpi.toFixed(1)),
        });
      }
      return points;
    }
    return buildLiveForecastSeries(stops, selectedZoneId, selectedStopId, stopHistory, busesMoved);
  }, [session?.isMock, liveForecast, stops, selectedZoneId, selectedStopId, stopHistory, busesMoved]);

  // Action handlers
  async function handlePreviewRec(rec: DispatchRecommendation) {
    if (!session) return;
    const rid = rec.recommendation_id;
    if (previews[rid]) return;
    setPreviewLoadingId(rid);
    setPreviewErrors((prev) => {
      const next = { ...prev };
      delete next[rid];
      return next;
    });
    try {
      if (session.isMock && mockEngineRef.current) {
        const res = mockEngineRef.current.previewRecommendation(rid);
        if (res) {
          setPreviews((prev) => ({ ...prev, [rid]: res }));
        }
        return;
      }
      const res = await api.previewRecommendation(session.token, rid);
      setPreviews((prev) => ({ ...prev, [rid]: res }));
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to run impact preview.";
      setPreviewErrors((prev) => ({ ...prev, [rid]: msg }));
    } finally {
      setPreviewLoadingId((cur) => (cur === rid ? null : cur));
    }
  }

  async function handleAcceptRec(rec: DispatchRecommendation) {
    if (!session) return;
    if (session.isMock && mockEngineRef.current) {
      mockEngineRef.current.decideDispatch(rec.recommendation_id, "approve", "Approved in Admin UI");
      syncFromMock();
      showToast(`Dispatched ${rec.bus_count} bus(es) to ${rec.zone_name || "target corridor"}`);
      setTimeout(() => {
        mockEngineRef.current?.markRecommendationExecuted(rec.recommendation_id);
        syncFromMock();
      }, 2500);
      return;
    }
    await api.decideDispatch(session.token, rec.recommendation_id, {
      action: "approve",
      reason: "Approved via TransitPulse Admin",
    });
    setRecommendations((prev) =>
      prev.map((r) =>
        r.recommendation_id === rec.recommendation_id ? { ...r, status: "approved" } : r
      )
    );
    setBusesMoved((n) => n + (rec.bus_count || rec.bus_ids?.length || 1));
    showToast(`Dispatched ${rec.bus_count} bus(es) to ${rec.zone_name || "target corridor"}`);
    void loadLiveSnapshot(session.token).catch(() => {});
  }

  async function handleDeclineRec(rec: DispatchRecommendation, reason: string) {
    if (!session) return;
    if (session.isMock && mockEngineRef.current) {
      mockEngineRef.current.decideDispatch(rec.recommendation_id, "reject", reason);
      syncFromMock();
      showToast(`Declined recommendation (${reason})`);
      return;
    }
    await api.decideDispatch(session.token, rec.recommendation_id, {
      action: "reject",
      reason,
    });
    setRecommendations((prev) =>
      prev.map((r) =>
        r.recommendation_id === rec.recommendation_id ? { ...r, status: "rejected" } : r
      )
    );
    showToast(`Declined recommendation (${reason})`);
    void loadLiveSnapshot(session.token).catch(() => {});
  }

  async function handleResolveAnomaly(anomalyId: string) {
    if (!session) return;
    if (session.isMock && mockEngineRef.current) {
      mockEngineRef.current.resolveAnomaly(anomalyId);
      syncFromMock();
      showToast("Anomaly marked resolved");
      return;
    }
    await api.resolveAnomaly(session.token, anomalyId);
    setAnomalies((prev) =>
      prev.map((a) =>
        a.anomaly_id === anomalyId ? { ...a, resolved_at: new Date().toISOString() } : a
      )
    );
    showToast("Anomaly marked resolved");
  }

  async function handleDemoStart(scenarioName: string, speedFactor: number) {
    if (!session) return;
    setDemoBusy("start");
    try {
      if (session.isMock && mockEngineRef.current) {
        mockEngineRef.current.demoStart(scenarioName, speedFactor);
        syncFromMock();
      } else {
        const st = await api.demoStart(session.token, {
          scenario_name: scenarioName,
          speed_factor: speedFactor,
        });
        setDemoStatus(st);
        await loadLiveSnapshot(session.token);
      }
      showToast(`Started scenario: ${scenarioName}`);
    } finally {
      setDemoBusy(null);
    }
  }

  async function handleTriggerFair() {
    if (!session) return;
    setDemoBusy("fair");
    try {
      if (session.isMock && mockEngineRef.current) {
        mockEngineRef.current.demoTriggerFair();
        syncFromMock();
      } else {
        const st = await api.demoTriggerFair(session.token);
        setDemoStatus(st);
        await loadLiveSnapshot(session.token);
      }
      setSelectedZoneId("zone:basavanagudi");
      setSelectedStopId(null);
      showToast("Basavanagudi Fair surge triggered (Bull Temple 2 km radius)");
    } finally {
      setDemoBusy(null);
    }
  }

  async function handleSpeedChange(speedFactor: number) {
    if (!session) return;
    setDemoBusy("speed");
    try {
      if (session.isMock && mockEngineRef.current) {
        mockEngineRef.current.demoSetSpeed(speedFactor);
        syncFromMock();
      } else {
        const st = await api.demoSpeed(session.token, speedFactor);
        setDemoStatus(st);
      }
      showToast(`Playback speed set to ${speedFactor}×`);
    } finally {
      setDemoBusy(null);
    }
  }

  async function handleDemoReset() {
    if (!session) return;
    setDemoBusy("reset");
    try {
      if (session.isMock && mockEngineRef.current) {
        mockEngineRef.current.demoReset();
        syncFromMock();
      } else {
        const st = await api.demoReset(session.token);
        setDemoStatus(st);
        setBusesMoved(0);
        await loadLiveSnapshot(session.token);
      }
      setSelectedStopId(null);
      setSelectedRouteId(null);
      showToast("Simulation and runtime telemetry reset");
    } finally {
      setDemoBusy(null);
    }
  }

  function jumpToSection(sec: NavSection, domId: string) {
    setActiveNav(sec);
    const el = document.getElementById(domId);
    el?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  if (authLoading || !session) {
    return (
      <div className="min-h-screen bg-bg flex items-center justify-center p-6">
        <div className="w-full max-w-sm rounded-card border border-border bg-surface p-6 shadow-card space-y-3">
          <div className="h-4 w-36 animate-pulse rounded bg-surface-subtle" />
          <div className="h-3 w-56 animate-pulse rounded bg-surface-subtle" />
          <div className="h-24 animate-pulse rounded-lg bg-surface-subtle" />
        </div>
      </div>
    );
  }

  const navItems: Array<{ id: NavSection; domId: string; label: string; icon: React.ComponentType<{ className?: string }> }> = [
    { id: "overview", domId: "sec-overview", label: "Overview", icon: LayoutDashboard },
    { id: "map", domId: "sec-map", label: "Network Map", icon: MapIcon },
    { id: "recommendations", domId: "sec-recommendations", label: "Dispatches", icon: Sparkles },
    { id: "anomalies", domId: "sec-anomalies", label: "Anomalies", icon: AlertOctagon },
    { id: "flows", domId: "sec-flows", label: "Passenger Flow", icon: ArrowRightLeft },
  ];

  return (
    <div className="min-h-screen bg-bg flex flex-col lg:flex-row">
      {/* Left Navigation Sidebar */}
      <aside className="lg:w-56 lg:shrink-0 border-b lg:border-b-0 lg:border-r border-border bg-surface px-4 py-4 flex lg:flex-col justify-between gap-4">
        <div className="flex lg:flex-col items-center lg:items-stretch gap-6">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-accent text-white shrink-0">
              <Bus className="h-4 w-4" />
            </span>
            <div>
              <div className="text-sm font-semibold tracking-tight text-text leading-none">
                TransitPulse
              </div>
              <div className="text-[11px] text-muted mt-0.5">BMTC Operations</div>
            </div>
          </div>

          <nav aria-label="Dashboard sections" className="hidden sm:flex lg:flex-col gap-1">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = activeNav === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => jumpToSection(item.id, item.domId)}
                  className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium transition-colors text-left ${
                    active
                      ? "bg-accent-soft text-accent"
                      : "text-muted hover:bg-surface-subtle hover:text-text"
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        <div className="flex lg:flex-col items-center lg:items-stretch gap-3">
          <div className="hidden lg:block rounded-lg border border-border bg-surface-subtle/60 p-3 text-[11px] space-y-1">
            <div className="font-medium text-text">{session.display_name}</div>
            <div className="text-muted">Role: {session.role}</div>
          </div>
          <button
            type="button"
            onClick={() => {
              logout();
              router.replace("/login");
            }}
            className="inline-flex items-center justify-center gap-2 rounded-lg border border-border bg-surface px-3 py-2 text-xs font-medium text-muted hover:bg-surface-subtle hover:text-text"
          >
            <LogOut className="h-3.5 w-3.5" />
            <span>Sign out</span>
          </button>
        </div>
      </aside>

      {/* Main Canvas */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Top Bar */}
        <header className="border-b border-border bg-surface px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-base font-semibold tracking-tight text-text">
              Crowd &amp; Fleet Control Center
            </h1>
            <p className="text-xs text-muted">
              Dynamic fleet rebalancing across 24 BMTC pilot routes &amp; 646 stops
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            {toastMsg && (
              <div className="inline-flex items-center gap-1.5 rounded-full border border-accent/30 bg-accent-soft px-3 py-1 text-xs font-medium text-accent">
                <CheckCircle2 className="h-3.5 w-3.5" />
                <span>{toastMsg}</span>
              </div>
            )}

            <div className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-3 py-1 text-xs">
              <Radio
                className={`h-3.5 w-3.5 ${
                  wsStatus === "connected"
                    ? "text-severity-low"
                    : wsStatus === "connecting"
                    ? "text-severity-moderate"
                    : "text-muted"
                }`}
              />
              <span className="font-medium text-text">
                {session.isMock
                  ? "Mock Mode (Live Sim)"
                  : wsStatus === "connected"
                  ? "WebSocket Live"
                  : wsStatus === "connecting"
                  ? "Connecting WS..."
                  : "Polling Fallback"}
              </span>
            </div>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 space-y-5 max-w-[1600px] w-full mx-auto">
          {errorBanner && (
            <div
              role="alert"
              className="rounded-card border border-severity-critical/30 bg-severity-critical/5 px-4 py-3 text-xs text-severity-critical flex items-center justify-between gap-3"
            >
              <span>{errorBanner}</span>
              <button
                type="button"
                onClick={() => session && loadLiveSnapshot(session.token)}
                className="rounded-md border border-border bg-surface px-2.5 py-1 font-medium text-text hover:bg-surface-subtle"
              >
                Retry
              </button>
            </div>
          )}

          {/* (f) Demo Controls */}
          <DemoControlsBar
            status={demoStatus}
            busyAction={demoBusy}
            onStart={handleDemoStart}
            onTriggerFair={handleTriggerFair}
            onSpeedChange={handleSpeedChange}
            onReset={handleDemoReset}
          />

          {/* (a) Top KPI Strip */}
          <section id="sec-overview" aria-label="Network KPIs">
            <KpiStrip overview={overview} busesMoved={busesMoved} loading={initialLoading} />
          </section>

          {/* Row 1: Map (left) + Recommendations (right) */}
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-stretch">
            <div id="sec-map" className="xl:col-span-7 flex flex-col">
              <PilotNetworkMap
                stops={stops}
                routes={routes}
                buses={buses}
                selectedStopId={selectedStopId}
                selectedRouteId={selectedRouteId}
                selectedRouteDetail={selectedRouteDetail}
                fairActive={Boolean(demoStatus?.fair_triggered)}
                onSelectStop={setSelectedStopId}
                onSelectRoute={setSelectedRouteId}
              />
            </div>

            <div id="sec-recommendations" className="xl:col-span-5 flex flex-col">
              <RecommendationsPanel
                recommendations={recommendations}
                routes={routes}
                loading={initialLoading}
                previews={previews}
                previewLoadingId={previewLoadingId}
                previewErrors={previewErrors}
                onPreview={handlePreviewRec}
                onAccept={handleAcceptRec}
                onDecline={handleDeclineRec}
                onHighlightRoute={(rid) => {
                  setSelectedRouteId(rid);
                  setActiveNav("map");
                }}
              />
            </div>
          </div>

          {/* Row 2: CPI Trend & Forecast Chart (left) + Anomalies Feed (right) */}
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-stretch">
            <div className="xl:col-span-7 flex flex-col">
              <CpiForecastChart
                zones={PILOT_ZONES}
                selectedZoneId={selectedZoneId}
                onSelectZone={(z) => {
                  setSelectedZoneId(z);
                  setSelectedStopId(null);
                }}
                selectedStopName={selectedStop?.stop_name || null}
                onClearSelectedStop={() => setSelectedStopId(null)}
                data={chartData}
                modelName={liveForecast?.model_name || (session?.isMock ? "mock_trend" : null)}
                topDrivers={liveForecast?.top_drivers}
                loading={initialLoading}
              />
            </div>

            <div id="sec-anomalies" className="xl:col-span-5 flex flex-col">
              <AnomaliesFeed
                anomalies={anomalies}
                routes={routes}
                stops={stops}
                loading={initialLoading}
                onResolve={handleResolveAnomaly}
                onSelectStop={(sid) => {
                  setSelectedStopId(sid);
                  setActiveNav("map");
                }}
              />
            </div>
          </div>

          {/* Row 3: Passenger Flow Sankey (Origin -> Destination Zones) */}
          <div id="sec-flows">
            <PassengerFlowSankey
              flows={flows}
              windowMin={flowWindowMin}
              onWindowChange={setFlowWindowMin}
              fairActive={Boolean(demoStatus?.fair_triggered)}
              loading={initialLoading}
            />
          </div>

          <footer className="pt-2 pb-4 border-t border-border/70 flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted">
            <span className="inline-flex items-center gap-1.5">
              <Activity className="h-3.5 w-3.5 text-accent" />
              TransitPulse Admin · Fixed routes preserved · Privacy-first anonymous queues
            </span>
            <span>
              {demoStatus?.scenario_name
                ? `Scenario: ${demoStatus.scenario_name} (${demoStatus.speed_factor}×)`
                : "Ready"}
            </span>
          </footer>
        </main>
      </div>
    </div>
  );
}
