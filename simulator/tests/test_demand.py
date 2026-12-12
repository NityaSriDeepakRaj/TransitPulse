"""Step 1 tests: Poisson arrival rates, downstream OD invariant, and seed reproducibility."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from simulator.demand import DemandGenerator
from simulator.engine import SimulationEngine
from simulator.sinks import JsonlSink


def test_poisson_arrival_counts_match_rates_within_tolerance(cfg_and_net) -> None:
    cfg, net = cfg_and_net
    test_cfg = replace(cfg, seed=123, start_sec=8 * 3600, end_sec=9 * 3600)
    rng = np.random.default_rng(test_cfg.seed)
    gen = DemandGenerator(net, test_cfg, rng)

    # Expected network arrivals in 300 s of hour 8 = base_rate * hourly_multiplier(8) * (300/3600)
    win_sec = 300
    expected_total = test_cfg.base_rate * test_cfg.hourly_multiplier(8) * (win_sec / 3600.0)

    # Run 5 independent windows to test both total mean and per-stop Poisson rates
    observed_totals = []
    stop_counts: dict[str, int] = {}
    for trial in range(5):
        trial_rng = np.random.default_rng(1000 + trial)
        trial_gen = DemandGenerator(net, test_cfg, trial_rng)
        pairs = trial_gen.sample_tick(8 * 3600, win_sec)
        observed_totals.append(len(pairs))
        for _, req in pairs:
            stop_counts[req.stop_id] = stop_counts.get(req.stop_id, 0) + 1

    mean_total = sum(observed_totals) / len(observed_totals)
    # Standard error of 5-trial Poisson mean = sqrt(expected_total / 5); 5-sigma tolerance
    se_total = np.sqrt(expected_total / 5.0)
    assert abs(mean_total - expected_total) <= 5.0 * se_total

    # Check top-5 busiest origin stops against 5-window expected Poisson rate (5-sigma tolerance)
    top5_indices = np.argsort(gen.origin_weights)[-5:]
    for idx in top5_indices:
        sid = gen.origin_stop_ids[int(idx)]
        exp_5w = 5.0 * (win_sec / 3600.0) * gen.expected_stop_rate_per_hour(sid, hour=8)
        obs_5w = stop_counts.get(sid, 0)
        assert abs(obs_5w - exp_5w) <= 5.0 * np.sqrt(max(exp_5w, 1.0))


def test_destinations_are_always_downstream_and_excluded_routes_absent(cfg_and_net) -> None:
    cfg, net = cfg_and_net
    rng = np.random.default_rng(999)
    gen = DemandGenerator(net, cfg, rng)

    # Excluded routes (e.g. V-DIVYA DARSHANA-4) must not appear in patterns or scheduled trips
    excluded = {r.lower() for r in cfg.exclude_routes}
    for pat in net.patterns.values():
        assert net.route_short_names.get(pat.route_id, "").lower() not in excluded
    for trip in net.trips:
        assert net.route_short_names.get(trip.route_id, "").lower() not in excluded

    # Map (origin_stop_id, dest_stop_id) validity across all kept patterns
    valid_od_pairs: set[tuple[str, str]] = set()
    for pat in net.patterns.values():
        n = len(pat.stop_ids)
        for i in range(n):
            for j in range(i + cfg.min_downstream_hops, n):
                if pat.stop_ids[i] != pat.stop_ids[j]:
                    valid_od_pairs.add((pat.stop_ids[i], pat.stop_ids[j]))

    pairs = gen.sample_tick(18 * 3600, 1800)
    assert len(pairs) > 0
    for _, req in pairs:
        assert req.route_id is None  # not tied to a single route
        assert req.destination_stop_id != req.stop_id
        assert (req.stop_id, req.destination_stop_id) in valid_od_pairs


def test_same_seed_gives_identical_output(cfg_and_net, tmp_path: Path) -> None:
    cfg, net = cfg_and_net
    # 5-minute morning window for fast end-to-end determinism verification
    short_cfg = replace(cfg, seed=777, start_sec=8 * 3600, end_sec=8 * 3600 + 300)

    out1 = tmp_path / "run1.jsonl"
    out2 = tmp_path / "run2.jsonl"

    s1 = JsonlSink(out1)
    try:
        sum1 = SimulationEngine(net, short_cfg, s1).run()
    finally:
        s1.close()

    s2 = JsonlSink(out2)
    try:
        sum2 = SimulationEngine(net, short_cfg, s2).run()
    finally:
        s2.close()

    assert sum1 == sum2
    assert out1.read_bytes() == out2.read_bytes()
    assert out1.stat().st_size > 0
    gt1 = out1.with_name(f"{out1.stem}_ground_truth{out1.suffix}")
    gt2 = out2.with_name(f"{out2.stem}_ground_truth{out2.suffix}")
    assert gt1.read_bytes() == gt2.read_bytes()
