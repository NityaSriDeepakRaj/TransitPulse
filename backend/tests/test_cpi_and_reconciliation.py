"""Tests for 5-term CPI calculation and ticket-vs-sensor reconciliation flags."""

from __future__ import annotations

from datetime import timedelta
import uuid

from backend.services.cpi import compute_all_cpi_snapshots, compute_stop_snapshot
from backend.services.reconciliation import reconcile_tickets_and_sensors
from backend.state import QueueRequestRecord, SensorCountRecord, TicketRecord
from backend.tests.conftest import auth_header


def test_cpi_five_terms_and_route_summary(test_ctx) -> None:
    _client, _app, state, _sim = test_ctx
    now_dt = state.now()

    # Empty stop -> CPI == 0.0
    snap_empty = compute_stop_snapshot(state, "S_FAIR_1", now_dt, state.constants)
    assert snap_empty.cpi == 0.0
    assert snap_empty.waiting == 0

    # Add 75 waiting passengers (35 bypassed, waiting 900s) at S_FAIR_1 (exceeds 40 seats on BUS-FAIR-01)
    for i in range(75):
        state.queue_requests[f"r-{i}"] = QueueRequestRecord(
            request_id=f"r-{i}",
            passenger_id=None,
            stop_id="S_FAIR_1",
            route_id=None,
            destination_stop_id="S_CORR_1",
            priority_class="general",
            status="bypassed" if i < 35 else "waiting",
            bypass_count=1 if i < 35 else 0,
            created_at=now_dt - timedelta(seconds=900),
        )

    snaps, route_summaries = compute_all_cpi_snapshots(state, now_dt=now_dt)
    fair_snap = next(s for s in snaps if s.stop_id == "S_FAIR_1")
    # Calibrated constants (density_ref=250, unserved_ref=250, wait_mult=4.0):
    # Density: 75/250=0.30 (w=0.25 -> 7.5); Wait: 900/3600=0.25 (w=0.15 -> 3.75);
    # Shortage: (75-40)/75=0.467 (w=0.15 -> 7.0); Unserved: 35/250=0.14 (w=0.25 -> 3.5) => ~21.75
    assert fair_snap.waiting == 75
    assert fair_snap.unserved == 35
    assert 18.0 <= fair_snap.cpi <= 40.0

    r_fair_summary = next(r for r in route_summaries if r["route_id"] == "R_FAIR")
    assert r_fair_summary["total_waiting"] == 75
    assert r_fair_summary["max_cpi"] == fair_snap.cpi


def test_reconciliation_flags_all_four_anomaly_types_with_confidence(test_ctx) -> None:
    client, _app, state, _sim = test_ctx
    now_dt = state.now()

    # 1. Missing tickets: 12 boarded on sensor, only 3 tickets issued
    state.sensor_counts.append(
        SensorCountRecord("s-miss-1", "BUS-MISS", "S_FAIR_1", "R_FAIR", "T-MISS", boarded=12, alighted=0, ts=now_dt)
    )
    for i in range(3):
        state.tickets.append(
            TicketRecord(f"t-miss-{i}", "S_FAIR_1", "S_CORR_1", "BUS-MISS", "R_FAIR", "T-MISS", None, now_dt, "ticket")
        )

    # 2. Slow ticketing: 6 boarded at S_FAIR_1 at t=0, tickets issued 120s later
    state.sensor_counts.append(
        SensorCountRecord("s-slow-1", "BUS-SLOW", "S_FAIR_1", "R_FAIR", "T-SLOW", boarded=6, alighted=0, ts=now_dt)
    )
    for i in range(6):
        state.tickets.append(
            TicketRecord(
                f"t-slow-{i}",
                "S_FAIR_1",
                "S_CORR_1",
                "BUS-SLOW",
                "R_FAIR",
                "T-SLOW",
                None,
                now_dt + timedelta(seconds=120),
                "ticket",
            )
        )

    # 3. Over-travel: 4 p2p tickets sold to S_FAIR_2, 0 alighted there, 4 alighted downstream at S_CORR_1
    state.sensor_counts.extend(
        [
            SensorCountRecord("s-ot-1", "BUS-OT", "S_FAIR_1", "R_FAIR", "T-OT", boarded=4, alighted=0, ts=now_dt),
            SensorCountRecord("s-ot-2", "BUS-OT", "S_FAIR_2", "R_FAIR", "T-OT", boarded=0, alighted=0, ts=now_dt + timedelta(minutes=3)),
            SensorCountRecord("s-ot-3", "BUS-OT", "S_CORR_1", "R_FAIR", "T-OT", boarded=0, alighted=4, ts=now_dt + timedelta(minutes=6)),
        ]
    )
    for i in range(4):
        state.tickets.append(
            TicketRecord(f"t-ot-{i}", "S_FAIR_1", "S_FAIR_2", "BUS-OT", "R_FAIR", "T-OT", None, now_dt, "ticket")
        )

    # 4. Sensor fault (stuck_read): 3 consecutive identical non-zero readings
    for k, sid in enumerate(["S_FAIR_1", "S_FAIR_2", "S_CORR_2"]):
        state.sensor_counts.append(
            SensorCountRecord(f"s-flt-{k}", "BUS-FLT", sid, "R_FAIR", "T-FLT", boarded=3, alighted=1, ts=now_dt + timedelta(minutes=k))
        )

    flags = reconcile_tickets_and_sensors(state, now_dt=now_dt)
    types = {f.type for f in flags}
    assert {"missing_tickets", "slow_ticketing", "over_travel", "sensor_fault"}.issubset(types)
    for f in flags:
        assert 0.0 < f.confidence <= 1.0

    # Admin API returns detected anomalies with confidence
    adm_hdr = auth_header(client, "admin", "admin", "admin123")
    resp = client.get("/api/v1/admin/anomalies", headers=adm_hdr)
    assert resp.status_code == 200
    assert len(resp.json()["items"]) >= 4
    assert all(0.0 < item["confidence"] <= 1.0 for item in resp.json()["items"])


def test_reconciliation_ignores_small_sensor_noise_and_admin_ws_receives_cpi(test_ctx) -> None:
    client, app, state, _sim = test_ctx
    now_dt = state.now()

    # Normal +-1 noise on 10 boarded vs 9 tickets -> should NOT flag missing_tickets
    state.sensor_counts.append(
        SensorCountRecord("s-ok-1", "BUS-OK", "S_FAIR_1", "R_FAIR", "T-OK", boarded=10, alighted=0, ts=now_dt)
    )
    for i in range(9):
        state.tickets.append(
            TicketRecord(f"t-ok-{i}", "S_FAIR_1", "S_CORR_1", "BUS-OK", "R_FAIR", "T-OK", None, now_dt, "ticket")
        )
    flags = reconcile_tickets_and_sensors(state, now_dt=now_dt)
    assert all(f.bus_id != "BUS-OK" for f in flags)

    # Admin WebSocket receives CPI updates when triggered
    state.queue_requests["ws-q1"] = QueueRequestRecord(
        request_id="ws-q1",
        passenger_id=None,
        stop_id="S_FAIR_1",
        route_id=None,
        destination_stop_id="S_CORR_1",
        priority_class="general",
        status="waiting",
        bypass_count=0,
        created_at=now_dt - timedelta(seconds=120),
    )
    adm_hdr = auth_header(client, "admin", "admin", "admin123")
    adm_token = adm_hdr["Authorization"].split(" ", 1)[1]
    from backend.services.cpi import run_cpi_update_cycle

    with client.websocket_connect(f"/ws/admin?token={adm_token}") as ws:
        assert client.portal is not None
        client.portal.call(run_cpi_update_cycle, state, app.state.db, app.state.ws, now_dt)
        msg1 = ws.receive_json()
        msg2 = ws.receive_json()
        assert {msg1["event_type"], msg2["event_type"]} == {"stop.crowd.updated", "route.cpi.updated"}


def test_db_write_throttling_for_snapshots_and_positions(test_ctx) -> None:
    client, app, state, _sim = test_ctx
    from backend.services.cpi import run_cpi_update_cycle

    persisted_snaps: list[int] = []
    persisted_pos: list[int] = []
    orig_snap = app.state.db.insert_crowd_snapshots
    orig_pos = app.state.db.insert_positions
    app.state.db.insert_crowd_snapshots = lambda items: persisted_snaps.append(len(items))
    app.state.db.insert_positions = lambda rows: persisted_pos.append(len(rows))

    try:
        now_dt = state.now()
        # Low-CPI stop (< 15.0) should stay in memory/WS and NOT write to DB
        state.queue_requests["low-q"] = QueueRequestRecord(
            request_id="low-q",
            passenger_id=None,
            stop_id="S_DONOR_1",
            route_id=None,
            destination_stop_id="S_DONOR_2",
            priority_class="general",
            status="waiting",
            bypass_count=0,
            created_at=now_dt - timedelta(seconds=10),
        )
        # High-CPI stop (>= 15.0 under calibrated constants)
        for i in range(80):
            state.queue_requests[f"hi-{i}"] = QueueRequestRecord(
                request_id=f"hi-{i}",
                passenger_id=None,
                stop_id="S_FAIR_1",
                route_id=None,
                destination_stop_id="S_CORR_1",
                priority_class="general",
                status="bypassed" if i < 40 else "waiting",
                bypass_count=1 if i < 40 else 0,
                created_at=now_dt - timedelta(seconds=900),
            )

        assert client.portal is not None
        # t=0: only S_FAIR_1 written (S_DONOR_1 below CPI threshold 15.0)
        client.portal.call(run_cpi_update_cycle, state, app.state.db, app.state.ws, now_dt, 30, 15.0)
        assert persisted_snaps == [1]

        # t=+10s: throttled (< 30s) -> no DB write, even though live state updated
        client.portal.call(run_cpi_update_cycle, state, app.state.db, app.state.ws, now_dt + timedelta(seconds=10), 30, 15.0)
        assert persisted_snaps == [1]

        # t=+35s: >= 30s -> writes S_FAIR_1 again
        client.portal.call(run_cpi_update_cycle, state, app.state.db, app.state.ws, now_dt + timedelta(seconds=35), 30, 15.0)
        assert persisted_snaps == [1, 1]

        # Bus position throttling: 3 ticks 10s apart -> only t=0 and t=+30s written
        sim_hdr = auth_header(client, "simulator", "simulator", "sim123")
        for sec in (0, 10, 20, 30):
            ts_str = (now_dt + timedelta(seconds=sec)).isoformat().replace("+00:00", "Z")
            resp = client.post(
                "/api/v1/ingest/positions",
                json={"items": [{"ts": ts_str, "bus_id": "BUS-SAMPLE-1", "route_id": "R_FAIR", "lat": 12.94, "lon": 77.57, "onboard_count": sec}]},
                headers=sim_hdr,
            )
            assert resp.status_code == 202
        assert persisted_pos == [1, 0, 0, 1]
    finally:
        app.state.db.insert_crowd_snapshots = orig_snap
        app.state.db.insert_positions = orig_pos
