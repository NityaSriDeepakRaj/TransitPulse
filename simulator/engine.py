"""Scheduled-trip bus simulation engine with Step 2b/3/3b realism, reporting, and anomaly injection."""

from __future__ import annotations

import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any

import numpy as np

from simulator.config import SimConfig
from simulator.demand import DemandGenerator, format_sim_ts
from simulator.models import (
    AnomalyEvent,
    BusPositionEvent,
    BusState,
    QueueRequest,
    ScheduledTrip,
    SensorCountEvent,
    SimulationSummary,
    TicketEvent,
    TripStopTime,
)
from simulator.network import TransitNetwork, bearing_deg, haversine_km
from simulator.policies import (
    BusObs,
    DonorBusCandidate,
    FixedSchedulePolicy,
    PatternCandidateObs,
    Policy,
    PolicyState,
    ReassignAction,
    StopQueueObs,
)
from simulator.scenarios import ScenarioSpec, select_stops_in_radius
from simulator.sinks import EventSink


@dataclass(frozen=True)
class _TripAssignment:
    trip: ScheduledTrip
    bus_id: str


def _wait_stats(values: list[float]) -> dict[str, float | int]:
    if not values:
        return {"count": 0, "mean_sec": 0.0, "p50_sec": 0.0, "p95_sec": 0.0, "max_sec": 0.0, "gini": 0.0}
    arr = np.sort(np.asarray(values, dtype=np.float64))
    n = int(arr.size)
    total = float(np.sum(arr))
    if n <= 1 or total <= 0.0:
        gini = 0.0
    else:
        idx = np.arange(1, n + 1, dtype=np.float64)
        gini = float(np.sum((2.0 * idx - n - 1.0) * arr) / (n * total))
        gini = max(0.0, min(0.999999, gini))
    return {
        "count": n,
        "mean_sec": round(float(np.mean(arr)), 2),
        "p50_sec": round(float(np.percentile(arr, 50)), 2),
        "p95_sec": round(float(np.percentile(arr, 95)), 2),
        "max_sec": round(float(arr[-1]), 2),
        "gini": round(gini, 4),
    }


def _load_stats(values: list[float]) -> dict[str, float | int]:
    if not values:
        return {
            "segment_count": 0,
            "mean_load_factor_pct": 0.0,
            "p90_load_factor_pct": 0.0,
            "share_ge_90_pct": 0.0,
        }
    arr = np.asarray(values, dtype=np.float64)
    return {
        "segment_count": int(arr.size),
        "mean_load_factor_pct": round(float(np.mean(arr)), 2),
        "p90_load_factor_pct": round(float(np.percentile(arr, 90)), 2),
        "share_ge_90_pct": round(float(np.mean(arr >= 90.0) * 100.0), 2),
    }


def _apply_city_speed_slowdown(
    trip: ScheduledTrip,
    city_surges: tuple,
) -> ScheduledTrip:
    """Stretch segment travel times for segments departing during active city_surge windows."""
    if not city_surges:
        return trip
    sts = trip.stop_times
    new_sts: list[TripStopTime] = [sts[0]]
    cum_delay = 0
    for i in range(len(sts) - 1):
        prev_orig = sts[i]
        next_orig = sts[i + 1]
        cur_dep = prev_orig.departure_sec + cum_delay
        seg_dt = max(0, next_orig.arrival_sec - prev_orig.departure_sec)
        dwell_dt = max(0, next_orig.departure_sec - next_orig.arrival_sec)

        # Find slowest active speed_factor at segment departure
        sf = 1.0
        for cs in city_surges:
            if cs.start_sec <= cur_dep < cs.end_sec:
                sf = min(sf, cs.speed_factor)
        if sf < 1.0 and seg_dt > 0:
            stretched_dt = int(round(seg_dt / sf))
            cum_delay += stretched_dt - seg_dt

        new_arr = next_orig.arrival_sec + cum_delay
        new_dep = new_arr + dwell_dt
        new_sts.append(
            TripStopTime(
                stop_sequence=next_orig.stop_sequence,
                stop_id=next_orig.stop_id,
                arrival_sec=new_arr,
                departure_sec=new_dep,
            )
        )
    return ScheduledTrip(
        trip_id=trip.trip_id,
        route_id=trip.route_id,
        pattern_id=trip.pattern_id,
        service_id=trip.service_id,
        direction_id=trip.direction_id,
        stop_times=tuple(new_sts),
    )


def assign_buses_to_trips(
    network: TransitNetwork,
    config: SimConfig,
    scenario: ScenarioSpec | None = None,
) -> tuple[list[_TripAssignment], int]:
    """Apply scenario route_failures/speed_factors and deterministically chain physical buses."""
    cancelled = 0
    trips_to_run: list[ScheduledTrip] = []
    failures = scenario.route_failures if scenario is not None else ()
    city_surges = scenario.city_surges if scenario is not None else ()

    for trip in network.trips:
        short = network.route_short_names.get(trip.route_id, trip.route_id)
        is_failed = any(
            (rf.route.lower() == trip.route_id.lower() or rf.route.lower() == short.lower())
            and rf.start_sec <= trip.start_sec < rf.end_sec
            for rf in failures
        )
        if is_failed:
            cancelled += 1
            continue
        trips_to_run.append(_apply_city_speed_slowdown(trip, city_surges))

    assignments: list[_TripAssignment] = []
    idle_pool: dict[str, list[tuple[str, str, int]]] = defaultdict(list)
    route_counters: dict[str, int] = defaultdict(int)

    for trip in trips_to_run:
        start_stop = trip.stop_times[0].stop_id
        end_stop = trip.stop_times[-1].stop_id
        short = network.route_short_names.get(trip.route_id, trip.route_id)
        pool = idle_pool[trip.route_id]

        chosen_idx: int | None = None
        for idx, (_bid, prev_end_stop, avail_sec) in enumerate(pool):
            if prev_end_stop == start_stop and avail_sec <= trip.start_sec:
                chosen_idx = idx
                break

        if chosen_idx is not None:
            bid, _, _ = pool.pop(chosen_idx)
        else:
            route_counters[trip.route_id] += 1
            bid = f"BUS-{short}-{route_counters[trip.route_id]:02d}"

        pool.append((bid, end_stop, trip.end_sec + config.turnaround_buffer_sec))
        assignments.append(_TripAssignment(trip=trip, bus_id=bid))

    return assignments, cancelled


class SimulationEngine:
    """Runs scheduled trips, Poisson arrivals, reneging, any-route boarding, tickets, sensors, and anomalies."""

    def __init__(
        self,
        network: TransitNetwork,
        config: SimConfig,
        sink: EventSink,
        service_date: str = "2026-12-12",
        rng: np.random.Generator | None = None,
    ) -> None:
        self.network = network
        self.config = config
        self.sink = sink
        self.service_date = service_date
        self.rng = rng if rng is not None else np.random.default_rng(config.seed)
        self.anom_rng = np.random.default_rng(config.seed + 100003)
        self.sensor_rng = np.random.default_rng(config.seed + 200003)
        self.demand = DemandGenerator(network, config, self.rng, service_date=service_date)

    def _next_anom_uuid(self) -> str:
        return str(uuid.UUID(bytes=self.anom_rng.bytes(16), version=4))

    def _next_sensor_uuid(self) -> str:
        return str(uuid.UUID(bytes=self.sensor_rng.bytes(16), version=4))

    def _sort_eligible(self, eligible: list[QueueRequest], now_sec: float) -> list[QueueRequest]:
        if self.config.boarding_order == "fifo":
            return sorted(eligible, key=lambda r: (r.created_at_sec, r.seq_order))
        base_w = self.config.priority_base_weights
        step_s = self.config.aging_step_sec
        return sorted(
            eligible,
            key=lambda r: (
                -(base_w[r.priority_class] + max(0.0, now_sec - r.created_at_sec) / step_s),
                r.created_at_sec,
                r.seq_order,
            ),
        )

    def _emit_position_for_trip(
        self,
        bus: BusState,
        trip: ScheduledTrip,
        t_sec: int,
    ) -> BusPositionEvent | None:
        sts = trip.stop_times
        if t_sec < trip.start_sec or t_sec > trip.end_sec:
            return None

        seg_idx = 0
        for i in range(len(sts) - 1):
            if t_sec <= sts[i + 1].arrival_sec:
                seg_idx = i
                break
        else:
            seg_idx = len(sts) - 2

        prev_st = sts[seg_idx]
        next_st = sts[seg_idx + 1]
        s_prev = self.network.stops[prev_st.stop_id]
        s_next = self.network.stops[next_st.stop_id]

        t0 = prev_st.departure_sec
        t1 = next_st.arrival_sec
        if t1 > t0 and t_sec >= t0:
            frac = min(1.0, max(0.0, (t_sec - t0) / (t1 - t0)))
            lat = s_prev.lat + frac * (s_next.lat - s_prev.lat)
            lon = s_prev.lon + frac * (s_next.lon - s_prev.lon)
            dist_km = haversine_km(s_prev.lat, s_prev.lon, s_next.lat, s_next.lon)
            speed_kmh = round(dist_km / ((t1 - t0) / 3600.0), 2)
        else:
            lat, lon = s_prev.lat, s_prev.lon
            speed_kmh = 0.0

        hdg = round(bearing_deg(s_prev.lat, s_prev.lon, s_next.lat, s_next.lon), 2)
        pos = BusPositionEvent(
            ts_iso=format_sim_ts(self.service_date, t_sec),
            bus_id=bus.bus_id,
            route_id=trip.route_id,
            trip_id=trip.trip_id,
            lat=round(lat, 6),
            lon=round(lon, 6),
            speed_kmh=speed_kmh,
            heading_deg=hdg,
            next_stop_id=next_st.stop_id,
            stop_sequence=next_st.stop_sequence,
            onboard_count=len(bus.onboard),
            capacity=bus.capacity,
        )
        self.sink.emit_bus_position(pos)
        bus.last_pos_emit_sec = t_sec
        return pos

    def _plan_anomalies(
        self,
        assignments: list[_TripAssignment],
        start_sec: int,
        end_sec: int,
    ) -> tuple[dict[int, dict], dict[int, tuple[str, int, int]]]:
        """Select deterministic injected anomaly targets per trip."""
        cfg = self.config
        trip_ticket_anoms: dict[int, dict] = {}
        bus_to_trips: dict[str, list[int]] = defaultdict(list)

        in_window_indices = [
            i
            for i, asgn in enumerate(assignments)
            if not (asgn.trip.end_sec < start_sec or asgn.trip.start_sec >= end_sec)
        ]

        for idx in in_window_indices:
            bus_to_trips[assignments[idx].bus_id].append(idx)
            u = float(self.anom_rng.random())
            if u < cfg.missing_tickets_trip_share:
                trip_ticket_anoms[idx] = {
                    "kind": "missing_tickets",
                    "boarded_total": 0,
                    "tickets_missing": 0,
                }
            elif u < cfg.missing_tickets_trip_share + cfg.slow_ticketing_trip_share:
                delay = int(
                    self.anom_rng.integers(
                        cfg.slow_ticketing_delay_stops_min,
                        cfg.slow_ticketing_delay_stops_max + 1,
                    )
                )
                trip_ticket_anoms[idx] = {
                    "kind": "slow_ticketing",
                    "delay_stops": delay,
                    "delayed_tickets": 0,
                }

        trip_sensor_faults: dict[int, tuple[str, int, int]] = {}
        for bid in sorted(bus_to_trips):
            if float(self.anom_rng.random()) < cfg.sensor_fault_bus_share:
                t_choices = bus_to_trips[bid]
                chosen_trip_idx = int(t_choices[int(self.anom_rng.integers(0, len(t_choices)))])
                mode = "zero_read" if float(self.anom_rng.random()) < 0.5 else "stuck_read"
                stuck_b = int(self.anom_rng.integers(1, 5)) if mode == "stuck_read" else 0
                stuck_a = int(self.anom_rng.integers(0, 4)) if mode == "stuck_read" else 0
                trip_sensor_faults[chosen_trip_idx] = (mode, stuck_b, stuck_a)

        return trip_ticket_anoms, trip_sensor_faults

    def _build_pattern_templates(
        self,
        assignments: list[_TripAssignment],
    ) -> tuple[dict[str, tuple[tuple[str, ...], tuple[int, ...], tuple[int, ...]]], dict[str, PatternCandidateObs]]:
        """Compute representative segment/dwell timings per pattern_id for reassigned trips."""
        by_pat: dict[str, list[ScheduledTrip]] = defaultdict(list)
        for asgn in assignments:
            by_pat[asgn.trip.pattern_id].append(asgn.trip)

        templates: dict[str, tuple[tuple[str, ...], tuple[int, ...], tuple[int, ...]]] = {}
        pat_obs: dict[str, PatternCandidateObs] = {}
        for pid, pat in self.network.patterns.items():
            trips_p = by_pat.get(pid)
            if not trips_p or len(pat.stop_ids) < 2:
                continue
            ref = trips_p[0]
            n_stops = len(ref.stop_times)
            seg_samples = [[] for _ in range(n_stops - 1)]
            dwell_samples = [[] for _ in range(n_stops)]
            for tr in trips_p[:25]:
                if len(tr.stop_times) != n_stops:
                    continue
                for i in range(n_stops):
                    dwell_samples[i].append(max(0, tr.stop_times[i].departure_sec - tr.stop_times[i].arrival_sec))
                    if i < n_stops - 1:
                        seg_samples[i].append(max(30, tr.stop_times[i + 1].arrival_sec - tr.stop_times[i].departure_sec))
            seg_dts = tuple(int(np.median(s)) if s else 120 for s in seg_samples)
            dwell_dts = tuple(int(np.median(d)) if d else 0 for d in dwell_samples)
            templates[pid] = (pat.stop_ids, seg_dts, dwell_dts)

            start_stop = self.network.stops[pat.stop_ids[0]]
            est_dur = sum(seg_dts) + sum(dwell_dts)
            pat_obs[pid] = PatternCandidateObs(
                pattern_id=pid,
                route_id=pat.route_id,
                start_stop_id=pat.stop_ids[0],
                start_lat=start_stop.lat,
                start_lon=start_stop.lon,
                stop_ids=pat.stop_ids,
                est_duration_sec=est_dur,
            )
        return templates, pat_obs

    def run(
        self,
        event_multiplier_by_stop: dict[str, float] | None = None,
        scenario: ScenarioSpec | None = None,
        policy: Policy | None = None,
        control: Any | None = None,
        fork_state: dict[str, Any] | None = None,
        forced_actions: list[ReassignAction] | None = None,
        sample_stops: set[str] | None = None,
        sample_interval_sec: int = 120,
    ) -> SimulationSummary:
        """Execute full simulation over [config.start_sec, config.end_sec) or a 30-min fork."""
        cfg = self.config
        start_sec = cfg.start_sec
        end_sec = int(fork_state["end_sec"]) if fork_state is not None else cfg.end_sec
        tick_sec = cfg.tick_sec
        active_policy = policy if policy is not None else FixedSchedulePolicy()

        assignments, cancelled_trips = assign_buses_to_trips(self.network, cfg, scenario=scenario)
        base_assignment_count = len(assignments)
        pattern_templates, pattern_obs_map = self._build_pattern_templates(assignments)

        # Precompute last departure time per (origin_stop_id, dest_stop_id) across surviving trips
        last_od_any_bus: dict[tuple[str, str], int] = {}
        for asgn in assignments:
            sts = asgn.trip.stop_times
            for i, st in enumerate(sts[:-1]):
                for j in range(i + 1, len(sts)):
                    k = (st.stop_id, sts[j].stop_id)
                    if st.departure_sec > last_od_any_bus.get(k, -1):
                        last_od_any_bus[k] = st.departure_sec

        unique_buses: dict[str, BusState] = {}
        bus_home_route: dict[str, str] = {}
        bus_trip_indices: dict[str, list[int]] = defaultdict(list)
        route_trip_indices: dict[str, list[int]] = defaultdict(list)
        bus_pos_ll: dict[str, tuple[float, float]] = {}

        for idx, asgn in enumerate(assignments):
            bid = asgn.bus_id
            bus_trip_indices[bid].append(idx)
            route_trip_indices[asgn.trip.route_id].append(idx)
            if bid not in unique_buses:
                first_stop = self.network.stops[asgn.trip.stop_times[0].stop_id]
                bus_pos_ll[bid] = (first_stop.lat, first_stop.lon)
                bus_home_route[bid] = asgn.trip.route_id
                unique_buses[bid] = BusState(
                    bus_id=bid,
                    route_id=asgn.trip.route_id,
                    trip_id=asgn.trip.trip_id,
                    pattern_id=asgn.trip.pattern_id,
                    capacity=cfg.bus_capacity,
                    status="active",
                )
        self.sink.register_buses(list(unique_buses.values()))

        bus_active_trip: dict[str, int | None] = {bid: None for bid in unique_buses}
        bus_current_route: dict[str, str] = dict(bus_home_route)
        bus_deadhead_until: dict[str, int] = {bid: -1 for bid in unique_buses}
        bus_cooldown_until: dict[str, int] = {bid: -1 for bid in unique_buses}
        cancelled_by_reassign: set[int] = set()
        reassigned_trip_indices: set[int] = set()
        reassignment_actions_log: list[dict] = []
        recent_sensor_buffer: list[SensorCountEvent] = []

        trip_ticket_anoms: dict[int, dict] = {}
        trip_sensor_faults: dict[int, tuple[str, int, int]] = {}
        if fork_state is None:
            trip_ticket_anoms, trip_sensor_faults = self._plan_anomalies(assignments, start_sec, end_sec)

        # Precompute zone_surge stop sets from scenario
        zone_stop_sets: list[tuple[str, set[str], float, int, int]] = []
        if scenario is not None:
            for zs in scenario.zone_surges:
                zstops = select_stops_in_radius(self.network, zs.lat, zs.lon, zs.radius_km)
                zone_stop_sets.append((zs.name, zstops, zs.multiplier, zs.start_sec, zs.end_sec))

        sensor_fault_counts: dict[int, int] = defaultdict(int)
        over_travel_map: dict[str, tuple[str, int, int]] = {}

        n_ticks = max(1, (end_sec - start_sec + tick_sec - 1) // tick_sec)
        tick_events: list[list[tuple[int, int, int]]] = [[] for _ in range(n_ticks)]
        tick_starts: list[list[int]] = [[] for _ in range(n_ticks)]
        tick_ends: list[list[int]] = [[] for _ in range(n_ticks)]

        for trip_idx, asgn in enumerate(assignments):
            trip = asgn.trip
            if trip.end_sec < start_sec or trip.start_sec >= end_sec:
                continue
            s_tick = max(0, (trip.start_sec - start_sec) // tick_sec)
            if s_tick < n_ticks:
                tick_starts[s_tick].append(trip_idx)
            e_tick = min(n_ticks - 1, max(0, (trip.end_sec - start_sec) // tick_sec))
            tick_ends[e_tick].append(trip_idx)
            for stop_idx, st in enumerate(trip.stop_times):
                if start_sec <= st.arrival_sec < end_sec:
                    t_idx = (st.arrival_sec - start_sec) // tick_sec
                    tick_events[t_idx].append((st.arrival_sec, trip_idx, stop_idx))

        active_trips: dict[int, BusState] = {}
        stop_queues: dict[str, list[QueueRequest]] = defaultdict(list)
        stop_min_abandon: dict[str, float] = {}
        summary = SimulationSummary(buses_used=len(unique_buses), cancelled_trips=cancelled_trips)
        bypassed_ids: set[str] = set()
        trips_started: set[int] = set()

        # Restore forked live state if running a twin preview branch
        start_tick_idx = 0
        if fork_state is not None:
            self.rng.bit_generator.state = fork_state["rng_state"]
            self.anom_rng.bit_generator.state = fork_state["anom_rng_state"]
            self.sensor_rng.bit_generator.state = fork_state["sensor_rng_state"]
            self.demand._seq_counter = int(fork_state["seq_counter"])
            cancelled_by_reassign.update(fork_state.get("cancelled_by_reassign", ()))
            bus_active_trip.update(fork_state["bus_active_trip"])
            bus_current_route.update(fork_state["bus_current_route"])
            bus_deadhead_until.update(fork_state["bus_deadhead_until"])
            bus_cooldown_until.update(fork_state["bus_cooldown_until"])
            bus_pos_ll.update(fork_state["bus_pos_ll"])
            if fork_state.get("zone_stop_sets") is not None:
                zone_stop_sets = [(zn, set(zs), float(m), int(s), int(e)) for zn, zs, m, s, e in fork_state["zone_stop_sets"]]

            for extra_trip, extra_bid in fork_state.get("extra_assignments", ()):
                new_idx = len(assignments)
                assignments.append(_TripAssignment(trip=extra_trip, bus_id=extra_bid))
                reassigned_trip_indices.add(new_idx)
                route_trip_indices[extra_trip.route_id].append(new_idx)
                if extra_trip.end_sec >= start_sec and extra_trip.start_sec < end_sec:
                    s_tk = max(0, (extra_trip.start_sec - start_sec) // tick_sec)
                    if s_tk < n_ticks:
                        tick_starts[s_tk].append(new_idx)
                    e_tk = min(n_ticks - 1, max(0, (extra_trip.end_sec - start_sec) // tick_sec))
                    tick_ends[e_tk].append(new_idx)
                    for s_i, st_k in enumerate(extra_trip.stop_times):
                        if start_sec <= st_k.arrival_sec < end_sec:
                            tk = (st_k.arrival_sec - start_sec) // tick_sec
                            tick_events[tk].append((st_k.arrival_sec, new_idx, s_i))

            from dataclasses import replace as _dc_replace

            for ti, b_state in fork_state["active_trips"].items():
                active_trips[ti] = BusState(
                    bus_id=b_state.bus_id,
                    route_id=b_state.route_id,
                    trip_id=b_state.trip_id,
                    pattern_id=b_state.pattern_id,
                    capacity=b_state.capacity,
                    status=b_state.status,
                    last_pos_emit_sec=b_state.last_pos_emit_sec,
                    max_load_seen=b_state.max_load_seen,
                    onboard=[_dc_replace(r) for r in b_state.onboard],
                )
            for sid, q_list in fork_state["stop_queues"].items():
                copied_q = [_dc_replace(r) for r in q_list]
                stop_queues[sid] = copied_q
                if copied_q:
                    stop_min_abandon[sid] = min(r.abandon_at_sec for r in copied_q)

            start_tick_idx = max(0, (int(fork_state["t0"]) - start_sec) // tick_sec)

        # Report accumulators (hours mapped to 0..23)
        hourly_arrivals: dict[int, int] = defaultdict(int)
        hourly_no_service_skipped: dict[int, int] = defaultdict(int)
        hourly_boarded: dict[int, int] = defaultdict(int)
        hourly_abandoned: dict[int, int] = defaultdict(int)
        hourly_bypass_events: dict[int, int] = defaultdict(int)
        hourly_segment_loads: dict[int, list[float]] = defaultdict(list)
        wait_all: list[float] = []
        effective_wait_all: list[float] = []
        wait_by_hour: dict[int, list[float]] = defaultdict(list)
        wait_by_priority: dict[str, list[float]] = defaultdict(list)

        # Per-stop report accumulators & observable recent-arrival timestamps for ML policy features
        stop_arrivals: dict[str, int] = defaultdict(int)
        stop_arrival_times_hist: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=1500))
        track_policy_arrivals = type(active_policy) is not FixedSchedulePolicy
        stop_boarded: dict[str, int] = defaultdict(int)
        stop_abandoned: dict[str, int] = defaultdict(int)
        stop_bypass_events: dict[str, int] = defaultdict(int)
        stop_boarded_waits: dict[str, list[float]] = defaultdict(list)
        stop_effective_waits: dict[str, list[float]] = defaultdict(list)

        def record_anomaly(anom: AnomalyEvent) -> None:
            self.sink.emit_ground_truth_anomaly(anom)
            summary.anomalies_by_type[anom.type] = summary.anomalies_by_type.get(anom.type, 0) + 1

        def expire_stop_queue(sid: str, cutoff_sec: float) -> None:
            if stop_min_abandon.get(sid, float("inf")) > cutoff_sec:
                return
            q = stop_queues.get(sid)
            if not q:
                stop_min_abandon[sid] = float("inf")
                return
            kept: list[QueueRequest] = []
            next_min = float("inf")
            for req in q:
                if req.abandon_at_sec <= cutoff_sec:
                    req.status = "abandoned"
                    self.sink.update_queue_request(req)
                    summary.total_abandoned += 1
                    hourly_abandoned[int(req.abandon_at_sec // 3600) % 24] += 1
                    abnd_wait = max(0.0, req.abandon_at_sec - req.created_at_sec)
                    effective_wait_all.append(abnd_wait)
                    stop_abandoned[sid] += 1
                    stop_effective_waits[sid].append(abnd_wait)
                else:
                    kept.append(req)
                    if req.abandon_at_sec < next_min:
                        next_min = req.abandon_at_sec
            stop_queues[sid] = kept
            stop_min_abandon[sid] = next_min

        import bisect

        def can_reassign_bus(
            bid: str,
            t_now: int,
            busy_end: int,
            precomputed_route_data: dict[str, tuple[list[int], list[int], list[int | None], list[int]]] | None = None,
        ) -> tuple[bool, list[int]]:
            """Check bus idle/cooldown and verify from_route keeps >=min_buses and <=max_headway."""
            if bus_active_trip.get(bid) is not None:
                return False, []
            if bus_deadhead_until.get(bid, -1) > t_now or bus_cooldown_until.get(bid, -1) > t_now:
                return False, []
            home_rid = bus_home_route[bid]
            overlapping = [
                ti
                for ti in bus_trip_indices[bid]
                if ti not in cancelled_by_reassign and t_now <= assignments[ti].trip.start_sec <= busy_end
            ]
            if not overlapping:
                return True, []

            ov_set = set(overlapping)
            if precomputed_route_data is not None:
                r_starts, r_ends, r_dirs, r_tis = precomputed_route_data[home_rid]
                # Count trips overlapping [t_now, busy_end] excluding ov_set
                hi_idx = bisect.bisect_right(r_starts, busy_end)
                in_win = 0
                for k in range(hi_idx):
                    if r_ends[k] >= t_now and r_tis[k] not in ov_set:
                        in_win += 1
                if in_win < cfg.min_buses_per_route:
                    return False, []
                for ci in overlapping:
                    c_trip = assignments[ci].trip
                    c_start = c_trip.start_sec
                    c_dir = c_trip.direction_id
                    pos = bisect.bisect_left(r_starts, c_start)
                    prev_start = None
                    for k in range(pos - 1, -1, -1):
                        if r_tis[k] not in ov_set and (c_dir is None or r_dirs[k] == c_dir):
                            prev_start = r_starts[k]
                            break
                    next_start = None
                    for k in range(pos, len(r_starts)):
                        if r_tis[k] not in ov_set and (c_dir is None or r_dirs[k] == c_dir):
                            next_start = r_starts[k]
                            break
                    if prev_start is not None and next_start is not None:
                        if (next_start - prev_start) > cfg.max_headway_sec:
                            return False, []
                return True, overlapping

            remaining_route_trips = [ti for ti in route_trip_indices[home_rid] if ti not in cancelled_by_reassign and ti not in ov_set]
            in_win = sum(
                1
                for ti in remaining_route_trips
                if not (assignments[ti].trip.end_sec < t_now or assignments[ti].trip.start_sec > busy_end)
            )
            if in_win < cfg.min_buses_per_route:
                return False, []

            for ci in overlapping:
                c_trip = assignments[ci].trip
                same_dir = [
                    ti
                    for ti in remaining_route_trips
                    if c_trip.direction_id is None or assignments[ti].trip.direction_id == c_trip.direction_id
                ]
                prev_start = max(
                    (assignments[ti].trip.start_sec for ti in same_dir if assignments[ti].trip.start_sec <= c_trip.start_sec),
                    default=None,
                )
                next_start = min(
                    (assignments[ti].trip.start_sec for ti in same_dir if assignments[ti].trip.start_sec >= c_trip.start_sec),
                    default=None,
                )
                if prev_start is not None and next_start is not None:
                    if (next_start - prev_start) > cfg.max_headway_sec:
                        return False, []
            return True, overlapping

        def build_policy_state(t_now: int) -> PolicyState:
            sq_obs: dict[str, StopQueueObs] = {}
            cut_5m = float(t_now) - 300.0
            cut_10m = float(t_now) - 600.0
            cut_15m = float(t_now) - 900.0
            for sid, q in stop_queues.items():
                if not q:
                    continue
                stop_obj = self.network.stops[sid]
                waits = [max(0.0, float(t_now) - r.created_at_sec) for r in q]
                atimes = stop_arrival_times_hist.get(sid)
                if atimes:
                    while atimes and atimes[0] <= cut_15m:
                        atimes.popleft()
                    a5 = sum(1 for t_a in atimes if t_a > cut_5m)
                    a10 = sum(1 for t_a in atimes if t_a > cut_10m)
                    a15 = len(atimes)
                else:
                    a5 = a10 = a15 = 0
                sq_obs[sid] = StopQueueObs(
                    stop_id=sid,
                    lat=stop_obj.lat,
                    lon=stop_obj.lon,
                    waiting_count=len(q),
                    bypassed_count=sum(1 for r in q if r.status == "bypassed"),
                    oldest_wait_sec=max(waits),
                    mean_wait_sec=sum(waits) / len(waits),
                    wait_p95_sec=float(np.percentile(waits, 95)),
                    arrivals_5m=a5,
                    arrivals_10m=a10,
                    arrivals_15m=a15,
                    w_ward_routes=float(stop_obj.w_ward_routes),
                )

            precomputed_route_data: dict[str, tuple[list[int], list[int], list[int | None], list[int]]] = {}
            for rid, t_list in route_trip_indices.items():
                items = [
                    (assignments[ti].trip.start_sec, assignments[ti].trip.end_sec, assignments[ti].trip.direction_id, ti)
                    for ti in t_list
                    if ti not in cancelled_by_reassign
                ]
                items.sort(key=lambda x: x[0])
                precomputed_route_data[rid] = (
                    [x[0] for x in items],
                    [x[1] for x in items],
                    [x[2] for x in items],
                    [x[3] for x in items],
                )

            bus_obs: dict[str, BusObs] = {}
            donors: list[DonorBusCandidate] = []
            for bid, b_meta in unique_buses.items():
                act_ti = bus_active_trip[bid]
                onboard_cnt = len(active_trips[act_ti].onboard) if act_ti is not None and act_ti in active_trips else 0
                lat_b, lon_b = bus_pos_ll[bid]
                next_start = None
                for ti in bus_trip_indices[bid]:
                    if ti not in cancelled_by_reassign:
                        st_s = assignments[ti].trip.start_sec
                        if st_s >= t_now:
                            next_start = st_s
                            break
                is_idle = act_ti is None and bus_deadhead_until[bid] <= t_now
                bus_obs[bid] = BusObs(
                    bus_id=bid,
                    home_route_id=bus_home_route[bid],
                    current_route_id=bus_current_route[bid],
                    lat=lat_b,
                    lon=lon_b,
                    onboard_count=onboard_cnt,
                    capacity=b_meta.capacity,
                    is_idle=is_idle,
                    cooldown_until_sec=bus_cooldown_until[bid],
                    next_trip_start_sec=next_start,
                )
                if is_idle and bus_cooldown_until[bid] <= t_now:
                    ok_donor, _ = can_reassign_bus(
                        bid, t_now, t_now + 3600, precomputed_route_data=precomputed_route_data
                    )
                    if ok_donor:
                        donors.append(
                            DonorBusCandidate(
                                bus_id=bid,
                                from_route_id=bus_home_route[bid],
                                lat=lat_b,
                                lon=lon_b,
                            )
                        )

            return PolicyState(
                t_sec=t_now,
                stop_queues=sq_obs,
                buses=bus_obs,
                recent_sensor_counts=tuple(recent_sensor_buffer),
                patterns=pattern_obs_map,
                donor_candidates=tuple(donors),
                max_moves_per_interval=cfg.max_moves_per_interval,
                deadhead_speed_kmh=cfg.deadhead_speed_kmh,
                min_deadhead_sec=cfg.min_deadhead_sec,
            )

        def execute_reassignments(actions: list[ReassignAction], t_now: int) -> None:
            accepted = 0
            for act in actions:
                if accepted >= cfg.max_moves_per_interval:
                    break
                if act.bus_id not in unique_buses or act.from_route_id == act.to_route_id:
                    continue
                tmpl = pattern_templates.get(act.to_pattern_id)
                if tmpl is None:
                    continue
                stop_ids_t, seg_dts, dwell_dts = tmpl
                target_start = self.network.stops[stop_ids_t[0]]
                cur_lat, cur_lon = bus_pos_ll[act.bus_id]
                dist_km = haversine_km(cur_lat, cur_lon, target_start.lat, target_start.lon)
                req_dh = max(
                    cfg.min_deadhead_sec,
                    int(round((dist_km / cfg.deadhead_speed_kmh) * 3600.0)),
                )
                eff_sec = max(t_now + req_dh, act.effective_time_sec)
                if eff_sec >= end_sec:
                    continue

                trip_dur = sum(seg_dts) + sum(dwell_dts)
                busy_end = eff_sec + trip_dur + cfg.turnaround_buffer_sec
                ok, overlapping = can_reassign_bus(act.bus_id, t_now, busy_end)
                if not ok:
                    continue

                cancelled_by_reassign.update(overlapping)
                # Build synthetic ScheduledTrip for the reassigned bus
                new_sts: list[TripStopTime] = []
                cur_t = eff_sec
                for k, sid_k in enumerate(stop_ids_t):
                    arr_k = cur_t
                    dep_k = arr_k + dwell_dts[k]
                    new_sts.append(TripStopTime(stop_sequence=k + 1, stop_id=sid_k, arrival_sec=arr_k, departure_sec=dep_k))
                    if k < len(seg_dts):
                        cur_t = dep_k + seg_dts[k]

                new_trip = ScheduledTrip(
                    trip_id=f"REASSIGN-{act.bus_id}-{t_now}",
                    route_id=act.to_route_id,
                    pattern_id=act.to_pattern_id,
                    service_id="reassigned",
                    direction_id=self.network.patterns[act.to_pattern_id].direction_id,
                    stop_times=tuple(new_sts),
                )
                new_idx = len(assignments)
                assignments.append(_TripAssignment(trip=new_trip, bus_id=act.bus_id))
                reassigned_trip_indices.add(new_idx)
                route_trip_indices[act.to_route_id].append(new_idx)

                # Register into tick buckets
                s_tick = max(0, (new_trip.start_sec - start_sec) // tick_sec)
                if s_tick < n_ticks:
                    tick_starts[s_tick].append(new_idx)
                e_tick = min(n_ticks - 1, max(0, (new_trip.end_sec - start_sec) // tick_sec))
                tick_ends[e_tick].append(new_idx)
                for s_idx, st_k in enumerate(new_trip.stop_times):
                    if start_sec <= st_k.arrival_sec < end_sec:
                        tk = (st_k.arrival_sec - start_sec) // tick_sec
                        tick_events[tk].append((st_k.arrival_sec, new_idx, s_idx))

                bus_current_route[act.bus_id] = act.to_route_id
                bus_deadhead_until[act.bus_id] = eff_sec
                bus_cooldown_until[act.bus_id] = eff_sec + trip_dur + cfg.bus_cooldown_sec
                bus_pos_ll[act.bus_id] = (target_start.lat, target_start.lon)

                summary.buses_moved += 1
                summary.reassigned_trips += 1
                summary.total_deadhead_sec += req_dh
                reassignment_actions_log.append(
                    {
                        "time_sec": t_now,
                        "ts_iso": format_sim_ts(self.service_date, float(t_now)),
                        "bus_id": act.bus_id,
                        "from_route_id": act.from_route_id,
                        "to_route_id": act.to_route_id,
                        "to_pattern_id": act.to_pattern_id,
                        "deadhead_sec": req_dh,
                        "effective_time_sec": eff_sec,
                        "duration_sec": trip_dur,
                        "reason": act.reason,
                    }
                )
                accepted += 1

        from simulator.sinks import NullSink

        is_null_sink = type(self.sink) is NullSink
        pending_forced: list[ReassignAction] = list(forced_actions or ())
        twin_series: list[dict[str, Any]] = []
        twin_t0 = int(fork_state["t0"]) if fork_state is not None else start_sec
        twin_focus = set(sample_stops or ())
        prev_sample_waiting: dict[str, int] = {
            sid: len(stop_queues.get(sid, ())) for sid in twin_focus
        }
        next_sample_sec = twin_t0

        def _capture_fork_snapshot(cur_t0: int) -> dict[str, Any]:
            from dataclasses import replace as _dc_replace

            return {
                "t0": cur_t0,
                "start_sec": start_sec,
                "seed": cfg.seed,
                "base_rate": cfg.base_rate,
                "boarding_order": cfg.boarding_order,
                "scenario_name": scenario.name if scenario is not None else None,
                "rng_state": self.rng.bit_generator.state,
                "anom_rng_state": self.anom_rng.bit_generator.state,
                "sensor_rng_state": self.sensor_rng.bit_generator.state,
                "seq_counter": self.demand._seq_counter,
                "cancelled_by_reassign": set(cancelled_by_reassign),
                "bus_active_trip": dict(bus_active_trip),
                "bus_current_route": dict(bus_current_route),
                "bus_deadhead_until": dict(bus_deadhead_until),
                "bus_cooldown_until": dict(bus_cooldown_until),
                "bus_pos_ll": dict(bus_pos_ll),
                "zone_stop_sets": [(zn, set(zs), m, s, e) for zn, zs, m, s, e in zone_stop_sets],
                "extra_assignments": [
                    (assignments[i].trip, assignments[i].bus_id)
                    for i in range(base_assignment_count, len(assignments))
                ],
                "active_trips": {
                    ti: BusState(
                        bus_id=b.bus_id,
                        route_id=b.route_id,
                        trip_id=b.trip_id,
                        pattern_id=b.pattern_id,
                        capacity=b.capacity,
                        status=b.status,
                        last_pos_emit_sec=b.last_pos_emit_sec,
                        max_load_seen=b.max_load_seen,
                        onboard=[_dc_replace(r) for r in b.onboard],
                    )
                    for ti, b in active_trips.items()
                },
                "stop_queues": {
                    sid: [_dc_replace(r) for r in q]
                    for sid, q in stop_queues.items()
                    if q
                },
            }

        def _record_twin_sample(cur_sec: int) -> None:
            if not twin_focus:
                return
            import yaml
            from simulator.config import DEFAULT_CONSTANTS_PATH

            if not hasattr(_record_twin_sample, "_consts"):
                _record_twin_sample._consts = yaml.safe_load(DEFAULT_CONSTANTS_PATH.read_text(encoding="utf-8"))  # type: ignore[attr-defined]
            rc = _record_twin_sample._consts  # type: ignore[attr-defined]
            cw = rc["cpi"]["weights"]
            sla = rc["sla"]
            cap = max(1, int(rc["fleet"]["default_bus_capacity"]))
            dens_ref = float(sla.get("density_ref_count", 250))
            gr_ref = float(sla.get("growth_ref_rate_per_min", 6.0))
            uns_ref = float(sla.get("unserved_ref_count", 250))
            wait_sat = float(rc["cpi"]["wait_saturation_multiplier"]) * float(sla["horizon_sec"])
            min_floor = int(sla["min_available_seats_floor"])

            route_free: dict[str, int] = defaultdict(int)
            for b in active_trips.values():
                route_free[b.route_id] += max(0, b.capacity - len(b.onboard))
            stop_route_map = getattr(self.network, "stop_routes", None)

            cpis: list[float] = []
            cur_waits: list[float] = []
            waiting_tot = 0
            bypassed_now = 0
            abnd_tot = sum(stop_abandoned.get(sid, 0) for sid in twin_focus)
            dt_sample_min = max(1.0, sample_interval_sec / 60.0)

            for sid in twin_focus:
                q = stop_queues.get(sid, ())
                w = len(q)
                waiting_tot += w
                prev_w = prev_sample_waiting.get(sid, w)
                gr = max(0.0, (w - prev_w) / dt_sample_min)
                prev_sample_waiting[sid] = w
                if w == 0:
                    cpis.append(0.0)
                    continue
                byp = sum(1 for r in q if r.status == "bypassed" or r.bypass_count > 0)
                bypassed_now += byp
                waits_s = [max(0.0, float(cur_sec) - r.created_at_sec) for r in q]
                cur_waits.extend(waits_s)
                wp95 = float(np.percentile(waits_s, 95))
                if stop_route_map is not None:
                    avail = sum(route_free.get(rid, 0) for rid in stop_route_map.get(sid, ()))
                else:
                    avail = 0
                c_avail = max(min_floor, avail)
                cpi_s = 100.0 * (
                    cw["density"] * min(1.0, w / dens_ref)
                    + cw["wait_time"] * min(1.0, wp95 / wait_sat)
                    + cw["capacity_shortage"] * min(1.0, max(0.0, w - c_avail) / float(w))
                    + cw["growth_rate"] * min(1.0, gr / gr_ref)
                    + cw["unserved"] * min(1.0, byp / uns_ref)
                )
                cpis.append(min(100.0, max(0.0, cpi_s)))

            window_waits = list(cur_waits)
            for sid in twin_focus:
                window_waits.extend(stop_effective_waits.get(sid, ()))
            mean_wait = round(float(np.mean(window_waits)), 2) if window_waits else 0.0
            mean_cpi = round(float(np.mean(cpis)), 2) if cpis else 0.0

            twin_series.append(
                {
                    "offset_min": int(round((cur_sec - twin_t0) / 60.0)),
                    "sim_time_sec": cur_sec,
                    "mean_cpi": mean_cpi,
                    "mean_wait_sec": mean_wait,
                    "waiting_passengers": waiting_tot,
                    "unserved_count": bypassed_now + abnd_tot,
                }
            )

        if fork_state is not None and twin_focus:
            _record_twin_sample(twin_t0)
            next_sample_sec = twin_t0 + sample_interval_sec

        for t_idx in range(start_tick_idx, n_ticks):
            t0 = start_sec + t_idx * tick_sec
            dt = min(tick_sec, end_sec - t0)

            if control is not None:
                while getattr(control, "paused", False) and not getattr(control, "stop_requested", False):
                    if getattr(control, "has_snapshot_request", lambda: False)():
                        control.fulfill_snapshot(_capture_fork_snapshot(t0))
                    time.sleep(0.05)
                if getattr(control, "stop_requested", False):
                    break
                control.update_clock(t0, format_sim_ts(self.service_date, float(t0)))

                # Drain dynamic zone surges (e.g. "trigger fair now")
                for zs_name, zs_stops, zs_mult, zs_start, zs_end in control.pop_zone_surges(
                    self.network, t0
                ):
                    zone_stop_sets.append((zs_name, zs_stops, zs_mult, zs_start, zs_end))

                # Drain real passenger cancellations
                for cancel_id in control.pop_cancelled_request_ids():
                    for sid, q in stop_queues.items():
                        for req in q:
                            if req.request_id == cancel_id and req.status in {"waiting", "bypassed"}:
                                req.status = "cancelled"
                        stop_queues[sid] = [r for r in q if r.request_id != cancel_id]

                # Drain real passenger queue joins into the exact same stop_queues as simulated riders
                for ext in control.pop_external_queue_requests():
                    sid = ext["stop_id"]
                    if sid not in self.network.stops:
                        continue
                    dest_id = ext.get("destination_stop_id")
                    if not dest_id and sid in self.network.od_choices:
                        _r, dest_id = self.demand._sample_destination(sid)
                    if not dest_id:
                        continue
                    self.demand._seq_counter += 1
                    t_arr = float(t0)
                    req_obj = QueueRequest(
                        request_id=ext["request_id"],
                        passenger_id=ext.get("passenger_id") or ext["request_id"],
                        stop_id=sid,
                        route_id=ext.get("route_id"),
                        destination_stop_id=dest_id,
                        priority_class=ext.get("priority_class", "general"),
                        status="waiting",
                        bypass_count=0,
                        created_at_sec=t_arr,
                        created_at_iso=ext.get("created_at") or format_sim_ts(self.service_date, t_arr),
                        seq_order=self.demand._seq_counter,
                        abandon_at_sec=t_arr + cfg.patience_mean_sec,
                    )
                    stop_queues[sid].append(req_obj)
                    if req_obj.abandon_at_sec < stop_min_abandon.get(sid, float("inf")):
                        stop_min_abandon[sid] = req_obj.abandon_at_sec
                    stop_arrivals[sid] += 1
                    if track_policy_arrivals:
                        stop_arrival_times_hist[sid].append(t_arr)
                    summary.total_arrivals += 1

                # Drain external ReassignActions pushed from backend admin accept
                ext_actions = control.pop_actions(t0, pattern_obs_map, bus_current_route)
                if ext_actions:
                    execute_reassignments(ext_actions, t0)

                if getattr(control, "has_snapshot_request", lambda: False)():
                    control.fulfill_snapshot(_capture_fork_snapshot(t0))

            # Apply forced twin actions (retried across ticks if a target bus is finishing a trip)
            if pending_forced:
                still_pending: list[ReassignAction] = []
                for act in pending_forced:
                    before_cnt = summary.buses_moved
                    execute_reassignments([act], t0)
                    if summary.buses_moved == before_cnt:
                        still_pending.append(act)
                pending_forced = still_pending

            # Policy decision hook every decision_interval_sec
            if cfg.decision_interval_sec > 0 and (t0 - start_sec) % cfg.decision_interval_sec == 0:
                recent_sensor_buffer.clear()
                if type(active_policy) is not FixedSchedulePolicy:
                    p_state = build_policy_state(t0)
                    actions = active_policy.decide(p_state, t0)
                    if actions:
                        execute_reassignments(actions, t0)

            for trip_idx in tick_starts[t_idx]:
                if trip_idx in cancelled_by_reassign:
                    continue
                asgn = assignments[trip_idx]
                bus_active_trip[asgn.bus_id] = trip_idx
                bus_current_route[asgn.bus_id] = asgn.trip.route_id
                active_trips[trip_idx] = BusState(
                    bus_id=asgn.bus_id,
                    route_id=asgn.trip.route_id,
                    trip_id=asgn.trip.trip_id,
                    pattern_id=asgn.trip.pattern_id,
                    capacity=cfg.bus_capacity,
                    status="reassigned" if trip_idx in reassigned_trip_indices else "active",
                )
                trips_started.add(trip_idx)

            # Compose active scenario event multipliers for this tick [t0, t0+dt)
            tick_mult_by_stop = dict(event_multiplier_by_stop) if event_multiplier_by_stop else None
            if scenario is not None and (zone_stop_sets or scenario.city_surges):
                city_mult = 1.0
                for cs in scenario.city_surges:
                    if cs.start_sec <= t0 < cs.end_sec:
                        city_mult *= cs.multiplier
                active_zones = [
                    (zstops, mult)
                    for _zname, zstops, mult, zstart, zend in zone_stop_sets
                    if zstart <= t0 < zend
                ]
                if city_mult != 1.0 or active_zones:
                    if tick_mult_by_stop is None:
                        tick_mult_by_stop = {}
                    if city_mult != 1.0:
                        for sid in self.demand.origin_stop_ids:
                            tick_mult_by_stop[sid] = tick_mult_by_stop.get(sid, cfg.event_multiplier) * city_mult
                    for zstops, mult in active_zones:
                        for sid in zstops:
                            if sid in self.network.stops:
                                tick_mult_by_stop[sid] = tick_mult_by_stop.get(sid, cfg.event_multiplier) * mult

            arrivals = self.demand.sample_tick(t0, dt, event_multiplier_by_stop=tick_mult_by_stop)
            arr_ptr = 0
            n_arr = len(arrivals)

            def flush_arrivals_up_to(cutoff_sec: float) -> None:
                nonlocal arr_ptr
                while arr_ptr < n_arr and arrivals[arr_ptr][0].created_at_sec <= cutoff_sec:
                    pax, req = arrivals[arr_ptr]
                    arr_ptr += 1
                    # Requirement 3: skip arrival if no remaining scheduled bus serves origin -> destination
                    last_sec = last_od_any_bus.get((req.stop_id, req.destination_stop_id), -1)
                    if req.created_at_sec > last_sec:
                        summary.no_service_skipped += 1
                        hourly_no_service_skipped[int(req.created_at_sec // 3600) % 24] += 1
                        continue
                    stop_queues[req.stop_id].append(req)
                    if req.abandon_at_sec < stop_min_abandon.get(req.stop_id, float("inf")):
                        stop_min_abandon[req.stop_id] = req.abandon_at_sec
                    self.sink.emit_passenger(pax)
                    self.sink.emit_queue_request(req)
                    summary.total_arrivals += 1
                    hourly_arrivals[int(pax.created_at_sec // 3600) % 24] += 1
                    stop_arrivals[req.stop_id] += 1
                    if track_policy_arrivals:
                        stop_arrival_times_hist[req.stop_id].append(req.created_at_sec)

            events = tick_events[t_idx]
            if events:
                events.sort(key=lambda e: (e[0], assignments[e[1]].trip.route_id, assignments[e[1]].trip.trip_id))
                for arr_sec, trip_idx, stop_idx in events:
                    if trip_idx in cancelled_by_reassign:
                        continue
                    flush_arrivals_up_to(float(arr_sec))
                    bus = active_trips.get(trip_idx)
                    if bus is None:
                        asgn = assignments[trip_idx]
                        bus_active_trip[asgn.bus_id] = trip_idx
                        bus_current_route[asgn.bus_id] = asgn.trip.route_id
                        bus = BusState(
                            bus_id=asgn.bus_id,
                            route_id=asgn.trip.route_id,
                            trip_id=asgn.trip.trip_id,
                            pattern_id=asgn.trip.pattern_id,
                            capacity=cfg.bus_capacity,
                            status="reassigned" if trip_idx in reassigned_trip_indices else "active",
                        )
                        active_trips[trip_idx] = bus
                        trips_started.add(trip_idx)

                    trip = assignments[trip_idx].trip
                    sts = trip.stop_times
                    st = sts[stop_idx]
                    stop_ll = self.network.stops[st.stop_id]
                    bus_pos_ll[bus.bus_id] = (stop_ll.lat, stop_ll.lon)
                    is_last_stop = stop_idx == len(sts) - 1
                    arr_iso = format_sim_ts(self.service_date, float(arr_sec))
                    ev_hour = int(arr_sec // 3600) % 24

                    # Expire reneging passengers at this stop up to arr_sec before boarding
                    expire_stop_queue(st.stop_id, float(arr_sec))

                    # 1. Alight passengers whose destination is this stop
                    actual_alighted_here = 0
                    if bus.onboard:
                        staying: list[QueueRequest] = []
                        for onboard_req in bus.onboard:
                            if onboard_req.destination_stop_id == st.stop_id or is_last_stop:
                                actual_alighted_here += 1
                                ot = over_travel_map.pop(onboard_req.request_id, None)
                                if ot is not None:
                                    tkt_dest_id, tkt_dest_idx, act_dest_idx = ot
                                    record_anomaly(
                                        AnomalyEvent(
                                            anomaly_id=self._next_anom_uuid(),
                                            type="over_travel",
                                            bus_id=bus.bus_id,
                                            route_id=trip.route_id,
                                            stop_id=st.stop_id,
                                            severity="low",
                                            detected_at_iso=arr_iso,
                                            details={
                                                "trip_id": trip.trip_id,
                                                "passenger_id": onboard_req.passenger_id,
                                                "origin_stop": onboard_req.stop_id,
                                                "ticketed_destination_stop": tkt_dest_id,
                                                "actual_alighted_stop": st.stop_id,
                                                "over_travel_stops": max(1, act_dest_idx - tkt_dest_idx),
                                            },
                                        )
                                    )
                            else:
                                staying.append(onboard_req)
                        bus.onboard = staying
                        summary.total_alighted += actual_alighted_here

                    # 2. Board FIRST bus serving destination on ANY route/pattern
                    actual_boarded_here = 0
                    if not is_last_stop:
                        q = stop_queues.get(st.stop_id)
                        if q:
                            eligible: list[QueueRequest] = []
                            ineligible: list[QueueRequest] = []
                            for req in q:
                                if self.network.is_downstream(
                                    trip.pattern_id, st.stop_sequence, req.destination_stop_id
                                ):
                                    eligible.append(req)
                                else:
                                    ineligible.append(req)

                            if eligible:
                                ordered = self._sort_eligible(eligible, float(arr_sec))
                                free = max(0, bus.capacity - len(bus.onboard))
                                to_board = ordered[:free]
                                to_bypass = ordered[free:]

                                anom_info = trip_ticket_anoms.get(trip_idx)
                                for req in to_board:
                                    req.status = "served"
                                    req.served_at_sec = float(arr_sec)
                                    req.served_at_iso = arr_iso
                                    req.served_by_bus_id = bus.bus_id
                                    bus.onboard.append(req)
                                    self.sink.update_queue_request(req)
                                    summary.total_boarded += 1
                                    actual_boarded_here += 1

                                    wait_sec = max(0.0, float(arr_sec) - req.created_at_sec)
                                    arr_hour = int(req.created_at_sec // 3600) % 24
                                    wait_all.append(wait_sec)
                                    effective_wait_all.append(wait_sec)
                                    wait_by_hour[arr_hour].append(wait_sec)
                                    wait_by_priority[req.priority_class].append(wait_sec)
                                    hourly_boarded[arr_hour] += 1
                                    stop_boarded[st.stop_id] += 1
                                    stop_boarded_waits[st.stop_id].append(wait_sec)
                                    stop_effective_waits[st.stop_id].append(wait_sec)

                                    if anom_info and anom_info["kind"] == "missing_tickets":
                                        anom_info["boarded_total"] += 1
                                        if float(self.anom_rng.random()) < cfg.missing_ticket_boarding_prob:
                                            anom_info["tickets_missing"] += 1
                                            summary.missing_tickets_count += 1
                                            continue

                                    issued_iso = arr_iso
                                    if anom_info and anom_info["kind"] == "slow_ticketing":
                                        delayed_idx = min(stop_idx + anom_info["delay_stops"], len(sts) - 1)
                                        if delayed_idx > stop_idx:
                                            issued_iso = format_sim_ts(
                                                self.service_date, float(sts[delayed_idx].arrival_sec)
                                            )
                                            anom_info["delayed_tickets"] += 1
                                            summary.slow_tickets_count += 1

                                    is_pass = float(self.anom_rng.random()) < cfg.pass_holder_share
                                    if is_pass:
                                        self.sink.emit_ticket(
                                            TicketEvent(
                                                ticket_id=self._next_anom_uuid(),
                                                origin_stop=st.stop_id,
                                                destination_stop=None,
                                                bus_id=bus.bus_id,
                                                route_id=trip.route_id,
                                                trip_id=trip.trip_id,
                                                passenger_id=req.passenger_id,
                                                issued_at_iso=issued_iso,
                                                source="pass_tap",
                                            )
                                        )
                                        summary.pass_taps_issued += 1
                                    else:
                                        printed_dest = req.destination_stop_id
                                        if float(self.anom_rng.random()) < cfg.over_travel_passenger_share:
                                            actual_idx = None
                                            for k in range(stop_idx + 1, len(sts)):
                                                if sts[k].stop_id == req.destination_stop_id:
                                                    actual_idx = k
                                                    break
                                            if actual_idx is not None and actual_idx >= stop_idx + 2:
                                                short_idx = int(self.anom_rng.integers(stop_idx + 1, actual_idx))
                                                printed_dest = sts[short_idx].stop_id
                                                over_travel_map[req.request_id] = (
                                                    printed_dest,
                                                    short_idx,
                                                    actual_idx,
                                                )
                                                summary.over_travel_count += 1

                                        self.sink.emit_ticket(
                                            TicketEvent(
                                                ticket_id=self._next_anom_uuid(),
                                                origin_stop=st.stop_id,
                                                destination_stop=printed_dest,
                                                bus_id=bus.bus_id,
                                                route_id=trip.route_id,
                                                trip_id=trip.trip_id,
                                                passenger_id=req.passenger_id,
                                                issued_at_iso=issued_iso,
                                                source="ticket",
                                            )
                                        )
                                        summary.tickets_issued += 1

                                for req in to_bypass:
                                    req.status = "bypassed"
                                    req.bypass_count += 1
                                    self.sink.update_queue_request(req)
                                    summary.total_bypass_events += 1
                                    hourly_bypass_events[ev_hour] += 1
                                    stop_bypass_events[st.stop_id] += 1
                                    bypassed_ids.add(req.request_id)

                                remaining = ineligible + to_bypass
                                stop_queues[st.stop_id] = remaining
                                stop_min_abandon[st.stop_id] = min(
                                    (r.abandon_at_sec for r in remaining),
                                    default=float("inf"),
                                )

                    # 3. Door APC sensor counts with noise or injected sensor_fault
                    fault = trip_sensor_faults.get(trip_idx)
                    if fault is not None or actual_boarded_here > 0 or actual_alighted_here > 0:
                        if fault is not None:
                            mode, stuck_b, stuck_a = fault
                            obs_b, obs_a = (0, 0) if mode == "zero_read" else (stuck_b, stuck_a)
                            sensor_fault_counts[trip_idx] += 1
                            summary.sensor_fault_events += 1
                        else:
                            if float(self.sensor_rng.random()) < cfg.sensor_dropout_prob:
                                obs_b, obs_a = 0, 0
                                summary.sensor_dropout_events += 1
                            else:
                                obs_b, obs_a = actual_boarded_here, actual_alighted_here
                                changed = False
                                if float(self.sensor_rng.random()) < cfg.sensor_miscount_prob:
                                    delta = -1 if float(self.sensor_rng.random()) < 0.5 else 1
                                    obs_b = max(0, obs_b + delta)
                                    changed = True
                                if float(self.sensor_rng.random()) < cfg.sensor_miscount_prob:
                                    delta = -1 if float(self.sensor_rng.random()) < 0.5 else 1
                                    obs_a = max(0, obs_a + delta)
                                    changed = True
                                if changed:
                                    summary.sensor_miscount_events += 1

                        sensor_ev = SensorCountEvent(
                            sensor_event_id=self._next_sensor_uuid(),
                            bus_id=bus.bus_id,
                            stop_id=st.stop_id,
                            route_id=trip.route_id,
                            trip_id=trip.trip_id,
                            boarded=obs_b,
                            alighted=obs_a,
                            ts_iso=arr_iso,
                        )
                        self.sink.emit_sensor_count(sensor_ev)
                        recent_sensor_buffer.append(sensor_ev)
                        summary.sensor_events_emitted += 1

                    # Track load & record departing trip-segment load factor (hours >= 24 mapped to 0..23)
                    load_now = len(bus.onboard)
                    assert load_now <= bus.capacity, f"Capacity exceeded on {bus.bus_id}: {load_now} > {bus.capacity}"
                    if load_now > bus.max_load_seen:
                        bus.max_load_seen = load_now
                    if load_now > summary.max_bus_load:
                        summary.max_bus_load = load_now
                        summary.max_bus_load_bus_id = bus.bus_id
                        summary.max_bus_load_route_id = trip.route_id

                    if not is_last_stop:
                        dep_hour = int(st.departure_sec // 3600) % 24
                        hourly_segment_loads[dep_hour].append((load_now / bus.capacity) * 100.0)

            flush_arrivals_up_to(float(t0 + dt))

            # Expire any reneging passengers across active stops up to end of tick
            for sid in list(stop_min_abandon.keys()):
                if stop_min_abandon[sid] <= t0 + dt:
                    expire_stop_queue(sid, float(t0 + dt))

            for sid, q in stop_queues.items():
                qlen = len(q)
                if qlen > summary.peak_waiting_by_stop.get(sid, 0):
                    summary.peak_waiting_by_stop[sid] = qlen

            if not is_null_sink:
                for trip_idx, bus in active_trips.items():
                    if t0 - bus.last_pos_emit_sec >= cfg.bus_position_interval_sec:
                        pos = self._emit_position_for_trip(bus, assignments[trip_idx].trip, t0)
                        if pos is not None:
                            bus_pos_ll[bus.bus_id] = (pos.lat, pos.lon)
                            summary.bus_positions_emitted += 1

            for trip_idx in tick_ends[t_idx]:
                if trip_idx in cancelled_by_reassign:
                    continue
                bus = active_trips.pop(trip_idx, None)
                trip = assignments[trip_idx].trip
                end_stop = self.network.stops[trip.stop_times[-1].stop_id]
                bus_id_ended = assignments[trip_idx].bus_id
                if bus_active_trip.get(bus_id_ended) == trip_idx:
                    bus_active_trip[bus_id_ended] = None
                    bus_pos_ll[bus_id_ended] = (end_stop.lat, end_stop.lon)
                end_iso = format_sim_ts(self.service_date, float(trip.end_sec))
                if bus is not None and bus.onboard:
                    summary.total_alighted += len(bus.onboard)
                    bus.onboard.clear()

                anom_info = trip_ticket_anoms.get(trip_idx)
                if anom_info:
                    if anom_info["kind"] == "missing_tickets" and anom_info["tickets_missing"] > 0:
                        record_anomaly(
                            AnomalyEvent(
                                anomaly_id=self._next_anom_uuid(),
                                type="missing_tickets",
                                bus_id=assignments[trip_idx].bus_id,
                                route_id=trip.route_id,
                                stop_id=None,
                                severity="medium",
                                detected_at_iso=end_iso,
                                details={
                                    "trip_id": trip.trip_id,
                                    "boarded_total": anom_info["boarded_total"],
                                    "tickets_missing": anom_info["tickets_missing"],
                                },
                            )
                        )
                    elif anom_info["kind"] == "slow_ticketing" and anom_info["delayed_tickets"] > 0:
                        record_anomaly(
                            AnomalyEvent(
                                anomaly_id=self._next_anom_uuid(),
                                type="slow_ticketing",
                                bus_id=assignments[trip_idx].bus_id,
                                route_id=trip.route_id,
                                stop_id=None,
                                severity="low",
                                detected_at_iso=end_iso,
                                details={
                                    "trip_id": trip.trip_id,
                                    "delay_stops": anom_info["delay_stops"],
                                    "delayed_tickets": anom_info["delayed_tickets"],
                                },
                            )
                        )

                fault = trip_sensor_faults.get(trip_idx)
                if fault is not None and sensor_fault_counts.get(trip_idx, 0) > 0:
                    mode, stuck_b, stuck_a = fault
                    record_anomaly(
                        AnomalyEvent(
                            anomaly_id=self._next_anom_uuid(),
                            type="sensor_fault",
                            bus_id=assignments[trip_idx].bus_id,
                            route_id=trip.route_id,
                            stop_id=None,
                            severity="medium",
                            detected_at_iso=end_iso,
                            details={
                                "trip_id": trip.trip_id,
                                "fault_mode": mode,
                                "stuck_reading": [stuck_b, stuck_a] if mode == "stuck_read" else None,
                                "affected_stops": sensor_fault_counts[trip_idx],
                            },
                        )
                    )

            if control is not None:
                if t_idx % 3 == 0:
                    self.sink.flush()
                spd = getattr(control, "speed_factor", cfg.simulation_speed)
                if spd > 0:
                    time.sleep(dt / spd)
            elif cfg.simulation_speed > 0:
                time.sleep(dt / cfg.simulation_speed)

            if fork_state is not None and twin_focus and (t0 + dt) >= next_sample_sec:
                _record_twin_sample(t0 + dt)
                next_sample_sec += sample_interval_sec

        summary.trips_run = len(trips_started)
        summary.distinct_bypassed_requests = len(bypassed_ids)
        summary.still_waiting_end = sum(len(q) for q in stop_queues.values())
        summary.still_onboard_end = sum(len(b.onboard) for b in active_trips.values())
        summary.peak_segment_load_factor_pct = (
            (summary.max_bus_load / cfg.bus_capacity) * 100.0 if cfg.bus_capacity > 0 else 0.0
        )

        # Split remaining day-end waiting passengers
        after_od_last_bus = 0
        other_waiting = 0
        other_bypassed = 0
        other_unexplained = 0
        for q in stop_queues.values():
            for req in q:
                last_sec = last_od_any_bus.get((req.stop_id, req.destination_stop_id), -1)
                if req.created_at_sec > last_sec:
                    after_od_last_bus += 1
                else:
                    other_waiting += 1
                    if req.bypass_count > 0:
                        other_bypassed += 1
                    else:
                        other_unexplained += 1

        per_hour_rows = []
        for h in range(24):
            seg_stats = _load_stats(hourly_segment_loads.get(h, []))
            per_hour_rows.append(
                {
                    "hour": h,
                    "arrivals": hourly_arrivals.get(h, 0),
                    "no_service_skipped": hourly_no_service_skipped.get(h, 0),
                    "boarded": hourly_boarded.get(h, 0),
                    "abandoned": hourly_abandoned.get(h, 0),
                    "bypass_events": hourly_bypass_events.get(h, 0),
                    "segment_load": seg_stats,
                    "wait_time_sec": _wait_stats(wait_by_hour.get(h, [])),
                }
            )

        wait_by_prio_stats = {
            pclass: _wait_stats(wait_by_priority.get(pclass, []))
            for pclass in sorted(cfg.priority_shares.keys())
        }

        # Account for any remaining waiting riders at end_sec in effective_wait
        for sid, q in stop_queues.items():
            for req in q:
                rem_wait = max(0.0, float(end_sec) - req.created_at_sec)
                effective_wait_all.append(rem_wait)
                stop_effective_waits[sid].append(rem_wait)

        # Build per-stop wait & unserved metrics
        per_stop_wait: dict[str, dict] = {}
        for sid in sorted(stop_arrivals):
            s_arr = stop_arrivals[sid]
            s_brd = stop_boarded.get(sid, 0)
            s_abnd = stop_abandoned.get(sid, 0)
            s_still = len(stop_queues.get(sid, []))
            s_uns = s_abnd + s_still
            per_stop_wait[sid] = {
                "stop_name": self.network.stops[sid].stop_name,
                "arrivals": s_arr,
                "boarded": s_brd,
                "abandoned": s_abnd,
                "still_waiting_end": s_still,
                "bypass_events": stop_bypass_events.get(sid, 0),
                "share_unserved_pct": round((s_uns / s_arr) * 100.0, 2) if s_arr > 0 else 0.0,
                "boarded_wait_sec": _wait_stats(stop_boarded_waits.get(sid, [])),
                "effective_wait_sec": _wait_stats(stop_effective_waits.get(sid, [])),
            }

        def summarize_stop_subset(subset_ids: set[str]) -> dict:
            arr_s = sum(stop_arrivals.get(sid, 0) for sid in subset_ids)
            brd_s = sum(stop_boarded.get(sid, 0) for sid in subset_ids)
            abnd_s = sum(stop_abandoned.get(sid, 0) for sid in subset_ids)
            still_s = sum(len(stop_queues.get(sid, [])) for sid in subset_ids)
            byp_s = sum(stop_bypass_events.get(sid, 0) for sid in subset_ids)
            b_waits = [w for sid in subset_ids for w in stop_boarded_waits.get(sid, [])]
            e_waits = [w for sid in subset_ids for w in stop_effective_waits.get(sid, [])]
            uns_s = abnd_s + still_s
            return {
                "stop_count": len(subset_ids),
                "arrivals": arr_s,
                "boarded": brd_s,
                "abandoned": abnd_s,
                "still_waiting_end": still_s,
                "bypass_events": byp_s,
                "share_unserved_pct": round((uns_s / arr_s) * 100.0, 2) if arr_s > 0 else 0.0,
                "boarded_wait_sec": _wait_stats(b_waits),
                "effective_wait_sec": _wait_stats(e_waits),
            }

        zone_summaries: dict[str, dict] = {}
        all_origin_ids = set(self.demand.origin_stop_ids)
        # Always include Bull Temple 2 km zone summary so normal/fair/failure can be compared directly
        bull_2km_all = select_stops_in_radius(self.network, 12.9427, 77.5678, 2.0)
        zone_summaries["bull_temple_2km"] = {
            "total_stops_in_radius": len(bull_2km_all),
            "zone": summarize_stop_subset(bull_2km_all),
            "rest_of_network": summarize_stop_subset(all_origin_ids - bull_2km_all),
        }
        for zname, zstops, _mult, _zs, _ze in zone_stop_sets:
            if zname not in zone_summaries:
                zone_summaries[zname] = {
                    "total_stops_in_radius": len(zstops),
                    "zone": summarize_stop_subset(zstops),
                    "rest_of_network": summarize_stop_subset(all_origin_ids - zstops),
                }

        # Part A.1: Per-route summary for any route_failure events
        route_failure_summaries: dict[str, dict] = {}
        if scenario is not None and scenario.route_failures:
            short_to_rid = {v.lower(): k for k, v in self.network.route_short_names.items()}
            for rf in scenario.route_failures:
                failed_rid = short_to_rid.get(rf.route.lower(), rf.route)
                failed_stops = {
                    sid
                    for pat in self.network.patterns.values()
                    if pat.route_id == failed_rid
                    for sid in pat.stop_ids
                }
                route_failure_summaries[rf.route] = {
                    "route_id": failed_rid,
                    "stops_served_by_failed_route": summarize_stop_subset(failed_stops),
                    "rest_of_network": summarize_stop_subset(all_origin_ids - failed_stops),
                }

        total_tkt_tap = summary.tickets_issued + summary.pass_taps_issued
        non_fault_sensors = max(0, summary.sensor_events_emitted - summary.sensor_fault_events)
        sensor_noise_events = summary.sensor_miscount_events + summary.sensor_dropout_events
        total_unserved = summary.total_abandoned + summary.still_waiting_end
        share_unserved_pct = (
            round((total_unserved / summary.total_arrivals) * 100.0, 2)
            if summary.total_arrivals > 0
            else 0.0
        )

        summary.report = {
            "config": {
                "seed": cfg.seed,
                "day_of_week": cfg.day_of_week,
                "base_rate": cfg.base_rate,
                "boarding_order": cfg.boarding_order,
                "exclude_routes": list(cfg.exclude_routes),
                "bus_capacity": cfg.bus_capacity,
                "patience_mean_sec": cfg.patience_mean_sec,
                "pass_holder_share": cfg.pass_holder_share,
            },
            "scenario": (
                {
                    "name": scenario.name,
                    "split": scenario.split,
                    "cancelled_trips": summary.cancelled_trips,
                    "zone_surges": [zs.name for zs in scenario.zone_surges],
                    "route_failures": [rf.route for rf in scenario.route_failures],
                    "city_surges": [cs.name for cs in scenario.city_surges],
                }
                if scenario is not None
                else None
            ),
            "totals": {
                "trips_run": summary.trips_run,
                "cancelled_trips": summary.cancelled_trips,
                "reassigned_trips": summary.reassigned_trips,
                "buses_used": summary.buses_used,
                "buses_moved": summary.buses_moved,
                "total_deadhead_min": round(summary.total_deadhead_sec / 60.0, 2),
                "bus_positions_emitted": summary.bus_positions_emitted,
                "arrivals": summary.total_arrivals,
                "no_service_skipped": summary.no_service_skipped,
                "boarded": summary.total_boarded,
                "alighted": summary.total_alighted,
                "abandoned": summary.total_abandoned,
                "bypass_events": summary.total_bypass_events,
                "distinct_bypassed_requests": summary.distinct_bypassed_requests,
                "still_waiting_end": summary.still_waiting_end,
                "total_unserved": total_unserved,
                "share_unserved_pct": share_unserved_pct,
                "still_onboard_end": summary.still_onboard_end,
                "max_bus_load": summary.max_bus_load,
                "peak_segment_load_factor_pct": round(summary.peak_segment_load_factor_pct, 2),
            },
            "wait_time_overall_sec": _wait_stats(wait_all),
            "effective_wait_overall_sec": _wait_stats(effective_wait_all),
            "wait_time_by_priority_sec": wait_by_prio_stats,
            "per_hour": per_hour_rows,
            "zone_summaries": zone_summaries,
            "route_failure_summaries": route_failure_summaries,
            "reassignment": {
                "policy": active_policy.name,
                "forecast_hook": getattr(active_policy, "forecast_hook_name", "none"),
                "approvals_count": len(
                    {(a["time_sec"], a["from_route_id"], a["to_route_id"]) for a in reassignment_actions_log}
                ),
                "buses_moved": summary.buses_moved,
                "reassigned_trips": summary.reassigned_trips,
                "total_deadhead_sec": summary.total_deadhead_sec,
                "total_deadhead_min": round(summary.total_deadhead_sec / 60.0, 2),
                "actions": reassignment_actions_log,
            },
            "per_stop_wait": per_stop_wait,
            "still_waiting_end_breakdown": {
                "total": summary.still_waiting_end,
                "arrived_after_last_bus": after_od_last_bus,
                "other": other_waiting,
                "other_bypassed_by_full_last_bus": other_bypassed,
                "other_not_bypassed": other_unexplained,
            },
            "ticketing_and_sensors": {
                "tickets_issued": summary.tickets_issued,
                "pass_taps_issued": summary.pass_taps_issued,
                "total_tickets_and_taps": total_tkt_tap,
                "missing_tickets_count": summary.missing_tickets_count,
                "ticket_coverage_pct": round((total_tkt_tap / summary.total_boarded) * 100.0, 2)
                if summary.total_boarded > 0
                else 0.0,
                "slow_tickets_count": summary.slow_tickets_count,
                "over_travel_count": summary.over_travel_count,
                "sensor_events_emitted": summary.sensor_events_emitted,
                "sensor_miscount_events": summary.sensor_miscount_events,
                "sensor_dropout_events": summary.sensor_dropout_events,
                "sensor_fault_events": summary.sensor_fault_events,
                "sensor_noise_rate_pct": round((sensor_noise_events / non_fault_sensors) * 100.0, 2)
                if non_fault_sensors > 0
                else 0.0,
            },
            "anomalies_by_type": dict(sorted(summary.anomalies_by_type.items())),
            "twin_series": twin_series,
        }

        self.sink.flush()
        return summary
