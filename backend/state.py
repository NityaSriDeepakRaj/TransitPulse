"""In-memory network cache and live operational state for TransitPulse backend."""

from __future__ import annotations

import csv
import math
import threading
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.config import Constants, ROOT_DIR


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def parse_iso_dt(ts_str: str | datetime) -> datetime:
    if isinstance(ts_str, datetime):
        return ts_str if ts_str.tzinfo else ts_str.replace(tzinfo=timezone.utc)
    s = ts_str.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def format_iso_dt(dt: datetime | None = None) -> str:
    val = dt or datetime.now(timezone.utc)
    if val.tzinfo is None:
        val = val.replace(tzinfo=timezone.utc)
    return val.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass
class StopRecord:
    stop_id: str
    stop_code: str | None
    stop_name: str
    stop_lat: float
    stop_lon: float
    ward: str | None = None
    ward_key: str | None = None
    outside_wards: bool = False
    n_routes: float | None = None
    w_ward: float | None = None
    w_ward_routes: float | None = None


@dataclass
class RouteRecord:
    route_id: str
    agency_id: str
    route_short_name: str
    route_long_name: str
    route_desc: str | None = None
    route_type: int = 3


@dataclass
class RoutePatternRecord:
    pattern_id: str
    route_id: str
    direction_id: int | None
    n_trips: int


@dataclass
class RouteStopRecord:
    route_id: str
    pattern_id: str
    stop_id: str
    stop_sequence: int
    stop_name: str
    stop_lat: float
    stop_lon: float


@dataclass
class EdgeRecord:
    route_id: str
    from_stop: str
    to_stop: str
    dist_m: float


@dataclass
class WardRecord:
    ward_key: str
    ward: str
    population: int
    weight: float


@dataclass
class DepotRecord:
    depot_id: str
    name: str
    mobile_number: str | None
    email: str | None
    lat: float | None
    lon: float | None


@dataclass
class AccountRecord:
    id: str
    role: str
    display_name: str
    username: str
    password_hash: str
    is_active: bool = True


@dataclass
class DriverAssignmentRecord:
    assignment_id: str
    driver_id: str
    bus_id: str
    route_id: str
    trip_id: str | None
    valid_from: datetime
    valid_to: datetime | None = None


@dataclass
class BusRecord:
    bus_id: str
    depot_id: str | None = None
    current_route_id: str | None = None
    current_trip_id: str | None = None
    capacity: int = 50
    status: str = "active"
    driver_id: str | None = None
    lat: float | None = None
    lon: float | None = None
    speed_kmh: float | None = None
    heading_deg: float | None = None
    next_stop_id: str | None = None
    stop_sequence: int | None = None
    onboard_count: int = 0
    ts: datetime | None = None
    cooldown_until: datetime | None = None


@dataclass
class QueueRequestRecord:
    request_id: str
    passenger_id: str | None
    stop_id: str
    route_id: str | None
    destination_stop_id: str | None
    priority_class: str
    status: str
    bypass_count: int
    created_at: datetime
    served_at: datetime | None = None
    served_by_bus_id: str | None = None


@dataclass
class TicketRecord:
    ticket_id: str
    origin_stop: str
    destination_stop: str | None
    bus_id: str
    route_id: str | None
    trip_id: str | None
    passenger_id: str | None
    issued_at: datetime
    source: str


@dataclass
class SensorCountRecord:
    sensor_event_id: str
    bus_id: str
    stop_id: str
    route_id: str | None
    trip_id: str | None
    boarded: int
    alighted: int
    ts: datetime


@dataclass
class CrowdSnapshotRecord:
    stop_id: str
    ts: datetime
    waiting: int
    unserved: int
    growth_rate: float
    cpi: float
    wait_p95: float
    avg_wait: float | None
    max_wait: float | None
    wait_gini: float | None


@dataclass
class DispatchRecommendationRecord:
    recommendation_id: str
    route_id: str
    from_route_id: str | None
    depot_id: str | None
    bus_id: str
    bus_ids: list[str]
    bus_count: int
    to_pattern_id: str | None
    zone_name: str | None
    summary: str | None
    reason: str | None
    constraints_checked: dict[str, Any]
    forecast_hook_used: str | None
    score: float
    score_breakdown: dict[str, float]
    expected_impact: dict[str, Any]
    status: str
    created_at: datetime
    expires_at: datetime | None


@dataclass
class AdminDecisionRecord:
    decision_id: str
    recommendation_id: str | None
    admin_id: str
    action: str
    reason: str | None
    override_payload: dict[str, Any] | None
    decided_at: datetime


@dataclass
class AnomalyRecord:
    anomaly_id: str
    type: str
    bus_id: str | None
    route_id: str | None
    stop_id: str | None
    severity: str
    confidence: float
    detected_at: datetime
    resolved_at: datetime | None
    details: dict[str, Any]


class RuntimeState:
    """Thread-safe in-memory state holding static network and real-time operational streams."""

    def __init__(self, constants: Constants) -> None:
        self.constants = constants
        self.lock = threading.RLock()

        # Static network
        self.stops: dict[str, StopRecord] = {}
        self.routes: dict[str, RouteRecord] = {}
        self.patterns: dict[str, RoutePatternRecord] = {}
        self.route_stops: dict[str, list[RouteStopRecord]] = defaultdict(list)  # route_id -> list
        self.pattern_stops: dict[str, list[RouteStopRecord]] = defaultdict(list)  # pattern_id -> ordered list
        self.stop_routes: dict[str, set[str]] = defaultdict(set)  # stop_id -> route_ids
        self.route_stop_ids: dict[str, set[str]] = defaultdict(set)  # route_id -> stop_ids
        self.edges: dict[str, list[EdgeRecord]] = defaultdict(list)
        self.wards: dict[str, WardRecord] = {}
        self.depots: dict[str, DepotRecord] = {}

        # Auth / accounts / assignments
        self.accounts_by_username: dict[str, AccountRecord] = {}
        self.accounts_by_id: dict[str, AccountRecord] = {}
        self.passengers: dict[str, str] = {}  # passenger_id -> priority_class
        self.driver_assignments: dict[str, DriverAssignmentRecord] = {}  # assignment_id -> rec

        # Live operational data
        self.buses: dict[str, BusRecord] = {}
        self.queue_requests: dict[str, QueueRequestRecord] = {}
        self.tickets: list[TicketRecord] = []
        self.sensor_counts: list[SensorCountRecord] = []
        self.latest_crowd: dict[str, CrowdSnapshotRecord] = {}
        self.crowd_history: dict[str, deque[CrowdSnapshotRecord]] = defaultdict(lambda: deque(maxlen=120))
        self.stop_arrival_times: dict[str, deque[datetime]] = defaultdict(lambda: deque(maxlen=1500))
        self.seen_arrival_ids: set[str] = set()
        self.latest_route_cpi: dict[str, dict[str, Any]] = {}
        self.baseline_avg_cpi: float | None = None

        self.recommendations: dict[str, DispatchRecommendationRecord] = {}
        self.preview_cache: dict[str, dict[str, Any]] = {}
        self.decisions: list[AdminDecisionRecord] = []
        self.anomalies: dict[str, AnomalyRecord] = {}
        self.reconciled_keys: set[tuple[str, str, str, str]] = set()  # (type, bus_id, trip_id, stop_id)

        # DB write throttling watermarks (live state & WebSockets remain unthrottled)
        self.last_db_snapshot_ts: dict[str, datetime] = {}
        self.last_db_pos_ts: dict[str, datetime] = {}

        self.current_clock: datetime | None = None

    def now(self) -> datetime:
        return self.current_clock or datetime.now(timezone.utc)

    def record_stop_arrival(self, stop_id: str, request_id: str, created_at: datetime) -> None:
        """Track unique passenger queue arrivals per stop for trailing 5/10/15-min ML features."""
        with self.lock:
            if request_id in self.seen_arrival_ids:
                return
            if len(self.seen_arrival_ids) > 100000:
                self.seen_arrival_ids.clear()
            self.seen_arrival_ids.add(request_id)
            self.stop_arrival_times[stop_id].append(created_at)

    def clear_runtime(self) -> None:
        """Reset all live operational state while keeping static network and accounts."""
        with self.lock:
            for bus in self.buses.values():
                bus.onboard_count = 0
                bus.status = "active"
                bus.lat = None
                bus.lon = None
                bus.ts = None
                bus.cooldown_until = None
            self.queue_requests.clear()
            self.tickets.clear()
            self.sensor_counts.clear()
            self.latest_crowd.clear()
            self.crowd_history.clear()
            self.stop_arrival_times.clear()
            self.seen_arrival_ids.clear()
            self.latest_route_cpi.clear()
            self.baseline_avg_cpi = None
            self.recommendations.clear()
            self.preview_cache.clear()
            self.decisions.clear()
            self.anomalies.clear()
            self.reconciled_keys.clear()
            self.last_db_snapshot_ts.clear()
            self.last_db_pos_ts.clear()
            self.current_clock = None

    def load_static_from_csv(self, cleaned_dir: Path | None = None, reference_dir: Path | None = None) -> None:
        cdir = cleaned_dir or (ROOT_DIR / "data" / "cleaned")
        rdir = reference_dir or (ROOT_DIR / "data" / "reference")

        with self.lock:
            self.stops.clear()
            self.routes.clear()
            self.patterns.clear()
            self.route_stops.clear()
            self.pattern_stops.clear()
            self.stop_routes.clear()
            self.route_stop_ids.clear()
            self.edges.clear()
            self.wards.clear()
            self.depots.clear()

            if (cdir / "ward_weights.csv").exists():
                with (cdir / "ward_weights.csv").open("r", encoding="utf-8", newline="") as f:
                    for rec in csv.DictReader(f):
                        wk = rec["ward_key"].strip()
                        self.wards[wk] = WardRecord(
                            ward_key=wk,
                            ward=rec["ward"].strip(),
                            population=int(rec["population"]),
                            weight=float(rec["weight"]),
                        )

            ward_by_name = {w.ward: w.ward_key for w in self.wards.values()}
            sw_map: dict[str, dict[str, str]] = {}
            if (cdir / "stop_weights.csv").exists():
                with (cdir / "stop_weights.csv").open("r", encoding="utf-8", newline="") as f:
                    for rec in csv.DictReader(f):
                        sw_map[rec["stop_id"].strip()] = rec

            if (cdir / "stops.csv").exists():
                with (cdir / "stops.csv").open("r", encoding="utf-8", newline="") as f:
                    for rec in csv.DictReader(f):
                        sid = rec["stop_id"].strip()
                        sw = sw_map.get(sid, {})
                        wname = (sw.get("ward") or "").strip() or None
                        self.stops[sid] = StopRecord(
                            stop_id=sid,
                            stop_code=(rec.get("stop_code") or "").strip() or None,
                            stop_name=rec["stop_name"].strip(),
                            stop_lat=float(rec["stop_lat"]),
                            stop_lon=float(rec["stop_lon"]),
                            ward=wname,
                            ward_key=ward_by_name.get(wname) if wname else None,
                            outside_wards=(sw.get("outside_wards", "").strip().lower() in {"true", "1"}),
                            n_routes=float(sw["n_routes"]) if sw.get("n_routes") else None,
                            w_ward=float(sw["w_ward"]) if sw.get("w_ward") else None,
                            w_ward_routes=float(sw["w_ward_routes"]) if sw.get("w_ward_routes") else None,
                        )

            if (cdir / "routes.csv").exists():
                with (cdir / "routes.csv").open("r", encoding="utf-8", newline="") as f:
                    for rec in csv.DictReader(f):
                        rid = rec["route_id"].strip()
                        self.routes[rid] = RouteRecord(
                            route_id=rid,
                            agency_id=rec["agency_id"].strip(),
                            route_short_name=rec["route_short_name"].strip(),
                            route_long_name=rec["route_long_name"].strip(),
                            route_desc=(rec.get("route_desc") or "").strip() or None,
                            route_type=int(rec.get("route_type") or 3),
                        )

            if (cdir / "route_patterns.csv").exists():
                with (cdir / "route_patterns.csv").open("r", encoding="utf-8", newline="") as f:
                    for rec in csv.DictReader(f):
                        pid = rec["pattern_id"].strip()
                        did = (rec.get("direction_id") or "").strip()
                        self.patterns[pid] = RoutePatternRecord(
                            pattern_id=pid,
                            route_id=rec["route_id"].strip(),
                            direction_id=int(did) if did != "" else None,
                            n_trips=int(rec["n_trips"]),
                        )

            if (cdir / "route_stops.csv").exists():
                with (cdir / "route_stops.csv").open("r", encoding="utf-8", newline="") as f:
                    for rec in csv.DictReader(f):
                        rid = rec["route_id"].strip()
                        pid = rec["pattern_id"].strip()
                        sid = rec["stop_id"].strip()
                        seq = int(rec["stop_sequence"])
                        st = self.stops.get(sid)
                        if st is None:
                            continue
                        rs = RouteStopRecord(
                            route_id=rid,
                            pattern_id=pid,
                            stop_id=sid,
                            stop_sequence=seq,
                            stop_name=st.stop_name,
                            stop_lat=st.stop_lat,
                            stop_lon=st.stop_lon,
                        )
                        self.route_stops[rid].append(rs)
                        self.pattern_stops[pid].append(rs)
                        self.stop_routes[sid].add(rid)
                        self.route_stop_ids[rid].add(sid)
                for pid in self.pattern_stops:
                    self.pattern_stops[pid].sort(key=lambda r: r.stop_sequence)
                for rid in self.route_stops:
                    self.route_stops[rid].sort(key=lambda r: (r.pattern_id, r.stop_sequence))

            if (cdir / "edges.csv").exists():
                with (cdir / "edges.csv").open("r", encoding="utf-8", newline="") as f:
                    for rec in csv.DictReader(f):
                        rid = rec["route_id"].strip()
                        self.edges[rid].append(
                            EdgeRecord(
                                route_id=rid,
                                from_stop=rec["from_stop"].strip(),
                                to_stop=rec["to_stop"].strip(),
                                dist_m=float(rec["dist_m"]),
                            )
                        )

            if (rdir / "depots.csv").exists():
                with (rdir / "depots.csv").open("r", encoding="cp1252", newline="") as f:
                    for rec in csv.DictReader(f):
                        did = rec["Depots"].replace("\xa0", " ").strip()
                        name = rec["Name"].replace("\xa0", " ").strip()
                        coords = rec.get("Coordinates", "").replace("\xa0", " ").strip()
                        lat = lon = None
                        if coords and "," in coords:
                            parts = [p.strip() for p in coords.split(",")]
                            if len(parts) == 2:
                                lat, lon = float(parts[0]), float(parts[1])
                        self.depots[did] = DepotRecord(
                            depot_id=did,
                            name=name,
                            mobile_number=(rec.get("Mobile_Number") or "").replace("\xa0", " ").strip() or None,
                            email=(rec.get("E_mail") or "").replace("\xa0", " ").strip() or None,
                            lat=lat,
                            lon=lon,
                        )

    def snap_nearest_stop(self, lat: float, lon: float, radius_m: float | None = None) -> StopRecord | None:
        """Snap transient coordinates in memory to nearest stop (never stored or logged)."""
        with self.lock:
            best_stop: StopRecord | None = None
            best_dist = float("inf")
            for st in self.stops.values():
                d = haversine_m(lat, lon, st.stop_lat, st.stop_lon)
                if d < best_dist:
                    best_dist = d
                    best_stop = st
            if best_stop is None:
                return None
            if radius_m is not None and best_dist > radius_m:
                return None
            return best_stop

    def priority_score(self, req: QueueRequestRecord, at_time: datetime | None = None) -> float:
        now_dt = at_time or self.now()
        wait_sec = max(0.0, (now_dt - req.created_at).total_seconds())
        base = float(self.constants.priority_base_weights.get(req.priority_class, 1.0))
        return round(base + wait_sec / self.constants.aging_step_sec, 4)

    def compute_queue_ranks(self, stop_id: str, at_time: datetime | None = None) -> dict[str, tuple[float, int]]:
        """Return {request_id: (priority_score, 1-based rank)} for active waiting/bypassed riders at stop_id."""
        now_dt = at_time or self.now()
        with self.lock:
            active = [
                r
                for r in self.queue_requests.values()
                if r.stop_id == stop_id and r.status in {"waiting", "bypassed"}
            ]
        scored = [
            (r.request_id, self.priority_score(r, now_dt), r.created_at)
            for r in active
        ]
        scored.sort(key=lambda item: (-item[1], item[2], item[0]))
        return {rid: (score, idx + 1) for idx, (rid, score, _) in enumerate(scored)}

    def active_assignment_for_driver(self, driver_id: str) -> DriverAssignmentRecord | None:
        with self.lock:
            matches = [
                a
                for a in self.driver_assignments.values()
                if a.driver_id == driver_id and a.valid_to is None
            ]
            if not matches:
                return None
            matches.sort(key=lambda a: a.valid_from, reverse=True)
            return matches[0]

    def active_assignments_for_bus(self, bus_id: str) -> list[DriverAssignmentRecord]:
        with self.lock:
            return [
                a
                for a in self.driver_assignments.values()
                if a.bus_id == bus_id and a.valid_to is None
            ]

    def estimate_bus_etas_for_stop(self, stop_id: str) -> list[dict[str, Any]]:
        """Estimate ETAs (seconds) for active/reassigned buses approaching stop_id."""
        with self.lock:
            st = self.stops.get(stop_id)
            if st is None:
                return []
            serving_routes = self.stop_routes.get(stop_id, set())
            results: list[dict[str, Any]] = []
            for bus in self.buses.values():
                if bus.status not in {"active", "reassigned"}:
                    continue
                if bus.current_route_id not in serving_routes:
                    continue
                if bus.lat is not None and bus.lon is not None:
                    dist_m = haversine_m(bus.lat, bus.lon, st.stop_lat, st.stop_lon)
                    speed_mps = max(bus.speed_kmh or 20.0, 12.0) * (1000.0 / 3600.0)
                    eta_sec = int(round(dist_m / speed_mps))
                else:
                    eta_sec = 420
                cap = max(1, bus.capacity)
                load_pct = round((bus.onboard_count / cap) * 100.0, 2)
                if load_pct < 30.0:
                    band = "low"
                elif load_pct < 60.0:
                    band = "moderate"
                elif load_pct < 80.0:
                    band = "high"
                else:
                    band = "critical"
                route = self.routes.get(bus.current_route_id or "")
                results.append(
                    {
                        "bus_id": bus.bus_id,
                        "route_id": bus.current_route_id,
                        "route_short_name": route.route_short_name if route else (bus.current_route_id or ""),
                        "eta_sec": max(0, eta_sec),
                        "onboard_count": bus.onboard_count,
                        "capacity": cap,
                        "predicted_load_pct": load_pct,
                        "crowd_band": band,
                    }
                )
            results.sort(key=lambda r: (r["eta_sec"], r["bus_id"]))
            return results
