"""Tests for POST /api/v1/admin/recommendations/{id}/preview: caching, timeout error, LightGBM fallback, and isolation."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from backend.services.cpi import compute_all_cpi_snapshots
from backend.services.recommender import generate_grouped_recommendations
from backend.services.sim_client import SimulatorPreviewTimeoutError
from backend.state import QueueRequestRecord
from backend.tests.conftest import auth_header


def _seed_fair_queues(state) -> None:
    now_dt = state.now()
    idx = 0
    for sid, cnt in [("S_FAIR_1", 28), ("S_HOT2_1", 20)]:
        for i in range(cnt):
            idx += 1
            state.queue_requests[f"pv-{idx}"] = QueueRequestRecord(
                request_id=f"pv-{idx}",
                passenger_id=None,
                stop_id=sid,
                route_id=None,
                destination_stop_id="S_CORR_1",
                priority_class="senior" if i % 4 == 0 else "general",
                status="bypassed" if i < cnt // 2 else "waiting",
                bypass_count=1 if i < cnt // 2 else 0,
                created_at=now_dt - timedelta(seconds=480),
            )


def test_preview_caches_simulation_result_and_does_not_mutate_live_state(test_ctx) -> None:
    client, _app, state, sim_client = test_ctx
    adm_hdr = auth_header(client, "admin", "admin", "admin123")
    _seed_fair_queues(state)
    compute_all_cpi_snapshots(state)
    recs = generate_grouped_recommendations(state)
    assert recs
    rec = recs[0]

    calls: list[str] = []

    async def fake_preview(recommendation_id: str, to_route_id: str, actions: list, focus_stop_ids: list, timeout_sec: float = 20.0):
        calls.append(recommendation_id)
        return {
            "estimate_mode": "simulation",
            "estimate_label": "Simulated estimate over the next 30 min",
            "horizon_min": 30,
            "sample_interval_min": 2,
            "focus_stop_count": len(focus_stop_ids),
            "series": [
                {
                    "offset_min": m,
                    "no_action_cpi": 60.0 + m * 0.4,
                    "with_move_cpi": 60.0 - m * 0.5,
                    "no_action_wait_sec": 420.0 + m * 5.0,
                    "with_move_wait_sec": 420.0 - m * 4.0,
                    "no_action_waiting": 48 + m,
                    "with_move_waiting": max(10, 48 - m),
                    "no_action_unserved": 14 + m // 3,
                    "with_move_unserved": max(0, 14 - m // 2),
                }
                for m in range(0, 31, 2)
            ],
            "summary": {
                "avg_wait_delta_pct": -47.4,
                "waiting_now_delta": -60,
                "unserved_delta": -24,
                "cpi_delta": -27.0,
                "no_action_end_wait_sec": 570.0,
                "with_move_end_wait_sec": 300.0,
                "no_action_end_waiting": 78,
                "with_move_end_waiting": 18,
                "no_action_end_unserved": 24,
                "with_move_end_unserved": 0,
            },
            "conservation": {
                "bus_count_conserved": True,
                "no_action_buses": 5,
                "with_move_buses": 5,
                "max_bus_load_with_move": 46,
                "buses_moved": len(actions),
            },
        }

    sim_client.preview_recommendation = fake_preview  # type: ignore[method-assign]

    before_req_count = len(state.queue_requests)
    before_bus_routes = {b.bus_id: b.current_route_id for b in state.buses.values()}

    # First call invokes simulator preview
    r1 = client.post(f"/api/v1/admin/recommendations/{rec.recommendation_id}/preview", headers=adm_hdr)
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["cached"] is False
    assert d1["estimate_mode"] == "simulation"
    assert d1["estimate_label"] == "Simulated estimate over the next 30 min"
    assert d1["conservation"]["bus_count_conserved"] is True
    assert len(d1["series"]) == 16
    assert len(calls) == 1

    # Second call returns cached result without calling simulator again
    r2 = client.post(f"/api/v1/admin/recommendations/{rec.recommendation_id}/preview", headers=adm_hdr)
    assert r2.status_code == 200
    assert r2.json()["cached"] is True
    assert len(calls) == 1

    # Live backend state untouched
    assert rec.status == "pending"
    assert len(state.queue_requests) == before_req_count
    assert {b.bus_id: b.current_route_id for b in state.buses.values()} == before_bus_routes


def test_preview_timeout_returns_504_and_fallback_returns_lightgbm_estimate(test_ctx) -> None:
    client, _app, state, sim_client = test_ctx
    adm_hdr = auth_header(client, "admin", "admin", "admin123")
    _seed_fair_queues(state)
    compute_all_cpi_snapshots(state)
    recs = generate_grouped_recommendations(state)
    rec = recs[0]

    async def timeout_preview(*_args, **_kwargs):
        raise SimulatorPreviewTimeoutError("Digital twin preview timed out after 20.0s")

    sim_client.preview_recommendation = timeout_preview  # type: ignore[method-assign]

    # Strict mode returns clear 504 timeout error
    r_err = client.post(
        f"/api/v1/admin/recommendations/{rec.recommendation_id}/preview?allow_fallback=false",
        headers=adm_hdr,
    )
    assert r_err.status_code == 504
    assert "timed out" in r_err.json()["detail"].lower()

    # Default allow_fallback=true falls back to LightGBM forecast hook with capacity bump
    r_fb = client.post(
        f"/api/v1/admin/recommendations/{rec.recommendation_id}/preview",
        headers=adm_hdr,
    )
    assert r_fb.status_code == 200
    fb = r_fb.json()
    assert fb["estimate_mode"] == "forecast_fallback"
    assert fb["estimate_label"] == "forecast-based estimate"
    assert fb["conservation"]["bus_count_conserved"] is True
    assert fb["summary"]["avg_wait_delta_pct"] <= 0.0
    assert len(fb["series"]) == 16
    assert fb["warning"]


def test_preview_sources_never_reference_anomaly_ground_truth() -> None:
    root = Path(__file__).resolve().parents[2]
    for rel in ("backend/services/preview.py", "simulator/twin.py"):
        src = (root / rel).read_text(encoding="utf-8")
        assert "anomaly_ground_truth" not in src
