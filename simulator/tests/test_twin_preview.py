"""Tests for digital twin 30-min preview: state isolation, determinism, conservation, and timeout."""

from __future__ import annotations

import threading
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from simulator.config import load_config
from simulator.engine import SimulationEngine
from simulator.network import TransitNetwork
from simulator.policies import FixedSchedulePolicy
from simulator.server import RealtimeControl, create_sim_app
from simulator.sinks import NullSink
from simulator.tests.test_reassignment import _two_route_network
from simulator.twin import PreviewTimeoutError, TwinPreviewRunner, run_twin_branches


def test_twin_preview_deterministic_conserves_buses_and_includes_live_passenger() -> None:
    cfg = load_config()
    test_cfg = replace(
        cfg,
        seed=17,
        start_sec=8 * 3600,
        end_sec=9 * 3600 + 600,
        base_rate=400.0,
        hourly_multipliers={h: 1.0 for h in range(24)},
        exclude_routes=(),
        decision_interval_sec=300,
        bus_cooldown_sec=60,
        min_buses_per_route=1,
        max_headway_sec=1800,
    )
    net = _two_route_network(test_cfg)
    control = RealtimeControl()
    control.reset(scenario_name="normal_weekday", speed_factor=50.0)
    # Inject a real passenger who joined live before the fork
    control.queue_external_join(
        {
            "request_id": "live-pax-001",
            "passenger_id": "pax-live-1",
            "stop_id": "B1",
            "destination_stop_id": "B2",
            "priority_class": "senior",
        }
    )

    live_cfg = replace(test_cfg, simulation_speed=50.0)
    captured: dict = {}

    def _run_live() -> None:
        try:
            SimulationEngine(net, live_cfg, NullSink()).run(policy=FixedSchedulePolicy(), control=control)
        finally:
            control.running = False

    th = threading.Thread(target=_run_live, daemon=True)
    th.start()
    try:
        # Wait until at least one tick has processed the live join
        deadline = time.time() + 5.0
        while time.time() < deadline:
            if control.current_sim_time_sec is not None and not control._pending_queue_joins:
                break
            time.sleep(0.05)
        snap = control.request_snapshot(timeout_sec=3.0)
        assert snap is not None
        captured["snap"] = snap
    finally:
        control.stop_requested = True
        th.join(timeout=3.0)

    snap = captured["snap"]
    # Real passenger who joined live is present in the fork (or already boarded)
    b1_ids = {r.request_id for r in snap["stop_queues"].get("B1", ())}
    onboard_ids = {r.request_id for b in snap["active_trips"].values() for r in b.onboard}
    assert "live-pax-001" in (b1_ids | onboard_ids)

    actions = [
        {
            "bus_id": "BUS-RA-02",
            "from_route_id": "RA",
            "to_route_id": "RB",
            "to_pattern_id": "RB:p1",
            "reason": "test_twin",
        }
    ]

    # Run twice from the same fork snapshot -> must be strictly deterministic
    res1 = run_twin_branches(
        fork_state=snap,
        action_specs=actions,
        to_route_id="RB",
        focus_stop_ids=["B1"],
        horizon_sec=1800,
        sample_interval_sec=120,
        network=net,
        base_cfg=test_cfg,
    )
    res2 = run_twin_branches(
        fork_state=snap,
        action_specs=actions,
        to_route_id="RB",
        focus_stop_ids=["B1"],
        horizon_sec=1800,
        sample_interval_sec=120,
        network=net,
        base_cfg=test_cfg,
    )

    assert res1 == res2
    assert res1["estimate_mode"] == "simulation"
    assert res1["estimate_label"] == "Simulated estimate over the next 30 min"
    assert len(res1["series"]) == 16  # 0, 2, 4, ..., 30 min
    assert res1["series"][0]["no_action_cpi"] == res1["series"][0]["with_move_cpi"]
    assert res1["conservation"]["bus_count_conserved"] is True
    assert res1["conservation"]["no_action_buses"] == res1["conservation"]["with_move_buses"] == 3
    assert res1["conservation"]["max_bus_load_with_move"] <= test_cfg.bus_capacity


@pytest.mark.anyio
async def test_twin_preview_timeout_raises_error() -> None:
    cfg = load_config()
    net = TransitNetwork.from_cleaned_csv(cfg)
    # Build minimal valid snapshot at 17:00
    snap = {
        "t0": 17 * 3600,
        "start_sec": 17 * 3600,
        "seed": 42,
        "base_rate": cfg.base_rate,
        "boarding_order": "fifo",
        "scenario_name": None,
        "rng_state": __import__("numpy").random.default_rng(42).bit_generator.state,
        "anom_rng_state": __import__("numpy").random.default_rng(43).bit_generator.state,
        "sensor_rng_state": __import__("numpy").random.default_rng(44).bit_generator.state,
        "seq_counter": 0,
        "cancelled_by_reassign": set(),
        "bus_active_trip": {},
        "bus_current_route": {},
        "bus_deadhead_until": {},
        "bus_cooldown_until": {},
        "bus_pos_ll": {},
        "zone_stop_sets": [],
        "extra_assignments": [],
        "active_trips": {},
        "stop_queues": {},
    }
    runner = TwinPreviewRunner(timeout_sec=0.05)
    try:
        with pytest.raises(PreviewTimeoutError):
            await runner.run_preview(
                fork_state=snap,
                action_specs=[],
                to_route_id=next(iter(net.patterns.values())).route_id,
                focus_stop_ids=list(net.stops.keys())[:3],
                timeout_sec=0.05,
            )
    finally:
        runner.shutdown()


def test_control_preview_returns_409_when_not_running() -> None:
    app = create_sim_app()
    client = TestClient(app)
    resp = client.post(
        "/control/preview",
        json={
            "recommendation_id": "rec-1",
            "to_route_id": "R1",
            "actions": [],
            "focus_stop_ids": [],
            "timeout_sec": 5.0,
        },
    )
    assert resp.status_code == 409
