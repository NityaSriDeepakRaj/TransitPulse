"""Fast tests for Phase 3 simulator ApiSink and real-time control service."""

from __future__ import annotations

import json
import time

import httpx
from fastapi.testclient import TestClient

from simulator.models import BusPositionEvent, BusState, QueueRequest, SensorCountEvent, TicketEvent
from simulator.server import create_sim_app
from simulator.sinks import ApiSink


def test_apisink_streams_batches_without_reading_ground_truth() -> None:
    calls: list[tuple[str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        calls.append((request.url.path, body))
        if request.url.path.endswith("/auth/login"):
            return httpx.Response(200, json={"access_token": "sim-jwt-token"})
        return httpx.Response(202, json={"accepted": len(body.get("items", []))})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    sink = ApiSink(api_base_url="http://backend.local/api/v1", password="sim123", batch_size=100, client=client)

    sink.register_buses([BusState("BUS-1", "R1", "T1", "R1:p1", 50)])
    sink.emit_queue_request(
        QueueRequest(
            request_id="req-1",
            passenger_id="pax-1",
            stop_id="S1",
            route_id=None,
            destination_stop_id="S2",
            priority_class="senior",
            status="waiting",
            bypass_count=0,
            created_at_sec=100.0,
            created_at_iso="2026-12-12T12:00:00.000Z",
            seq_order=1,
        )
    )
    sink.emit_bus_position(
        BusPositionEvent("2026-12-12T12:00:10.000Z", "BUS-1", "R1", "T1", 12.95, 77.57, 25.0, 90.0, "S2", 2, 12, 50)
    )
    sink.emit_ticket(
        TicketEvent("tkt-1", "S1", "S2", "BUS-1", "R1", "T1", "pax-1", "2026-12-12T12:00:10.000Z", "ticket")
    )
    sink.emit_sensor_count(
        SensorCountEvent("sen-1", "BUS-1", "S1", "R1", "T1", 1, 0, "2026-12-12T12:00:10.000Z")
    )
    sink.close()

    paths = [p for p, _ in calls]
    assert "/api/v1/auth/login" in paths
    assert "/api/v1/ingest/buses" in paths
    assert "/api/v1/ingest/positions" in paths
    assert "/api/v1/ingest/queue-requests" in paths
    assert "/api/v1/ingest/tickets" in paths
    assert "/api/v1/ingest/sensor-counts" in paths
    assert not any("anomaly" in p for p in paths)


def test_simulator_control_service_start_pause_speed_fair_actions_stop() -> None:
    app = create_sim_app()
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.post("/control/load-scenario", json={"scenario_name": "basavanagudi_fair"}).status_code == 200

        # Refuse held-out test scenarios in interactive simulator service
        assert client.post("/control/load-scenario", json={"scenario_name": "test_itpl_surge"}).status_code == 403

        r_start = client.post(
            "/control/start",
            json={"scenario_name": "normal_weekday", "speed_factor": 600.0, "start_sec": 60300, "sink": "null"},
        )
        assert r_start.status_code == 200
        assert r_start.json()["running"] is True

        assert client.post("/control/pause").json()["paused"] is True
        assert client.post("/control/resume").json()["paused"] is False
        assert client.post("/control/speed", json={"speed_factor": 1200.0}).json()["speed_factor"] == 1200.0
        assert client.post("/control/trigger-fair").json()["fair_triggered"] is True
        assert client.post(
            "/control/queue-requests",
            json={"request_id": "real-req-1", "stop_id": "01x746ou", "priority_class": "senior"},
        ).status_code == 200
        assert client.post(
            "/control/apply-actions",
            json={"actions": [{"bus_id": "BUS-12-01", "from_route_id": "BMTC:7b52009b64fd", "to_route_id": "BMTC:547f8d325735"}]},
        ).status_code == 200

        time.sleep(0.15)
        st = client.post("/control/stop").json()
        assert st["running"] is False
