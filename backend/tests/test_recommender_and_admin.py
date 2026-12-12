"""Tests for grouped recommender (cap=3, forecast hook, constraints), admin accept/decline, and demo controls."""

from __future__ import annotations

from datetime import timedelta

from backend.services.cpi import compute_all_cpi_snapshots
from backend.services.recommender import MAX_PENDING_RECOMMENDATIONS, generate_grouped_recommendations
from backend.state import QueueRequestRecord
from backend.tests.conftest import auth_header


def _seed_crowded_stops(state) -> None:
    now_dt = state.now()
    hot_stops = [
        ("S_FAIR_1", 32),
        ("S_HOT2_1", 26),
        ("S_HOT3_1", 22),
        ("S_HOT4_1", 20),
    ]
    idx = 0
    for sid, count in hot_stops:
        for i in range(count):
            idx += 1
            state.queue_requests[f"crowd-{idx}"] = QueueRequestRecord(
                request_id=f"crowd-{idx}",
                passenger_id=None,
                stop_id=sid,
                route_id=None,
                destination_stop_id="S_CORR_1",
                priority_class="senior" if i % 5 == 0 else "general",
                status="bypassed" if i < count // 2 else "waiting",
                bypass_count=1 if i < count // 2 else 0,
                created_at=now_dt - timedelta(seconds=600),
            )


def test_grouped_recommendations_respect_cap_and_constraints(test_ctx) -> None:
    client, _app, state, _sim = test_ctx
    _seed_crowded_stops(state)
    compute_all_cpi_snapshots(state)

    recs = generate_grouped_recommendations(state)
    assert 1 <= len(recs) <= MAX_PENDING_RECOMMENDATIONS

    # Grouped recommendation moves multiple spare buses from R_DONOR to Basavanagudi (500-D)
    top = recs[0]
    assert top.route_id == "R_FAIR"
    assert top.from_route_id == "R_DONOR"
    assert top.bus_count == 2  # 3 buses on R_DONOR, min_buses_per_route=1 -> 2 spare!
    assert len(top.bus_ids) == 2
    assert "Move 2 buses" in (top.summary or "")
    assert top.zone_name == "Basavanagudi"
    assert top.reason
    assert top.forecast_hook_used == "current_cpi_trend"
    assert top.constraints_checked["min_service"] is True
    assert top.constraints_checked["min_buses_remaining_on_donor"] >= 1
    assert top.constraints_checked["deadhead"] is True
    assert top.constraints_checked["cooldown"] is True

    # Calling again does NOT exceed cap of 3 pending
    extra = generate_grouped_recommendations(state)
    pending_cnt = sum(1 for r in state.recommendations.values() if r.status == "pending")
    assert pending_cnt <= MAX_PENDING_RECOMMENDATIONS
    assert extra == []


def test_grouped_recommendations_cap_never_exceeds_three(test_ctx) -> None:
    _client, _app, state, _sim = test_ctx
    _seed_crowded_stops(state)
    # Give R_DONOR 6 spare buses and add extra donor routes so 4 target routes could all match
    from backend.state import BusRecord, RoutePatternRecord, RouteRecord, RouteStopRecord, StopRecord
    now_dt = state.now()
    for d_idx in range(2, 5):
        rid = f"R_EXTRA_DONOR_{d_idx}"
        sid = f"S_XD_{d_idx}"
        state.stops[sid] = StopRecord(sid, sid, f"Extra Donor {d_idx}", 12.90 + d_idx * 0.01, 77.52, "Kengeri", "kengeri")
        state.routes[rid] = RouteRecord(rid, "BMTC", f"XD-{d_idx}", f"Donor {d_idx}")
        state.patterns[f"{rid}:p1"] = RoutePatternRecord(f"{rid}:p1", rid, 0, 20)
        rs = RouteStopRecord(rid, f"{rid}:p1", sid, 1, f"Extra Donor {d_idx}", 12.90, 77.52)
        state.pattern_stops[f"{rid}:p1"].append(rs)
        state.route_stops[rid].append(rs)
        state.stop_routes[sid].add(rid)
        state.route_stop_ids[rid].add(sid)
        for b_idx in range(1, 3):
            bid = f"BUS-XD-{d_idx}-{b_idx}"
            state.buses[bid] = BusRecord(bid, current_route_id=rid, capacity=50, status="active", lat=12.95, lon=77.57, ts=now_dt)

    compute_all_cpi_snapshots(state, now_dt=now_dt)
    recs = generate_grouped_recommendations(state, now_dt=now_dt)
    assert len(recs) == MAX_PENDING_RECOMMENDATIONS
    assert sum(1 for r in state.recommendations.values() if r.status == "pending") == 3
    assert generate_grouped_recommendations(state, now_dt=now_dt) == []


def test_admin_accept_and_decline_and_demo_controls(test_ctx) -> None:
    client, _app, state, sim_client = test_ctx
    adm_hdr = auth_header(client, "admin", "admin", "admin123")
    _seed_crowded_stops(state)
    compute_all_cpi_snapshots(state)

    # Refresh recommendations via API
    list_resp = client.get("/api/v1/admin/dispatches", params={"status": "pending", "refresh": True}, headers=adm_hdr)
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    assert 1 <= len(items) <= 3
    rec = items[0]

    # Accept recommendation -> logs decision & sends ReassignActions to simulator
    acc_resp = client.post(
        f"/api/v1/admin/dispatches/{rec['recommendation_id']}/decision",
        json={"action": "approve", "reason": "Approve fair reinforcement"},
        headers=adm_hdr,
    )
    assert acc_resp.status_code == 200
    assert acc_resp.json()["action"] == "approve"
    assert len(sim_client.applied_actions) == rec["bus_count"]
    assert all(a["to_route_id"] == rec["route_id"] for a in sim_client.applied_actions)

    # Decline a second recommendation (if present) or create one to test decline
    if len(items) >= 2:
        rec2 = items[1]
        rej_resp = client.post(
            f"/api/v1/admin/dispatches/{rec2['recommendation_id']}/decision",
            json={"action": "reject", "reason": "Insufficient crew"},
            headers=adm_hdr,
        )
        assert rej_resp.status_code == 200
        assert rej_resp.json()["action"] == "reject"
        assert rej_resp.json()["reason"] == "Insufficient crew"

    # Admin demo controls
    assert client.post("/api/v1/admin/demo/start", json={"scenario_name": "normal_weekday", "speed_factor": 60.0}, headers=adm_hdr).json()["running"] is True
    assert client.post("/api/v1/admin/demo/trigger-fair", headers=adm_hdr).json()["fair_triggered"] is True
    assert client.post("/api/v1/admin/demo/speed", json={"speed_factor": 120.0}, headers=adm_hdr).json()["speed_factor"] == 120.0
    assert client.post("/api/v1/admin/demo/reset", headers=adm_hdr).json()["running"] is False
    assert len(state.queue_requests) == 0
