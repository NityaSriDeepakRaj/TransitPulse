"""Digital twin counterfactual preview runner (30-min no-action vs with-move branches)."""

from __future__ import annotations

import asyncio
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

from simulator.config import DEFAULT_CONFIG_PATH, ROOT_DIR, SimConfig, load_config
from simulator.engine import SimulationEngine
from simulator.network import TransitNetwork
from simulator.policies import FixedSchedulePolicy, ReassignAction
from simulator.scenarios import ScenarioSpec, load_scenario
from simulator.sinks import NullSink

SCENARIOS_DIR = ROOT_DIR / "simulator" / "scenarios"

_TWIN_CFG: SimConfig | None = None
_TWIN_NET: TransitNetwork | None = None


class PreviewTimeoutError(TimeoutError):
    """Raised when the digital twin preview exceeds the hard timeout."""


def _init_twin_worker(config_path_str: str) -> None:
    global _TWIN_CFG, _TWIN_NET
    _TWIN_CFG = load_config(Path(config_path_str))
    _TWIN_NET = TransitNetwork.from_cleaned_csv(_TWIN_CFG)


def _resolve_focus_stops(
    net: TransitNetwork,
    route_id: str,
    focus_stop_ids: list[str] | None = None,
) -> set[str]:
    if focus_stop_ids:
        valid = {sid for sid in focus_stop_ids if sid in net.stops}
        if valid:
            return valid
    stops = {
        sid
        for pat in net.patterns.values()
        if pat.route_id == route_id
        for sid in pat.stop_ids
    }
    return stops


def _build_reassign_actions(
    net: TransitNetwork,
    action_specs: list[dict[str, Any]],
    t0: int,
    bus_current_route: dict[str, str],
) -> list[ReassignAction]:
    out: list[ReassignAction] = []
    for spec in action_specs:
        bid = str(spec["bus_id"])
        to_rid = str(spec["to_route_id"])
        to_pid = str(spec.get("to_pattern_id") or "")
        if not to_pid or to_pid not in net.patterns:
            to_pid = next((pid for pid, pat in net.patterns.items() if pat.route_id == to_rid), "")
        if not to_pid:
            continue
        from_rid = str(spec.get("from_route_id") or bus_current_route.get(bid, ""))
        out.append(
            ReassignAction(
                bus_id=bid,
                from_route_id=from_rid,
                to_route_id=to_rid,
                to_pattern_id=to_pid,
                effective_time_sec=t0,
                duration_sec=1800,
                deadhead_sec=0,
                reason=str(spec.get("reason") or "twin_preview"),
            )
        )
    return out


def run_twin_branches(
    fork_state: dict[str, Any],
    action_specs: list[dict[str, Any]],
    to_route_id: str,
    focus_stop_ids: list[str] | None = None,
    horizon_sec: int = 1800,
    sample_interval_sec: int = 120,
    network: TransitNetwork | None = None,
    base_cfg: SimConfig | None = None,
) -> dict[str, Any]:
    """Execute identical-seed 30-min twin branches (no_action vs with_move) from `fork_state`."""
    cfg = base_cfg or _TWIN_CFG or load_config(DEFAULT_CONFIG_PATH)
    net = network or _TWIN_NET or TransitNetwork.from_cleaned_csv(cfg)

    t0 = int(fork_state["t0"])
    end_sec = t0 + int(horizon_sec)
    run_cfg = replace(
        cfg,
        seed=int(fork_state["seed"]),
        base_rate=float(fork_state.get("base_rate", cfg.base_rate)),
        boarding_order=str(fork_state.get("boarding_order", cfg.boarding_order)),
        start_sec=int(fork_state.get("start_sec", cfg.start_sec)),
        simulation_speed=0.0,
    )

    scenario: ScenarioSpec | None = None
    sc_name = fork_state.get("scenario_name")
    if sc_name:
        sc_path = SCENARIOS_DIR / (sc_name if str(sc_name).endswith(".yaml") else f"{sc_name}.yaml")
        if sc_path.exists():
            loaded = load_scenario(sc_path)
            if loaded.split != "test":
                scenario = loaded

    focus_set = _resolve_focus_stops(net, to_route_id, focus_stop_ids)
    actions = _build_reassign_actions(
        net=net,
        action_specs=action_specs,
        t0=t0,
        bus_current_route=fork_state.get("bus_current_route", {}),
    )

    branch_a_fork = {**fork_state, "end_sec": end_sec}
    branch_b_fork = {**fork_state, "end_sec": end_sec}

    sum_a = SimulationEngine(network=net, config=run_cfg, sink=NullSink()).run(
        scenario=scenario,
        policy=FixedSchedulePolicy(),
        fork_state=branch_a_fork,
        forced_actions=None,
        sample_stops=focus_set,
        sample_interval_sec=sample_interval_sec,
    )

    sum_b = SimulationEngine(network=net, config=run_cfg, sink=NullSink()).run(
        scenario=scenario,
        policy=FixedSchedulePolicy(),
        fork_state=branch_b_fork,
        forced_actions=actions,
        sample_stops=focus_set,
        sample_interval_sec=sample_interval_sec,
    )

    ser_a = sum_a.report.get("twin_series") or []
    ser_b = sum_b.report.get("twin_series") or []
    n_pts = min(len(ser_a), len(ser_b))
    combined_series: list[dict[str, Any]] = []
    for i in range(n_pts):
        pa, pb = ser_a[i], ser_b[i]
        combined_series.append(
            {
                "offset_min": int(pa["offset_min"]),
                "no_action_cpi": float(pa["mean_cpi"]),
                "with_move_cpi": float(pb["mean_cpi"]),
                "no_action_wait_sec": float(pa["mean_wait_sec"]),
                "with_move_wait_sec": float(pb["mean_wait_sec"]),
                "no_action_waiting": int(pa["waiting_passengers"]),
                "with_move_waiting": int(pb["waiting_passengers"]),
                "no_action_unserved": int(pa["unserved_count"]),
                "with_move_unserved": int(pb["unserved_count"]),
            }
        )

    end_a = ser_a[n_pts - 1] if n_pts > 0 else {"mean_cpi": 0.0, "mean_wait_sec": 0.0, "waiting_passengers": 0, "unserved_count": 0}
    end_b = ser_b[n_pts - 1] if n_pts > 0 else {"mean_cpi": 0.0, "mean_wait_sec": 0.0, "waiting_passengers": 0, "unserved_count": 0}

    a_wait = float(end_a["mean_wait_sec"])
    b_wait = float(end_b["mean_wait_sec"])
    avg_wait_delta_pct = round(((b_wait - a_wait) / a_wait) * 100.0, 1) if a_wait > 0 else 0.0
    waiting_now_delta = int(end_b["waiting_passengers"]) - int(end_a["waiting_passengers"])
    unserved_delta = int(end_b["unserved_count"]) - int(end_a["unserved_count"])
    cpi_delta = round(float(end_b["mean_cpi"]) - float(end_a["mean_cpi"]), 2)

    bus_count_conserved = (sum_a.buses_used == sum_b.buses_used) and (sum_b.max_bus_load <= run_cfg.bus_capacity)

    return {
        "estimate_mode": "simulation",
        "estimate_label": "Simulated estimate over the next 30 min",
        "horizon_min": int(round(horizon_sec / 60.0)),
        "sample_interval_min": int(round(sample_interval_sec / 60.0)),
        "focus_stop_count": len(focus_set),
        "series": combined_series,
        "summary": {
            "avg_wait_delta_pct": avg_wait_delta_pct,
            "waiting_now_delta": waiting_now_delta,
            "unserved_delta": unserved_delta,
            "cpi_delta": cpi_delta,
            "no_action_end_wait_sec": a_wait,
            "with_move_end_wait_sec": b_wait,
            "no_action_end_waiting": int(end_a["waiting_passengers"]),
            "with_move_end_waiting": int(end_b["waiting_passengers"]),
            "no_action_end_unserved": int(end_a["unserved_count"]),
            "with_move_end_unserved": int(end_b["unserved_count"]),
        },
        "conservation": {
            "bus_count_conserved": bool(bus_count_conserved),
            "no_action_buses": int(sum_a.buses_used),
            "with_move_buses": int(sum_b.buses_used),
            "max_bus_load_with_move": int(sum_b.max_bus_load),
            "buses_moved": int(sum_b.buses_moved),
        },
    }


class TwinPreviewRunner:
    """Manages an isolated worker process for 30-min twin preview with a hard 20s timeout."""

    def __init__(self, timeout_sec: float = 20.0) -> None:
        self.timeout_sec = timeout_sec
        self._pool: ProcessPoolExecutor | None = None

    def _ensure_pool(self) -> ProcessPoolExecutor:
        if self._pool is None:
            self._pool = ProcessPoolExecutor(
                max_workers=1,
                initializer=_init_twin_worker,
                initargs=(str(DEFAULT_CONFIG_PATH),),
            )
        return self._pool

    def shutdown(self) -> None:
        if self._pool is not None:
            try:
                for proc in list((getattr(self._pool, "_processes", {}) or {}).values()):
                    try:
                        proc.kill()
                    except Exception:
                        pass
                self._pool.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass
            self._pool = None

    async def run_preview(
        self,
        fork_state: dict[str, Any],
        action_specs: list[dict[str, Any]],
        to_route_id: str,
        focus_stop_ids: list[str] | None = None,
        timeout_sec: float | None = None,
    ) -> dict[str, Any]:
        eff_timeout = float(timeout_sec if timeout_sec is not None else self.timeout_sec)
        loop = asyncio.get_running_loop()
        pool = self._ensure_pool()
        fut = loop.run_in_executor(
            pool,
            run_twin_branches,
            fork_state,
            action_specs,
            to_route_id,
            focus_stop_ids,
        )
        try:
            return await asyncio.wait_for(fut, timeout=eff_timeout)
        except asyncio.TimeoutError as exc:
            self.shutdown()
            raise PreviewTimeoutError(
                f"Digital twin preview timed out after {eff_timeout:.1f}s"
            ) from exc
