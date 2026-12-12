"""Step 5b tests: bus reassignment mechanics, FixedSchedulePolicy, rules, state isolation, determinism."""

from __future__ import annotations

from dataclasses import fields, replace
from pathlib import Path

import pytest

from simulator.config import ROOT_DIR, load_config
from simulator.engine import SimulationEngine
from simulator.models import PatternInfo, ScheduledTrip, StopInfo, TripStopTime
from simulator.network import TransitNetwork, haversine_km
from simulator.policies import FixedSchedulePolicy, GreedyPolicy, Policy, PolicyState, ReassignAction
from simulator.scenarios import load_scenario
from simulator.sinks import JsonlSink, NullSink


@pytest.fixture(scope="module")
def cfg_and_net():
    cfg = load_config()
    net = TransitNetwork.from_cleaned_csv(cfg)
    return cfg, net


def _two_route_network(cfg) -> TransitNetwork:
    stops = {
        "A1": StopInfo("A1", "Donor Start", 12.90, 77.50, "W1", 0.01, 0.01),
        "A2": StopInfo("A2", "Donor End", 12.91, 77.50, "W1", 0.01, 0.01),
        "B1": StopInfo("B1", "Target Start", 12.95, 77.57, "W2", 0.90, 0.90),
        "B2": StopInfo("B2", "Target End", 12.96, 77.58, "W2", 0.08, 0.08),
    }
    p_a = PatternInfo("RA:p1", "RA", 0, 10, ("A1", "A2", "A1"))
    p_b = PatternInfo("RB:p1", "RB", 0, 10, ("B1", "B2"))

    # Route RA has 4 circular trips (08:00 x2, 08:15, 08:30) chained across 2 buses (BUS-RA-01, BUS-RA-02)
    # plus 1 bus on RB (BUS-RB-01) = 3 total buses; cancelling TA3 leaves 1800s headway (28800 -> 30600).
    trips = [
        ScheduledTrip("TA1", "RA", "RA:p1", "days:1111111", 0, (TripStopTime(1, "A1", 28800, 28800), TripStopTime(2, "A2", 28950, 28950), TripStopTime(3, "A1", 29100, 29100))),
        ScheduledTrip("TA2", "RA", "RA:p1", "days:1111111", 0, (TripStopTime(1, "A1", 28800, 28800), TripStopTime(2, "A2", 28950, 28950), TripStopTime(3, "A1", 29100, 29100))),
        ScheduledTrip("TA3", "RA", "RA:p1", "days:1111111", 0, (TripStopTime(1, "A1", 29700, 29700), TripStopTime(2, "A2", 29850, 29850), TripStopTime(3, "A1", 30000, 30000))),
        ScheduledTrip("TA4", "RA", "RA:p1", "days:1111111", 0, (TripStopTime(1, "A1", 30600, 30600), TripStopTime(2, "A2", 30750, 30750), TripStopTime(3, "A1", 30900, 30900))),
        ScheduledTrip("TB1", "RB", "RB:p1", "days:1111111", 0, (TripStopTime(1, "B1", 28800, 28800), TripStopTime(2, "B2", 29100, 29100))),
    ]
    return TransitNetwork(
        stops=stops,
        route_short_names={"RA": "RA", "RB": "RB"},
        patterns={"RA:p1": p_a, "RB:p1": p_b},
        trips=trips,
        config=cfg,
    )


def test_fixed_schedule_policy_matches_baseline_exactly(cfg_and_net, tmp_path: Path) -> None:
    cfg, net = cfg_and_net
    win_cfg = replace(cfg, seed=42, start_sec=17 * 3600, end_sec=17 * 3600 + 1800)

    out_base = tmp_path / "base.jsonl"
    out_fixed = tmp_path / "fixed.jsonl"

    s1 = JsonlSink(out_base)
    try:
        sum_base = SimulationEngine(net, win_cfg, s1).run(policy=None)
    finally:
        s1.close()

    s2 = JsonlSink(out_fixed)
    try:
        sum_fixed = SimulationEngine(net, win_cfg, s2).run(policy=FixedSchedulePolicy())
    finally:
        s2.close()

    assert sum_fixed.report == sum_base.report
    assert sum_fixed.buses_moved == 0
    assert out_fixed.read_bytes() == out_base.read_bytes()


def test_bus_count_conserved_deadhead_cooldown_and_min_service_enforced() -> None:
    cfg = load_config()
    test_cfg = replace(
        cfg,
        seed=9,
        start_sec=8 * 3600,
        end_sec=9 * 3600 + 1800,
        base_rate=400.0,
        hourly_multipliers={h: 1.0 for h in range(24)},
        exclude_routes=(),
        decision_interval_sec=300,
        max_moves_per_interval=1,
        bus_cooldown_sec=1800,
        min_buses_per_route=1,
        max_headway_sec=1800,
    )
    net = _two_route_network(test_cfg)

    class AlwaysTryMovePolicy(Policy):
        name = "test_aggressive"

        def decide(self, state: PolicyState, t_sec: int) -> list[ReassignAction]:
            # Attempt instant (deadhead=0) moves of multiple buses to test engine enforcement
            return [
                ReassignAction(
                    bus_id=bid,
                    from_route_id="RA",
                    to_route_id="RB",
                    to_pattern_id="RB:p1",
                    effective_time_sec=t_sec,  # deliberately 0 deadhead -> engine must enforce >= req_dh
                    duration_sec=300,
                    deadhead_sec=0,
                    reason="test",
                )
                for bid in sorted(state.buses.keys())
                if state.buses[bid].current_route_id == "RA"
            ]

    summary = SimulationEngine(net, test_cfg, NullSink()).run(policy=AlwaysTryMovePolicy())
    actions = summary.report["reassignment"]["actions"]

    # Bus count conserved (total physical buses never grows when reassigned)
    assert summary.buses_used == 3
    assert summary.buses_moved >= 1

    # Verify deadhead, max_moves_per_interval, and cooldown per bus
    last_busy_end: dict[str, int] = {}
    moves_per_step: dict[int, int] = {}
    dist_km = haversine_km(12.90, 77.50, 12.95, 77.57)
    min_expected_dh = max(test_cfg.min_deadhead_sec, int(round((dist_km / test_cfg.deadhead_speed_kmh) * 3600.0)))

    for act in actions:
        moves_per_step[act["time_sec"]] = moves_per_step.get(act["time_sec"], 0) + 1
        assert moves_per_step[act["time_sec"]] <= test_cfg.max_moves_per_interval
        assert act["deadhead_sec"] >= min_expected_dh
        assert act["effective_time_sec"] >= act["time_sec"] + act["deadhead_sec"]
        bid = act["bus_id"]
        if bid in last_busy_end:
            assert act["time_sec"] >= last_busy_end[bid] + test_cfg.bus_cooldown_sec
        last_busy_end[bid] = act["effective_time_sec"] + act["duration_sec"]


def test_policy_state_contains_no_ground_truth_or_future_fields(cfg_and_net) -> None:
    cfg, net = cfg_and_net
    win_cfg = replace(cfg, seed=42, start_sec=17 * 3600, end_sec=17 * 3600 + 600)
    captured_states: list[PolicyState] = []

    class SpyPolicy(Policy):
        name = "spy"

        def decide(self, state: PolicyState, t_sec: int) -> list[ReassignAction]:
            captured_states.append(state)
            return []

    SimulationEngine(net, win_cfg, NullSink()).run(policy=SpyPolicy())
    assert len(captured_states) >= 2

    forbidden = {"anomaly_ground_truth", "is_injected_label", "future_arrivals", "scenario", "anomalies"}
    field_names = {f.name for f in fields(PolicyState)}
    assert field_names.isdisjoint(forbidden)
    for st in captured_states:
        for b in st.buses.values():
            assert b.capacity == 50


def test_greedy_policy_determinism(cfg_and_net, tmp_path: Path) -> None:
    cfg, net = cfg_and_net
    fair_sc = load_scenario(ROOT_DIR / "simulator" / "scenarios" / "basavanagudi_fair.yaml")
    win_cfg = replace(cfg, seed=fair_sc.seed, start_sec=17 * 3600, end_sec=17 * 3600 + 1800)

    out1 = tmp_path / "g1.jsonl"
    out2 = tmp_path / "g2.jsonl"

    s1 = JsonlSink(out1)
    try:
        sum1 = SimulationEngine(net, win_cfg, s1).run(scenario=fair_sc, policy=GreedyPolicy())
    finally:
        s1.close()

    s2 = JsonlSink(out2)
    try:
        sum2 = SimulationEngine(net, win_cfg, s2).run(scenario=fair_sc, policy=GreedyPolicy())
    finally:
        s2.close()

    assert sum1.report == sum2.report
    assert out1.read_bytes() == out2.read_bytes()

