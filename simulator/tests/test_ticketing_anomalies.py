"""Step 2b & Step 3 tests: tickets/taps accounting, sensor noise stats, labeled anomalies, isolation, determinism."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from simulator.config import load_config
from simulator.demand import DemandGenerator
from simulator.engine import SimulationEngine
from simulator.network import TransitNetwork
from simulator.sinks import JsonlSink
from simulator.tests.test_engine import RecordingSink


@pytest.fixture(scope="module")
def cfg_and_net():
    cfg = load_config()
    net = TransitNetwork.from_cleaned_csv(cfg)
    return cfg, net


def test_interchange_multiplier_scales_selected_stops(cfg_and_net) -> None:
    cfg, net = cfg_and_net
    boosted_cfg = replace(
        cfg,
        interchange_default_multiplier=1.0,
        interchange_per_stop_name={"Central Silk Board": 2.0},
    )
    gen_base = DemandGenerator(net, cfg, np.random.default_rng(1))
    gen_boost = DemandGenerator(net, boosted_cfg, np.random.default_rng(1))

    silk_id = next(sid for sid in gen_base.origin_stop_ids if "central silk board" in net.stops[sid].stop_name.lower())
    other_id = next(sid for sid in gen_base.origin_stop_ids if "central silk board" not in net.stops[sid].stop_name.lower())

    assert gen_boost.expected_stop_rate_per_hour(silk_id, 8) == pytest.approx(
        2.0 * gen_base.expected_stop_rate_per_hour(silk_id, 8)
    )
    assert gen_boost.expected_stop_rate_per_hour(other_id, 8) == pytest.approx(
        gen_base.expected_stop_rate_per_hour(other_id, 8)
    )


@pytest.mark.slow
def test_tickets_plus_taps_equal_boarded_minus_missing_and_sensor_stats(cfg_and_net) -> None:
    cfg, net = cfg_and_net
    # Peak 2-hour window (08:00 - 10:00) yields ~45k boardings and ~15k+ sensor events for tight stats
    win_cfg = replace(cfg, seed=2026, start_sec=8 * 3600, end_sec=10 * 3600)
    sink = RecordingSink()
    summary = SimulationEngine(net, win_cfg, sink).run()

    # 1. Exact ticket + pass_tap conservation against boardings and missing_tickets
    assert len(sink.tickets) == summary.tickets_issued + summary.pass_taps_issued
    assert len(sink.tickets) == summary.total_boarded - summary.missing_tickets_count
    assert summary.missing_tickets_count > 0

    # Check pass_tap destination is NULL and ticket destination is non-null
    taps = [t for t in sink.tickets if t.source == "pass_tap"]
    tkts = [t for t in sink.tickets if t.source == "ticket"]
    assert len(taps) == summary.pass_taps_issued
    assert len(tkts) == summary.tickets_issued
    assert all(t.destination_stop is None for t in taps)
    assert all(t.destination_stop is not None for t in tkts)
    obs_pass_share = len(taps) / len(sink.tickets)
    assert abs(obs_pass_share - win_cfg.pass_holder_share) < 0.02

    # 2. Sensor error stats match config rates within statistical tolerance
    assert len(sink.sensors) == summary.sensor_events_emitted
    non_fault = summary.sensor_events_emitted - summary.sensor_fault_events
    assert non_fault > 1000
    obs_dropout_rate = summary.sensor_dropout_events / non_fault
    assert abs(obs_dropout_rate - win_cfg.sensor_dropout_prob) < 0.01

    # Miscount applies independently to boarded and alighted (on non-dropout stops):
    # P(either changed) ≈ 1 - (1 - p)^2 (slightly lower when value == 0 and delta == -1 clamps to 0)
    non_drop = non_fault - summary.sensor_dropout_events
    obs_miscount_rate = summary.sensor_miscount_events / non_drop
    p_either = 1.0 - (1.0 - win_cfg.sensor_miscount_prob) ** 2
    assert 0.4 * p_either <= obs_miscount_rate <= 1.5 * p_either


@pytest.mark.slow
def test_injected_anomalies_labeled_and_isolated(cfg_and_net, tmp_path: Path) -> None:
    cfg, net = cfg_and_net
    # Use a window with many trips finishing cleanly (07:00 - 11:00)
    win_cfg = replace(cfg, seed=31415, start_sec=7 * 3600, end_sec=11 * 3600)
    out_jsonl = tmp_path / "sim.jsonl"
    sink = JsonlSink(out_jsonl)
    try:
        summary = SimulationEngine(net, win_cfg, sink).run()
    finally:
        sink.close()

    # All 4 injected anomaly types must appear and be labeled is_injected_label = True
    expected_types = {"missing_tickets", "slow_ticketing", "over_travel", "sensor_fault"}
    assert expected_types.issubset(set(summary.anomalies_by_type.keys()))
    for t in expected_types:
        assert summary.anomalies_by_type[t] > 0

    # Ground-truth file contains ONLY anomaly.ground_truth.injected events (isolated from telemetry)
    gt_jsonl = out_jsonl.with_name(f"{out_jsonl.stem}_ground_truth{out_jsonl.suffix}")
    gt_lines = [json.loads(ln) for ln in gt_jsonl.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(gt_lines) == sum(summary.anomalies_by_type.values())
    for ev in gt_lines:
        assert ev["event_type"] == "anomaly.ground_truth.injected"
        assert ev["payload"]["type"] in expected_types

    # Telemetry file MUST NOT contain any anomaly events or ground-truth markers
    telemetry_text = out_jsonl.read_text(encoding="utf-8")
    assert "anomaly.ground_truth.injected" not in telemetry_text
    assert "anomaly.detected" not in telemetry_text

    # Report breakdown sanity
    sw = summary.report["still_waiting_end_breakdown"]
    assert sw["arrived_after_last_bus"] + sw["other"] == summary.still_waiting_end
    assert len(summary.report["per_hour"]) == 24
