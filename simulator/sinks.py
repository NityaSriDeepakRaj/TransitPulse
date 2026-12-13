"""Pluggable event sinks for the TransitPulse simulator (jsonl, db, null; api planned for Phase 3)."""

from __future__ import annotations

import json
import os
import threading
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
import httpx
import psycopg
from psycopg.types.json import Jsonb

from simulator.models import (
    AnomalyEvent,
    BusPositionEvent,
    BusState,
    PassengerArrival,
    QueueRequest,
    SensorCountEvent,
    TicketEvent,
)


class EventSink(ABC):
    """Unified sink interface for simulator outputs.

    Implementations:
      - JsonlSink: writes deterministic telemetry JSONL + separate ground-truth anomaly labels JSONL.
      - DbSink: writes directly to PostgreSQL (Neon) tables.
      - NullSink: fast no-op sink for calibration/unit tests.
      - ApiSink (Phase 3): will stream batches to backend /api/v1/ingest/* and /ws/ingest/simulator.
    """

    @abstractmethod
    def register_buses(self, buses: list[BusState]) -> None: ...

    @abstractmethod
    def emit_passenger(self, passenger: PassengerArrival) -> None: ...

    @abstractmethod
    def emit_queue_request(self, req: QueueRequest) -> None: ...

    @abstractmethod
    def update_queue_request(self, req: QueueRequest) -> None: ...

    @abstractmethod
    def emit_bus_position(self, pos: BusPositionEvent) -> None: ...

    @abstractmethod
    def emit_ticket(self, ticket: TicketEvent) -> None: ...

    @abstractmethod
    def emit_sensor_count(self, sensor: SensorCountEvent) -> None: ...

    @abstractmethod
    def emit_ground_truth_anomaly(self, anomaly: AnomalyEvent) -> None: ...

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self.flush()


class NullSink(EventSink):
    """In-memory no-op sink for statistical tests and dry runs."""

    def register_buses(self, buses: list[BusState]) -> None:
        return None

    def emit_passenger(self, passenger: PassengerArrival) -> None:
        return None

    def emit_queue_request(self, req: QueueRequest) -> None:
        return None

    def update_queue_request(self, req: QueueRequest) -> None:
        return None

    def emit_bus_position(self, pos: BusPositionEvent) -> None:
        return None

    def emit_ticket(self, ticket: TicketEvent) -> None:
        return None

    def emit_sensor_count(self, sensor: SensorCountEvent) -> None:
        return None

    def emit_ground_truth_anomaly(self, anomaly: AnomalyEvent) -> None:
        return None


class JsonlSink(EventSink):
    """Writes deterministic contract-shaped telemetry JSONL and isolated ground-truth labels JSONL."""

    def __init__(self, output_path: Path, ground_truth_path: Path | None = None) -> None:
        self.output_path = Path(output_path)
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self.ground_truth_path = (
            Path(ground_truth_path)
            if ground_truth_path is not None
            else self.output_path.with_name(f"{self.output_path.stem}_ground_truth{self.output_path.suffix}")
        )
        self.ground_truth_path.parent.mkdir(parents=True, exist_ok=True)

        self._fp = self.output_path.open("w", encoding="utf-8", newline="\n")
        self._gt_fp = self.ground_truth_path.open("w", encoding="utf-8", newline="\n")
        self._seq = 0
        self._gt_seq = 0

    def _next_event_id(self) -> str:
        self._seq += 1
        return str(uuid.UUID(int=self._seq, version=4))

    def _next_gt_event_id(self) -> str:
        self._gt_seq += 1
        return str(uuid.UUID(int=self._gt_seq, version=4))

    def _write_envelope(self, fp, event_id: str, event_type: str, ts_iso: str, payload: dict[str, Any]) -> None:
        record = {
            "event_id": event_id,
            "event_type": event_type,
            "version": "1.0",
            "ts": ts_iso,
            "source": "simulator",
            "payload": payload,
        }
        fp.write(json.dumps(record, separators=(",", ":")) + "\n")

    def register_buses(self, buses: list[BusState]) -> None:
        return None

    def emit_passenger(self, passenger: PassengerArrival) -> None:
        self._write_envelope(
            self._fp,
            self._next_event_id(),
            "passenger.arrived",
            passenger.created_at_iso,
            {
                "passenger_id": passenger.passenger_id,
                "priority_class": passenger.priority_class,
                "created_at": passenger.created_at_iso,
            },
        )

    def emit_queue_request(self, req: QueueRequest) -> None:
        self._write_envelope(
            self._fp,
            self._next_event_id(),
            "queue.request.created",
            req.created_at_iso,
            {
                "request_id": req.request_id,
                "passenger_id": req.passenger_id,
                "stop_id": req.stop_id,
                "route_id": req.route_id,
                "destination_stop_id": req.destination_stop_id,
                "priority_class": req.priority_class,
                "status": req.status,
                "bypass_count": req.bypass_count,
                "created_at": req.created_at_iso,
                "served_at": req.served_at_iso,
                "served_by_bus_id": req.served_by_bus_id,
            },
        )

    def update_queue_request(self, req: QueueRequest) -> None:
        ts_iso = req.served_at_iso or req.created_at_iso
        self._write_envelope(
            self._fp,
            self._next_event_id(),
            "queue.request.updated",
            ts_iso,
            {
                "request_id": req.request_id,
                "passenger_id": req.passenger_id,
                "stop_id": req.stop_id,
                "route_id": req.route_id,
                "destination_stop_id": req.destination_stop_id,
                "priority_class": req.priority_class,
                "status": req.status,
                "bypass_count": req.bypass_count,
                "created_at": req.created_at_iso,
                "served_at": req.served_at_iso,
                "served_by_bus_id": req.served_by_bus_id,
            },
        )

    def emit_bus_position(self, pos: BusPositionEvent) -> None:
        self._write_envelope(
            self._fp,
            self._next_event_id(),
            "bus.position.updated",
            pos.ts_iso,
            {
                "bus_id": pos.bus_id,
                "route_id": pos.route_id,
                "trip_id": pos.trip_id,
                "lat": pos.lat,
                "lon": pos.lon,
                "speed_kmh": pos.speed_kmh,
                "heading_deg": pos.heading_deg,
                "next_stop_id": pos.next_stop_id,
                "stop_sequence": pos.stop_sequence,
                "onboard_count": pos.onboard_count,
                "capacity": pos.capacity,
            },
        )

    def emit_ticket(self, ticket: TicketEvent) -> None:
        self._write_envelope(
            self._fp,
            self._next_event_id(),
            "ticket.issued",
            ticket.issued_at_iso,
            {
                "ticket_id": ticket.ticket_id,
                "origin_stop": ticket.origin_stop,
                "destination_stop": ticket.destination_stop,
                "bus_id": ticket.bus_id,
                "route_id": ticket.route_id,
                "trip_id": ticket.trip_id,
                "passenger_id": ticket.passenger_id,
                "issued_at": ticket.issued_at_iso,
                "source": ticket.source,
            },
        )

    def emit_sensor_count(self, sensor: SensorCountEvent) -> None:
        self._write_envelope(
            self._fp,
            self._next_event_id(),
            "sensor.count.recorded",
            sensor.ts_iso,
            {
                "sensor_event_id": sensor.sensor_event_id,
                "bus_id": sensor.bus_id,
                "stop_id": sensor.stop_id,
                "route_id": sensor.route_id,
                "trip_id": sensor.trip_id,
                "boarded": sensor.boarded,
                "alighted": sensor.alighted,
                "ts": sensor.ts_iso,
            },
        )

    def emit_ground_truth_anomaly(self, anomaly: AnomalyEvent) -> None:
        # Written strictly to the isolated ground-truth file for evaluation only (never telemetry JSONL).
        self._write_envelope(
            self._gt_fp,
            self._next_gt_event_id(),
            "anomaly.ground_truth.injected",
            anomaly.detected_at_iso,
            {
                "anomaly_id": anomaly.anomaly_id,
                "type": anomaly.type,
                "bus_id": anomaly.bus_id,
                "route_id": anomaly.route_id,
                "stop_id": anomaly.stop_id,
                "severity": anomaly.severity,
                "detected_at": anomaly.detected_at_iso,
                "details": anomaly.details,
            },
        )

    def flush(self) -> None:
        if not self._fp.closed:
            self._fp.flush()
        if not self._gt_fp.closed:
            self._gt_fp.flush()

    def close(self) -> None:
        self.flush()
        if not self._fp.closed:
            self._fp.close()
        if not self._gt_fp.closed:
            self._gt_fp.close()


class DbSink(EventSink):
    """Writes simulated telemetry and evaluation-only injected anomalies directly to PostgreSQL."""

    def __init__(self, database_url: str, batch_size: int = 500) -> None:
        self.database_url = database_url
        self.batch_size = batch_size
        self._conn = psycopg.connect(database_url)
        self._passengers: list[tuple[Any, ...]] = []
        self._requests_new: list[tuple[Any, ...]] = []
        self._requests_upd: dict[str, tuple[Any, ...]] = {}
        self._positions: list[tuple[Any, ...]] = []
        self._tickets: list[tuple[Any, ...]] = []
        self._sensors: list[tuple[Any, ...]] = []
        self._anomalies: list[tuple[Any, ...]] = []

    def register_buses(self, buses: list[BusState]) -> None:
        if not buses:
            return
        with self._conn.transaction():
            with self._conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO buses (bus_id, current_route_id, current_trip_id, capacity, status)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (bus_id) DO UPDATE SET
                        current_route_id = EXCLUDED.current_route_id,
                        current_trip_id = EXCLUDED.current_trip_id,
                        capacity = EXCLUDED.capacity,
                        status = EXCLUDED.status,
                        updated_at = NOW();
                    """,
                    [(b.bus_id, b.route_id, b.trip_id, b.capacity, b.status) for b in buses],
                )

    def emit_passenger(self, passenger: PassengerArrival) -> None:
        self._passengers.append((passenger.passenger_id, passenger.priority_class, passenger.created_at_iso))
        self._maybe_flush()

    def emit_queue_request(self, req: QueueRequest) -> None:
        self._requests_new.append(
            (
                req.request_id,
                req.passenger_id,
                req.stop_id,
                req.route_id,
                req.destination_stop_id,
                req.priority_class,
                req.status,
                req.bypass_count,
                req.created_at_iso,
                req.served_at_iso,
                req.served_by_bus_id,
            )
        )
        self._maybe_flush()

    def update_queue_request(self, req: QueueRequest) -> None:
        self._requests_upd[req.request_id] = (
            req.status,
            req.bypass_count,
            req.served_at_iso,
            req.served_by_bus_id,
            req.request_id,
        )
        self._maybe_flush()

    def emit_bus_position(self, pos: BusPositionEvent) -> None:
        self._positions.append(
            (
                pos.ts_iso,
                pos.bus_id,
                pos.route_id,
                pos.trip_id,
                pos.lat,
                pos.lon,
                pos.speed_kmh,
                pos.heading_deg,
                pos.next_stop_id,
                pos.stop_sequence,
                pos.onboard_count,
            )
        )
        self._maybe_flush()

    def emit_ticket(self, ticket: TicketEvent) -> None:
        self._tickets.append(
            (
                ticket.ticket_id,
                ticket.origin_stop,
                ticket.destination_stop,
                ticket.bus_id,
                ticket.route_id,
                ticket.trip_id,
                ticket.passenger_id,
                ticket.issued_at_iso,
                ticket.source,
            )
        )
        self._maybe_flush()

    def emit_sensor_count(self, sensor: SensorCountEvent) -> None:
        self._sensors.append(
            (
                sensor.sensor_event_id,
                sensor.bus_id,
                sensor.stop_id,
                sensor.route_id,
                sensor.trip_id,
                sensor.boarded,
                sensor.alighted,
                sensor.ts_iso,
            )
        )
        self._maybe_flush()

    def emit_ground_truth_anomaly(self, anomaly: AnomalyEvent) -> None:
        self._anomalies.append(
            (
                anomaly.anomaly_id,
                anomaly.type,
                anomaly.bus_id,
                anomaly.route_id,
                anomaly.stop_id,
                anomaly.severity,
                anomaly.detected_at_iso,
                Jsonb(anomaly.details),
            )
        )
        self._maybe_flush()

    def _maybe_flush(self) -> None:
        total = (
            len(self._passengers)
            + len(self._requests_new)
            + len(self._requests_upd)
            + len(self._positions)
            + len(self._tickets)
            + len(self._sensors)
            + len(self._anomalies)
        )
        if total >= self.batch_size:
            self.flush()

    def flush(self) -> None:
        if not (
            self._passengers
            or self._requests_new
            or self._requests_upd
            or self._positions
            or self._tickets
            or self._sensors
            or self._anomalies
        ):
            return
        with self._conn.transaction():
            with self._conn.cursor() as cur:
                if self._passengers:
                    with cur.copy("COPY passengers (passenger_id, priority_class, created_at) FROM STDIN") as cp:
                        for row in self._passengers:
                            cp.write_row(row)
                    self._passengers.clear()

                if self._requests_new:
                    with cur.copy(
                        "COPY queue_requests (request_id, passenger_id, stop_id, route_id, "
                        "destination_stop_id, priority_class, status, bypass_count, created_at, "
                        "served_at, served_by_bus_id) FROM STDIN"
                    ) as cp:
                        for row in self._requests_new:
                            cp.write_row(row)
                    self._requests_new.clear()

                if self._requests_upd:
                    cur.executemany(
                        """
                        UPDATE queue_requests
                        SET status = %s,
                            bypass_count = %s,
                            served_at = %s,
                            served_by_bus_id = %s
                        WHERE request_id = %s;
                        """,
                        list(self._requests_upd.values()),
                    )
                    self._requests_upd.clear()

                if self._positions:
                    with cur.copy(
                        "COPY bus_positions (ts, bus_id, route_id, trip_id, lat, lon, speed_kmh, "
                        "heading_deg, next_stop_id, stop_sequence, onboard_count) FROM STDIN"
                    ) as cp:
                        for row in self._positions:
                            cp.write_row(row)
                    self._positions.clear()

                if self._tickets:
                    with cur.copy(
                        "COPY tickets (ticket_id, origin_stop, destination_stop, bus_id, route_id, "
                        "trip_id, passenger_id, issued_at, source) FROM STDIN"
                    ) as cp:
                        for row in self._tickets:
                            cp.write_row(row)
                    self._tickets.clear()

                if self._sensors:
                    with cur.copy(
                        "COPY sensor_counts (sensor_event_id, bus_id, stop_id, route_id, trip_id, "
                        "boarded, alighted, ts) FROM STDIN"
                    ) as cp:
                        for row in self._sensors:
                            cp.write_row(row)
                    self._sensors.clear()

                if self._anomalies:
                    cur.executemany(
                        """
                        INSERT INTO anomaly_ground_truth (
                            anomaly_id, type, bus_id, route_id, stop_id, severity,
                            detected_at, details
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (anomaly_id) DO NOTHING;
                        """,
                        self._anomalies,
                    )
                    self._anomalies.clear()

    def close(self) -> None:
        try:
            self.flush()
        finally:
            self._conn.close()


class ApiSink(EventSink):
    """Streams simulator telemetry batches to backend /api/v1/ingest/* endpoints (never reads anomaly_ground_truth)."""

    def __init__(
        self,
        api_base_url: str = "http://127.0.0.1:8000/api/v1",
        username: str = "simulator",
        password: str | None = None,
        batch_size: int = 100,
        timeout: float = 15.0,
        client: httpx.Client | None = None,
    ) -> None:
        env_path = Path(__file__).resolve().parent.parent / ".env"
        if env_path.exists():
            load_dotenv(env_path, override=False)
        self.api_base_url = api_base_url.rstrip("/")
        self.username = username
        self.password = password if password is not None else os.environ.get("DEMO_SIMULATOR_PASSWORD", "").strip()
        self.batch_size = batch_size
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout, trust_env=False)
        self._token: str | None = None
        self._lock = threading.Lock()

        self._buses: list[dict[str, Any]] = []
        self._positions: list[dict[str, Any]] = []
        self._requests: dict[str, dict[str, Any]] = {}
        self._tickets: list[dict[str, Any]] = []
        self._sensors: list[dict[str, Any]] = []

    def _ensure_token(self) -> str:
        if self._token:
            return self._token
        resp = self._client.post(
            f"{self.api_base_url}/auth/login",
            json={"role": "simulator", "username": self.username, "password": self.password},
        )
        resp.raise_for_status()
        self._token = str(resp.json()["access_token"])
        return self._token

    def _post_batch(self, path: str, items: list[dict[str, Any]]) -> None:
        if not items:
            return
        token = self._ensure_token()
        headers = {"Authorization": f"Bearer {token}"}
        resp = self._client.post(f"{self.api_base_url}{path}", json={"items": items}, headers=headers)
        if resp.status_code == 401:
            self._token = None
            token = self._ensure_token()
            headers = {"Authorization": f"Bearer {token}"}
            resp = self._client.post(f"{self.api_base_url}{path}", json={"items": items}, headers=headers)
        resp.raise_for_status()

    def register_buses(self, buses: list[BusState]) -> None:
        if not buses:
            return
        with self._lock:
            self._buses.extend(
                {
                    "bus_id": b.bus_id,
                    "route_id": b.route_id,
                    "trip_id": b.trip_id,
                    "capacity": b.capacity,
                    "status": b.status,
                }
                for b in buses
            )
        self.flush()

    def emit_passenger(self, passenger: PassengerArrival) -> None:
        # Queue requests create anonymous passengers idempotently on backend ingest
        return None

    def emit_queue_request(self, req: QueueRequest) -> None:
        with self._lock:
            self._requests[req.request_id] = {
                "request_id": req.request_id,
                "passenger_id": req.passenger_id,
                "stop_id": req.stop_id,
                "route_id": req.route_id,
                "destination_stop_id": req.destination_stop_id,
                "priority_class": req.priority_class,
                "status": req.status,
                "bypass_count": req.bypass_count,
                "created_at": req.created_at_iso,
                "served_at": req.served_at_iso,
                "served_by_bus_id": req.served_by_bus_id,
            }
        self._maybe_flush()

    def update_queue_request(self, req: QueueRequest) -> None:
        self.emit_queue_request(req)

    def emit_bus_position(self, pos: BusPositionEvent) -> None:
        with self._lock:
            self._positions.append(
                {
                    "ts": pos.ts_iso,
                    "bus_id": pos.bus_id,
                    "route_id": pos.route_id,
                    "trip_id": pos.trip_id,
                    "lat": pos.lat,
                    "lon": pos.lon,
                    "speed_kmh": pos.speed_kmh,
                    "heading_deg": pos.heading_deg,
                    "next_stop_id": pos.next_stop_id,
                    "stop_sequence": pos.stop_sequence,
                    "onboard_count": pos.onboard_count,
                }
            )
        self._maybe_flush()

    def emit_ticket(self, ticket: TicketEvent) -> None:
        with self._lock:
            self._tickets.append(
                {
                    "ticket_id": ticket.ticket_id,
                    "origin_stop": ticket.origin_stop,
                    "destination_stop": ticket.destination_stop,
                    "bus_id": ticket.bus_id,
                    "route_id": ticket.route_id,
                    "trip_id": ticket.trip_id,
                    "passenger_id": ticket.passenger_id,
                    "issued_at": ticket.issued_at_iso,
                    "source": ticket.source,
                }
            )
        self._maybe_flush()

    def emit_sensor_count(self, sensor: SensorCountEvent) -> None:
        with self._lock:
            self._sensors.append(
                {
                    "sensor_event_id": sensor.sensor_event_id,
                    "bus_id": sensor.bus_id,
                    "stop_id": sensor.stop_id,
                    "route_id": sensor.route_id,
                    "trip_id": sensor.trip_id,
                    "boarded": sensor.boarded,
                    "alighted": sensor.alighted,
                    "ts": sensor.ts_iso,
                }
            )
        self._maybe_flush()

    def emit_ground_truth_anomaly(self, anomaly: AnomalyEvent) -> None:
        # Kept isolated from live operational API stream (never read by backend/detectors).
        return None

    def _maybe_flush(self) -> None:
        with self._lock:
            total = (
                len(self._buses)
                + len(self._positions)
                + len(self._requests)
                + len(self._tickets)
                + len(self._sensors)
            )
        if total >= self.batch_size:
            self.flush()

    def flush(self) -> None:
        with self._lock:
            buses = self._buses[:]
            positions = self._positions[:]
            requests = list(self._requests.values())
            tickets = self._tickets[:]
            sensors = self._sensors[:]
            self._buses.clear()
            self._positions.clear()
            self._requests.clear()
            self._tickets.clear()
            self._sensors.clear()

        if not (buses or positions or requests or tickets or sensors):
            return
        try:
            if buses:
                self._post_batch("/ingest/buses", buses)
            if positions:
                self._post_batch("/ingest/positions", positions)
            if requests:
                self._post_batch("/ingest/queue-requests", requests)
            if tickets:
                self._post_batch("/ingest/tickets", tickets)
            if sensors:
                self._post_batch("/ingest/sensor-counts", sensors)
        except Exception:
            # Keep simulation running resiliently if backend is temporarily unreachable
            pass

    def close(self) -> None:
        try:
            self.flush()
        finally:
            if self._owns_client:
                self._client.close()
