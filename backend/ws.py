"""WebSocket connection manager, channel subscriptions, and event envelope formatting."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket

from backend.auth import AuthPrincipal


def build_event_envelope(
    event_type: str,
    payload: dict[str, Any],
    source: str = "backend",
    ts: str | None = None,
) -> dict[str, Any]:
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "version": "1.0",
        "ts": ts or datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "source": source,
        "payload": payload,
    }


@dataclass
class WsConnection:
    websocket: WebSocket
    endpoint: str  # "user" | "driver" | "admin" | "simulator"
    principal: AuthPrincipal
    channels: set[str] = field(default_factory=set)


class WebSocketManager:
    """Manages active WebSocket clients across /ws/user, /ws/driver, /ws/admin, /ws/ingest/simulator."""

    def __init__(self) -> None:
        self.connections: list[WsConnection] = []

    def is_channel_allowed(self, conn: WsConnection, channel: str) -> bool:
        role = "user" if conn.principal.role == "passenger" else conn.principal.role
        if role == "admin":
            return True
        if channel.startswith("stop:") or channel.startswith("route:"):
            return role in {"user", "driver"}
        if channel.startswith("request:"):
            return role == "user"
        if channel.startswith("driver:"):
            target_drv = channel.split(":", 1)[1]
            return role == "driver" and conn.principal.subject_id == target_drv
        if channel.startswith("bus:"):
            target_bus = channel.split(":", 1)[1]
            return role == "driver" and (
                conn.principal.bus_id is None or conn.principal.bus_id == target_bus
            )
        if channel == "network:all":
            return role == "admin"
        return False

    async def connect(self, websocket: WebSocket, endpoint: str, principal: AuthPrincipal) -> WsConnection:
        await websocket.accept()
        default_channels: set[str] = set()
        if endpoint == "admin":
            default_channels.add("network:all")
        elif endpoint == "driver" and principal.role == "driver":
            default_channels.add(f"driver:{principal.subject_id}")
            if principal.bus_id:
                default_channels.add(f"bus:{principal.bus_id}")
        conn = WsConnection(
            websocket=websocket,
            endpoint=endpoint,
            principal=principal,
            channels=default_channels,
        )
        self.connections.append(conn)
        return conn

    def disconnect(self, conn: WsConnection) -> None:
        if conn in self.connections:
            self.connections.remove(conn)

    async def handle_client_frame(self, conn: WsConnection, data: dict[str, Any]) -> None:
        etype = data.get("event_type")
        payload = data.get("payload") or {}
        if etype == "system.ping":
            await conn.websocket.send_json(build_event_envelope("system.pong", {}))
            return
        if etype == "client.subscribe":
            for ch in payload.get("channels") or []:
                if self.is_channel_allowed(conn, str(ch)):
                    conn.channels.add(str(ch))
                else:
                    await conn.websocket.send_json(
                        build_event_envelope(
                            "system.error",
                            {
                                "code": "UNAUTHORIZED_CHANNEL",
                                "message": f"Role '{conn.principal.role}' cannot subscribe to {ch}",
                                "ref_event_id": data.get("event_id"),
                            },
                        )
                    )
        elif etype == "client.unsubscribe":
            for ch in payload.get("channels") or []:
                conn.channels.discard(str(ch))

    async def broadcast(self, event_type: str, payload: dict[str, Any], channels: set[str], ts: str | None = None) -> None:
        if not self.connections:
            return
        envelope = build_event_envelope(event_type, payload, ts=ts)
        dead: list[WsConnection] = []
        for conn in list(self.connections):
            # Admin on network:all receives all network:all events; others receive matching channels
            if conn.channels & channels:
                try:
                    await conn.websocket.send_json(envelope)
                except Exception:
                    dead.append(conn)
        for d in dead:
            self.disconnect(d)
