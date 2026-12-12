"""Step 2 tests: capacity limit, passenger conservation, and bypass counting."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from simulator.config import load_config
from simulator.engine import SimulationEngine
from simulator.models import (
    AnomalyEvent,
    BusPositionEvent,
    BusState,
    PassengerArrival,
    PatternInfo,
    QueueRequest,
    ScheduledTrip,
    SensorCountEvent,
    StopInfo,
    TicketEvent,
    TripStopTime,
)
from simulator.network import TransitNetwork
from simulator.sinks import EventSink, NullSink


class RecordingSink(EventSink):
    """Captures emitted bus positions, tickets, sensors, anomalies, and latest queue_request states."""

    def __init__(self) -> None:
        self.positions: list[BusPositionEvent] = []
        self.requests: dict[str, QueueRequest] = {}
        self.passengers: list[PassengerArrival] = []
        self.tickets: list[TicketEvent] = []
        self.sensors: list[SensorCountEvent] = []
        self.anomalies: list[AnomalyEvent] = []

    def register_buses(self, buses: list[BusState]) -> None:
        return None

    def emit_passenger(self, passenger: PassengerArrival) -> None:
        self.passengers.append(passenger)

    def emit_queue_request(self, req: QueueRequest) -> None:
        self.requests[req.request_id] = req

    def update_queue_request(self, req: QueueRequest) -> None:
        self.requests[req.request_id] = req

    def emit_bus_position(self, pos: BusPositionEvent) -> None:
        self.positions.append(pos)

    def emit_ticket(self, ticket: TicketEvent) -> None:
        self.tickets.append(ticket)

    def emit_sensor_count(self, sensor: SensorCountEvent) -> None:
        self.sensors.append(sensor)

    def emit_ground_truth_anomaly(self, anomaly: AnomalyEvent) -> None:
        self.anomalies.append(anomaly)


def _mini_network(cfg) -> TransitNetwork:
    stops = {
        "S1": StopInfo("S1", "Origin Hub", 12.97, 77.57, "WardA", 0.99, 0.99),
        "S2": StopInfo("S2", "Mid Stop", 12.98, 77.58, "WardA", 0.01, 0.01),
        "S3": StopInfo("S3", "End Hub", 12.99, 77.59, "WardA", 0.00, 0.00),
    }
    pat = PatternInfo("R1:p1", "R1", 0, 2, ("S1", "S2", "S3"))
    # Two buses at t=30600 (08:30) and t=31200 (08:40)
    t1 = ScheduledTrip(
        trip_id="T1",
        route_id="R1",
        pattern_id="R1:p1",
        service_id="days:1111111",
        direction_id=0,
        stop_times=(
            TripStopTime(1, "S1", 30600, 30600),
            TripStopTime(2, "S2", 30900, 30900),
            TripStopTime(3, "S3", 31200, 31200),
        ),
    )
    t2 = ScheduledTrip(
        trip_id="T2",
        route_id="R1",
        pattern_id="R1:p1",
        service_id="days:1111111",
        direction_id=0,
        stop_times=(
            TripStopTime(1, "S1", 31200, 31200),
            TripStopTime(2, "S2", 31500, 31500),
            TripStopTime(3, "S3", 31800, 31800),
        ),
    )
    return TransitNetwork(stops=stops, route_short_names={"R1": "R1"}, patterns={"R1:p1": pat}, trips=[t1, t2], config=cfg)


@pytest.mark.slow
def test_capacity_never_exceeded_and_passenger_conservation() -> None:
    cfg = load_config()
    net = TransitNetwork.from_cleaned_csv(cfg)
    # High-demand peak window (08:00 - 10:00) so buses actually hit capacity
    peak_cfg = replace(cfg, seed=55, start_sec=8 * 3600, end_sec=10 * 3600, base_rate=18000.0)
    sink = RecordingSink()
    summary = SimulationEngine(net, peak_cfg, sink).run()

    assert summary.total_arrivals > 0
    assert summary.max_bus_load <= peak_cfg.bus_capacity
    assert all(pos.onboard_count <= peak_cfg.bus_capacity for pos in sink.positions)

    # Exact passenger conservation accounting (with reneging):
    # 1) admitted arrivals = boarded + abandoned + still_waiting_end
    assert summary.total_arrivals == summary.total_boarded + summary.total_abandoned + summary.still_waiting_end
    # 2) boarded = alighted + still_onboard_end
    assert summary.total_boarded == summary.total_alighted + summary.still_onboard_end
    # 3) Every request in sink matches served / abandoned / waiting_or_bypassed counts
    served_cnt = sum(1 for r in sink.requests.values() if r.status == "served")
    abandoned_cnt = sum(1 for r in sink.requests.values() if r.status == "abandoned")
    waiting_or_bypassed_cnt = sum(1 for r in sink.requests.values() if r.status in {"waiting", "bypassed"})
    assert served_cnt == summary.total_boarded
    assert abandoned_cnt == summary.total_abandoned
    assert waiting_or_bypassed_cnt == summary.still_waiting_end


def test_bypass_and_bypass_count_incremented_when_bus_full() -> None:
    cfg = load_config()
    # Heavy arrival rate at S1 before T1 arrives at 08:30 so >50 riders wait -> bypass occurs on T1,
    # then remaining riders board T2 at 08:40!
    mini_cfg = replace(
        cfg,
        seed=7,
        start_sec=8 * 3600,
        end_sec=9 * 3600,
        base_rate=220.0,
        hourly_multipliers={h: 1.0 for h in range(24)},
    )
    net = _mini_network(mini_cfg)
    sink = RecordingSink()
    summary = SimulationEngine(net, mini_cfg, sink).run()

    assert summary.total_arrivals > mini_cfg.bus_capacity
    assert summary.max_bus_load == mini_cfg.bus_capacity
    assert summary.total_bypass_events > 0
    assert summary.distinct_bypassed_requests > 0

    # Requests that were bypassed when T1 was full and later boarded T2 (or abandoned) retain bypass_count >= 1
    had_bypass = [r for r in sink.requests.values() if r.bypass_count > 0]
    assert len(had_bypass) == summary.distinct_bypassed_requests
    assert sum(r.bypass_count for r in sink.requests.values()) == summary.total_bypass_events
    assert summary.total_arrivals == summary.total_boarded + summary.total_abandoned + summary.still_waiting_end


def test_any_route_boarding_reneging_and_no_service_skipped() -> None:
    cfg = load_config()
    # Two routes (R1 and R2) both serve S1 -> S2; R1 has 0 trips (or late trip), R2 arrives first at 08:10,
    # while arrivals after 08:20 have no remaining bus and are counted as no_service_skipped.
    # Also set short patience (300 s) so riders arriving at 08:00 wait > 5 min and abandon before 08:10!
    stops = {
        "S1": StopInfo("S1", "Hub", 12.97, 77.57, "WardA", 0.99, 0.99),
        "S2": StopInfo("S2", "Dest", 12.98, 77.58, "WardA", 0.01, 0.01),
    }
    p1 = PatternInfo("R1:p1", "R1", 0, 1, ("S1", "S2"))
    p2 = PatternInfo("R2:p1", "R2", 0, 10, ("S1", "S2"))
    t_r2 = ScheduledTrip(
        trip_id="T_R2",
        route_id="R2",
        pattern_id="R2:p1",
        service_id="days:1111111",
        direction_id=0,
        stop_times=(TripStopTime(1, "S1", 29400, 29400), TripStopTime(2, "S2", 29700, 29700)),  # 08:10 -> 08:15
    )
    t_r1 = ScheduledTrip(
        trip_id="T_R1",
        route_id="R1",
        pattern_id="R1:p1",
        service_id="days:1111111",
        direction_id=0,
        stop_times=(TripStopTime(1, "S1", 30000, 30000), TripStopTime(2, "S2", 30300, 30300)),  # 08:20 -> 08:25
    )
    test_cfg = replace(
        cfg,
        seed=11,
        start_sec=8 * 3600,
        end_sec=9 * 3600,
        base_rate=120.0,
        hourly_multipliers={h: 1.0 for h in range(24)},
        exclude_routes=(),
        patience_mean_sec=300.0,
        patience_jitter_sec=0.0,
        patience_min_sec=300.0,
    )
    net = TransitNetwork(
        stops=stops,
        route_short_names={"R1": "R1", "R2": "R2"},
        patterns={"R1:p1": p1, "R2:p1": p2},
        trips=[t_r2, t_r1],
        config=test_cfg,
    )
    sink = RecordingSink()
    summary = SimulationEngine(net, test_cfg, sink).run()

    # Early riders (08:00-08:05) abandoned before T_R2 at 08:10; 08:05-08:10 riders boarded T_R2 (any route);
    # 08:20-09:00 riders had no remaining bus and were skipped!
    assert summary.total_abandoned > 0
    assert summary.total_boarded > 0
    assert summary.no_service_skipped > 0
    assert summary.still_waiting_end == 0
    assert summary.total_arrivals == summary.total_boarded + summary.total_abandoned + summary.still_waiting_end
    assert any(r.served_by_bus_id == "BUS-R2-01" for r in sink.requests.values() if r.status == "served")
