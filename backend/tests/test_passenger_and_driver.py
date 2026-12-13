"""Tests for passenger queue flow, transient geo-snapping, driver assignment, and WebSocket push."""

from __future__ import annotations

from datetime import timedelta

from backend.tests.conftest import auth_header


def test_passenger_join_snap_priority_status_and_leave(test_ctx) -> None:
    client, _app, state, sim_client = test_ctx
    pax_hdr = auth_header(client, "passenger", priority_class="general")
    sen_hdr = auth_header(client, "user", priority_class="senior")

    # List stops snapped to transient coordinates near Bull Temple (12.9428, 77.5679)
    stops_resp = client.get("/api/v1/stops", params={"lat": 12.9428, "lon": 77.5679, "radius_m": 1500}, headers=pax_hdr)
    assert stops_resp.status_code == 200
    items = stops_resp.json()["items"]
    assert len(items) >= 1
    assert items[0]["stop_id"] == "S_FAIR_1"

    # General passenger joins via lat/lon snapping (no stop_id passed)
    j1 = client.post(
        "/api/v1/queue-requests",
        params={"lat": 12.9428, "lon": 77.5679},
        json={"priority_class": "general"},
        headers=pax_hdr,
    )
    assert j1.status_code == 201, j1.text
    req1 = j1.json()
    assert req1["stop_id"] == "S_FAIR_1"
    assert req1["queue_rank"] == 1
    assert req1["next_bus_eta_sec"] is not None
    # Forwarded to simulator client so real joins enter the simulator queue
    assert len(sim_client.submitted_requests) == 1
    assert sim_client.submitted_requests[0]["request_id"] == req1["request_id"]

    # Senior passenger joins the same stop and jumps ahead in priority rank
    j2 = client.post(
        "/api/v1/queue-requests",
        json={"stop_id": "S_FAIR_1", "priority_class": "senior"},
        headers=sen_hdr,
    )
    assert j2.status_code == 201
    req2 = j2.json()
    assert req2["queue_rank"] == 1
    assert req2["priority_score"] >= 3.0

    # Advance clock by 60 s -> wait_sec increases & general rank reflects senior ahead
    state.current_clock = state.now() + timedelta(seconds=60)
    status_resp = client.get(f"/api/v1/queue-requests/{req1['request_id']}", headers=pax_hdr)
    assert status_resp.status_code == 200
    st1 = status_resp.json()
    assert st1["queue_rank"] == 2
    assert st1["wait_sec"] >= 60.0

    # Leave queue -> status cancelled and forwarded to simulator
    del_resp = client.delete(f"/api/v1/queue-requests/{req1['request_id']}", headers=pax_hdr)
    assert del_resp.status_code == 200
    assert del_resp.json()["status"] == "cancelled"
    assert req1["request_id"] in sim_client.cancelled_requests


def test_driver_assignment_and_websocket_push_on_accept(test_ctx) -> None:
    client, _app, state, _sim_client = test_ctx
    drv_hdr = auth_header(client, "driver", "driver1", "driver123")
    drv_token = drv_hdr["Authorization"].split(" ", 1)[1]
    adm_hdr = auth_header(client, "admin", "admin", "admin123")

    asgn = client.get("/api/v1/driver/assignment", headers=drv_hdr)
    assert asgn.status_code == 200
    assert asgn.json()["bus_id"] == "BUS-DONOR-01"
    assert asgn.json()["route_id"] == "R_DONOR"

    # Connect driver WebSocket and trigger a manual dispatch for BUS-DONOR-01 -> R_FAIR
    with client.websocket_connect(f"/ws/driver?token={drv_token}") as ws:
        man = client.post(
            "/api/v1/admin/dispatches/manual",
            json={"bus_id": "BUS-DONOR-01", "route_id": "R_FAIR", "reason": "Fair surge support"},
            headers=adm_hdr,
        )
        assert man.status_code == 201

        msg = ws.receive_json()
        assert msg["event_type"] == "driver.assignment.updated"
        assert msg["payload"]["bus_id"] == "BUS-DONOR-01"
        assert msg["payload"]["route_id"] == "R_FAIR"

    # Assignment endpoint reflects the updated route
    asgn_after = client.get("/api/v1/driver/assignment", headers=drv_hdr)
    assert asgn_after.status_code == 200
    assert asgn_after.json()["route_id"] == "R_FAIR"


def test_ingest_queue_request_ws_includes_wait_sec_and_rank(test_ctx) -> None:
    client, _app, state, _sim = test_ctx
    pax_hdr = auth_header(client, "passenger", priority_class="general")
    pax_token = pax_hdr["Authorization"].split(" ", 1)[1]
    sim_hdr = auth_header(client, "simulator", "simulator", "sim123")

    join_resp = client.post(
        "/api/v1/queue-requests",
        json={"stop_id": "S_FAIR_1", "priority_class": "general"},
        headers=pax_hdr,
    )
    assert join_resp.status_code == 201
    req_data = join_resp.json()
    rid = req_data["request_id"]

    with client.websocket_connect(f"/ws/user?token={pax_token}") as ws:
        ws.send_json(
            {
                "event_type": "client.subscribe",
                "payload": {"channels": [f"request:{rid}"]},
            }
        )
        # Advance clock by 45s and ingest bypass update -> WS payload must preserve wait_sec >= 45 and rank
        state.current_clock = state.now() + timedelta(seconds=45)
        ing = client.post(
            "/api/v1/ingest/queue-requests",
            json={
                "items": [
                    {
                        "request_id": rid,
                        "stop_id": "S_FAIR_1",
                        "priority_class": "general",
                        "status": "bypassed",
                        "bypass_count": 1,
                    }
                ]
            },
            headers=sim_hdr,
        )
        assert ing.status_code == 202
        msg = ws.receive_json()
        assert msg["event_type"] == "queue.request.updated"
        assert msg["payload"]["request_id"] == rid
        assert msg["payload"]["wait_sec"] >= 45.0
        assert msg["payload"]["queue_rank"] == 1
