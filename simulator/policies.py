"""Bus reassignment policies and observable-only PolicyState (Phase 2 Step 5).

Strictly observable inputs only: stop queue waits/counts, bus positions/loads/cooldowns,
recent door sensor counts, and scheduled route headways. Never accesses future arrivals
or anomaly_ground_truth.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from simulator.models import SensorCountEvent
from simulator.network import haversine_km


@dataclass(frozen=True)
class StopQueueObs:
    stop_id: str
    lat: float
    lon: float
    waiting_count: int
    bypassed_count: int
    oldest_wait_sec: float
    mean_wait_sec: float


@dataclass(frozen=True)
class BusObs:
    bus_id: str
    home_route_id: str
    current_route_id: str
    lat: float
    lon: float
    onboard_count: int
    capacity: int
    is_idle: bool
    cooldown_until_sec: int
    next_trip_start_sec: int | None


@dataclass(frozen=True)
class PatternCandidateObs:
    pattern_id: str
    route_id: str
    start_stop_id: str
    start_lat: float
    start_lon: float
    stop_ids: tuple[str, ...]
    est_duration_sec: int


@dataclass(frozen=True)
class DonorBusCandidate:
    bus_id: str
    from_route_id: str
    lat: float
    lon: float


@dataclass(frozen=True)
class PolicyState:
    t_sec: int
    stop_queues: dict[str, StopQueueObs]
    buses: dict[str, BusObs]
    recent_sensor_counts: tuple[SensorCountEvent, ...]
    patterns: dict[str, PatternCandidateObs]
    donor_candidates: tuple[DonorBusCandidate, ...]
    max_moves_per_interval: int
    deadhead_speed_kmh: float
    min_deadhead_sec: int


@dataclass(frozen=True)
class ReassignAction:
    bus_id: str
    from_route_id: str
    to_route_id: str
    to_pattern_id: str
    effective_time_sec: int
    duration_sec: int
    deadhead_sec: int
    reason: str


class Policy(ABC):
    """Interface for bus reassignment policies."""

    name: str = "base"

    @abstractmethod
    def decide(self, state: PolicyState, t_sec: int) -> list[ReassignAction]: ...


class FixedSchedulePolicy(Policy):
    """Baseline fixed-schedule policy: performs zero reassignments."""

    name = "fixed_schedule"

    def decide(self, state: PolicyState, t_sec: int) -> list[ReassignAction]:
        return []


class GreedyPolicy(Policy):
    """Simple heuristic policy: move an eligible low-pressure bus to the highest-pressure pattern."""

    name = "greedy"

    def __init__(self, min_target_waiting: int = 12, min_pressure_ratio: float = 2.0) -> None:
        self.min_target_waiting = min_target_waiting
        self.min_pressure_ratio = min_pressure_ratio

    def decide(self, state: PolicyState, t_sec: int) -> list[ReassignAction]:
        if not state.donor_candidates or not state.patterns:
            return []

        # Compute observable queue pressure per stop and per route/pattern
        route_pressure: dict[str, float] = {}
        pattern_scores: list[tuple[float, int, PatternCandidateObs]] = []

        for pat in state.patterns.values():
            seen_stops = set(pat.stop_ids)
            p_score = 0.0
            max_wait_cnt = 0
            for sid in seen_stops:
                sq = state.stop_queues.get(sid)
                if sq is None or sq.waiting_count == 0:
                    continue
                stop_p = sq.waiting_count * (1.0 + sq.oldest_wait_sec / 900.0)
                p_score += stop_p
                if sq.waiting_count > max_wait_cnt:
                    max_wait_cnt = sq.waiting_count
            if p_score > route_pressure.get(pat.route_id, 0.0):
                route_pressure[pat.route_id] = p_score
            if max_wait_cnt >= self.min_target_waiting:
                pattern_scores.append((p_score, max_wait_cnt, pat))

        if not pattern_scores:
            return []

        # Highest-pressure target patterns first (deterministic tie-break on pattern_id)
        pattern_scores.sort(key=lambda item: (-item[0], item[2].pattern_id))

        # Donor candidates sorted by lowest home-route pressure, then bus_id
        donors = sorted(
            state.donor_candidates,
            key=lambda d: (route_pressure.get(d.from_route_id, 0.0), d.bus_id),
        )

        actions: list[ReassignAction] = []
        used_buses: set[str] = set()
        used_routes: set[str] = set()

        for target_score, max_w, target_pat in pattern_scores:
            if len(actions) >= state.max_moves_per_interval:
                break
            if target_pat.route_id in used_routes:
                continue

            # Pick closest eligible donor on a clearly lower-pressure route
            best_donor: DonorBusCandidate | None = None
            best_dh = 10**9
            for d in donors:
                if d.bus_id in used_buses or d.from_route_id == target_pat.route_id:
                    continue
                d_press = route_pressure.get(d.from_route_id, 0.0)
                if d_press * self.min_pressure_ratio >= target_score:
                    continue
                dist_km = haversine_km(d.lat, d.lon, target_pat.start_lat, target_pat.start_lon)
                dh_sec = max(
                    state.min_deadhead_sec,
                    int(round((dist_km / state.deadhead_speed_kmh) * 3600.0)),
                )
                # Prefer close buses (deadhead <= 30 min) so the bus arrives while the surge is active
                if dh_sec <= 1800 and dh_sec < best_dh:
                    best_dh = dh_sec
                    best_donor = d

            if best_donor is None:
                continue

            used_buses.add(best_donor.bus_id)
            used_routes.add(target_pat.route_id)
            actions.append(
                ReassignAction(
                    bus_id=best_donor.bus_id,
                    from_route_id=best_donor.from_route_id,
                    to_route_id=target_pat.route_id,
                    to_pattern_id=target_pat.pattern_id,
                    effective_time_sec=t_sec + best_dh,
                    duration_sec=target_pat.est_duration_sec,
                    deadhead_sec=best_dh,
                    reason=f"high_stop_pressure(score={target_score:.1f},max_q={max_w})_donor_pressure={route_pressure.get(best_donor.from_route_id, 0.0):.1f}",
                )
            )

        return actions
