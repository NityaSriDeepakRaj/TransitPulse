"""Typed data models for the TransitPulse simulator."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class StopInfo:
    stop_id: str
    stop_name: str
    lat: float
    lon: float
    ward: str | None
    w_ward: float
    w_ward_routes: float


@dataclass(frozen=True)
class PatternInfo:
    pattern_id: str
    route_id: str
    direction_id: int | None
    n_trips: int
    stop_ids: tuple[str, ...]  # ordered by stop_sequence (1..N)


@dataclass(frozen=True)
class TripStopTime:
    stop_sequence: int
    stop_id: str
    arrival_sec: int
    departure_sec: int


@dataclass(frozen=True)
class ScheduledTrip:
    trip_id: str
    route_id: str
    pattern_id: str
    service_id: str
    direction_id: int | None
    stop_times: tuple[TripStopTime, ...]

    @property
    def start_sec(self) -> int:
        return self.stop_times[0].departure_sec

    @property
    def end_sec(self) -> int:
        return self.stop_times[-1].arrival_sec


@dataclass
class PassengerArrival:
    passenger_id: str
    priority_class: str
    created_at_sec: float
    created_at_iso: str


@dataclass
class QueueRequest:
    request_id: str
    passenger_id: str
    stop_id: str
    route_id: str | None
    destination_stop_id: str
    priority_class: str
    status: str  # waiting | boarding | bypassed | abandoned | served | cancelled | expired
    bypass_count: int
    created_at_sec: float
    created_at_iso: str
    seq_order: int
    abandon_at_sec: float = float("inf")
    served_at_sec: float | None = None
    served_at_iso: str | None = None
    served_by_bus_id: str | None = None


@dataclass
class BusState:
    bus_id: str
    route_id: str
    trip_id: str
    pattern_id: str
    capacity: int
    status: str = "active"
    onboard: list[QueueRequest] = field(default_factory=list)
    next_stop_idx: int = 0
    last_pos_emit_sec: int = -999999
    max_load_seen: int = 0


@dataclass(frozen=True)
class BusPositionEvent:
    ts_iso: str
    bus_id: str
    route_id: str
    trip_id: str
    lat: float
    lon: float
    speed_kmh: float
    heading_deg: float
    next_stop_id: str | None
    stop_sequence: int | None
    onboard_count: int
    capacity: int


@dataclass(frozen=True)
class TicketEvent:
    ticket_id: str
    origin_stop: str
    destination_stop: str | None
    bus_id: str
    route_id: str
    trip_id: str
    passenger_id: str
    issued_at_iso: str
    source: str  # 'ticket' | 'pass_tap'


@dataclass(frozen=True)
class SensorCountEvent:
    sensor_event_id: str
    bus_id: str
    stop_id: str
    route_id: str
    trip_id: str
    boarded: int
    alighted: int
    ts_iso: str


@dataclass(frozen=True)
class AnomalyEvent:
    anomaly_id: str
    type: str
    bus_id: str | None
    route_id: str | None
    stop_id: str | None
    severity: str
    detected_at_iso: str
    details: dict[str, Any]
    is_injected_label: bool = True


@dataclass
class SimulationSummary:
    total_arrivals: int = 0
    no_service_skipped: int = 0
    total_boarded: int = 0
    total_alighted: int = 0
    total_abandoned: int = 0
    total_bypass_events: int = 0
    distinct_bypassed_requests: int = 0
    still_waiting_end: int = 0
    still_onboard_end: int = 0
    max_bus_load: int = 0
    max_bus_load_bus_id: str | None = None
    max_bus_load_route_id: str | None = None
    peak_segment_load_factor_pct: float = 0.0
    trips_run: int = 0
    cancelled_trips: int = 0
    reassigned_trips: int = 0
    buses_used: int = 0
    buses_moved: int = 0
    total_deadhead_sec: int = 0
    bus_positions_emitted: int = 0
    # Step 3 counters
    tickets_issued: int = 0
    pass_taps_issued: int = 0
    missing_tickets_count: int = 0
    slow_tickets_count: int = 0
    over_travel_count: int = 0
    sensor_events_emitted: int = 0
    sensor_miscount_events: int = 0
    sensor_dropout_events: int = 0
    sensor_fault_events: int = 0
    anomalies_by_type: dict[str, int] = field(default_factory=dict)
    peak_waiting_by_stop: dict[str, int] = field(default_factory=dict)
    report: dict[str, Any] = field(default_factory=dict)
