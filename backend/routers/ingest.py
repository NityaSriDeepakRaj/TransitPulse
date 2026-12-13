"""Simulator ingestion endpoints (/ingest/*)."""

from __future__ import annotations

import asyncio
import uuid

from fastapi import APIRouter, Depends, Request, status
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from backend.auth import AuthPrincipal, require_roles
from backend.models import (
    AnomalyGroundTruthInput,
    BusPositionInput,
    BusRegisterInput,
    CreateQueueRequest,
    IngestAck,
    SensorCountInput,
    TicketInput,
)
from backend.services.reconciliation import run_reconciliation_cycle
from backend.state import (
    BusRecord,
    QueueRequestRecord,
    RuntimeState,
    SensorCountRecord,
    TicketRecord,
    format_iso_dt,
    parse_iso_dt,
)

router = APIRouter(prefix="/ingest", tags=["Simulator"])


class BusesBatch(BaseModel):
    items: list[BusRegisterInput] = Field(min_length=1)


class PositionsBatch(BaseModel):
    items: list[BusPositionInput] = Field(min_length=1)


class SensorCountsBatch(BaseModel):
    items: list[SensorCountInput] = Field(min_length=1)


class TicketsBatch(BaseModel):
    items: list[TicketInput] = Field(min_length=1)


class QueueRequestsBatch(BaseModel):
    items: list[CreateQueueRequest] = Field(min_length=1)


class AnomaliesBatch(BaseModel):
    items: list[AnomalyGroundTruthInput] = Field(min_length=1)


@router.post("/buses", response_model=IngestAck, status_code=status.HTTP_202_ACCEPTED)
def ingest_buses(
    body: BusesBatch,
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("simulator", "admin")),
) -> IngestAck:
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    records: list[BusRecord] = []
    with state.lock:
        for item in body.items:
            existing = state.buses.get(item.bus_id)
            if existing is None:
                rec = BusRecord(
                    bus_id=item.bus_id,
                    current_route_id=item.route_id,
                    current_trip_id=item.trip_id,
                    capacity=item.capacity,
                    status=item.status,
                )
                state.buses[item.bus_id] = rec
            else:
                existing.current_route_id = item.route_id or existing.current_route_id
                existing.current_trip_id = item.trip_id or existing.current_trip_id
                existing.capacity = item.capacity
                existing.status = item.status
                rec = existing
            records.append(rec)
    db.upsert_buses(records)
    return IngestAck(accepted=len(records))


@router.post("/positions", response_model=IngestAck, status_code=status.HTTP_202_ACCEPTED)
async def ingest_positions(
    body: PositionsBatch,
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("simulator", "admin")),
) -> IngestAck:
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    ws = request.app.state.ws
    sample_interval = request.app.state.settings.db_position_sample_interval_sec

    db_rows = []
    ws_events = []
    with state.lock:
        for item in body.items:
            dt = parse_iso_dt(item.ts)
            if state.current_clock is None or dt > state.current_clock:
                state.current_clock = dt
            bus = state.buses.get(item.bus_id)
            if bus is None:
                bus = BusRecord(bus_id=item.bus_id, capacity=state.constants.default_bus_capacity, status="active")
                state.buses[item.bus_id] = bus
            bus.current_route_id = item.route_id or bus.current_route_id
            bus.current_trip_id = item.trip_id or bus.current_trip_id
            bus.lat = item.lat
            bus.lon = item.lon
            bus.speed_kmh = item.speed_kmh
            bus.heading_deg = item.heading_deg
            bus.next_stop_id = item.next_stop_id
            bus.stop_sequence = item.stop_sequence
            bus.onboard_count = item.onboard_count
            bus.ts = dt

            # Sample DB bus_positions writes per bus every `db_position_sample_interval_sec`
            last_db_ts = state.last_db_pos_ts.get(item.bus_id)
            if last_db_ts is None or (dt - last_db_ts).total_seconds() >= sample_interval:
                state.last_db_pos_ts[item.bus_id] = dt
                db_rows.append(
                    (
                        dt,
                        item.bus_id,
                        item.route_id,
                        item.trip_id,
                        item.lat,
                        item.lon,
                        item.speed_kmh,
                        item.heading_deg,
                        item.next_stop_id,
                        item.stop_sequence,
                        item.onboard_count,
                    )
                )
            ws_events.append((item, bus.capacity, format_iso_dt(dt)))

    await asyncio.to_thread(db.insert_positions, db_rows)
    for item, cap, ts_iso in ws_events:
        ch = {"network:all", f"bus:{item.bus_id}"}
        if item.route_id:
            ch.add(f"route:{item.route_id}")
        if item.next_stop_id:
            ch.add(f"stop:{item.next_stop_id}")
        await ws.broadcast(
            "bus.position.updated",
            {
                "bus_id": item.bus_id,
                "route_id": item.route_id,
                "trip_id": item.trip_id,
                "lat": item.lat,
                "lon": item.lon,
                "speed_kmh": item.speed_kmh,
                "heading_deg": item.heading_deg,
                "next_stop_id": item.next_stop_id,
                "stop_sequence": item.stop_sequence,
                "onboard_count": item.onboard_count,
                "capacity": cap,
            },
            channels=ch,
            ts=ts_iso,
        )
    return IngestAck(accepted=len(db_rows))


@router.post("/sensor-counts", response_model=IngestAck, status_code=status.HTTP_202_ACCEPTED)
async def ingest_sensor_counts(
    body: SensorCountsBatch,
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("simulator", "admin")),
) -> IngestAck:
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    ws = request.app.state.ws

    records: list[SensorCountRecord] = []
    with state.lock:
        for item in body.items:
            dt = parse_iso_dt(item.ts)
            if state.current_clock is None or dt > state.current_clock:
                state.current_clock = dt
            rec = SensorCountRecord(
                sensor_event_id=item.sensor_event_id or str(uuid.uuid4()),
                bus_id=item.bus_id,
                stop_id=item.stop_id,
                route_id=item.route_id,
                trip_id=item.trip_id,
                boarded=item.boarded,
                alighted=item.alighted,
                ts=dt,
            )
            state.sensor_counts.append(rec)
            records.append(rec)

    await asyncio.to_thread(db.insert_sensor_counts, records)
    for rec in records:
        ts_iso = format_iso_dt(rec.ts)
        await ws.broadcast(
            "sensor.count.recorded",
            {
                "sensor_event_id": rec.sensor_event_id,
                "bus_id": rec.bus_id,
                "stop_id": rec.stop_id,
                "route_id": rec.route_id,
                "trip_id": rec.trip_id,
                "boarded": rec.boarded,
                "alighted": rec.alighted,
                "ts": ts_iso,
            },
            channels={f"bus:{rec.bus_id}", "network:all"},
            ts=ts_iso,
        )
    await run_reconciliation_cycle(state, db, ws)
    return IngestAck(accepted=len(records))


@router.post("/tickets", response_model=IngestAck, status_code=status.HTTP_202_ACCEPTED)
async def ingest_tickets(
    body: TicketsBatch,
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("simulator", "admin")),
) -> IngestAck:
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    ws = request.app.state.ws

    records: list[TicketRecord] = []
    with state.lock:
        for item in body.items:
            dt = parse_iso_dt(item.issued_at)
            if state.current_clock is None or dt > state.current_clock:
                state.current_clock = dt
            rec = TicketRecord(
                ticket_id=item.ticket_id or str(uuid.uuid4()),
                origin_stop=item.origin_stop,
                destination_stop=item.destination_stop,
                bus_id=item.bus_id,
                route_id=item.route_id,
                trip_id=item.trip_id,
                passenger_id=item.passenger_id,
                issued_at=dt,
                source=item.source,
            )
            state.tickets.append(rec)
            records.append(rec)

    await asyncio.to_thread(db.insert_tickets, records)
    await run_reconciliation_cycle(state, db, ws)
    return IngestAck(accepted=len(records))


@router.post("/queue-requests", response_model=IngestAck, status_code=status.HTTP_202_ACCEPTED)
async def ingest_queue_requests(
    body: QueueRequestsBatch,
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("simulator", "admin")),
) -> IngestAck:
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    ws = request.app.state.ws

    records: list[QueueRequestRecord] = []
    with state.lock:
        for item in body.items:
            if not item.stop_id:
                continue
            rid = item.request_id or str(uuid.uuid4())
            created_dt = parse_iso_dt(item.created_at) if item.created_at else state.now()
            served_dt = parse_iso_dt(item.served_at) if item.served_at else None
            if state.current_clock is None or created_dt > state.current_clock:
                state.current_clock = created_dt
            if served_dt and (state.current_clock is None or served_dt > state.current_clock):
                state.current_clock = served_dt

            existing = state.queue_requests.get(rid)
            if existing is not None:
                existing.status = item.status or existing.status
                if item.bypass_count is not None:
                    existing.bypass_count = item.bypass_count
                existing.served_at = served_dt or existing.served_at
                existing.served_by_bus_id = item.served_by_bus_id or existing.served_by_bus_id
                rec = existing
            else:
                rec = QueueRequestRecord(
                    request_id=rid,
                    passenger_id=item.passenger_id,
                    stop_id=item.stop_id,
                    route_id=item.route_id,
                    destination_stop_id=item.destination_stop_id,
                    priority_class=item.priority_class,
                    status=item.status or "waiting",
                    bypass_count=item.bypass_count or 0,
                    created_at=created_dt,
                    served_at=served_dt,
                    served_by_bus_id=item.served_by_bus_id,
                )
                state.queue_requests[rid] = rec
            state.record_stop_arrival(item.stop_id, rid, created_dt)
            records.append(rec)

    await asyncio.to_thread(db.upsert_queue_requests, records)
    if ws.connections:
        subscribed = {ch for conn in ws.connections for ch in conn.channels}
        ranks_by_stop: dict[str, dict[str, tuple[float, int]]] = {}
        now_dt = state.now()
        for rec in records:
            target_channels = {f"request:{rec.request_id}", f"stop:{rec.stop_id}"}
            if not (subscribed & target_channels):
                continue
            if rec.stop_id not in ranks_by_stop:
                ranks_by_stop[rec.stop_id] = state.compute_queue_ranks(rec.stop_id, at_time=now_dt)
            score, rank = ranks_by_stop[rec.stop_id].get(
                rec.request_id, (state.priority_score(rec, now_dt), None)
            )
            wait_sec = round(max(0.0, (now_dt - rec.created_at).total_seconds()), 1)
            await ws.broadcast(
                "queue.request.updated",
                {
                    "request_id": rec.request_id,
                    "passenger_id": rec.passenger_id,
                    "stop_id": rec.stop_id,
                    "route_id": rec.route_id,
                    "destination_stop_id": rec.destination_stop_id,
                    "priority_class": rec.priority_class,
                    "status": rec.status,
                    "bypass_count": rec.bypass_count,
                    "priority_score": score,
                    "queue_rank": rank if rec.status in {"waiting", "bypassed"} else None,
                    "wait_sec": wait_sec,
                    "created_at": format_iso_dt(rec.created_at),
                    "served_at": format_iso_dt(rec.served_at) if rec.served_at else None,
                    "served_by_bus_id": rec.served_by_bus_id,
                },
                channels=target_channels,
            )
    return IngestAck(accepted=len(records))


@router.post("/anomalies", response_model=IngestAck, status_code=status.HTTP_202_ACCEPTED)
def ingest_ground_truth_anomalies(
    body: AnomaliesBatch,
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("simulator", "admin")),
) -> IngestAck:
    """Write-only endpoint storing simulator ground-truth labels for offline evaluation only."""
    db = request.app.state.db
    rows = [
        (
            item.anomaly_id or str(uuid.uuid4()),
            item.type,
            item.bus_id,
            item.route_id,
            item.stop_id,
            item.severity,
            parse_iso_dt(item.detected_at),
            Jsonb(item.details),
        )
        for item in body.items
    ]
    db.insert_ground_truth_anomalies(rows)
    return IngestAck(accepted=len(rows))
