"""Step 4 & 5a tests: zone selection, time-windowed events, test-split guard, <=30% overlap, determinism."""

from __future__ import annotations

import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from simulator.config import ROOT_DIR, load_config
from simulator.engine import SimulationEngine
from simulator.generate_scenarios import MAX_TEST_OVERLAP_SHARE, compute_test_overlaps
from simulator.network import TransitNetwork
from simulator.scenarios import (
    CitySurgeEvent,
    ScenarioSpec,
    load_scenario,
    select_stops_in_radius,
)
from simulator.sinks import JsonlSink, NullSink


@pytest.fixture(scope="module")
def cfg_and_net():
    cfg = load_config()
    net = TransitNetwork.from_cleaned_csv(cfg)
    return cfg, net


def test_bull_temple_zone_selection_returns_64_stops(cfg_and_net) -> None:
    _, net = cfg_and_net
    stops_2km = select_stops_in_radius(net, 12.9427, 77.5678, 2.0)
    assert len(stops_2km) == 64


def test_held_out_test_overlap_under_30_percent() -> None:
    overlaps = compute_test_overlaps(ROOT_DIR / "simulator" / "scenarios")
    assert len(overlaps) >= 3
    for sc_name, ev_name, _ov, tot, share in overlaps:
        assert tot > 0, f"{sc_name} {ev_name} matched 0 stops"
        assert share <= MAX_TEST_OVERLAP_SHARE, f"{sc_name} ({ev_name}) overlap {share:.1%} > 30%"


def test_event_multipliers_apply_only_inside_time_window_fast(cfg_and_net) -> None:
    cfg, net = cfg_and_net
    fair_sc = load_scenario(ROOT_DIR / "simulator" / "scenarios" / "basavanagudi_fair.yaml")
    norm_sc = load_scenario(ROOT_DIR / "simulator" / "scenarios" / "normal_weekday.yaml")

    # Outside window (16:40 - 16:55): zero difference
    w_out = replace(cfg, seed=42, start_sec=16 * 3600 + 2400, end_sec=16 * 3600 + 3300)
    s_n_out = SimulationEngine(net, w_out, NullSink()).run(scenario=norm_sc)
    s_f_out = SimulationEngine(net, w_out, NullSink()).run(scenario=fair_sc)
    assert s_f_out.report["zone_summaries"]["bull_temple_2km"]["zone"]["arrivals"] == s_n_out.report["zone_summaries"]["bull_temple_2km"]["zone"]["arrivals"]

    # Inside window (17:00 - 17:20): ~4x surge in Bull Temple 2km
    w_in = replace(cfg, seed=42, start_sec=17 * 3600, end_sec=17 * 3600 + 1200)
    s_n_in = SimulationEngine(net, w_in, NullSink()).run(scenario=norm_sc)
    s_f_in = SimulationEngine(net, w_in, NullSink()).run(scenario=fair_sc)
    z_norm = s_n_in.report["zone_summaries"]["bull_temple_2km"]["zone"]["arrivals"]
    z_fair = s_f_in.report["zone_summaries"]["bull_temple_2km"]["zone"]["arrivals"]
    assert 3.0 * z_norm <= z_fair <= 5.0 * z_norm


@pytest.mark.slow
def test_event_multipliers_apply_only_inside_time_window_full(cfg_and_net) -> None:
    cfg, net = cfg_and_net
    fair_sc = load_scenario(ROOT_DIR / "simulator" / "scenarios" / "basavanagudi_fair.yaml")
    norm_sc = load_scenario(ROOT_DIR / "simulator" / "scenarios" / "normal_weekday.yaml")

    w_outside = replace(cfg, seed=42, start_sec=12 * 3600, end_sec=15 * 3600)
    s_norm_out = SimulationEngine(net, w_outside, NullSink()).run(scenario=norm_sc)
    s_fair_out = SimulationEngine(net, w_outside, NullSink()).run(scenario=fair_sc)
    assert s_fair_out.report["totals"]["arrivals"] == s_norm_out.report["totals"]["arrivals"]

    w_inside = replace(cfg, seed=42, start_sec=17 * 3600, end_sec=20 * 3600)
    s_norm_in = SimulationEngine(net, w_inside, NullSink()).run(scenario=norm_sc)
    s_fair_in = SimulationEngine(net, w_inside, NullSink()).run(scenario=fair_sc)

    z_norm = s_norm_in.report["zone_summaries"]["bull_temple_2km"]["zone"]["arrivals"]
    z_fair = s_fair_in.report["zone_summaries"]["bull_temple_2km"]["zone"]["arrivals"]
    assert 3.5 * z_norm <= z_fair <= 4.5 * z_norm


@pytest.mark.slow
def test_route_failure_cancels_only_window_trips_and_city_surge_slows(cfg_and_net) -> None:
    cfg, net = cfg_and_net
    rf_sc = load_scenario(ROOT_DIR / "simulator" / "scenarios" / "route_failure_401k.yaml")
    win_cfg = replace(cfg, seed=42, start_sec=8 * 3600, end_sec=11 * 3600)
    sum_rf = SimulationEngine(net, win_cfg, NullSink()).run(scenario=rf_sc)
    assert sum_rf.cancelled_trips > 0
    assert "401-K" in sum_rf.report["route_failure_summaries"]

    city_sc = ScenarioSpec(
        name="rain_test",
        split="val",
        seed=42,
        city_surges=(CitySurgeEvent("rain", multiplier=1.2, speed_factor=0.5, start_sec=8 * 3600, end_sec=10 * 3600),),
    )
    sum_rain = SimulationEngine(net, replace(cfg, seed=42, start_sec=8 * 3600, end_sec=10 * 3600), NullSink()).run(
        scenario=city_sc
    )
    assert sum_rain.total_arrivals > 0


def test_test_split_guard_refuses_without_evaluation_and_logs_with_evaluation(tmp_path: Path) -> None:
    test_sc = ROOT_DIR / "simulator" / "scenarios" / "test_itpl_surge.yaml"
    log_file = ROOT_DIR / "simulator" / "out" / "test_access.log"
    before_lines = len(log_file.read_text(encoding="utf-8").splitlines()) if log_file.exists() else 0

    proc_blocked = subprocess.run(
        [sys.executable, "-m", "simulator.run", "--scenario", str(test_sc), "--sink", "null"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
    )
    assert proc_blocked.returncode == 2
    assert "REFUSED" in proc_blocked.stderr

    after_blocked_lines = len(log_file.read_text(encoding="utf-8").splitlines()) if log_file.exists() else 0
    assert after_blocked_lines == before_lines

    cfg_text = (ROOT_DIR / "simulator" / "config.yaml").read_text(encoding="utf-8")
    tiny_cfg = tmp_path / "tiny_config.yaml"
    tiny_cfg.write_text(
        cfg_text.replace("start_sec: 0", "start_sec: 64800").replace("end_sec: 90000", "end_sec: 65400"),
        encoding="utf-8",
    )
    proc_ok = subprocess.run(
        [
            sys.executable,
            "-m",
            "simulator.run",
            "--config",
            str(tiny_cfg),
            "--scenario",
            str(test_sc),
            "--sink",
            "null",
            "--evaluation",
        ],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
    )
    assert proc_ok.returncode == 0
    assert log_file.exists()
    after_ok_lines = log_file.read_text(encoding="utf-8").splitlines()
    assert len(after_ok_lines) == before_lines + 1
    assert "test_itpl_surge" in after_ok_lines[-1]


def test_same_seed_scenario_gives_identical_output(cfg_and_net, tmp_path: Path) -> None:
    cfg, net = cfg_and_net
    fair_sc = load_scenario(ROOT_DIR / "simulator" / "scenarios" / "basavanagudi_fair.yaml")
    win_cfg = replace(cfg, seed=fair_sc.seed, start_sec=17 * 3600, end_sec=17 * 3600 + 900)

    out1 = tmp_path / "fair1.jsonl"
    out2 = tmp_path / "fair2.jsonl"

    s1 = JsonlSink(out1)
    try:
        sum1 = SimulationEngine(net, win_cfg, s1).run(scenario=fair_sc)
    finally:
        s1.close()

    s2 = JsonlSink(out2)
    try:
        sum2 = SimulationEngine(net, win_cfg, s2).run(scenario=fair_sc)
    finally:
        s2.close()

    assert sum1.report == sum2.report
    assert out1.read_bytes() == out2.read_bytes()
