"""PostgreSQL persistence layer for TransitPulse backend (never reads anomaly_ground_truth)."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from backend.auth import build_demo_accounts, hash_password
from backend.config import Settings
from backend.state import (
    AccountRecord,
    AdminDecisionRecord,
    AnomalyRecord,
    BusRecord,
    CrowdSnapshotRecord,
    DepotRecord,
    DispatchRecommendationRecord,
    DriverAssignmentRecord,
    EdgeRecord,
    QueueRequestRecord,
    RoutePatternRecord,
    RouteRecord,
    RouteStopRecord,
    RuntimeState,
    SensorCountRecord,
    StopRecord,
    TicketRecord,
    WardRecord,
)

logger = logging.getLogger(__name__)


class Database:
    """Thin psycopg3 pool wrapper synchronized with RuntimeState."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.pool: ConnectionPool | None = None

    def open(self) -> None:
        if not self.database_url:
            return
        self.pool = ConnectionPool(conninfo=self.database_url, min_size=1, max_size=6, open=True)

    def close(self) -> None:
        if self.pool is not None:
            self.pool.close()
            self.pool = None

    def ping(self) -> bool:
        if self.pool is None:
            return False
        try:
            with self.pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1;")
                    return cur.fetchone() == (1,)
        except Exception:
            logger.exception("Database ping failed")
            return False

    def load_static_into_state(self, state: RuntimeState, settings: Settings | None = None) -> bool:
        """Load static GTFS/ward/depot tables and accounts/buses/assignments from PostgreSQL."""
        if self.pool is None:
            return False
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM stops;")
                stop_cnt = cur.fetchone()[0]
                if stop_cnt == 0:
                    return False

                with state.lock:
                    state.stops.clear()
                    state.routes.clear()
                    state.patterns.clear()
                    state.route_stops.clear()
                    state.pattern_stops.clear()
                    state.stop_routes.clear()
                    state.route_stop_ids.clear()
                    state.edges.clear()
                    state.wards.clear()
                    state.depots.clear()

                    cur.execute("SELECT ward_key, ward, population, weight FROM wards;")
                    for wk, wname, pop, weight in cur.fetchall():
                        state.wards[wk] = WardRecord(wk, wname, int(pop), float(weight))

                    cur.execute(
                        "SELECT stop_id, stop_code, stop_name, stop_lat, stop_lon, ward, ward_key, "
                        "outside_wards, n_routes, w_ward, w_ward_routes FROM stops;"
                    )
                    for row in cur.fetchall():
                        state.stops[row[0]] = StopRecord(
                            stop_id=row[0],
                            stop_code=row[1],
                            stop_name=row[2],
                            stop_lat=float(row[3]),
                            stop_lon=float(row[4]),
                            ward=row[5],
                            ward_key=row[6],
                            outside_wards=bool(row[7]),
                            n_routes=float(row[8]) if row[8] is not None else None,
                            w_ward=float(row[9]) if row[9] is not None else None,
                            w_ward_routes=float(row[10]) if row[10] is not None else None,
                        )

                    cur.execute(
                        "SELECT route_id, agency_id, route_short_name, route_long_name, route_desc, route_type FROM routes;"
                    )
                    for row in cur.fetchall():
                        state.routes[row[0]] = RouteRecord(
                            route_id=row[0],
                            agency_id=row[1],
                            route_short_name=row[2],
                            route_long_name=row[3],
                            route_desc=row[4],
                            route_type=int(row[5]),
                        )

                    cur.execute("SELECT pattern_id, route_id, direction_id, n_trips FROM route_patterns;")
                    for pid, rid, did, n_trips in cur.fetchall():
                        state.patterns[pid] = RoutePatternRecord(pid, rid, did, int(n_trips))

                    cur.execute(
                        "SELECT rs.route_id, rs.pattern_id, rs.stop_id, rs.stop_sequence, "
                        "s.stop_name, s.stop_lat, s.stop_lon "
                        "FROM route_stops rs JOIN stops s ON s.stop_id = rs.stop_id "
                        "ORDER BY rs.pattern_id, rs.stop_sequence;"
                    )
                    for rid, pid, sid, seq, sname, slat, slon in cur.fetchall():
                        rs = RouteStopRecord(rid, pid, sid, int(seq), sname, float(slat), float(slon))
                        state.route_stops[rid].append(rs)
                        state.pattern_stops[pid].append(rs)
                        state.stop_routes[sid].add(rid)
                        state.route_stop_ids[rid].add(sid)

                    cur.execute("SELECT route_id, from_stop, to_stop, dist_m FROM edges;")
                    for rid, fs, ts, dm in cur.fetchall():
                        state.edges[rid].append(EdgeRecord(rid, fs, ts, float(dm)))

                    cur.execute("SELECT depot_id, name, mobile_number, email, lat, lon FROM depots;")
                    for did, name, mob, email, lat, lon in cur.fetchall():
                        state.depots[did] = DepotRecord(
                            did,
                            name,
                            mob,
                            email,
                            float(lat) if lat is not None else None,
                            float(lon) if lon is not None else None,
                        )

        self.seed_demo_accounts_and_assignments(state, settings=settings)
        self.load_runtime_snapshot(state)
        return True

    def seed_demo_accounts_and_assignments(
        self,
        state: RuntimeState,
        settings: Settings | None = None,
    ) -> None:
        """Seed demo accounts into `accounts` using .env/Settings passwords and initial demo buses."""
        demo_accounts = (
            build_demo_accounts(
                settings.demo_admin_password,
                settings.demo_driver_password,
                settings.demo_simulator_password,
            )
            if settings is not None
            else []
        )
        if self.pool is not None:
            with self.pool.connection() as conn:
                with conn.transaction():
                    with conn.cursor() as cur:
                        for acc_id, role, dname, uname, plain_pw in demo_accounts:
                            pw_hash = hash_password(plain_pw)
                            cur.execute(
                                """
                                INSERT INTO accounts (id, role, display_name, username, password_hash, is_active)
                                VALUES (%s, %s, %s, %s, %s, TRUE)
                                ON CONFLICT (id) DO UPDATE SET
                                    password_hash = EXCLUDED.password_hash,
                                    display_name = EXCLUDED.display_name,
                                    is_active = TRUE;
                                """,
                                (acc_id, role, dname, uname, pw_hash),
                            )

                        cur.execute(
                            "SELECT id, role, display_name, username, password_hash, is_active FROM accounts;"
                        )
                        with state.lock:
                            state.accounts_by_id.clear()
                            state.accounts_by_username.clear()
                            for aid, role, dname, uname, phash, active in cur.fetchall():
                                rec = AccountRecord(aid, role, dname, uname, phash, bool(active))
                                state.accounts_by_id[aid] = rec
                                state.accounts_by_username[uname] = rec

                        # Seed 5 demo buses & driver_assignments matched to pilot routes if empty
                        short_to_route = {r.route_short_name: r.route_id for r in state.routes.values()}
                        demo_fleet = [
                            ("drv-01", "BUS-500-D-01", short_to_route.get("500-D")),
                            ("drv-02", "BUS-401-K-01", short_to_route.get("401-K")),
                            ("drv-03", "BUS-143-01", short_to_route.get("143")),
                            ("drv-04", "BUS-215-01", short_to_route.get("215")),
                            ("drv-05", "BUS-12-01", short_to_route.get("12")),
                        ]
                        fallback_rid = next(iter(state.routes.keys()), None)
                        for drv_id, bus_id, rid in demo_fleet:
                            use_rid = rid or fallback_rid
                            if use_rid is None:
                                continue
                            cur.execute(
                                """
                                INSERT INTO buses (bus_id, current_route_id, capacity, status, driver_id)
                                VALUES (%s, %s, %s, 'active', %s)
                                ON CONFLICT (bus_id) DO NOTHING;
                                """,
                                (bus_id, use_rid, state.constants.default_bus_capacity, drv_id),
                            )
                            cur.execute(
                                """
                                INSERT INTO driver_assignments (driver_id, bus_id, route_id)
                                SELECT %s, %s, %s
                                WHERE NOT EXISTS (
                                    SELECT 1 FROM driver_assignments WHERE driver_id = %s AND valid_to IS NULL
                                )
                                AND NOT EXISTS (
                                    SELECT 1 FROM driver_assignments WHERE bus_id = %s AND valid_to IS NULL
                                );
                                """,
                                (drv_id, bus_id, use_rid, drv_id, bus_id),
                            )

                        cur.execute(
                            "SELECT bus_id, depot_id, current_route_id, current_trip_id, capacity, status, driver_id "
                            "FROM buses;"
                        )
                        with state.lock:
                            for bid, did, rid, tid, cap, st, drv_id in cur.fetchall():
                                state.buses[bid] = BusRecord(
                                    bus_id=bid,
                                    depot_id=did,
                                    current_route_id=rid,
                                    current_trip_id=tid,
                                    capacity=int(cap),
                                    status=st,
                                    driver_id=drv_id,
                                )

                        cur.execute(
                            "SELECT assignment_id::text, driver_id, bus_id, route_id, trip_id, valid_from, valid_to "
                            "FROM driver_assignments WHERE valid_to IS NULL;"
                        )
                        with state.lock:
                            state.driver_assignments.clear()
                            for aid, drv_id, bid, rid, tid, vf, vt in cur.fetchall():
                                state.driver_assignments[aid] = DriverAssignmentRecord(
                                    assignment_id=aid,
                                    driver_id=drv_id,
                                    bus_id=bid,
                                    route_id=rid,
                                    trip_id=tid,
                                    valid_from=vf,
                                    valid_to=vt,
                                )
        else:
            # In-memory fallback seeding (for unit tests with null DB)
            seed_in_memory_demo(state, settings=settings)

    def load_runtime_snapshot(self, state: RuntimeState) -> None:
        """Load recent active queues, recommendations, and anomalies from DB (never anomaly_ground_truth)."""
        if self.pool is None:
            return
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT request_id::text, passenger_id::text, stop_id, route_id,
                           destination_stop_id, priority_class, status, bypass_count,
                           created_at, served_at, served_by_bus_id
                    FROM queue_requests
                    WHERE status IN ('waiting', 'bypassed')
                    ORDER BY created_at DESC
                    LIMIT 5000;
                    """
                )
                with state.lock:
                    for row in cur.fetchall():
                        state.queue_requests[row[0]] = QueueRequestRecord(
                            request_id=row[0],
                            passenger_id=row[1],
                            stop_id=row[2],
                            route_id=row[3],
                            destination_stop_id=row[4],
                            priority_class=row[5],
                            status=row[6],
                            bypass_count=int(row[7]),
                            created_at=row[8],
                            served_at=row[9],
                            served_by_bus_id=row[10],
                        )

                cur.execute(
                    """
                    SELECT DISTINCT ON (stop_id)
                           stop_id, ts, waiting, unserved, growth_rate, cpi,
                           wait_p95, avg_wait, max_wait, wait_gini
                    FROM crowd_snapshots
                    ORDER BY stop_id, ts DESC;
                    """
                )
                with state.lock:
                    for row in cur.fetchall():
                        snap = CrowdSnapshotRecord(
                            stop_id=row[0],
                            ts=row[1],
                            waiting=int(row[2]),
                            unserved=int(row[3]),
                            growth_rate=float(row[4]),
                            cpi=float(row[5]),
                            wait_p95=float(row[6]),
                            avg_wait=float(row[7]) if row[7] is not None else None,
                            max_wait=float(row[8]) if row[8] is not None else None,
                            wait_gini=float(row[9]) if row[9] is not None else None,
                        )
                        state.latest_crowd[row[0]] = snap
                        state.crowd_history[row[0]].append(snap)

                cur.execute(
                    """
                    SELECT anomaly_id::text, type, bus_id, route_id, stop_id, severity,
                           detected_at, resolved_at, details
                    FROM anomalies
                    ORDER BY detected_at DESC
                    LIMIT 500;
                    """
                )
                with state.lock:
                    for row in cur.fetchall():
                        details = dict(row[8] or {})
                        conf = float(details.get("confidence", 0.8))
                        state.anomalies[row[0]] = AnomalyRecord(
                            anomaly_id=row[0],
                            type=row[1],
                            bus_id=row[2],
                            route_id=row[3],
                            stop_id=row[4],
                            severity=row[5],
                            confidence=conf,
                            detected_at=row[6],
                            resolved_at=row[7],
                            details=details,
                        )

    def create_passenger(self, passenger_id: str, priority_class: str) -> None:
        if self.pool is None:
            return
        with self.pool.connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO passengers (passenger_id, priority_class)
                        VALUES (%s, %s)
                        ON CONFLICT (passenger_id) DO NOTHING;
                        """,
                        (passenger_id, priority_class),
                    )

    def upsert_queue_requests(self, items: list[QueueRequestRecord]) -> None:
        if self.pool is None or not items:
            return
        with self.pool.connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    pax_rows = [
                        (r.passenger_id, r.priority_class, r.created_at)
                        for r in items
                        if r.passenger_id
                    ]
                    if pax_rows:
                        cur.executemany(
                            """
                            INSERT INTO passengers (passenger_id, priority_class, created_at)
                            VALUES (%s, %s, %s)
                            ON CONFLICT (passenger_id) DO NOTHING;
                            """,
                            pax_rows,
                        )
                    cur.executemany(
                        """
                        INSERT INTO queue_requests (
                            request_id, passenger_id, stop_id, route_id, destination_stop_id,
                            priority_class, status, bypass_count, created_at, served_at, served_by_bus_id
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (request_id) DO UPDATE SET
                            status = EXCLUDED.status,
                            bypass_count = EXCLUDED.bypass_count,
                            served_at = EXCLUDED.served_at,
                            served_by_bus_id = EXCLUDED.served_by_bus_id;
                        """,
                        [
                            (
                                r.request_id,
                                r.passenger_id,
                                r.stop_id,
                                r.route_id,
                                r.destination_stop_id,
                                r.priority_class,
                                r.status,
                                r.bypass_count,
                                r.created_at,
                                r.served_at,
                                r.served_by_bus_id,
                            )
                            for r in items
                        ],
                    )

    def upsert_buses(self, buses: list[BusRecord]) -> None:
        if self.pool is None or not buses:
            return
        with self.pool.connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO buses (bus_id, depot_id, current_route_id, current_trip_id, capacity, status, driver_id)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (bus_id) DO UPDATE SET
                            current_route_id = COALESCE(EXCLUDED.current_route_id, buses.current_route_id),
                            current_trip_id = COALESCE(EXCLUDED.current_trip_id, buses.current_trip_id),
                            capacity = EXCLUDED.capacity,
                            status = EXCLUDED.status,
                            updated_at = NOW();
                        """,
                        [
                            (b.bus_id, b.depot_id, b.current_route_id, b.current_trip_id, b.capacity, b.status, b.driver_id)
                            for b in buses
                        ],
                    )

    def insert_positions(self, rows: list[tuple[Any, ...]]) -> None:
        if self.pool is None or not rows:
            return
        with self.pool.connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    bus_ids = [(bid,) for bid in sorted({r[1] for r in rows})]
                    if bus_ids:
                        cur.executemany(
                            "INSERT INTO buses (bus_id, capacity, status) VALUES (%s, 50, 'active') "
                            "ON CONFLICT (bus_id) DO NOTHING;",
                            bus_ids,
                        )
                    cur.executemany(
                        """
                        INSERT INTO bus_positions (
                            ts, bus_id, route_id, trip_id, lat, lon, speed_kmh,
                            heading_deg, next_stop_id, stop_sequence, onboard_count
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (bus_id, ts) DO UPDATE SET
                            route_id = EXCLUDED.route_id,
                            trip_id = EXCLUDED.trip_id,
                            lat = EXCLUDED.lat,
                            lon = EXCLUDED.lon,
                            speed_kmh = EXCLUDED.speed_kmh,
                            heading_deg = EXCLUDED.heading_deg,
                            next_stop_id = EXCLUDED.next_stop_id,
                            stop_sequence = EXCLUDED.stop_sequence,
                            onboard_count = EXCLUDED.onboard_count;
                        """,
                        rows,
                    )

    def insert_tickets(self, items: list[TicketRecord]) -> None:
        if self.pool is None or not items:
            return
        with self.pool.connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    pax_rows = [(t.passenger_id,) for t in items if t.passenger_id]
                    if pax_rows:
                        cur.executemany(
                            "INSERT INTO passengers (passenger_id, priority_class) VALUES (%s, 'general') "
                            "ON CONFLICT (passenger_id) DO NOTHING;",
                            pax_rows,
                        )
                    cur.executemany(
                        """
                        INSERT INTO tickets (
                            ticket_id, origin_stop, destination_stop, bus_id, route_id,
                            trip_id, passenger_id, issued_at, source
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (ticket_id, issued_at) DO NOTHING;
                        """,
                        [
                            (
                                t.ticket_id,
                                t.origin_stop,
                                t.destination_stop,
                                t.bus_id,
                                t.route_id,
                                t.trip_id,
                                t.passenger_id,
                                t.issued_at,
                                t.source,
                            )
                            for t in items
                        ],
                    )

    def insert_sensor_counts(self, items: list[SensorCountRecord]) -> None:
        if self.pool is None or not items:
            return
        with self.pool.connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO sensor_counts (
                            sensor_event_id, bus_id, stop_id, route_id, trip_id, boarded, alighted, ts
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (sensor_event_id, ts) DO NOTHING;
                        """,
                        [
                            (
                                s.sensor_event_id,
                                s.bus_id,
                                s.stop_id,
                                s.route_id,
                                s.trip_id,
                                s.boarded,
                                s.alighted,
                                s.ts,
                            )
                            for s in items
                        ],
                    )

    def insert_ground_truth_anomalies(self, rows: list[tuple[Any, ...]]) -> None:
        """Write-only endpoint for simulator evaluation ground-truth labels (never read by backend)."""
        if self.pool is None or not rows:
            return
        with self.pool.connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO anomaly_ground_truth (
                            anomaly_id, type, bus_id, route_id, stop_id, severity, detected_at, details
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (anomaly_id) DO NOTHING;
                        """,
                        rows,
                    )

    def insert_crowd_snapshots(self, items: list[CrowdSnapshotRecord]) -> None:
        if self.pool is None or not items:
            return
        with self.pool.connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO crowd_snapshots (
                            stop_id, ts, waiting, unserved, growth_rate, cpi,
                            wait_p95, avg_wait, max_wait, wait_gini
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (stop_id, ts) DO UPDATE SET
                            waiting = EXCLUDED.waiting,
                            unserved = EXCLUDED.unserved,
                            growth_rate = EXCLUDED.growth_rate,
                            cpi = EXCLUDED.cpi,
                            wait_p95 = EXCLUDED.wait_p95,
                            avg_wait = EXCLUDED.avg_wait,
                            max_wait = EXCLUDED.max_wait,
                            wait_gini = EXCLUDED.wait_gini;
                        """,
                        [
                            (
                                s.stop_id,
                                s.ts,
                                s.waiting,
                                s.unserved,
                                s.growth_rate,
                                s.cpi,
                                s.wait_p95,
                                s.avg_wait,
                                s.max_wait,
                                s.wait_gini,
                            )
                            for s in items
                        ],
                    )

    def insert_anomalies(self, items: list[AnomalyRecord]) -> None:
        if self.pool is None or not items:
            return
        with self.pool.connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO anomalies (
                            anomaly_id, type, bus_id, route_id, stop_id, severity,
                            detected_at, resolved_at, details
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (anomaly_id) DO NOTHING;
                        """,
                        [
                            (
                                a.anomaly_id,
                                a.type,
                                a.bus_id,
                                a.route_id,
                                a.stop_id,
                                a.severity,
                                a.detected_at,
                                a.resolved_at,
                                Jsonb({**a.details, "confidence": a.confidence}),
                            )
                            for a in items
                        ],
                    )

    def resolve_anomaly(self, anomaly_id: str, resolved_at: datetime) -> None:
        if self.pool is None:
            return
        with self.pool.connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE anomalies SET resolved_at = %s WHERE anomaly_id = %s;",
                        (resolved_at, anomaly_id),
                    )

    def save_recommendations(self, recs: list[DispatchRecommendationRecord]) -> None:
        if self.pool is None or not recs:
            return
        with self.pool.connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    for rec in recs:
                        sb = {
                            **rec.score_breakdown,
                            "bus_ids": rec.bus_ids,
                            "bus_count": rec.bus_count,
                            "to_pattern_id": rec.to_pattern_id,
                            "zone_name": rec.zone_name,
                            "summary": rec.summary,
                            "reason": rec.reason,
                            "constraints_checked": rec.constraints_checked,
                            "forecast_hook_used": rec.forecast_hook_used,
                        }
                        cur.execute(
                            """
                            INSERT INTO dispatch_recommendations (
                                recommendation_id, route_id, from_route_id, depot_id, bus_id,
                                score, score_breakdown, expected_impact, status, created_at, expires_at
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (recommendation_id) DO UPDATE SET
                                status = EXCLUDED.status;
                            """,
                            (
                                rec.recommendation_id,
                                rec.route_id,
                                rec.from_route_id,
                                rec.depot_id,
                                rec.bus_id,
                                rec.score,
                                Jsonb(sb),
                                Jsonb(rec.expected_impact),
                                rec.status,
                                rec.created_at,
                                rec.expires_at,
                            ),
                        )

    def update_recommendation_status(self, recommendation_id: str, status: str) -> None:
        if self.pool is None:
            return
        with self.pool.connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE dispatch_recommendations SET status = %s WHERE recommendation_id = %s;",
                        (status, recommendation_id),
                    )

    def insert_admin_decision(self, dec: AdminDecisionRecord) -> None:
        if self.pool is None:
            return
        with self.pool.connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO admin_decisions (
                            decision_id, recommendation_id, admin_id, action, reason, override_payload, decided_at
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s);
                        """,
                        (
                            dec.decision_id,
                            dec.recommendation_id,
                            dec.admin_id,
                            dec.action,
                            dec.reason,
                            Jsonb(dec.override_payload) if dec.override_payload is not None else None,
                            dec.decided_at,
                        ),
                    )

    def rotate_driver_assignment(
        self,
        driver_id: str,
        bus_id: str,
        route_id: str,
        trip_id: str | None,
        valid_from: datetime,
    ) -> DriverAssignmentRecord:
        assignment_id = str(uuid.uuid4())
        rec = DriverAssignmentRecord(
            assignment_id=assignment_id,
            driver_id=driver_id,
            bus_id=bus_id,
            route_id=route_id,
            trip_id=trip_id,
            valid_from=valid_from,
            valid_to=None,
        )
        if self.pool is not None:
            with self.pool.connection() as conn:
                with conn.transaction():
                    with conn.cursor() as cur:
                        cur.execute(
                            "UPDATE driver_assignments SET valid_to = GREATEST(valid_from, %s) "
                            "WHERE (driver_id = %s OR bus_id = %s) AND valid_to IS NULL;",
                            (valid_from, driver_id, bus_id),
                        )
                        cur.execute(
                            """
                            SELECT COALESCE(MAX(valid_to), %s)
                            FROM driver_assignments
                            WHERE driver_id = %s OR bus_id = %s;
                            """,
                            (valid_from, driver_id, bus_id),
                        )
                        max_prev_to = cur.fetchone()[0]
                        eff_from = max(valid_from, max_prev_to) if max_prev_to is not None else valid_from
                        rec.valid_from = eff_from
                        cur.execute(
                            """
                            INSERT INTO driver_assignments (
                                assignment_id, driver_id, bus_id, route_id, trip_id, valid_from, valid_to
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, NULL);
                            """,
                            (assignment_id, driver_id, bus_id, route_id, trip_id, eff_from),
                        )
                        cur.execute(
                            """
                            UPDATE buses
                            SET current_route_id = %s,
                                current_trip_id = COALESCE(%s, current_trip_id),
                                driver_id = %s,
                                status = 'reassigned',
                                updated_at = NOW()
                            WHERE bus_id = %s;
                            """,
                            (route_id, trip_id, driver_id, bus_id),
                        )
        return rec

    def query_flow_pairs(
        self,
        since_dt: datetime,
        until_dt: datetime,
        limit: int = 25000,
    ) -> tuple[list[tuple[str, str, str | None]], list[tuple[str, str, str | None]]]:
        """Read recent OD pairs from tickets and queue_requests operational tables."""
        if self.pool is None:
            return [], []
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT origin_stop, destination_stop, passenger_id::text
                    FROM tickets
                    WHERE issued_at >= %s
                      AND issued_at <= %s
                      AND destination_stop IS NOT NULL
                    ORDER BY issued_at DESC
                    LIMIT %s;
                    """,
                    (since_dt, until_dt, limit),
                )
                ticket_rows = [(str(r[0]), str(r[1]), r[2]) for r in cur.fetchall()]
                cur.execute(
                    """
                    SELECT stop_id, destination_stop_id, passenger_id::text
                    FROM queue_requests
                    WHERE created_at >= %s
                      AND created_at <= %s
                      AND destination_stop_id IS NOT NULL
                      AND status <> 'abandoned'
                    ORDER BY created_at DESC
                    LIMIT %s;
                    """,
                    (since_dt, until_dt, limit),
                )
                queue_rows = [(str(r[0]), str(r[1]), r[2]) for r in cur.fetchall()]
        return ticket_rows, queue_rows

    def reset_runtime_tables(self) -> None:
        if self.pool is None:
            return
        with self.pool.connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        TRUNCATE TABLE
                            bus_positions,
                            queue_requests,
                            tickets,
                            sensor_counts,
                            crowd_snapshots,
                            admin_decisions,
                            dispatch_recommendations,
                            anomalies
                        RESTART IDENTITY CASCADE;
                        """
                    )


def seed_in_memory_demo(state: RuntimeState, settings: Settings | None = None) -> None:
    """Seed demo accounts and initial bus/driver assignments purely in memory."""
    demo_accounts = (
        build_demo_accounts(
            settings.demo_admin_password,
            settings.demo_driver_password,
            settings.demo_simulator_password,
        )
        if settings is not None
        else []
    )
    with state.lock:
        if not state.accounts_by_username and demo_accounts:
            for acc_id, role, dname, uname, plain_pw in demo_accounts:
                rec = AccountRecord(
                    id=acc_id,
                    role=role,
                    display_name=dname,
                    username=uname,
                    password_hash=hash_password(plain_pw),
                    is_active=True,
                )
                state.accounts_by_id[acc_id] = rec
                state.accounts_by_username[uname] = rec

        if not state.buses and state.routes:
            short_to_route = {r.route_short_name: r.route_id for r in state.routes.values()}
            fallback_rid = next(iter(state.routes.keys()))
            demo_fleet = [
                ("drv-01", "BUS-500-D-01", short_to_route.get("500-D", fallback_rid)),
                ("drv-02", "BUS-401-K-01", short_to_route.get("401-K", fallback_rid)),
                ("drv-03", "BUS-143-01", short_to_route.get("143", fallback_rid)),
                ("drv-04", "BUS-215-01", short_to_route.get("215", fallback_rid)),
                ("drv-05", "BUS-12-01", short_to_route.get("12", fallback_rid)),
            ]
            now_dt = datetime.now(timezone.utc)
            for drv_id, bus_id, rid in demo_fleet:
                state.buses[bus_id] = BusRecord(
                    bus_id=bus_id,
                    current_route_id=rid,
                    capacity=state.constants.default_bus_capacity,
                    status="active",
                    driver_id=drv_id,
                )
                aid = str(uuid.uuid4())
                state.driver_assignments[aid] = DriverAssignmentRecord(
                    assignment_id=aid,
                    driver_id=drv_id,
                    bus_id=bus_id,
                    route_id=rid,
                    trip_id=None,
                    valid_from=now_dt,
                    valid_to=None,
                )
