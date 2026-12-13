"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { MotionConfig } from "framer-motion";
import {
  Bus,
  LogOut,
  Moon,
  RefreshCw,
  Sun,
  Wifi,
  WifiOff,
  Wrench,
} from "lucide-react";
import {
  ApiError,
  ackDriverDispatch,
  fetchAuthMe,
  fetchDriverTripContext,
  fetchRouteDetail,
  loginDriver,
  postDriverBoarding,
} from "@/lib/api";
import { IS_MOCK_MODE, SESSION_STORAGE_KEY, THEME_STORAGE_KEY } from "@/lib/config";
import { mockGetRouteShortName, mockTriggerAdminMove } from "@/lib/mock";
import type {
  BusPositionUpdatedPayload,
  DispatchDecidedPayload,
  DriverAssignmentUpdatedPayload,
  DriverTripContext,
  LoginResponse,
  RouteDetail,
  StopCrowdUpdatedPayload,
  WsEnvelope,
} from "@/lib/types";
import { DriverWsClient, type WsConnectionStatus } from "@/lib/ws";
import { BoardingPanel } from "./BoardingPanel";
import {
  DispatchBanner,
  buildNoticeFromDispatch,
  type ReassignmentNotice,
} from "./DispatchBanner";
import { DriverLogin } from "./DriverLogin";
import { TripSkeleton } from "./TripSkeleton";
import { UpcomingStopsList } from "./UpcomingStopsList";

interface StoredSession {
  accessToken: string;
  driverId: string;
  displayName: string | null;
}

export function DriverConsole() {
  const [darkMode, setDarkMode] = useState(false);
  const [session, setSession] = useState<StoredSession | null>(null);
  const [bootstrapping, setBootstrapping] = useState(true);

  const [loginLoading, setLoginLoading] = useState(false);
  const [loginError, setLoginError] = useState<string | null>(null);

  const [tripContext, setTripContext] = useState<DriverTripContext | null>(null);
  const [tripLoading, setTripLoading] = useState(false);
  const [tripError, setTripError] = useState<string | null>(null);

  const [routesById, setRoutesById] = useState<Record<string, RouteDetail>>({});
  const routesCacheRef = useRef<Record<string, RouteDetail>>({});

  const [wsStatus, setWsStatus] = useState<WsConnectionStatus>(
    IS_MOCK_MODE ? "mock" : "disconnected"
  );
  const wsClientRef = useRef<DriverWsClient | null>(null);

  const [etaNextStopSec, setEtaNextStopSec] = useState<number | null>(null);

  const [boardingLoading, setBoardingLoading] = useState(false);
  const [boardingError, setBoardingError] = useState<string | null>(null);
  const [lastLoggedMsg, setLastLoggedMsg] = useState<string | null>(null);

  const [manualNotice, setManualNotice] = useState<ReassignmentNotice | null>(null);
  const [dismissedIds, setDismissedIds] = useState<Set<string>>(new Set());
  const [ackLoading, setAckLoading] = useState(false);
  const [ackError, setAckError] = useState<string | null>(null);

  // Sync theme with DOM & localStorage
  useEffect(() => {
    try {
      const savedTheme = localStorage.getItem(THEME_STORAGE_KEY);
      const isDark = savedTheme === "dark";
      setDarkMode(isDark);
      document.documentElement.setAttribute("data-theme", isDark ? "dark" : "light");
    } catch {
      // ignore storage failure
    }
  }, []);

  const toggleTheme = useCallback(() => {
    setDarkMode((prev) => {
      const next = !prev;
      document.documentElement.setAttribute("data-theme", next ? "dark" : "light");
      try {
        localStorage.setItem(THEME_STORAGE_KEY, next ? "dark" : "light");
      } catch {
        // ignore
      }
      return next;
    });
  }, []);

  const ensureRouteLoaded = useCallback(
    async (token: string, routeId: string | null | undefined) => {
      if (!routeId || routesCacheRef.current[routeId]) return;
      try {
        const detail = await fetchRouteDetail(token, routeId);
        routesCacheRef.current[routeId] = detail;
        setRoutesById((prev) => ({ ...prev, [routeId]: detail }));
      } catch {
        // non-fatal: fall back to route_id display
      }
    },
    []
  );

  const resolveRouteName = useCallback(
    (routeId: string | null | undefined): string => {
      if (!routeId) return "--";
      const cached = routesById[routeId];
      if (cached) return cached.route_short_name;
      if (IS_MOCK_MODE) return mockGetRouteShortName(routeId);
      return routeId.replace(/^BMTC:/, "");
    },
    [routesById]
  );

  const refreshTrip = useCallback(
    async (activeSession: StoredSession, quiet = false) => {
      if (!quiet) setTripLoading(true);
      try {
        const ctx = await fetchDriverTripContext(
          activeSession.accessToken,
          activeSession.driverId
        );
        setTripContext(ctx);
        setTripError(null);

        const routeIds = new Set<string>();
        if (ctx.assignment?.route_id) routeIds.add(ctx.assignment.route_id);
        if (ctx.bus.current_route_id) routeIds.add(ctx.bus.current_route_id);
        for (const d of ctx.active_dispatches) {
          if (d.route_id) routeIds.add(d.route_id);
          if (d.from_route_id) routeIds.add(d.from_route_id);
        }
        await Promise.all(
          Array.from(routeIds).map((rid) => ensureRouteLoaded(activeSession.accessToken, rid))
        );
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          try {
            localStorage.removeItem(SESSION_STORAGE_KEY);
          } catch {
            // ignore
          }
          setSession(null);
          setTripContext(null);
          return;
        }
        setTripError(
          err instanceof Error ? err.message : "Could not load your assigned trip."
        );
      } finally {
        if (!quiet) setTripLoading(false);
      }
    },
    [ensureRouteLoaded]
  );

  // Restore session on startup
  useEffect(() => {
    let cancelled = false;
    async function bootstrap() {
      try {
        const raw = localStorage.getItem(SESSION_STORAGE_KEY);
        if (!raw) {
          setBootstrapping(false);
          return;
        }
        const parsed = JSON.parse(raw) as StoredSession;
        if (!parsed?.accessToken) {
          setBootstrapping(false);
          return;
        }
        const me = await fetchAuthMe(parsed.accessToken);
        if (cancelled) return;
        const verified: StoredSession = {
          accessToken: parsed.accessToken,
          driverId: me.subject_id,
          displayName: me.display_name,
        };
        setSession(verified);
        await refreshTrip(verified);
      } catch {
        try {
          localStorage.removeItem(SESSION_STORAGE_KEY);
        } catch {
          // ignore
        }
      } finally {
        if (!cancelled) setBootstrapping(false);
      }
    }
    bootstrap();
    return () => {
      cancelled = true;
    };
  }, [refreshTrip]);

  // Handle incoming WebSocket domain events
  const handleWsEvent = useCallback(
    (envelope: WsEnvelope) => {
      if (!session) return;
      const { event_type, payload } = envelope;

      if (event_type === "bus.position.updated") {
        const p = payload as unknown as BusPositionUpdatedPayload;
        setEtaNextStopSec(p.eta_next_stop_sec ?? null);
        setTripContext((prev) => {
          if (!prev || prev.bus.bus_id !== p.bus_id) return prev;
          const cap = Math.max(1, p.capacity || prev.bus.capacity);
          return {
            ...prev,
            bus: {
              ...prev.bus,
              current_route_id: p.route_id ?? prev.bus.current_route_id,
              current_trip_id: p.trip_id ?? prev.bus.current_trip_id,
              lat: p.lat,
              lon: p.lon,
              speed_kmh: p.speed_kmh,
              heading_deg: p.heading_deg,
              next_stop_id: p.next_stop_id ?? prev.bus.next_stop_id,
              onboard_count: p.onboard_count,
              capacity: cap,
              load_factor_pct: Math.round((p.onboard_count / cap) * 1000) / 10,
              ts: envelope.ts,
            },
          };
        });
      } else if (event_type === "stop.crowd.updated") {
        const p = payload as unknown as StopCrowdUpdatedPayload;
        setTripContext((prev) => {
          if (!prev) return prev;
          const idx = prev.upcoming_stops.findIndex((s) => s.stop_id === p.stop_id);
          if (idx === -1) return prev;
          const updatedStops = [...prev.upcoming_stops];
          updatedStops[idx] = {
            ...updatedStops[idx],
            waiting: p.waiting,
            cpi: p.cpi,
            priority_breakdown: p.priority_breakdown || updatedStops[idx].priority_breakdown,
          };
          return { ...prev, upcoming_stops: updatedStops };
        });
      } else if (event_type === "dispatch.decided") {
        const p = payload as unknown as DispatchDecidedPayload;
        if (p.action === "approve" || p.action === "override" || p.action === "manual_dispatch") {
          void ensureRouteLoaded(session.accessToken, p.target_route_id);
          void ensureRouteLoaded(session.accessToken, p.from_route_id);
          if (!p.recommendation_id) {
            setManualNotice({
              recommendationId: null,
              fromRouteLabel: p.from_route_id ? resolveRouteName(p.from_route_id) : null,
              toRouteLabel: resolveRouteName(p.target_route_id),
              zoneName: null,
              summary: `Manual reassignment to Route ${resolveRouteName(p.target_route_id)}`,
              reason: p.reason,
              status: "pending_ack",
            });
          }
          void refreshTrip(session, true);
        }
      } else if (event_type === "driver.assignment.updated") {
        const p = payload as unknown as DriverAssignmentUpdatedPayload;
        void ensureRouteLoaded(session.accessToken, p.route_id);
        setLastLoggedMsg(null);
        if (p.reason === "dispatch_approved" || p.reason === "manual_dispatch") {
          setManualNotice((existing) =>
            existing || {
              recommendationId: null,
              fromRouteLabel: null,
              toRouteLabel: resolveRouteName(p.route_id),
              zoneName: null,
              summary: `Assigned to Route ${resolveRouteName(p.route_id)}`,
              reason: "Dispatch order received from operations control.",
              status: "pending_ack",
            }
          );
        }
        void refreshTrip(session, true);
      } else if (event_type === "sensor.count.recorded") {
        void refreshTrip(session, true);
      }
    },
    [ensureRouteLoaded, refreshTrip, resolveRouteName, session]
  );

  // Connect WebSocket when authenticated
  useEffect(() => {
    if (!session) {
      wsClientRef.current?.disconnect();
      wsClientRef.current = null;
      return;
    }

    const client = new DriverWsClient(session.accessToken, {
      onStatusChange: setWsStatus,
      onEvent: handleWsEvent,
    });
    wsClientRef.current = client;
    client.connect();

    return () => {
      client.disconnect();
      if (wsClientRef.current === client) wsClientRef.current = null;
    };
  }, [session, handleWsEvent]);

  // Keep WS subscriptions synced with assigned driver/bus/route/upcoming stops
  const subKey = useMemo(() => {
    if (!session || !tripContext) return "";
    const routeId = tripContext.assignment?.route_id || tripContext.bus.current_route_id;
    const stopChannels = tripContext.upcoming_stops.slice(0, 12).map((s) => `stop:${s.stop_id}`);
    return [
      `driver:${session.driverId}`,
      `bus:${tripContext.bus.bus_id}`,
      routeId ? `route:${routeId}` : "",
      ...stopChannels,
    ]
      .filter(Boolean)
      .join("|");
  }, [session, tripContext]);

  useEffect(() => {
    if (!subKey || !wsClientRef.current) return;
    wsClientRef.current.updateSubscriptions(subKey.split("|"));
  }, [subKey]);

  // Periodic fallback refresh (keeps counts fresh even without WS in mock/reconnecting)
  useEffect(() => {
    if (!session) return;
    const intervalMs = wsStatus === "live" ? 15_000 : 8_000;
    const timer = setInterval(() => {
      void refreshTrip(session, true);
    }, intervalMs);
    return () => clearInterval(timer);
  }, [session, wsStatus, refreshTrip]);

  async function handleLogin(username: string, password: string) {
    setLoginLoading(true);
    setLoginError(null);
    try {
      const res: LoginResponse = await loginDriver(username, password);
      const nextSession: StoredSession = {
        accessToken: res.access_token,
        driverId: res.subject_id,
        displayName: res.display_name,
      };
      try {
        localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(nextSession));
      } catch {
        // ignore
      }
      setSession(nextSession);
      setDismissedIds(new Set());
      setManualNotice(null);
      await refreshTrip(nextSession);
    } catch (err) {
      setLoginError(
        err instanceof Error ? err.message : "Sign-in failed. Verify driver username and password."
      );
    } finally {
      setLoginLoading(false);
    }
  }

  function handleSignOut() {
    wsClientRef.current?.disconnect();
    try {
      localStorage.removeItem(SESSION_STORAGE_KEY);
    } catch {
      // ignore
    }
    setSession(null);
    setTripContext(null);
    setManualNotice(null);
    setLastLoggedMsg(null);
    setBoardingError(null);
    setAckError(null);
  }

  async function handleSubmitBoarding(
    stopId: string,
    boarded: number,
    alighted: number
  ): Promise<boolean> {
    if (!session || !tripContext) return false;
    setBoardingLoading(true);
    setBoardingError(null);
    try {
      const res = await postDriverBoarding(session.accessToken, {
        bus_id: tripContext.bus.bus_id,
        stop_id: stopId,
        boarded,
        alighted,
        served_request_ids: [],
      });
      const stopName =
        tripContext.upcoming_stops.find((s) => s.stop_id === stopId)?.stop_name || stopId;
      setLastLoggedMsg(
        `Logged +${boarded} / -${alighted} at ${stopName} · Onboard ${res.onboard_count}`
      );
      await refreshTrip(session, true);
      return true;
    } catch (err) {
      setBoardingError(
        err instanceof Error ? err.message : "Could not record boarding count."
      );
      return false;
    } finally {
      setBoardingLoading(false);
    }
  }

  // Derive active dispatch banner notice
  const activeBannerNotice: ReassignmentNotice | null = useMemo(() => {
    if (!tripContext) return manualNotice;
    const pendingRec = tripContext.active_dispatches.find((d) => d.status === "approved");
    if (pendingRec) {
      return buildNoticeFromDispatch(pendingRec, resolveRouteName);
    }
    const recentExecuted = tripContext.active_dispatches.find(
      (d) => d.status === "executed" && !dismissedIds.has(d.recommendation_id)
    );
    if (recentExecuted) {
      return buildNoticeFromDispatch(recentExecuted, resolveRouteName);
    }
    return manualNotice;
  }, [tripContext, manualNotice, dismissedIds, resolveRouteName]);

  async function handleAcknowledge(recommendationId: string) {
    if (!session) return;
    setAckLoading(true);
    setAckError(null);
    try {
      await ackDriverDispatch(session.accessToken, recommendationId);
      setManualNotice(null);
      await refreshTrip(session, true);
    } catch (err) {
      setAckError(
        err instanceof Error ? err.message : "Could not acknowledge dispatch move."
      );
    } finally {
      setAckLoading(false);
    }
  }

  function handleDismissBanner() {
    if (activeBannerNotice?.recommendationId) {
      setDismissedIds((prev) => {
        const next = new Set(prev);
        next.add(activeBannerNotice.recommendationId!);
        return next;
      });
    }
    setManualNotice(null);
  }

  function handleMockTriggerMove() {
    if (!session || !IS_MOCK_MODE) return;
    mockTriggerAdminMove(session.driverId);
    setDismissedIds(new Set());
    setManualNotice(null);
    setLastLoggedMsg(null);
    void refreshTrip(session, true);
  }

  const assignedRouteId =
    tripContext?.assignment?.route_id || tripContext?.bus.current_route_id || null;
  const routeDetail = assignedRouteId ? routesById[assignedRouteId] : undefined;
  const routeShort = routeDetail?.route_short_name || resolveRouteName(assignedRouteId);
  const routeLong = routeDetail?.route_long_name || null;
  const tripId =
    tripContext?.assignment?.trip_id || tripContext?.bus.current_trip_id || "Active Duty";

  return (
    <MotionConfig reducedMotion="user">
      {bootstrapping ? (
        <main className="min-h-screen bg-bg pt-4">
          <TripSkeleton />
        </main>
      ) : !session ? (
        <DriverLogin
          onSubmit={handleLogin}
          error={loginError}
          loading={loginLoading}
          darkMode={darkMode}
          onToggleTheme={toggleTheme}
        />
      ) : (
        <div className="min-h-screen bg-bg pb-10">
          {/* Top Glanceable Duty Header (Assigned Route & Bus ONLY) */}
          <header className="sticky top-0 z-20 border-b border-border bg-surface/95 backdrop-blur">
            <div className="mx-auto flex max-w-lg items-center justify-between gap-2 px-4 py-3">
              <div className="min-w-0 flex items-center gap-2.5">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent text-white">
                  <Bus className="h-5 w-5" aria-hidden="true" />
                </div>
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="shrink-0 whitespace-nowrap rounded-md bg-accent-soft px-2 py-0.5 text-sm font-bold text-accent">
                      {routeShort}
                    </span>
                    <span className="truncate text-sm font-semibold text-text">
                      {tripContext?.bus.bus_id || "Assigned Bus"}
                    </span>
                  </div>
                  <p className="mt-0.5 truncate text-xs text-muted">
                    {routeLong || `Trip: ${tripId}`}
                  </p>
                </div>
              </div>

              <div className="flex shrink-0 items-center gap-1">
                <span
                  className={`inline-flex items-center gap-1 rounded-full border px-2 py-1 text-[11px] font-medium ${
                    wsStatus === "live"
                      ? "border-severity-low/30 bg-severity-low/10 text-severity-low"
                      : wsStatus === "mock"
                      ? "border-info/30 bg-info/10 text-info"
                      : "border-severity-moderate/35 bg-severity-moderate/10 text-severity-moderate"
                  }`}
                  title={`Connection status: ${wsStatus}`}
                >
                  {wsStatus === "live" || wsStatus === "mock" ? (
                    <Wifi className="h-3 w-3" aria-hidden="true" />
                  ) : (
                    <WifiOff className="h-3 w-3" aria-hidden="true" />
                  )}
                  <span className="capitalize">{wsStatus}</span>
                </span>

                <button
                  type="button"
                  onClick={() => void refreshTrip(session)}
                  className="flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-surface text-muted hover:text-text"
                  aria-label="Refresh trip state"
                  title="Refresh"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${tripLoading ? "animate-spin" : ""}`} />
                </button>

                <button
                  type="button"
                  onClick={toggleTheme}
                  className="flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-surface text-muted hover:text-text"
                  aria-label={darkMode ? "Switch to light theme" : "Switch to soft dark theme"}
                  title={darkMode ? "Light mode" : "Night shift mode"}
                >
                  {darkMode ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
                </button>

                <button
                  type="button"
                  onClick={handleSignOut}
                  className="flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-surface text-muted hover:text-severity-critical"
                  aria-label="Sign out"
                  title="Sign out"
                >
                  <LogOut className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          </header>

          <main className="mx-auto w-full max-w-lg space-y-4 px-4 pt-4">
            {tripLoading && !tripContext ? (
              <TripSkeleton />
            ) : tripError && !tripContext ? (
              <div className="rounded-card border border-severity-critical/35 bg-surface p-6 text-center shadow-card">
                <p className="text-base font-semibold text-text">
                  Unable to load your assigned trip
                </p>
                <p className="mt-1 text-sm text-muted">{tripError}</p>
                <button
                  type="button"
                  onClick={() => void refreshTrip(session)}
                  className="mt-4 inline-flex min-h-[44px] items-center justify-center rounded-xl bg-accent px-5 text-sm font-semibold text-white hover:bg-accent-hover"
                >
                  Try Again
                </button>
              </div>
            ) : tripContext ? (
              <>
                {/* Current Trip Summary Strip */}
                <div className="flex items-center justify-between rounded-card border border-border bg-surface px-4 py-2.5 text-xs text-muted shadow-card">
                  <span>
                    Driver: <strong className="text-text">{session.displayName || session.driverId}</strong>
                  </span>
                  <span className="truncate pl-2 tabular-nums">
                    Trip: <strong className="text-text">{tripId}</strong>
                  </span>
                </div>

                {/* Admin Dispatch / Reassignment Banner */}
                <DispatchBanner
                  notice={activeBannerNotice}
                  ackLoading={ackLoading}
                  ackError={ackError}
                  onAcknowledge={handleAcknowledge}
                  onDismiss={handleDismissBanner}
                />

                {/* Boarding Count & Onboard Load */}
                <BoardingPanel
                  bus={tripContext.bus}
                  upcomingStops={tripContext.upcoming_stops}
                  submitting={boardingLoading}
                  lastLoggedMsg={lastLoggedMsg}
                  error={boardingError}
                  onSubmitBoarding={handleSubmitBoarding}
                />

                {/* Assigned Route Next Stops & Crowd Levels */}
                <UpcomingStopsList
                  stops={tripContext.upcoming_stops}
                  nextStopId={tripContext.bus.next_stop_id}
                  etaNextStopSec={etaNextStopSec}
                />

                {/* Mock-only helper controls for standalone demos */}
                {IS_MOCK_MODE && (
                  <div className="rounded-card border border-dashed border-border bg-surface-subtle p-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 text-xs font-medium text-muted">
                        <Wrench className="h-3.5 w-3.5" aria-hidden="true" />
                        Demo Mock Controls
                      </span>
                      <button
                        type="button"
                        onClick={handleMockTriggerMove}
                        className="rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-semibold text-accent hover:border-accent"
                      >
                        Simulate Admin Reassignment
                      </button>
                    </div>
                  </div>
                )}
              </>
            ) : null}
          </main>
        </div>
      )}
    </MotionConfig>
  );
}

