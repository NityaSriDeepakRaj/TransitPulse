"""Shared fast fixtures for TransitPulse backend unit tests (in-memory state + NullSimulatorClient)."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.config import load_constants, Settings
from backend.db import Database, seed_in_memory_demo
from backend.services.sim_client import NullSimulatorClient
from backend.state import (
    BusRecord,
    DriverAssignmentRecord,
    EdgeRecord,
    RoutePatternRecord,
    RouteRecord,
    RouteStopRecord,
    RuntimeState,
    StopRecord,
    WardRecord,
)


def build_test_state() -> RuntimeState:
    constants = load_constants()
    state = RuntimeState(constants)

    # 2 wards, 6 stops (2 near Bull Temple 12.9427, 77.5678; 2 on donor route R_DONOR; 2 on R_ALT)
    state.wards["basavanagudi"] = WardRecord("basavanagudi", "Basavanagudi", 50000, 0.5)
    state.wards["kengeri"] = WardRecord("kengeri", "Kengeri", 30000, 0.5)

    stops_data = [
        ("S_FAIR_1", "Bull Temple", 12.9427, 77.5678, "Basavanagudi", "basavanagudi"),
        ("S_FAIR_2", "Gandhi Bazaar", 12.9450, 77.5710, "Basavanagudi", "basavanagudi"),
        ("S_DONOR_1", "Donor North", 12.9200, 77.5400, "Kengeri", "kengeri"),
        ("S_DONOR_2", "Donor South", 12.9150, 77.5450, "Kengeri", "kengeri"),
        ("S_CORR_1", "Silk Board", 12.9174, 77.6236, "Basavanagudi", "basavanagudi"),
        ("S_CORR_2", "Jayanagara", 12.9250, 77.5900, "Basavanagudi", "basavanagudi"),
        ("S_HOT2_1", "KR Market", 12.9630, 77.5750, "Kengeri", "kengeri"),
        ("S_HOT3_1", "Majestic", 12.9775, 77.5733, "Kengeri", "kengeri"),
        ("S_HOT4_1", "Shivajinagara", 12.9840, 77.6032, "Kengeri", "kengeri"),
    ]
    for sid, name, lat, lon, ward, wk in stops_data:
        state.stops[sid] = StopRecord(
            stop_id=sid,
            stop_code=sid,
            stop_name=name,
            stop_lat=lat,
            stop_lon=lon,
            ward=ward,
            ward_key=wk,
            outside_wards=False,
            n_routes=2,
            w_ward=0.1,
            w_ward_routes=0.1,
        )

    routes_data = [
        ("R_FAIR", "500-D", "Basavanagudi <=> Silk Board"),
        ("R_DONOR", "143", "Kengeri Loop"),
        ("R_HOT2", "215", "KR Market Express"),
        ("R_HOT3", "401-K", "Majestic Line"),
        ("R_HOT4", "290-E", "Shivajinagara Line"),
    ]
    for rid, short, long_n in routes_data:
        state.routes[rid] = RouteRecord(rid, "BMTC", short, long_n)
        pid = f"{rid}:p1"
        state.patterns[pid] = RoutePatternRecord(pid, rid, 0, 40)

    pat_stops_map = {
        "R_FAIR:p1": ["S_FAIR_1", "S_FAIR_2", "S_CORR_2", "S_CORR_1"],
        "R_DONOR:p1": ["S_DONOR_1", "S_DONOR_2"],
        "R_HOT2:p1": ["S_HOT2_1", "S_CORR_2"],
        "R_HOT3:p1": ["S_HOT3_1", "S_CORR_1"],
        "R_HOT4:p1": ["S_HOT4_1", "S_CORR_1"],
    }
    for pid, sids in pat_stops_map.items():
        rid = pid.split(":")[0]
        for idx, sid in enumerate(sids, start=1):
            st = state.stops[sid]
            rs = RouteStopRecord(rid, pid, sid, idx, st.stop_name, st.stop_lat, st.stop_lon)
            state.pattern_stops[pid].append(rs)
            state.route_stops[rid].append(rs)
            state.stop_routes[sid].add(rid)
            state.route_stop_ids[rid].add(sid)
        for a, b in zip(sids, sids[1:]):
            state.edges[rid].append(EdgeRecord(rid, a, b, 1200.0))

    seed_in_memory_demo(state, settings=Settings(
        database_url="",
        jwt_secret="test-secret-key-minimum-32-bytes-long",
        jwt_exp_minutes=60,
        cors_origins=["*"],
        simulator_url="http://127.0.0.1:8100",
        cpi_interval_sec=10,
        db_snapshot_interval_sec=30,
        db_snapshot_cpi_threshold=15.0,
        db_position_sample_interval_sec=30,
        demo_admin_password="admin123",
        demo_driver_password="driver123",
        demo_simulator_password="sim123",
        constants=constants,
    ))
    # Replace seeded buses with predictable test fleet (3 buses on R_DONOR so 2 are spare, 1 on each target)
    now_dt = datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc)
    state.current_clock = now_dt
    state.buses.clear()
    state.driver_assignments.clear()

    fleet = [
        ("BUS-DONOR-01", "R_DONOR", "drv-01", 12.9200, 77.5400),
        ("BUS-DONOR-02", "R_DONOR", "drv-02", 12.9200, 77.5400),
        ("BUS-DONOR-03", "R_DONOR", "drv-03", 12.9150, 77.5450),
        ("BUS-FAIR-01", "R_FAIR", "drv-04", 12.9427, 77.5678),
        ("BUS-HOT2-01", "R_HOT2", "drv-05", 12.9630, 77.5750),
        ("BUS-HOT3-01", "R_HOT3", None, 12.9775, 77.5733),
        ("BUS-HOT4-01", "R_HOT4", None, 12.9840, 77.6032),
    ]
    for bid, rid, drv, lat, lon in fleet:
        state.buses[bid] = BusRecord(
            bus_id=bid,
            current_route_id=rid,
            current_trip_id=f"T-{bid}",
            capacity=50,
            status="active",
            driver_id=drv,
            lat=lat,
            lon=lon,
            speed_kmh=25.0,
            onboard_count=10,
            ts=now_dt,
        )
        if drv:
            aid = str(uuid.uuid4())
            state.driver_assignments[aid] = DriverAssignmentRecord(
                assignment_id=aid,
                driver_id=drv,
                bus_id=bid,
                route_id=rid,
                trip_id=f"T-{bid}",
                valid_from=now_dt,
                valid_to=None,
            )
    return state


@pytest.fixture()
def test_ctx():
    constants = load_constants()
    settings = Settings(
        database_url="",
        jwt_secret="test-secret-key-minimum-32-bytes-long",
        jwt_exp_minutes=60,
        cors_origins=["*"],
        simulator_url="http://127.0.0.1:8100",
        cpi_interval_sec=10,
        db_snapshot_interval_sec=30,
        db_snapshot_cpi_threshold=15.0,
        db_position_sample_interval_sec=30,
        demo_admin_password="admin123",
        demo_driver_password="driver123",
        demo_simulator_password="sim123",
        constants=constants,
    )
    state = build_test_state()
    db = Database("")
    sim_client = NullSimulatorClient()
    app = create_app(
        settings=settings,
        db=db,
        state=state,
        sim_client=sim_client,
        enable_background_tasks=False,
        load_csv_if_no_db=False,
    )
    with TestClient(app) as client:
        yield client, app, state, sim_client


def auth_header(client: TestClient, role: str, username: str | None = None, password: str | None = None, priority_class: str = "general") -> dict[str, str]:
    body: dict = {"role": role, "priority_class": priority_class}
    if username is not None:
        body["username"] = username
    if password is not None:
        body["password"] = password
    resp = client.post("/api/v1/auth/login", json=body)
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
