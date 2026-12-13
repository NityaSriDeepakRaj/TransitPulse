"""Bus reassignment policies and observable-only PolicyState (Phase 2 Step 5).

Strictly observable inputs only: stop queue waits/counts, bus positions/loads/cooldowns,
recent door sensor counts, and scheduled route headways. Never accesses future arrivals
or anomaly_ground_truth.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from pathlib import Path
import random

import numpy as np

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
    wait_p95_sec: float = 0.0
    arrivals_5m: int = 0
    arrivals_10m: int = 0
    arrivals_15m: int = 0
    w_ward_routes: float = 0.0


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


class TransitPulsePolicy(Policy):
    """Real TransitPulse recommender + trained LightGBMForecastHook (strict no-fallback).

    Uses the calibrated 5-term Crowd Pressure Index (density, wait_time, capacity_shortage,
    growth_rate, unserved), LightGBM 15-min lookahead stop CPI forecasts, grouped donor-to-target
    allocation (up to 4 buses per grouped approval), sole-route outage priority, and constants
    from `contracts/constants.yaml`.
    """

    name = "transitpulse"

    def __init__(
        self,
        admin_approval_delay_sec: int = 60,
        min_target_cpi: float = 25.0,
        min_pressure_ratio: float = 1.5,
        forecast_horizon_min: int = 15,
        artifacts_dir: Path | None = None,
        max_approvals_per_hour: int | None = None,
        max_buses_per_approval: int = 4,
        approval_delay_range: tuple[int, int] | None = None,
        approval_seed: int = 42,
        sole_route_outage_boost: float = 25.0,
    ) -> None:
        from backend.ml.forecaster import LightGBMForecastHook

        self.admin_approval_delay_sec = admin_approval_delay_sec
        self.min_target_cpi = min_target_cpi
        self.min_pressure_ratio = min_pressure_ratio
        self.forecast_horizon_min = forecast_horizon_min
        self.max_approvals_per_hour = max_approvals_per_hour
        self.max_buses_per_approval = max(1, int(max_buses_per_approval))
        self.approval_delay_range = approval_delay_range
        self.sole_route_outage_boost = float(sole_route_outage_boost)
        self._approval_rng = random.Random(approval_seed)
        self._approval_timestamps: deque[int] = deque()

        # Require trained LightGBM models — NEVER allow silent fallback to CurrentTrendForecastHook
        self._forecast_hook = LightGBMForecastHook(artifacts_dir=artifacts_dir)
        if self._forecast_hook.using_fallback or self._forecast_hook.name != "lightgbm_cpi":
            raise RuntimeError(
                f"TransitPulsePolicy requires trained LightGBMForecastHook ('lightgbm_cpi'), "
                f"got fallback hook={self._forecast_hook.name!r}. Train models first via `python -m backend.ml.train`."
            )
        self.forecast_hook_name: str = self._forecast_hook.name

        self._prev_waiting: dict[str, tuple[int, int]] = {}
        self._prev_cpi: dict[str, float] = {}

        # Load tunable constants from contracts/constants.yaml (matches backend recommender)
        import yaml
        from simulator.config import DEFAULT_CONSTANTS_PATH

        raw_consts = yaml.safe_load(DEFAULT_CONSTANTS_PATH.read_text(encoding="utf-8"))
        self._fleet_consts = raw_consts["fleet"]
        self._sla_consts = raw_consts["sla"]
        self._cpi_consts = raw_consts["cpi"]
        self._dispatch_consts = raw_consts["dispatch"]
        self._cached_pat_sig: int | None = None
        self._stop_routes: dict[str, set[str]] = {}
        self._patterns_by_route: dict[str, list[PatternCandidateObs]] = {}
        self._pat_unique_stops: dict[str, tuple[str, ...]] = {}
        self._route_unique_stops: dict[str, tuple[str, ...]] = {}

    def decide(self, state: PolicyState, t_sec: int) -> list[ReassignAction]:
        if not state.donor_candidates or not state.patterns:
            return []

        if self.max_approvals_per_hour is not None:
            while self._approval_timestamps and self._approval_timestamps[0] <= t_sec - 3600:
                self._approval_timestamps.popleft()
            approvals_remaining = max(0, self.max_approvals_per_hour - len(self._approval_timestamps))
            if approvals_remaining <= 0:
                return []
        else:
            approvals_remaining = 10**6

        cap = max(1, int(self._fleet_consts["default_bus_capacity"]))
        max_headway_sec = int(self._fleet_consts["max_headway_sec"])
        horizon_sec = int(self._sla_consts["horizon_sec"])
        min_avail_floor = int(self._sla_consts["min_available_seats_floor"])
        density_ref = float(self._sla_consts.get("density_ref_count", 250))
        growth_ref = float(self._sla_consts["growth_ref_rate_per_min"])
        unserved_ref = float(self._sla_consts["unserved_ref_count"])
        wait_sat_mult = float(self._cpi_consts["wait_saturation_multiplier"])
        cw = self._cpi_consts["weights"]
        sw = self._dispatch_consts["score_weights"]

        # Observable active buses per route & mean load
        route_spare_seats: dict[str, int] = {}
        route_active_buses: dict[str, int] = {}
        route_loads_list: dict[str, list[float]] = {}
        route_bus_coords: dict[str, list[tuple[int, float, float]]] = {}
        for b in state.buses.values():
            b_cap = max(1, b.capacity)
            free = max(0, b_cap - b.onboard_count)
            route_spare_seats[b.current_route_id] = route_spare_seats.get(b.current_route_id, 0) + free
            if not b.is_idle or b.onboard_count > 0:
                route_active_buses[b.current_route_id] = route_active_buses.get(b.current_route_id, 0) + 1
            route_loads_list.setdefault(b.current_route_id, []).append((b.onboard_count / b_cap) * 100.0)
            route_bus_coords.setdefault(b.current_route_id, []).append((free, b.lat, b.lon))

        route_mean_load = {rid: sum(vs) / len(vs) for rid, vs in route_loads_list.items() if vs}
        any_network_active = sum(route_active_buses.values()) > 0

        # Cache static pattern/stop topology once per network
        pat_sig = len(state.patterns)
        if self._cached_pat_sig != pat_sig:
            stop_routes: dict[str, set[str]] = {}
            pats_by_route: dict[str, list[PatternCandidateObs]] = {}
            pat_unique: dict[str, tuple[str, ...]] = {}
            route_unique_sets: dict[str, set[str]] = {}
            for pid, pat in state.patterns.items():
                pats_by_route.setdefault(pat.route_id, []).append(pat)
                uniq = tuple(dict.fromkeys(pat.stop_ids))
                pat_unique[pid] = uniq
                r_set = route_unique_sets.setdefault(pat.route_id, set())
                for sid in uniq:
                    stop_routes.setdefault(sid, set()).add(pat.route_id)
                    r_set.add(sid)
            self._stop_routes = stop_routes
            self._patterns_by_route = pats_by_route
            self._pat_unique_stops = pat_unique
            self._route_unique_stops = {rid: tuple(s) for rid, s in route_unique_sets.items()}
            self._cached_pat_sig = pat_sig

        stop_routes = self._stop_routes
        hour_of_day = float((t_sec / 3600.0) % 24.0)

        # Compute 5-term CPI and build exact 17-dim feature matrix for LightGBM batch prediction
        stop_cpi: dict[str, float] = {}
        stop_wait_p95: dict[str, float] = {}
        active_sids: list[str] = []
        feat_rows: list[list[float]] = []

        for sid, sq in state.stop_queues.items():
            w = sq.waiting_count
            if w <= 0:
                continue
            prev = self._prev_waiting.get(sid)
            if prev is not None and t_sec > prev[0]:
                dt_min = max(1.0, (t_sec - prev[0]) / 60.0)
                growth_rate = max(0.0, (w - prev[1]) / dt_min)
            else:
                growth_rate = 0.0

            serving = stop_routes.get(sid, ())
            avail_seats = 0
            load_sum = 0.0
            load_cnt = 0
            for rid_s in serving:
                if rid_s in route_mean_load:
                    load_sum += route_mean_load[rid_s]
                    load_cnt += 1
                for free_s, blat, blon in route_bus_coords.get(rid_s, ()):
                    if haversine_km(sq.lat, sq.lon, blat, blon) <= 5.0:
                        avail_seats += free_s
            bus_load_mean = (load_sum / load_cnt) if load_cnt > 0 else 0.0

            c_avail = max(min_avail_floor, avail_seats)
            wait_p95 = sq.wait_p95_sec if sq.wait_p95_sec > 0 else sq.oldest_wait_sec * 0.9

            t_density = min(1.0, max(0.0, w / density_ref))
            t_wait = min(1.0, max(0.0, wait_p95 / (wait_sat_mult * float(horizon_sec))))
            t_shortage = min(1.0, max(0.0, max(0.0, w - c_avail) / float(w)))
            t_growth = min(1.0, max(0.0, growth_rate / growth_ref))
            t_unserved = min(1.0, max(0.0, sq.bypassed_count / unserved_ref))

            cpi_val = 100.0 * (
                cw["density"] * t_density
                + cw["wait_time"] * t_wait
                + cw["capacity_shortage"] * t_shortage
                + cw["growth_rate"] * t_growth
                + cw["unserved"] * t_unserved
            )
            cpi_val = round(min(100.0, max(0.0, cpi_val)), 2)
            stop_cpi[sid] = cpi_val
            stop_wait_p95[sid] = wait_p95

            cpi_delta_5m = cpi_val - self._prev_cpi.get(sid, cpi_val)
            a5 = float(sq.arrivals_5m)
            a10 = float(sq.arrivals_10m)
            a15 = float(sq.arrivals_15m)
            arr_ratio = (a5 / 5.0) / max(0.05, a15 / 15.0)
            n_routes = float(len(serving) or 1)

            active_sids.append(sid)
            feat_rows.append(
                [
                    float(w),
                    float(sq.bypassed_count),
                    float(wait_p95),
                    float(sq.mean_wait_sec),
                    float(sq.oldest_wait_sec),
                    a5,
                    a10,
                    a15,
                    float(arr_ratio),
                    float(growth_rate),
                    float(bus_load_mean),
                    float(avail_seats),
                    float(cpi_val),
                    float(cpi_delta_5m),
                    hour_of_day,
                    n_routes,
                    float(sq.w_ward_routes),
                ]
            )

        stop_pred_cpi: dict[str, float] = {}
        if feat_rows:
            X = np.asarray(feat_rows, dtype=np.float32)
            preds = self._forecast_hook.predict_batch_cpi(X, horizon_min=self.forecast_horizon_min)
            for sid, pval in zip(active_sids, preds):
                stop_pred_cpi[sid] = float(pval)

        # Update waiting & CPI history for next 300s step
        self._prev_waiting = {sid: (t_sec, sq.waiting_count) for sid, sq in state.stop_queues.items() if sq.waiting_count > 0}
        self._prev_cpi = stop_cpi

        # Score each route/pattern using top-5 stops' LightGBM forecasted CPI + sole-route outage priority
        route_pressure: dict[str, float] = {}
        target_candidates: list[tuple[float, float, float, str, PatternCandidateObs, int, float]] = []

        for rid, pats in self._patterns_by_route.items():
            best_pat: PatternCandidateObs | None = None
            best_pat_tuple: tuple[float, int, float] | None = None
            for p in pats:
                p_scores = [
                    (stop_pred_cpi[sid], state.stop_queues[sid].waiting_count, stop_wait_p95[sid])
                    for sid in self._pat_unique_stops[p.pattern_id]
                    if sid in stop_pred_cpi
                ]
                if not p_scores:
                    continue
                p_scores.sort(key=lambda x: -x[0])
                top5 = p_scores[:5]
                avg_top = sum(x[0] for x in top5) / len(top5)
                tot_w = sum(x[1] for x in p_scores)
                max_w95 = max(x[2] for x in p_scores)
                if best_pat is None or (avg_top, tot_w) > (best_pat_tuple[0], best_pat_tuple[1]):  # type: ignore[index]
                    best_pat = p
                    best_pat_tuple = (avg_top, tot_w, max_w95)

            route_scores = [
                (stop_pred_cpi[sid], state.stop_queues[sid].waiting_count, stop_wait_p95[sid], sid)
                for sid in self._route_unique_stops[rid]
                if sid in stop_pred_cpi
            ]
            if not route_scores or best_pat is None:
                route_pressure[rid] = 0.0
                continue

            route_scores.sort(key=lambda x: -x[0])
            top5_r = route_scores[:5]
            avg_top_cpi = sum(x[0] for x in top5_r) / len(top5_r)
            max_cpi = top5_r[0][0]
            route_pressure[rid] = round(avg_top_cpi, 2)

            total_waiting = sum(x[1] for x in route_scores)
            max_wait_p95 = max(x[2] for x in route_scores)
            sole_route_queued = sum(
                1
                for _c, w_cnt, _wp, sid in route_scores
                if len(stop_routes.get(sid, ())) == 1 and w_cnt >= 5
            )
            outage_bonus = (
                self.sole_route_outage_boost
                if (any_network_active and route_active_buses.get(rid, 0) == 0 and sole_route_queued >= 1)
                else 0.0
            )
            if max_cpi >= self.min_target_cpi or total_waiting >= 12 or outage_bonus > 0.0:
                priority_key = max_cpi + outage_bonus
                target_candidates.append(
                    (priority_key, max_cpi, avg_top_cpi, rid, best_pat, total_waiting, max_wait_p95)
                )

        if not target_candidates:
            return []

        target_candidates.sort(key=lambda item: (-item[0], -item[5], item[3]))

        actions: list[ReassignAction] = []
        used_buses: set[str] = set()
        used_routes: set[str] = set()
        approvals_used = 0

        for prio_key, max_cpi, _avg_top, to_rid, to_pat, total_waiting, max_wait_p95 in target_candidates:
            if len(actions) >= state.max_moves_per_interval or approvals_used >= approvals_remaining:
                break
            if to_rid in used_routes:
                continue

            # Pick donor bus maximizing proximity + donor slack across eligible donor routes
            best_choice: tuple[float, int, str, DonorBusCandidate] | None = None
            for d in state.donor_candidates:
                if d.bus_id in used_buses or d.from_route_id == to_rid:
                    continue
                d_cpi = route_pressure.get(d.from_route_id, 0.0)
                if d_cpi * self.min_pressure_ratio >= max(prio_key, 1.0):
                    continue
                dist_km = haversine_km(d.lat, d.lon, to_pat.start_lat, to_pat.start_lon)
                dh_sec = max(
                    state.min_deadhead_sec,
                    int(round((dist_km / state.deadhead_speed_kmh) * 3600.0)),
                )
                if dh_sec > max_headway_sec:
                    continue
                eta_prox = max(0.0, 1.0 - (dh_sec / float(max_headway_sec)))
                donor_slack = max(0.0, 1.0 - d_cpi / max(max_cpi, 1.0))
                combo = sw["eta_proximity_norm"] * eta_prox + sw["donor_slack_norm"] * donor_slack
                cand = (-combo, dh_sec, d.bus_id, d)
                if best_choice is None or cand[:3] < best_choice[:3]:
                    best_choice = cand

            if best_choice is None:
                continue

            best_dh = best_choice[1]
            best_d = best_choice[3]
            best_from_rid = best_d.from_route_id

            # Group up to max_buses_per_approval (e.g. 4) from same donor route under one approval
            unserved_on_target = sum(
                state.stop_queues[sid].bypassed_count
                for sid in self._route_unique_stops[to_rid]
                if sid in state.stop_queues
            )
            slots_left = state.max_moves_per_interval - len(actions)
            if self.max_buses_per_approval >= 4 and (max_cpi >= 65.0 or total_waiting >= 150 or unserved_on_target >= 40):
                needed_n = min(4, max(2, (total_waiting + 49) // cap))
            elif max_cpi >= 40.0 and total_waiting >= 60:
                needed_n = 2
            else:
                needed_n = 1
            want_n = min(self.max_buses_per_approval, slots_left, needed_n)

            same_route_donors: list[tuple[int, DonorBusCandidate]] = [(best_dh, best_d)]
            if want_n > 1:
                for d in state.donor_candidates:
                    if d.bus_id == best_d.bus_id or d.bus_id in used_buses or d.from_route_id != best_from_rid:
                        continue
                    dist_km = haversine_km(d.lat, d.lon, to_pat.start_lat, to_pat.start_lon)
                    dh_sec = max(
                        state.min_deadhead_sec,
                        int(round((dist_km / state.deadhead_speed_kmh) * 3600.0)),
                    )
                    if dh_sec <= max_headway_sec:
                        same_route_donors.append((dh_sec, d))
                same_route_donors.sort(key=lambda item: (item[0], item[1].bus_id))

            chosen = same_route_donors[:want_n]
            avg_dh = sum(dh for dh, _ in chosen) / len(chosen)
            score = 100.0 * (
                sw["target_cpi_norm"] * min(1.0, max_cpi / 100.0)
                + sw["headway_gap_norm"] * min(1.0, max_wait_p95 / float(horizon_sec))
                + sw["eta_proximity_norm"] * max(0.0, 1.0 - (avg_dh / float(max_headway_sec)))
                + sw["donor_slack_norm"] * min(1.0, max(0.0, 1.0 - route_pressure.get(best_from_rid, 0.0) / max(max_cpi, 1.0)))
            )

            approval_delay = (
                self._approval_rng.randint(self.approval_delay_range[0], self.approval_delay_range[1])
                if self.approval_delay_range is not None
                else self.admin_approval_delay_sec
            )
            approvals_used += 1
            self._approval_timestamps.append(t_sec)
            used_routes.add(to_rid)

            for dh_sec, d in chosen:
                used_buses.add(d.bus_id)
                actions.append(
                    ReassignAction(
                        bus_id=d.bus_id,
                        from_route_id=d.from_route_id,
                        to_route_id=to_rid,
                        to_pattern_id=to_pat.pattern_id,
                        effective_time_sec=t_sec + approval_delay + dh_sec,
                        duration_sec=to_pat.est_duration_sec,
                        deadhead_sec=dh_sec,
                        reason=(
                            f"{self.name}(hook={self.forecast_hook_name},score={score:.1f},"
                            f"pred_cpi={max_cpi:.1f},wait={total_waiting},donor_cpi={route_pressure.get(best_from_rid, 0.0):.1f},"
                            f"admin_delay={approval_delay}s)"
                        ),
                    )
                )

        return actions


class TransitPulseLimitedPolicy(TransitPulsePolicy):
    """Throughput-limited human-in-the-loop variant: <=6 grouped approvals/hr, up to 4 buses each, 60-180s delay."""

    name = "transitpulse_limited"

    def __init__(
        self,
        max_approvals_per_hour: int = 6,
        max_buses_per_approval: int = 4,
        approval_delay_range: tuple[int, int] = (60, 180),
        approval_seed: int = 42,
        **kwargs,
    ) -> None:
        super().__init__(
            max_approvals_per_hour=max_approvals_per_hour,
            max_buses_per_approval=max_buses_per_approval,
            approval_delay_range=approval_delay_range,
            approval_seed=approval_seed,
            **kwargs,
        )
