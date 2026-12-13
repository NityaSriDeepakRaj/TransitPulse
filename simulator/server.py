"""Real-time simulator HTTP control service (port 8100)."""

from __future__ import annotations

import os
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from simulator.config import ROOT_DIR, load_config
from simulator.engine import SimulationEngine
from simulator.network import TransitNetwork
from simulator.policies import FixedSchedulePolicy, PatternCandidateObs, ReassignAction
from simulator.scenarios import ScenarioSpec, load_scenario, select_stops_in_radius
from simulator.sinks import ApiSink, EventSink, NullSink
from simulator.twin import PreviewTimeoutError, TwinPreviewRunner

SCENARIOS_DIR = ROOT_DIR / "simulator" / "scenarios"


class StartRequest(BaseModel):
    scenario_name: str = "normal_weekday"
    speed_factor: float = Field(default=60.0, gt=0.0)
    seed: int | None = None
    start_sec: int | None = None
    sink: str = "api"
    api_url: str | None = None


class SpeedRequest(BaseModel):
    speed_factor: float = Field(gt=0.0)


class LoadScenarioRequest(BaseModel):
    scenario_name: str


class ApplyActionsRequest(BaseModel):
    actions: list[dict[str, Any]]


class ExternalQueueRequest(BaseModel):
    request_id: str
    passenger_id: str | None = None
    stop_id: str
    route_id: str | None = None
    destination_stop_id: str | None = None
    priority_class: str = "general"
    created_at: str | None = None


class PreviewRequest(BaseModel):
    recommendation_id: str
    to_route_id: str
    actions: list[dict[str, Any]] = Field(default_factory=list)
    focus_stop_ids: list[str] = Field(default_factory=list)
    timeout_sec: float = Field(default=20.0, gt=0.1, le=30.0)


class RealtimeControl:
    """Thread-safe control bridge between FastAPI (8100) and SimulationEngine.run()."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.running: bool = False
        self.paused: bool = False
        self.stop_requested: bool = False
        self.scenario_name: str | None = None
        self.speed_factor: float = 60.0
        self.current_sim_time_sec: int | None = None
        self.current_sim_ts: str | None = None
        self.fair_triggered: bool = False
        self.actions_applied_count: int = 0

        self._pending_zone_surges: list[tuple[str, float, float, float, float, int]] = []
        self._pending_actions: list[dict[str, Any]] = []
        self._pending_queue_joins: list[dict[str, Any]] = []
        self._pending_cancellations: list[str] = []
        self._snapshot_requested: bool = False
        self._snapshot_event = threading.Event()
        self._snapshot_data: dict[str, Any] | None = None

    def reset(self, scenario_name: str, speed_factor: float) -> None:
        with self._lock:
            self.running = True
            self.paused = False
            self.stop_requested = False
            self.scenario_name = scenario_name
            self.speed_factor = speed_factor
            self.current_sim_time_sec = None
            self.current_sim_ts = None
            self.fair_triggered = False
            self.actions_applied_count = 0
            self._pending_zone_surges.clear()
            self._pending_actions.clear()
            self._pending_queue_joins.clear()
            self._pending_cancellations.clear()
            self._snapshot_requested = False
            self._snapshot_data = None
            self._snapshot_event.clear()

    def has_snapshot_request(self) -> bool:
        with self._lock:
            return self._snapshot_requested

    def fulfill_snapshot(self, snap: dict[str, Any]) -> None:
        with self._lock:
            self._snapshot_data = snap
            self._snapshot_requested = False
        self._snapshot_event.set()

    def request_snapshot(self, timeout_sec: float = 2.0) -> dict[str, Any] | None:
        with self._lock:
            if not self.running:
                return None
            self._snapshot_data = None
            self._snapshot_event.clear()
            self._snapshot_requested = True
        if not self._snapshot_event.wait(timeout=timeout_sec):
            with self._lock:
                self._snapshot_requested = False
            return None
        with self._lock:
            return self._snapshot_data

    def update_clock(self, t_sec: int, ts_iso: str) -> None:
        with self._lock:
            self.current_sim_time_sec = t_sec
            self.current_sim_ts = ts_iso

    def trigger_fair_now(self) -> None:
        with self._lock:
            self.fair_triggered = True
            self._pending_zone_surges.append(("bull_temple_fair_live", 12.9427, 77.5678, 2.0, 4.0, 3 * 3600))

    def pop_zone_surges(
        self,
        network: TransitNetwork,
        t_now: int,
    ) -> list[tuple[str, set[str], float, int, int]]:
        with self._lock:
            items = self._pending_zone_surges[:]
            self._pending_zone_surges.clear()
        out = []
        for name, lat, lon, rad, mult, dur in items:
            zstops = select_stops_in_radius(network, lat, lon, rad)
            out.append((name, zstops, mult, t_now, t_now + dur))
        return out

    def queue_actions(self, actions: list[dict[str, Any]]) -> None:
        with self._lock:
            self._pending_actions.extend(actions)

    def pop_actions(
        self,
        t_now: int,
        pattern_obs_map: dict[str, PatternCandidateObs],
        bus_current_route: dict[str, str],
    ) -> list[ReassignAction]:
        with self._lock:
            raw = self._pending_actions[:]
            self._pending_actions.clear()
        out: list[ReassignAction] = []
        for act in raw:
            bus_id = str(act["bus_id"])
            to_route_id = str(act["to_route_id"])
            to_pat_id = str(act.get("to_pattern_id") or "")
            if not to_pat_id or to_pat_id not in pattern_obs_map:
                to_pat_id = next(
                    (pid for pid, p in pattern_obs_map.items() if p.route_id == to_route_id),
                    "",
                )
            if not to_pat_id:
                continue
            pat = pattern_obs_map[to_pat_id]
            out.append(
                ReassignAction(
                    bus_id=bus_id,
                    from_route_id=str(act.get("from_route_id") or bus_current_route.get(bus_id, "")),
                    to_route_id=to_route_id,
                    to_pattern_id=to_pat_id,
                    effective_time_sec=t_now,
                    duration_sec=pat.est_duration_sec,
                    deadhead_sec=0,
                    reason=str(act.get("reason") or "admin_approved"),
                )
            )
        if out:
            with self._lock:
                self.actions_applied_count += len(out)
        return out

    def queue_external_join(self, req: dict[str, Any]) -> None:
        with self._lock:
            self._pending_queue_joins.append(req)

    def pop_external_queue_requests(self) -> list[dict[str, Any]]:
        with self._lock:
            items = self._pending_queue_joins[:]
            self._pending_queue_joins.clear()
        return items

    def queue_cancellation(self, request_id: str) -> None:
        with self._lock:
            self._pending_cancellations.append(request_id)

    def pop_cancelled_request_ids(self) -> list[str]:
        with self._lock:
            items = self._pending_cancellations[:]
            self._pending_cancellations.clear()
        return items

    def status_dict(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": self.running,
                "paused": self.paused,
                "scenario_name": self.scenario_name,
                "speed_factor": self.speed_factor,
                "sim_time_sec": self.current_sim_time_sec,
                "sim_ts": self.current_sim_ts,
                "fair_triggered": self.fair_triggered,
                "actions_applied_count": self.actions_applied_count,
                "connected": True,
            }


class SimulatorServiceManager:
    """Manages background simulation thread and static network loading."""

    def __init__(self) -> None:
        env_path = ROOT_DIR / ".env"
        if env_path.exists():
            load_dotenv(env_path, override=False)
        self.cfg = load_config()
        self.network: TransitNetwork | None = None
        self.control = RealtimeControl()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._selected_scenario: str = "normal_weekday"
        self.twin_runner = TwinPreviewRunner(timeout_sec=20.0)

    def ensure_network(self) -> TransitNetwork:
        if self.network is None:
            self.network = TransitNetwork.from_cleaned_csv(self.cfg)
        return self.network

    def resolve_scenario(self, scenario_name: str) -> ScenarioSpec:
        fname = scenario_name if scenario_name.endswith(".yaml") else f"{scenario_name}.yaml"
        path = SCENARIOS_DIR / fname
        if not path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Scenario '{scenario_name}' not found in {SCENARIOS_DIR}",
            )
        sc = load_scenario(path)
        if sc.split == "test":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Held-out test scenarios are blocked in interactive simulator service.",
            )
        return sc

    def start(self, req: StartRequest) -> dict[str, Any]:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                self.control.stop_requested = True
                self.control.paused = False
                self._thread.join(timeout=3.0)

            sc = self.resolve_scenario(req.scenario_name)
            self._selected_scenario = sc.name
            net = self.ensure_network()
            seed = req.seed if req.seed is not None else sc.seed
            # Default interactive demo starts at 16:45 (60300 s) so Basavanagudi evening peak/fair is active quickly
            start_sec = req.start_sec if req.start_sec is not None else 16 * 3600 + 2700
            run_cfg = replace(
                self.cfg,
                seed=seed,
                start_sec=start_sec,
                simulation_speed=req.speed_factor,
                boarding_order="priority",
            )
            api_url = (req.api_url or os.environ.get("BACKEND_API_URL", "http://127.0.0.1:8000/api/v1")).rstrip("/")
            sink: EventSink = NullSink() if req.sink == "null" else ApiSink(api_base_url=api_url)
            self.control.reset(scenario_name=sc.name, speed_factor=req.speed_factor)

            def _runner() -> None:
                try:
                    engine = SimulationEngine(network=net, config=run_cfg, sink=sink)
                    engine.run(scenario=sc, policy=FixedSchedulePolicy(), control=self.control)
                finally:
                    sink.close()
                    self.control.running = False

            self._thread = threading.Thread(target=_runner, daemon=True, name="TransitPulseSimRunner")
            self._thread.start()
            return self.control.status_dict()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self.control.stop_requested = True
            self.control.paused = False
            if self._thread is not None and self._thread.is_alive():
                self._thread.join(timeout=3.0)
            self.control.running = False
            return self.control.status_dict()


def create_sim_app() -> FastAPI:
    app = FastAPI(title="TransitPulse Simulator Service", version="1.0.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    mgr = SimulatorServiceManager()
    app.state.mgr = mgr

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "running": mgr.control.running}

    @app.get("/control/status")
    def get_status() -> dict[str, Any]:
        return mgr.control.status_dict()

    @app.post("/control/load-scenario")
    def load_scenario_endpoint(body: LoadScenarioRequest) -> dict[str, Any]:
        sc = mgr.resolve_scenario(body.scenario_name)
        mgr._selected_scenario = sc.name
        mgr.control.scenario_name = sc.name
        return mgr.control.status_dict()

    @app.post("/control/start")
    def start_sim(body: StartRequest) -> dict[str, Any]:
        return mgr.start(body)

    @app.post("/control/pause")
    def pause_sim() -> dict[str, Any]:
        mgr.control.paused = True
        return mgr.control.status_dict()

    @app.post("/control/resume")
    def resume_sim() -> dict[str, Any]:
        mgr.control.paused = False
        return mgr.control.status_dict()

    @app.post("/control/stop")
    def stop_sim() -> dict[str, Any]:
        return mgr.stop()

    @app.post("/control/speed")
    def set_speed(body: SpeedRequest) -> dict[str, Any]:
        mgr.control.speed_factor = body.speed_factor
        return mgr.control.status_dict()

    @app.post("/control/trigger-fair")
    def trigger_fair() -> dict[str, Any]:
        if not mgr.control.running:
            mgr.start(StartRequest(scenario_name="normal_weekday", speed_factor=60.0))
        mgr.control.trigger_fair_now()
        return mgr.control.status_dict()

    @app.post("/control/apply-actions")
    def apply_actions(body: ApplyActionsRequest) -> dict[str, Any]:
        mgr.control.queue_actions(body.actions)
        return {"queued": len(body.actions)}

    @app.post("/control/queue-requests")
    def add_external_queue_request(body: ExternalQueueRequest) -> dict[str, Any]:
        mgr.control.queue_external_join(body.model_dump())
        return {"queued": body.request_id}

    @app.delete("/control/queue-requests/{request_id}")
    def cancel_external_queue_request(request_id: str) -> dict[str, Any]:
        mgr.control.queue_cancellation(request_id)
        return {"cancelled": request_id}

    @app.post("/control/preview")
    async def preview_impact(body: PreviewRequest) -> dict[str, Any]:
        import asyncio as _asyncio

        snap = await _asyncio.to_thread(mgr.control.request_snapshot, min(2.5, body.timeout_sec))
        if snap is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Live simulator is not running or did not yield a fork snapshot in time.",
            )
        try:
            result = await mgr.twin_runner.run_preview(
                fork_state=snap,
                action_specs=body.actions,
                to_route_id=body.to_route_id,
                focus_stop_ids=body.focus_stop_ids or None,
                timeout_sec=body.timeout_sec,
            )
        except PreviewTimeoutError as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail=str(exc),
            ) from exc
        return result

    return app


app = create_sim_app()
