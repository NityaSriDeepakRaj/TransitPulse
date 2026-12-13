import { getWsUrl } from "@/lib/api";
import type { WsEnvelope } from "@/types/contracts";

export type WsConnectionStatus = "disconnected" | "connecting" | "connected" | "error";

export interface AdminWsOptions {
  token: string;
  onEvent: (envelope: WsEnvelope) => void;
  onStatusChange?: (status: WsConnectionStatus) => void;
}

export class AdminWsClient {
  private ws: WebSocket | null = null;
  private token: string;
  private onEvent: (envelope: WsEnvelope) => void;
  private onStatusChange?: (status: WsConnectionStatus) => void;
  private pingTimer: ReturnType<typeof setInterval> | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private closedManually = false;
  private retryDelayMs = 1500;

  constructor(opts: AdminWsOptions) {
    this.token = opts.token;
    this.onEvent = opts.onEvent;
    this.onStatusChange = opts.onStatusChange;
  }

  connect() {
    if (this.closedManually) return;
    if (typeof window === "undefined") return;

    this.clearTimers();
    this.onStatusChange?.("connecting");

    try {
      const socket = new WebSocket(getWsUrl(this.token));
      this.ws = socket;

      socket.onopen = () => {
        this.retryDelayMs = 1500;
        this.onStatusChange?.("connected");
        // Ensure network:all subscription (backend also auto-subscribes /ws/admin)
        this.send({
          event_id: crypto.randomUUID(),
          event_type: "client.subscribe",
          version: "1.0",
          ts: new Date().toISOString(),
          source: "admin_app",
          payload: { channels: ["network:all"] },
        });
        this.pingTimer = setInterval(() => {
          this.send({
            event_id: crypto.randomUUID(),
            event_type: "system.ping",
            version: "1.0",
            ts: new Date().toISOString(),
            source: "admin_app",
            payload: {},
          });
        }, 25000);
      };

      socket.onmessage = (msg) => {
        try {
          const parsed = JSON.parse(String(msg.data)) as WsEnvelope;
          if (parsed && parsed.event_type) {
            this.onEvent(parsed);
          }
        } catch {
          // ignore malformed frames
        }
      };

      socket.onerror = () => {
        this.onStatusChange?.("error");
      };

      socket.onclose = () => {
        this.clearTimers();
        if (!this.closedManually) {
          this.onStatusChange?.("disconnected");
          const delay = this.retryDelayMs;
          this.retryDelayMs = Math.min(12000, Math.round(this.retryDelayMs * 1.5));
          this.reconnectTimer = setTimeout(() => this.connect(), delay);
        }
      };
    } catch {
      this.onStatusChange?.("error");
    }
  }

  send(frame: WsEnvelope) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(frame));
    }
  }

  private clearTimers() {
    if (this.pingTimer) {
      clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  disconnect() {
    this.closedManually = true;
    this.clearTimers();
    if (this.ws) {
      try {
        this.ws.close();
      } catch {
        // ignore
      }
      this.ws = null;
    }
    this.onStatusChange?.("disconnected");
  }
}
