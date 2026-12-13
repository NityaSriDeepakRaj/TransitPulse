"""Fast unit tests for LightGBM-backed TransitPulsePolicy and TransitPulseLimitedPolicy."""

from __future__ import annotations

from pathlib import Path
import re

import pytest

from simulator.policies import (
    BusObs,
    DonorBusCandidate,
    PatternCandidateObs,
    PolicyState,
    StopQueueObs,
    TransitPulseLimitedPolicy,
    TransitPulsePolicy,
)


def _sample_policy_state(t_sec: int = 32400) -> PolicyState:
    stop_queues = {
        "S1": StopQueueObs(
            stop_id="S1",
            lat=12.9427,
            lon=77.5678,
            waiting_count=180,
            bypassed_count=65,
            oldest_wait_sec=1800.0,
            mean_wait_sec=900.0,
            wait_p95_sec=1700.0,
            arrivals_5m=35,
            arrivals_10m=65,
            arrivals_15m=90,
            w_ward_routes=0.02,
        ),
        "S2": StopQueueObs(
            stop_id="S2",
            lat=12.9435,
            lon=77.5685,
            waiting_count=110,
            bypassed_count=30,
            oldest_wait_sec=1400.0,
            mean_wait_sec=700.0,
            wait_p95_sec=1300.0,
            arrivals_5m=20,
            arrivals_10m=40,
            arrivals_15m=55,
            w_ward_routes=0.01,
        ),
    }
    patterns = {
        "R_HOT:p1": PatternCandidateObs("R_HOT:p1", "R_HOT", "S1", 12.9427, 77.5678, ("S1", "S2"), 1200),
        "R_DONOR:p1": PatternCandidateObs("R_DONOR:p1", "R_DONOR", "S_D1", 12.9500, 77.5750, ("S_D1", "S_D2"), 1200),
    }
    buses = {
        f"B_D{i}": BusObs(f"B_D{i}", "R_DONOR", "R_DONOR", 12.9500, 77.5750, 5, 50, True, 0, None)
        for i in range(1, 7)
    }
    donors = tuple(
        DonorBusCandidate(f"B_D{i}", "R_DONOR", 12.9500, 77.5750) for i in range(1, 7)
    )
    return PolicyState(
        t_sec=t_sec,
        stop_queues=stop_queues,
        buses=buses,
        recent_sensor_counts=(),
        patterns=patterns,
        donor_candidates=donors,
        max_moves_per_interval=4,
        deadhead_speed_kmh=20.0,
        min_deadhead_sec=60,
    )


def test_transitpulse_fails_loudly_on_missing_lightgbm_models(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="current_cpi_trend"):
        TransitPulsePolicy(artifacts_dir=tmp_path / "missing_models")


def test_transitpulse_uses_lightgbm_hook_and_respects_limited_throughput() -> None:
    pol = TransitPulsePolicy()
    assert pol.forecast_hook_name == "lightgbm_cpi"
    st = _sample_policy_state(32400)
    actions = pol.decide(st, 32400)
    assert 1 <= len(actions) <= 4
    assert all("hook=lightgbm_cpi" in a.reason for a in actions)

    # TransitPulse-limited: <= 6 grouped approvals per rolling hour, up to 4 buses each, 60-180s delay
    lim = TransitPulseLimitedPolicy(approval_seed=42)
    assert lim.forecast_hook_name == "lightgbm_cpi"
    approvals_first_hour = 0
    for step in range(12):  # 12 * 300s = 1 hour
        t_now = 32400 + step * 300
        # Fresh queue each step to verify rolling 6-approval/hr limit
        acts = lim.decide(_sample_policy_state(t_now), t_now)
        if acts:
            approvals_first_hour += 1
            assert 1 <= len(acts) <= 4
            m = re.search(r"admin_delay=(\d+)s", acts[0].reason)
            assert m is not None
            assert 60 <= int(m.group(1)) <= 180
    assert approvals_first_hour == 6
    # Step at +3600s allows new approvals again as old timestamps expire
    acts_next_hr = lim.decide(_sample_policy_state(32400 + 3600), 32400 + 3600)
    assert len(acts_next_hr) >= 1
