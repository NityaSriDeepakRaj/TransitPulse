"""Load cleaned GTFS network (from CSV or PostgreSQL) and build downstream OD tables."""

from __future__ import annotations

import csv
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
import psycopg

from simulator.config import ROOT_DIR, SimConfig
from simulator.models import PatternInfo, ScheduledTrip, StopInfo, TripStopTime

DEFAULT_CLEANED_DIR = ROOT_DIR / "data" / "cleaned"


def parse_gtfs_time_sec(time_str: str) -> int:
    """Parse GTFS HH:MM:SS (supports >= 24:00:00) into integer seconds since midnight."""
    parts = time_str.strip().split(":")
    if len(parts) != 3:
        raise ValueError(f"Invalid GTFS time string: {time_str!r}")
    h, m, s = int(parts[0]), int(parts[1]), int(parts[2])
    return h * 3600 + m * 60 + s


def service_active_on_day(service_id: str, day_of_week: int) -> bool:
    """Check GTFS service_id bitmap ('days:1111111') for day_of_week (0=Mon .. 6=Sun)."""
    if service_id.startswith("days:") and len(service_id) == 12:
        bits = service_id[5:]
        return bits[day_of_week] == "1"
    return True


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    if lat1 == lat2 and lon1 == lon2:
        return 0.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


class TransitNetwork:
    """Static GTFS network, directional patterns, scheduled trips, and downstream OD CDFs."""

    def __init__(
        self,
        stops: dict[str, StopInfo],
        route_short_names: dict[str, str],
        patterns: dict[str, PatternInfo],
        trips: list[ScheduledTrip],
        config: SimConfig,
    ) -> None:
        self.stops = stops
        self.route_short_names = route_short_names

        excluded = {r.lower() for r in config.exclude_routes}
        excluded_route_ids = {
            rid
            for rid, short in route_short_names.items()
            if rid.lower() in excluded or short.lower() in excluded
        }
        self.patterns = {
            pid: pat
            for pid, pat in patterns.items()
            if pat.route_id not in excluded_route_ids
        }
        self.trips = [
            t
            for t in trips
            if t.route_id not in excluded_route_ids and t.pattern_id in self.patterns
        ]
        self.config = config

        # For fast downstream lookup: pattern_id -> {stop_id: tuple of stop_sequences}
        self.pattern_stop_seqs: dict[str, dict[str, tuple[int, ...]]] = {}
        for pid, pat in self.patterns.items():
            pos_map: dict[str, list[int]] = defaultdict(list)
            for seq, sid in enumerate(pat.stop_ids, start=1):
                pos_map[sid].append(seq)
            self.pattern_stop_seqs[pid] = {sid: tuple(seqs) for sid, seqs in pos_map.items()}

        # Build downstream OD candidates per origin stop_id
        self.od_choices: dict[str, list[tuple[str, str, str]]] = {}
        self.od_cdfs: dict[str, np.ndarray] = {}
        self._build_od_tables()

    def is_downstream(self, pattern_id: str, origin_seq: int, dest_stop_id: str) -> bool:
        seqs = self.pattern_stop_seqs.get(pattern_id, {}).get(dest_stop_id)
        if not seqs:
            return False
        return any(s > origin_seq for s in seqs)

    def _build_od_tables(self) -> None:
        min_hops = self.config.min_downstream_hops
        decay = self.config.distance_decay_km
        floor = self.config.dest_weight_floor

        raw_candidates: dict[str, dict[tuple[str, str, str], float]] = defaultdict(dict)
        for pid, pat in self.patterns.items():
            n = len(pat.stop_ids)
            for i in range(n):
                orig_id = pat.stop_ids[i]
                orig_stop = self.stops.get(orig_id)
                if orig_stop is None:
                    continue
                for j in range(i + min_hops, n):
                    dest_id = pat.stop_ids[j]
                    if dest_id == orig_id:
                        continue
                    dest_stop = self.stops.get(dest_id)
                    if dest_stop is None:
                        continue
                    dist_km = haversine_km(orig_stop.lat, orig_stop.lon, dest_stop.lat, dest_stop.lon)
                    w = math.exp(-dist_km / decay) * max(dest_stop.w_ward_routes, floor) * max(pat.n_trips, 1)
                    key = (pat.route_id, pid, dest_id)
                    # Keep maximum weight if circular pattern revisits same pair
                    if w > raw_candidates[orig_id].get(key, 0.0):
                        raw_candidates[orig_id][key] = w

        for orig_id in sorted(raw_candidates):
            items = sorted(raw_candidates[orig_id].items(), key=lambda kv: kv[0])
            choices = [k for k, _ in items]
            weights = np.array([w for _, w in items], dtype=np.float64)
            total = weights.sum()
            if total <= 0:
                continue
            probs = weights / total
            cdf = np.cumsum(probs)
            cdf[-1] = 1.0
            self.od_choices[orig_id] = choices
            self.od_cdfs[orig_id] = cdf

    @classmethod
    def from_cleaned_csv(cls, config: SimConfig, cleaned_dir: Path = DEFAULT_CLEANED_DIR) -> "TransitNetwork":
        """Load static network directly from data/cleaned/*.csv."""
        sw_map: dict[str, dict[str, str]] = {}
        with (cleaned_dir / "stop_weights.csv").open("r", encoding="utf-8", newline="") as f:
            for rec in csv.DictReader(f):
                sw_map[rec["stop_id"].strip()] = rec

        stops: dict[str, StopInfo] = {}
        with (cleaned_dir / "stops.csv").open("r", encoding="utf-8", newline="") as f:
            for rec in csv.DictReader(f):
                sid = rec["stop_id"].strip()
                sw = sw_map.get(sid, {})
                stops[sid] = StopInfo(
                    stop_id=sid,
                    stop_name=rec["stop_name"].strip(),
                    lat=float(rec["stop_lat"]),
                    lon=float(rec["stop_lon"]),
                    ward=sw.get("ward") or None,
                    w_ward=float(sw.get("w_ward", 0.0) or 0.0),
                    w_ward_routes=float(sw.get("w_ward_routes", 0.0) or 0.0),
                )

        route_short_names: dict[str, str] = {}
        with (cleaned_dir / "routes.csv").open("r", encoding="utf-8", newline="") as f:
            for rec in csv.DictReader(f):
                route_short_names[rec["route_id"].strip()] = rec["route_short_name"].strip()

        pattern_meta: dict[str, tuple[str, int | None, int]] = {}
        with (cleaned_dir / "route_patterns.csv").open("r", encoding="utf-8", newline="") as f:
            for rec in csv.DictReader(f):
                pid = rec["pattern_id"].strip()
                did = rec["direction_id"].strip()
                pattern_meta[pid] = (
                    rec["route_id"].strip(),
                    int(did) if did != "" else None,
                    int(rec["n_trips"]),
                )

        pat_stops: dict[str, list[tuple[int, str]]] = defaultdict(list)
        with (cleaned_dir / "route_stops.csv").open("r", encoding="utf-8", newline="") as f:
            for rec in csv.DictReader(f):
                pat_stops[rec["pattern_id"].strip()].append((int(rec["stop_sequence"]), rec["stop_id"].strip()))

        patterns: dict[str, PatternInfo] = {}
        for pid, (rid, did, n_trips) in pattern_meta.items():
            ordered = tuple(sid for _, sid in sorted(pat_stops.get(pid, []), key=lambda x: x[0]))
            patterns[pid] = PatternInfo(
                pattern_id=pid,
                route_id=rid,
                direction_id=did,
                n_trips=n_trips,
                stop_ids=ordered,
            )

        # Load active trips (skip trips with NULL/empty pattern_id or inactive service_id)
        active_trip_meta: dict[str, tuple[str, str, str, int | None]] = {}
        with (cleaned_dir / "trips.csv").open("r", encoding="utf-8", newline="") as f:
            for rec in csv.DictReader(f):
                pid = rec["pattern_id"].strip()
                if not pid or pid not in patterns:
                    continue
                svc = rec["service_id"].strip()
                if not service_active_on_day(svc, config.day_of_week):
                    continue
                tid = rec["trip_id"].strip()
                did = rec["direction_id"].strip()
                active_trip_meta[tid] = (
                    rec["route_id"].strip(),
                    pid,
                    svc,
                    int(did) if did != "" else None,
                )

        trip_st_map: dict[str, list[TripStopTime]] = defaultdict(list)
        with (cleaned_dir / "stop_times.csv").open("r", encoding="utf-8", newline="") as f:
            for rec in csv.DictReader(f):
                tid = rec["trip_id"].strip()
                if tid not in active_trip_meta:
                    continue
                trip_st_map[tid].append(
                    TripStopTime(
                        stop_sequence=int(rec["stop_sequence"]),
                        stop_id=rec["stop_id"].strip(),
                        arrival_sec=parse_gtfs_time_sec(rec["arrival_time"]),
                        departure_sec=parse_gtfs_time_sec(rec["departure_time"]),
                    )
                )

        trips: list[ScheduledTrip] = []
        for tid, (rid, pid, svc, did) in active_trip_meta.items():
            sts = tuple(sorted(trip_st_map.get(tid, []), key=lambda x: x.stop_sequence))
            if len(sts) < 2:
                continue
            trips.append(
                ScheduledTrip(
                    trip_id=tid,
                    route_id=rid,
                    pattern_id=pid,
                    service_id=svc,
                    direction_id=did,
                    stop_times=sts,
                )
            )

        trips.sort(key=lambda t: (t.start_sec, t.route_id, t.trip_id))
        return cls(stops=stops, route_short_names=route_short_names, patterns=patterns, trips=trips, config=config)

    @classmethod
    def from_db(cls, config: SimConfig, database_url: str) -> "TransitNetwork":
        """Load static network directly from PostgreSQL tables."""
        with psycopg.connect(database_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT stop_id, stop_name, stop_lat, stop_lon, ward, COALESCE(w_ward, 0), COALESCE(w_ward_routes, 0) FROM stops;"
                )
                stops = {
                    row[0]: StopInfo(
                        stop_id=row[0],
                        stop_name=row[1],
                        lat=float(row[2]),
                        lon=float(row[3]),
                        ward=row[4],
                        w_ward=float(row[5]),
                        w_ward_routes=float(row[6]),
                    )
                    for row in cur.fetchall()
                }

                cur.execute("SELECT route_id, route_short_name FROM routes;")
                route_short_names = {row[0]: row[1] for row in cur.fetchall()}

                cur.execute("SELECT pattern_id, route_id, direction_id, n_trips FROM route_patterns;")
                pattern_meta = {row[0]: (row[1], row[2], int(row[3])) for row in cur.fetchall()}

                cur.execute("SELECT pattern_id, stop_sequence, stop_id FROM route_stops ORDER BY pattern_id, stop_sequence;")
                pat_stops: dict[str, list[str]] = defaultdict(list)
                for pid, _, sid in cur.fetchall():
                    pat_stops[pid].append(sid)

                patterns = {
                    pid: PatternInfo(
                        pattern_id=pid,
                        route_id=rid,
                        direction_id=did,
                        n_trips=n_trips,
                        stop_ids=tuple(pat_stops.get(pid, [])),
                    )
                    for pid, (rid, did, n_trips) in pattern_meta.items()
                }

                cur.execute(
                    "SELECT trip_id, route_id, pattern_id, service_id, direction_id "
                    "FROM trips WHERE pattern_id IS NOT NULL;"
                )
                active_trip_meta = {}
                for tid, rid, pid, svc, did in cur.fetchall():
                    if pid in patterns and service_active_on_day(svc, config.day_of_week):
                        active_trip_meta[tid] = (rid, pid, svc, did)

                cur.execute(
                    "SELECT trip_id, stop_sequence, stop_id, "
                    "EXTRACT(EPOCH FROM arrival_time)::INT, EXTRACT(EPOCH FROM departure_time)::INT "
                    "FROM stop_times ORDER BY trip_id, stop_sequence;"
                )
                trip_st_map: dict[str, list[TripStopTime]] = defaultdict(list)
                for tid, seq, sid, arr_s, dep_s in cur.fetchall():
                    if tid in active_trip_meta:
                        trip_st_map[tid].append(TripStopTime(int(seq), sid, int(arr_s), int(dep_s)))

        trips = []
        for tid, (rid, pid, svc, did) in active_trip_meta.items():
            sts = tuple(trip_st_map.get(tid, []))
            if len(sts) >= 2:
                trips.append(ScheduledTrip(tid, rid, pid, svc, did, sts))
        trips.sort(key=lambda t: (t.start_sec, t.route_id, t.trip_id))
        return cls(stops=stops, route_short_names=route_short_names, patterns=patterns, trips=trips, config=config)
