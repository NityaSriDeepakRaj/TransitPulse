import { IS_MOCK_MODE, getWsUrl } from "./config";
import type { WsEnvelope } from "./types";

export type WsConnectionStatus = "connecting" | "live" | "reconnecting" | "mock" | "disconnected";

export interface DriverWsCallbacks {
  onStatusChange: (status: WsConnectionStatus) => void;
  onEvent: (envelope: WsEnvelope) => void;
}

function makeClientEnvelope(eventType: string, payload: Record<string, unknown>): WsEnvelope {
  const eventId =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  return {
    event_id: eventId,
    event_type: eventType,
    version: "1.0",
    ts: new Date().toISOString(),
    source: "driver_app",
    payload,
  };
}

export class DriverWsClient {
  private token: string;
  private callbacks: DriverWsCallbacks;
  private ws: WebSocket | null = null;
  private pingTimer: ReturnType<typeof setInterval> | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private closedManually = false;
  private attempt = 0;
  private desiredChannels = new Set<string>();

  constructor(token: string, callbacks: DriverWsCallbacks) {
    this.token = token;
    this.callbacks = callbacks;
  }

  connect(): void {
    if (IS_MOCK_MODE) {
      this.callbacks.onStatusChange("mock");
      return;
    }
    this.closedManually = false;
    this.openSocket();
  }

  updateSubscriptions(channels: string[]): void {
    const next = new Set(channels.filter(Boolean));
    const toUnsub: string[] = [];
    const toSub: string[] = [];

    for (const ch of this.desiredChannels) {
      if (!next.has(ch)) toUnsub.push(ch);
    }
    for (const ch of next) {
      if (!this.desiredChannels.has(ch)) toSub.push(ch);
    }
    this.desiredChannels = next;

    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      if (toUnsub.length > 0) {
        this.ws.send(JSON.stringify(makeClientEnvelope("client.unsubscribe", { channels: toUnsub })));
      }
      if (toSub.length > 0) {
        this.ws.send(JSON.stringify(makeClientEnvelope("client.subscribe", { channels: toSub })));
      }
    }
  }

  disconnect(): void {
    this.closedManually = true;
    this.clearTimers();
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.callbacks.onStatusChange("disconnected");
  }

  private clearTimers(): void {
    if (this.pingTimer) {
      clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  private openSocket(): void {
    this.clearTimers();
    this.callbacks.onStatusChange(this.attempt === 0 ? "connecting" : "reconnecting");

    const url = getWsUrl("/ws/driver", this.token);
    const socket = new WebSocket(url);
    this.ws = socket;

    socket.onopen = () => {
      this.attempt = 0;
      this.callbacks.onStatusChange("live");

      if (this.desiredChannels.size > 0) {
        socket.send(
          JSON.stringify(
            makeClientEnvelope("client.subscribe", { channels: Array.from(this.desiredChannels) })
          )
        );
      }

      this.pingTimer = setInterval(() => {
        if (socket.readyState === WebSocket.OPEN) {
          socket.send(JSON.stringify(makeClientEnvelope("system.ping", {})));
        }
      }, 25_000);
    };

    socket.onmessage = (evt) => {
      try {
        const envelope = JSON.parse(String(evt.data)) as WsEnvelope;
        if (envelope.event_type === "system.pong") return;
        this.callbacks.onEvent(envelope);
      } catch {
        // ignore malformed frames
      }
    };

    socket.onclose = () => {
      this.clearTimers();
      if (this.closedManually) return;
      this.callbacks.onStatusChange("reconnecting");
      const delayMs = Math.min(15_000, 1000 * Math.pow(2, Math.min(this.attempt, 4)));
      this.attempt += 1;
      this.reconnectTimer = setTimeout(() => {
        if (!this.closedManually) this.openSocket();
      }, delayMs);
    };

    socket.onerror = () => {
      // onclose handles reconnect
    };
  }
}

