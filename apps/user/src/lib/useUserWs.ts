"use client";

import { useEffect, useRef, useState } from "react";
import { getUserWsUrl, isMockEnvEnabled } from "./config";
import type {
  QueueRequestView,
  StopCrowdUpdatedPayload,
  WsEnvelope,
} from "./contracts";

export type WsConnectionState = "idle" | "connecting" | "connected" | "reconnecting" | "mock";

interface UseUserWsOptions {
  token: string | null;
  stopId: string | null;
  requestId: string | null;
  mockMode: boolean;
  onStopCrowdUpdated?: (payload: StopCrowdUpdatedPayload) => void;
  onQueueRequestUpdated?: (payload: QueueRequestView) => void;
  onBusApproaching?: () => void;
}

export function useUserWs({
  token,
  stopId,
  requestId,
  mockMode,
  onStopCrowdUpdated,
  onQueueRequestUpdated,
  onBusApproaching,
}: UseUserWsOptions): WsConnectionState {
  const [status, setStatus] = useState<WsConnectionState>("idle");
  const callbacksRef = useRef({
    onStopCrowdUpdated,
    onQueueRequestUpdated,
    onBusApproaching,
  });
  callbacksRef.current = {
    onStopCrowdUpdated,
    onQueueRequestUpdated,
    onBusApproaching,
  };

  useEffect(() => {
    if (mockMode || isMockEnvEnabled()) {
      setStatus("mock");
      return;
    }
    if (!token || (!stopId && !requestId)) {
      setStatus("idle");
      return;
    }

    let cancelled = false;
    let ws: WebSocket | null = null;
    let pingTimer: ReturnType<typeof setInterval> | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let attempt = 0;

    const sendSubscribe = (socket: WebSocket) => {
      const channels: string[] = [];
      if (stopId) channels.push(`stop:${stopId}`);
      if (requestId) channels.push(`request:${requestId}`);
      if (channels.length === 0) return;
      const frame: WsEnvelope<{ channels: string[] }> = {
        event_id: crypto.randomUUID(),
        event_type: "client.subscribe",
        version: "1.0",
        ts: new Date().toISOString(),
        source: "user_app",
        payload: { channels },
      };
      socket.send(JSON.stringify(frame));
    };

    const connect = () => {
      if (cancelled) return;
      setStatus(attempt === 0 ? "connecting" : "reconnecting");
      try {
        ws = new WebSocket(getUserWsUrl(token));
      } catch {
        scheduleReconnect();
        return;
      }

      ws.onopen = () => {
        if (cancelled || !ws) return;
        attempt = 0;
        setStatus("connected");
        sendSubscribe(ws);

        pingTimer = setInterval(() => {
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(
              JSON.stringify({
                event_id: crypto.randomUUID(),
                event_type: "system.ping",
                version: "1.0",
                ts: new Date().toISOString(),
                source: "user_app",
                payload: {},
              }),
            );
          }
        }, 25000);
      };

      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data) as WsEnvelope;
          if (msg.event_type === "stop.crowd.updated") {
            const payload = msg.payload as unknown as StopCrowdUpdatedPayload;
            if (!stopId || payload.stop_id === stopId) {
              callbacksRef.current.onStopCrowdUpdated?.(payload);
            }
          } else if (
            msg.event_type === "queue.request.updated" ||
            msg.event_type === "queue.request.created"
          ) {
            const payload = msg.payload as unknown as QueueRequestView;
            if (!requestId || payload.request_id === requestId) {
              callbacksRef.current.onQueueRequestUpdated?.(payload);
            }
          } else if (msg.event_type === "bus.position.updated") {
            callbacksRef.current.onBusApproaching?.();
          }
        } catch {
          // ignore malformed messages
        }
      };

      ws.onerror = () => {
        ws?.close();
      };

      ws.onclose = () => {
        if (pingTimer) {
          clearInterval(pingTimer);
          pingTimer = null;
        }
        if (!cancelled) {
          scheduleReconnect();
        }
      };
    };

    const scheduleReconnect = () => {
      if (cancelled) return;
      attempt += 1;
      setStatus("reconnecting");
      const delayMs = Math.min(10000, 1500 * attempt);
      reconnectTimer = setTimeout(connect, delayMs);
    };

    connect();

    return () => {
      cancelled = true;
      if (pingTimer) clearInterval(pingTimer);
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (ws) {
        ws.onopen = null;
        ws.onmessage = null;
        ws.onerror = null;
        ws.onclose = null;
        ws.close();
      }
    };
  }, [token, stopId, requestId, mockMode]);

  return status;
}
