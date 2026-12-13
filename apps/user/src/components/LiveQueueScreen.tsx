"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";
import { AlertCircle, Bus, CheckCircle2, Clock, MapPin, Radio, Users } from "lucide-react";
import { getQueueRequest, getStopCrowd, getStopEtas } from "@/lib/apiClient";
import {
  PRIORITY_OPTIONS,
  type BusArrivalEta,
  type CrowdSnapshot,
  type QueueRequestView,
  type StopCrowdUpdatedPayload,
  type StopWithCrowd,
} from "@/lib/contracts";
import { formatEtaLabel, formatWaitClock } from "@/lib/severity";
import { useUserWs } from "@/lib/useUserWs";
import { CrowdBadge } from "./CrowdBadge";

interface LiveQueueScreenProps {
  token: string;
  mockMode: boolean;
  stop: StopWithCrowd;
  initialRequest: QueueRequestView;
  leaving: boolean;
  error: string | null;
  onLeaveQueue: () => void;
  onStartNewTrip: () => void;
}

export function LiveQueueScreen({
  token,
  mockMode,
  stop,
  initialRequest,
  leaving,
  error,
  onLeaveQueue,
  onStartNewTrip,
}: LiveQueueScreenProps) {
  const [request, setRequest] = useState<QueueRequestView>(initialRequest);
  const [crowd, setCrowd] = useState<CrowdSnapshot | null>(stop.latest_crowd ?? null);
  const [etas, setEtas] = useState<BusArrivalEta[]>([]);
  const [etaLoading, setEtaLoading] = useState(true);
  const [confirmLeave, setConfirmLeave] = useState(false);

  // Monotonic wait timer: anchored to wall clock so server clock lag or partial WS events never reset it backward
  const initialWaitRounded = Math.max(0, Math.round(initialRequest.wait_sec ?? 0));
  const wallAnchorRef = useRef<{ requestId: string; baseWaitSec: number; wallMs: number }>({
    requestId: initialRequest.request_id,
    baseWaitSec: initialWaitRounded,
    wallMs: Date.now(),
  });
  const createdAtRef = useRef<string>(initialRequest.created_at);
  const [liveWaitSec, setLiveWaitSec] = useState<number>(initialWaitRounded);

  const syncWaitTimer = useCallback(
    (incoming: { request_id?: string; wait_sec?: number }, forceReset = false) => {
      const nowMs = Date.now();
      const serverWait =
        typeof incoming.wait_sec === "number" && Number.isFinite(incoming.wait_sec)
          ? Math.max(0, Math.round(incoming.wait_sec))
          : null;

      if (forceReset || (incoming.request_id && incoming.request_id !== wallAnchorRef.current.requestId)) {
        const base = serverWait ?? 0;
        wallAnchorRef.current = {
          requestId: incoming.request_id || wallAnchorRef.current.requestId,
          baseWaitSec: base,
          wallMs: nowMs,
        };
        setLiveWaitSec(base);
        return;
      }

      const currentElapsed =
        wallAnchorRef.current.baseWaitSec +
        Math.max(0, Math.floor((nowMs - wallAnchorRef.current.wallMs) / 1000));

      if (serverWait !== null && serverWait > currentElapsed) {
        wallAnchorRef.current = {
          ...wallAnchorRef.current,
          baseWaitSec: serverWait,
          wallMs: nowMs,
        };
        setLiveWaitSec(serverWait);
      } else {
        setLiveWaitSec((prev) => Math.max(prev, currentElapsed));
      }
    },
    [],
  );

  useEffect(() => {
    const isNewRequest = initialRequest.request_id !== wallAnchorRef.current.requestId;
    createdAtRef.current = initialRequest.created_at;
    setRequest(initialRequest);
    syncWaitTimer(initialRequest, isNewRequest);
  }, [initialRequest, syncWaitTimer]);

  useEffect(() => {
    if (request.status !== "waiting" && request.status !== "bypassed") return;
    const tick = () => {
      const elapsed =
        wallAnchorRef.current.baseWaitSec +
        Math.max(0, Math.floor((Date.now() - wallAnchorRef.current.wallMs) / 1000));
      setLiveWaitSec((prev) => Math.max(prev, elapsed));
    };
    const id = setInterval(tick, 500);
    return () => clearInterval(id);
  }, [request.status]);

  const refreshEtas = useCallback(async () => {
    try {
      const next = await getStopEtas(stop.stop_id, token, mockMode, createdAtRef.current);
      setEtas(next);
    } catch {
      // keep previous ETAs on transient failure
    } finally {
      setEtaLoading(false);
    }
  }, [stop.stop_id, token, mockMode]);

  const syncAll = useCallback(async () => {
    try {
      const [reqView, crowdResp, arrivalList] = await Promise.all([
        getQueueRequest(request.request_id, token, mockMode),
        getStopCrowd(stop.stop_id, token, mockMode),
        getStopEtas(stop.stop_id, token, mockMode, createdAtRef.current),
      ]);
      setRequest((prev) => ({ ...prev, ...reqView }));
      syncWaitTimer(reqView);
      setCrowd(crowdResp.current);
      setEtas(arrivalList);
      setEtaLoading(false);
    } catch {
      setEtaLoading(false);
    }
  }, [request.request_id, stop.stop_id, token, mockMode, syncWaitTimer]);

  useEffect(() => {
    void syncAll();
    const intervalMs = mockMode ? 2000 : 8000;
    const id = setInterval(() => {
      void syncAll();
    }, intervalMs);
    return () => clearInterval(id);
  }, [syncAll, mockMode]);

  const handleStopCrowdWs = useCallback((payload: StopCrowdUpdatedPayload) => {
    setCrowd(payload);
  }, []);

  const handleQueueRequestWs = useCallback(
    (payload: QueueRequestView) => {
      setRequest((prev) => ({
        ...prev,
        ...payload,
        queue_rank: payload.queue_rank !== undefined ? payload.queue_rank : prev.queue_rank,
        wait_sec: typeof payload.wait_sec === "number" ? payload.wait_sec : prev.wait_sec,
      }));
      syncWaitTimer(payload);
    },
    [syncWaitTimer],
  );

  const wsStatus = useUserWs({
    token,
    stopId: stop.stop_id,
    requestId: request.request_id,
    mockMode,
    onStopCrowdUpdated: handleStopCrowdWs,
    onQueueRequestUpdated: handleQueueRequestWs,
    onBusApproaching: refreshEtas,
  });

  const priorityLabel =
    PRIORITY_OPTIONS.find((p) => p.id === request.priority_class)?.label ?? request.priority_class;
  const nextBus = etas[0] ?? null;
  const nextEtaSec = nextBus?.eta_sec ?? request.next_bus_eta_sec ?? null;
  const isWaiting = request.status === "waiting" || request.status === "bypassed";
  const isServed = request.status === "served" || request.status === "boarding";

  const connectionLabel =
    wsStatus === "connected"
      ? "Live updates"
      : wsStatus === "mock"
        ? "Demo live mode"
        : "Syncing";

  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -8 }}
      transition={{ duration: 0.2, ease: "easeOut" }}
      className="flex flex-1 flex-col"
    >
      <header className="border-b border-border bg-bg px-4 pb-3 pt-4">
        <div className="flex items-center justify-between gap-2">
          <div className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-2.5 py-1 text-xs font-medium text-muted">
            <Radio
              size={12}
              className={
                wsStatus === "connected"
                  ? "animate-calm-pulse text-severity-low"
                  : wsStatus === "mock"
                    ? "text-info"
                    : "text-muted"
              }
              aria-hidden="true"
            />
            <span>{connectionLabel}</span>
          </div>
          <span className="rounded-full border border-border bg-surface px-2.5 py-1 text-xs font-medium text-text">
            {priorityLabel}
          </span>
        </div>

        <div className="mt-2.5 flex items-start gap-2">
          <MapPin size={18} className="mt-0.5 shrink-0 text-accent" aria-hidden="true" />
          <div className="min-w-0">
            <h1 className="text-lg font-semibold leading-snug text-text">{stop.stop_name}</h1>
            <p className="text-xs text-muted">{stop.ward || "Bengaluru BMTC Stop"}</p>
          </div>
        </div>
      </header>

      <div className="flex-1 space-y-4 px-4 py-4 pb-28">
        {request.status === "bypassed" ? (
          <div
            role="status"
            className="flex items-start gap-2.5 rounded-card border border-[#E8D9B0] bg-[#FBF6EA] p-3.5 text-xs text-[#846722]"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
            <div>
              <p className="font-semibold">
                Previous bus was full (bypassed {request.bypass_count}×)
              </p>
              <p className="mt-0.5">
                You remain in the queue and your priority score continues rising for the next bus.
              </p>
            </div>
          </div>
        ) : null}

        {isServed ? (
          <section className="rounded-card border border-[#C9DFD0] bg-[#EEF5F0] p-6 text-center shadow-soft space-y-3">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-severity-low text-white">
              <CheckCircle2 size={24} aria-hidden="true" />
            </div>
            <h2 className="text-xl font-semibold text-[#2E4F3B]">You are boarding now</h2>
            <p className="text-sm text-[#3D634C]">
              {request.served_by_bus_id
                ? `Boarded ${request.served_by_bus_id} after waiting ${formatWaitClock(liveWaitSec)}.`
                : `Boarded after waiting ${formatWaitClock(liveWaitSec)}.`}
            </p>
          </section>
        ) : (
          <section
            aria-label="Queue position and wait timer"
            className="rounded-card border border-border bg-surface p-5 shadow-soft"
          >
            <div className="grid grid-cols-2 divide-x divide-border">
              <div className="pr-4">
                <p className="text-xs font-medium uppercase tracking-wide text-muted">
                  Queue position
                </p>
                <p className="mt-1.5 text-4xl font-semibold tracking-tight text-accent tabular-nums">
                  {request.queue_rank != null ? `#${request.queue_rank}` : "—"}
                </p>
                <p className="mt-1.5 text-xs text-muted">
                  Score {request.priority_score.toFixed(2)}
                </p>
              </div>

              <div className="pl-4">
                <p className="flex items-center gap-1 text-xs font-medium uppercase tracking-wide text-muted">
                  <Clock size={12} aria-hidden="true" />
                  <span>Wait timer</span>
                </p>
                <p
                  className="mt-1.5 text-4xl font-semibold tracking-tight text-text tabular-nums"
                  aria-live="off"
                >
                  {formatWaitClock(liveWaitSec)}
                </p>
                <p className="mt-1.5 text-xs text-muted">Minutes : seconds</p>
              </div>
            </div>
          </section>
        )}

        <section
          aria-label="Next bus arrival"
          className="rounded-card border border-border bg-surface p-4 shadow-soft space-y-3"
        >
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-1.5 text-sm font-semibold text-text">
              <Bus size={16} className="text-accent" aria-hidden="true" />
              <span>Next bus ETA</span>
            </h2>
            {nextBus ? (
              <span className="rounded-control bg-accent-soft px-2.5 py-1 text-xs font-semibold text-accent">
                Route {nextBus.route_short_name}
              </span>
            ) : null}
          </div>

          {etaLoading ? (
            <div className="h-14 animate-pulse rounded-control bg-bg" />
          ) : nextBus ? (
            <div className="space-y-2.5">
              <div className="flex items-center justify-between rounded-control border border-border bg-bg px-3.5 py-3">
                <div>
                  <p className="text-2xl font-semibold text-text tabular-nums">
                    {formatEtaLabel(nextEtaSec)}
                  </p>
                  <p className="text-xs text-muted">
                    {nextBus.bus_id} · {nextBus.onboard_count}/{nextBus.capacity} onboard
                  </p>
                </div>
                <CrowdBadge band={nextBus.crowd_band} size="sm" />
              </div>

              {etas.slice(1, 3).map((bus) => (
                <div
                  key={bus.bus_id}
                  className="flex items-center justify-between px-1 text-xs text-muted"
                >
                  <span>
                    Route <strong className="font-medium text-text">{bus.route_short_name}</strong>{" "}
                    · {bus.onboard_count}/{bus.capacity} onboard
                  </span>
                  <span className="font-medium text-text tabular-nums">
                    {formatEtaLabel(bus.eta_sec)}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <div className="rounded-control border border-border bg-bg px-3.5 py-3 text-xs text-muted">
              {nextEtaSec != null
                ? `Estimated arrival in ${formatEtaLabel(nextEtaSec)}.`
                : "No live bus arrivals reported yet for this stop."}
            </div>
          )}
        </section>

        <section
          aria-label="Stop crowd level"
          className="rounded-card border border-border bg-surface p-4 shadow-soft space-y-3"
        >
          <div className="flex items-center justify-between gap-2">
            <h2 className="flex items-center gap-1.5 text-sm font-semibold text-text">
              <Users size={16} className="text-accent" aria-hidden="true" />
              <span>Stop crowd level</span>
            </h2>
            <CrowdBadge cpi={crowd?.cpi ?? 0} size="md" />
          </div>

          <div className="grid grid-cols-3 gap-2 rounded-control border border-border bg-bg p-3 text-center">
            <div>
              <p className="text-base font-semibold text-text tabular-nums">
                {crowd?.waiting ?? 0}
              </p>
              <p className="text-[11px] text-muted">Waiting</p>
            </div>
            <div>
              <p className="text-base font-semibold text-text tabular-nums">
                {crowd?.unserved ?? 0}
              </p>
              <p className="text-[11px] text-muted">Bypassed</p>
            </div>
            <div>
              <p className="text-base font-semibold text-text tabular-nums">
                {Math.round(crowd?.cpi ?? 0)}
              </p>
              <p className="text-[11px] text-muted">CPI / 100</p>
            </div>
          </div>
        </section>

        {error ? (
          <div
            role="alert"
            className="rounded-card border border-[#E4BEB9] bg-[#FAEEED] p-4 text-sm text-[#852D27]"
          >
            {error}
          </div>
        ) : null}
      </div>

      <div className="sticky bottom-0 border-t border-border bg-bg/95 px-4 py-3 backdrop-blur-sm">
        {isServed || !isWaiting ? (
          <button
            type="button"
            onClick={onStartNewTrip}
            className="flex min-h-[54px] w-full items-center justify-center rounded-control bg-accent px-5 text-base font-medium text-white shadow-soft transition-colors hover:bg-accent-hover"
          >
            Choose another stop
          </button>
        ) : confirmLeave ? (
          <div className="space-y-2.5">
            <p className="text-center text-xs font-medium text-text">
              Leave the queue at {stop.stop_name}? Your wait timer will reset.
            </p>
            <div className="grid grid-cols-2 gap-2.5">
              <button
                type="button"
                onClick={() => setConfirmLeave(false)}
                disabled={leaving}
                className="min-h-[50px] rounded-control border border-border bg-surface px-4 text-sm font-medium text-text shadow-soft transition-colors hover:bg-bg"
              >
                Stay in queue
              </button>
              <button
                type="button"
                onClick={onLeaveQueue}
                disabled={leaving}
                className="min-h-[50px] rounded-control bg-severity-critical px-4 text-sm font-medium text-white shadow-soft transition-opacity hover:opacity-95 disabled:opacity-60"
              >
                {leaving ? "Leaving..." : "Confirm leave"}
              </button>
            </div>
          </div>
        ) : (
          <button
            type="button"
            onClick={() => setConfirmLeave(true)}
            className="flex min-h-[54px] w-full items-center justify-center rounded-control border border-[#D8A59E] bg-[#FAEEED] px-5 text-base font-medium text-[#852D27] shadow-soft transition-colors hover:bg-[#F5E2E0]"
          >
            Leave queue
          </button>
        )}
      </div>
    </motion.div>
  );
}
