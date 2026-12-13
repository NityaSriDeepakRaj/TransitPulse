"""Admin endpoints: overview, wards, depots, dispatches, anomalies, driver assignments, and demo controls."""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from backend.auth import AuthPrincipal, require_roles
from backend.ml.forecaster import build_forecast_response
from backend.models import (
    AdminDecisionOut,
    AdminDecisionRequest,
    AdminOverviewMetricsOut,
    AnomalyOut,
    AnomalySeverity,
    AnomalyType,
    CreateDriverAssignmentRequest,
    DemoSpeedRequest,
    DemoStartRequest,
    DemoStatusResponse,
    DepotSummaryOut,
    DispatchRecommendationOut,
    DispatchStatus,
    DriverAssignment,
    AdminFlowsResponseOut,
    ForecastResponseOut,
    ManualDispatchRequest,
    PreviewImpactResponseOut,
    WardSummaryOut,
)
from backend.services.cpi import compute_gini
from backend.services.flows import compute_zone_flows
from backend.services.preview import generate_recommendation_preview
from backend.services.recommender import generate_grouped_recommendations
from backend.services.sim_client import SimulatorPreviewTimeoutError, SimulatorPreviewUnavailableError
from backend.state import AdminDecisionRecord, DispatchRecommendationRecord, RuntimeState, format_iso_dt

router = APIRouter(prefix="/admin", tags=["Admin"])


def _rec_to_out(rec: DispatchRecommendationRecord) -> DispatchRecommendationOut:
    return DispatchRecommendationOut(
        recommendation_id=rec.recommendation_id,
        route_id=rec.route_id,
        from_route_id=rec.from_route_id,
        depot_id=rec.depot_id,
        bus_id=rec.bus_id,
        bus_ids=rec.bus_ids or [rec.bus_id],
        bus_count=rec.bus_count,
        to_pattern_id=rec.to_pattern_id,
        zone_name=rec.zone_name,
        summary=rec.summary,
        reason=rec.reason,
        constraints_checked=rec.constraints_checked,
        forecast_hook_used=rec.forecast_hook_used,
        score=rec.score,
        score_breakdown=rec.score_breakdown,  # type: ignore[arg-type]
        expected_impact=rec.expected_impact,  # type: ignore[arg-type]
        status=rec.status,  # type: ignore[arg-type]
        created_at=format_iso_dt(rec.created_at),
        expires_at=format_iso_dt(rec.expires_at) if rec.expires_at else None,
    )


async def _apply_bus_reassignments(
    request: Request,
    bus_ids: list[str],
    from_route_id: str | None,
    to_route_id: str,
    to_pattern_id: str | None,
    reason: str,
) -> list[DriverAssignment]:
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    ws = request.app.state.ws
    sim_client = request.app.state.sim_client
    now_dt = state.now()
    now_iso = format_iso_dt(now_dt)

    # Pick a default pattern if none provided
    if not to_pattern_id:
        with state.lock:
            to_pattern_id = next(
                (p.pattern_id for p in state.patterns.values() if p.route_id == to_route_id),
                None,
            )

    sim_actions = [
        {
            "bus_id": bid,
            "from_route_id": from_route_id or state.buses[bid].current_route_id if bid in state.buses else (from_route_id or ""),
            "to_route_id": to_route_id,
            "to_pattern_id": to_pattern_id or "",
            "reason": reason,
        }
        for bid in bus_ids
    ]
    await sim_client.apply_actions(sim_actions)

    rotated_assignments: list[DriverAssignment] = []
    pending_rotations: list[tuple[str, str, str | None]] = []
    with state.lock:
        # Track drivers already assigned to recently reassigned buses so we can attach a demo driver to simulator buses if needed
        busy_drivers = {
            a.driver_id
            for a in state.driver_assignments.values()
            if a.valid_to is None and (a.bus_id in state.buses and state.buses[a.bus_id].status == "reassigned")
        }
        demo_driver_pool = [
            acc.id
            for acc in sorted(state.accounts_by_id.values(), key=lambda x: x.id)
            if acc.role == "driver" and acc.is_active
        ]

        for bid in bus_ids:
            bus = state.buses.get(bid)
            if bus is not None:
                bus.current_route_id = to_route_id
                bus.status = "reassigned"
                bus.cooldown_until = now_dt + timedelta(seconds=state.constants.bus_cooldown_sec)

            # Rotate active driver assignments attached to this bus
            active_for_bus = [
                a for a in state.driver_assignments.values() if a.bus_id == bid and a.valid_to is None
            ]
            if active_for_bus:
                for old in active_for_bus:
                    old.valid_to = now_dt
                    pending_rotations.append((old.driver_id, bid, None))
            elif bus is not None and bus.driver_id:
                pending_rotations.append((bus.driver_id, bid, None))
            elif demo_driver_pool:
                # Simulator bus without pre-bound demo driver: attach an available demo driver so Driver App receives live dispatch
                chosen_drv = next((d for d in demo_driver_pool if d not in busy_drivers), None)
                if chosen_drv is not None:
                    busy_drivers.add(chosen_drv)
                    for old in state.driver_assignments.values():
                        if old.driver_id == chosen_drv and old.valid_to is None:
                            old.valid_to = now_dt
                    if bus is not None:
                        bus.driver_id = chosen_drv
                    pending_rotations.append((chosen_drv, bid, None))

    for drv_id, bid, trip_id in pending_rotations:
        new_asgn = await asyncio.to_thread(
            db.rotate_driver_assignment, drv_id, bid, to_route_id, trip_id, now_dt
        )
        with state.lock:
            state.driver_assignments[new_asgn.assignment_id] = new_asgn
        rotated_assignments.append(
            DriverAssignment(
                assignment_id=new_asgn.assignment_id,
                driver_id=new_asgn.driver_id,
                bus_id=new_asgn.bus_id,
                route_id=new_asgn.route_id,
                trip_id=new_asgn.trip_id,
                valid_from=now_iso,
                valid_to=None,
            )
        )

    for asgn in rotated_assignments:
        await ws.broadcast(
            "driver.assignment.updated",
            {
                "assignment_id": asgn.assignment_id,
                "driver_id": asgn.driver_id,
                "bus_id": asgn.bus_id,
                "route_id": asgn.route_id,
                "trip_id": asgn.trip_id,
                "valid_from": asgn.valid_from,
                "valid_to": None,
                "reason": "dispatch_approved",
            },
            channels={f"driver:{asgn.driver_id}", f"bus:{asgn.bus_id}", "network:all"},
            ts=now_iso,
        )
    return rotated_assignments


@router.get("/overview", response_model=AdminOverviewMetricsOut)
def get_admin_overview(
    request: Request,
    window_minutes: int = Query(default=60, ge=1, le=1440),
    _principal: AuthPrincipal = Depends(require_roles("admin")),
) -> AdminOverviewMetricsOut:
    state: RuntimeState = request.app.state.state
    now_dt = state.now()
    with state.lock:
        snaps = list(state.latest_crowd.values())
        avg_cpi = round(sum(s.cpi for s in snaps) / len(snaps), 2) if snaps else 0.0
        active_reqs = [r for r in state.queue_requests.values() if r.status in {"waiting", "bypassed"}]
        waits = sorted(max(0.0, (now_dt - r.created_at).total_seconds()) for r in active_reqs)
        total_waiting = len(active_reqs)
        total_unserved = sum(1 for r in active_reqs if r.status == "bypassed" or r.bypass_count > 0)
        avg_wait = round(sum(waits) / len(waits), 2) if waits else 0.0
        max_wait = round(waits[-1], 2) if waits else 0.0
        wait_p95 = round(float(np.percentile(waits, 95)), 2) if waits else 0.0
        wait_gini = round(compute_gini(waits), 4) if waits else 0.0

        base_cpi = state.baseline_avg_cpi or avg_cpi
        crowd_red = round(((base_cpi - avg_cpi) / base_cpi) * 100.0, 2) if base_cpi > 0 else 0.0

        total_buses = len(state.buses)
        active_bus_list = [b for b in state.buses.values() if b.status in {"active", "reassigned"}]
        active_buses = len(active_bus_list)
        ops_pct = round((active_buses / total_buses) * 100.0, 2) if total_buses > 0 else 0.0
        total_cap = sum(max(1, b.capacity) for b in active_bus_list)
        total_onboard = sum(b.onboard_count for b in active_bus_list)
        cap_pct = round((total_onboard / total_cap) * 100.0, 2) if total_cap > 0 else 0.0
        active_anomalies = sum(1 for a in state.anomalies.values() if a.resolved_at is None)

    return AdminOverviewMetricsOut(
        ts=format_iso_dt(now_dt),
        avg_cpi=avg_cpi,
        total_waiting=total_waiting,
        total_unserved=total_unserved,
        avg_wait=avg_wait,
        max_wait=max_wait,
        wait_p95=wait_p95,
        wait_gini=wait_gini,
        crowd_reduction_pct=crowd_red,
        fleet_utilization_ops_pct=ops_pct,
        fleet_utilization_cap_pct=cap_pct,
        active_buses=active_buses,
        total_buses=total_buses,
        active_anomalies=active_anomalies,
    )


@router.get("/wards")
def list_wards(
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("admin")),
) -> dict[str, list[WardSummaryOut]]:
    state: RuntimeState = request.app.state.state
    with state.lock:
        stops_by_ward: dict[str, list[str]] = {}
        for s in state.stops.values():
            if s.ward_key:
                stops_by_ward.setdefault(s.ward_key, []).append(s.stop_id)
        items = []
        for wk, w in sorted(state.wards.items()):
            sids = stops_by_ward.get(wk, [])
            snaps = [state.latest_crowd[sid] for sid in sids if sid in state.latest_crowd]
            avg_cpi = round(sum(sn.cpi for sn in snaps) / len(snaps), 2) if snaps else 0.0
            tot_w = sum(sn.waiting for sn in snaps)
            items.append(
                WardSummaryOut(
                    ward_key=wk,
                    ward=w.ward,
                    population=w.population,
                    weight=w.weight,
                    stop_count=len(sids),
                    avg_cpi=avg_cpi,
                    total_waiting=tot_w,
                )
            )
    return {"items": items}


@router.get("/depots")
def list_depots(
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("admin")),
) -> dict[str, list[DepotSummaryOut]]:
    state: RuntimeState = request.app.state.state
    with state.lock:
        items = []
        for d in sorted(state.depots.values(), key=lambda x: x.depot_id):
            buses = [b for b in state.buses.values() if b.depot_id == d.depot_id]
            items.append(
                DepotSummaryOut(
                    depot_id=d.depot_id,
                    name=d.name,
                    mobile_number=d.mobile_number,
                    email=d.email,
                    lat=d.lat,
                    lon=d.lon,
                    total_buses=len(buses),
                    active_buses=sum(1 for b in buses if b.status in {"active", "reassigned"}),
                )
            )
    return {"items": items}


@router.get("/dispatches")
def list_dispatches(
    request: Request,
    dispatch_status: DispatchStatus | None = Query(default=None, alias="status"),
    refresh: bool = False,
    _principal: AuthPrincipal = Depends(require_roles("admin")),
) -> dict[str, list[DispatchRecommendationOut]]:
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    if refresh:
        recs = generate_grouped_recommendations(state, forecast_hook=request.app.state.forecast_hook)
        if recs:
            db.save_recommendations(recs)

    with state.lock:
        recs_all = list(state.recommendations.values())
    recs_all.sort(key=lambda r: (-r.score, r.created_at), reverse=False)
    items = [
        _rec_to_out(r)
        for r in recs_all
        if dispatch_status is None or r.status == dispatch_status
    ]
    return {"items": items}


@router.post("/dispatches/{recommendation_id}/decision", response_model=AdminDecisionOut)
async def decide_dispatch(
    recommendation_id: str,
    body: AdminDecisionRequest,
    request: Request,
    principal: AuthPrincipal = Depends(require_roles("admin")),
) -> AdminDecisionOut:
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    ws = request.app.state.ws
    now_dt = state.now()
    now_iso = format_iso_dt(now_dt)

    with state.lock:
        rec = state.recommendations.get(recommendation_id)
        if rec is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recommendation not found")

        if body.action == "reject":
            rec.status = "rejected"
        elif body.action in {"approve", "override"}:
            rec.status = "approved"
        else:
            rec.status = "approved"

        dec = AdminDecisionRecord(
            decision_id=str(uuid.uuid4()),
            recommendation_id=recommendation_id,
            admin_id=principal.subject_id,
            action=body.action,
            reason=body.reason,
            override_payload=body.override_payload,
            decided_at=now_dt,
        )
        state.decisions.append(dec)
        target_route = (
            str(body.override_payload["route_id"])
            if body.action == "override" and body.override_payload and "route_id" in body.override_payload
            else rec.route_id
        )
        bus_ids = list(rec.bus_ids or [rec.bus_id])
        from_route_id = rec.from_route_id
        to_pattern_id = rec.to_pattern_id

    await asyncio.to_thread(db.update_recommendation_status, recommendation_id, rec.status)
    await asyncio.to_thread(db.insert_admin_decision, dec)

    if body.action in {"approve", "override"}:
        await _apply_bus_reassignments(
            request=request,
            bus_ids=bus_ids,
            from_route_id=from_route_id,
            to_route_id=target_route,
            to_pattern_id=to_pattern_id,
            reason=body.reason or rec.reason or "admin_approved",
        )

    await ws.broadcast(
        "dispatch.decided",
        {
            "decision_id": dec.decision_id,
            "recommendation_id": recommendation_id,
            "admin_id": dec.admin_id,
            "action": dec.action,
            "reason": dec.reason,
            "bus_id": bus_ids[0],
            "bus_ids": bus_ids,
            "target_route_id": target_route,
            "from_route_id": from_route_id,
            "override_payload": dec.override_payload,
            "decided_at": now_iso,
        },
        channels={"network:all"} | {f"bus:{b}" for b in bus_ids},
        ts=now_iso,
    )

    return AdminDecisionOut(
        decision_id=dec.decision_id,
        recommendation_id=dec.recommendation_id,
        admin_id=dec.admin_id,
        action=dec.action,  # type: ignore[arg-type]
        reason=dec.reason,
        override_payload=dec.override_payload,
        decided_at=now_iso,
    )


@router.post("/recommendations/{recommendation_id}/preview", response_model=PreviewImpactResponseOut)
async def preview_recommendation_impact(
    recommendation_id: str,
    request: Request,
    allow_fallback: bool = Query(default=True),
    force_refresh: bool = Query(default=False),
    _principal: AuthPrincipal = Depends(require_roles("admin")),
) -> PreviewImpactResponseOut:
    """Preview 30-min digital twin counterfactual impact (no action vs with move), cached per recommendation."""
    try:
        res = await generate_recommendation_preview(
            state=request.app.state.state,
            sim_client=request.app.state.sim_client,
            forecast_hook=request.app.state.forecast_hook,
            recommendation_id=recommendation_id,
            allow_fallback=allow_fallback,
            force_refresh=force_refresh,
            timeout_sec=20.0,
        )
    except KeyError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recommendation not found")
    except SimulatorPreviewTimeoutError as exc:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=str(exc))
    except SimulatorPreviewUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    return PreviewImpactResponseOut(**res)


@router.post("/dispatches/manual", response_model=AdminDecisionOut, status_code=status.HTTP_201_CREATED)
async def manual_dispatch(
    body: ManualDispatchRequest,
    request: Request,
    principal: AuthPrincipal = Depends(require_roles("admin")),
) -> AdminDecisionOut:
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    now_dt = state.now()
    now_iso = format_iso_dt(now_dt)

    if body.route_id not in state.routes:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Route {body.route_id} not found")

    dec = AdminDecisionRecord(
        decision_id=str(uuid.uuid4()),
        recommendation_id=None,
        admin_id=principal.subject_id,
        action="manual_dispatch",
        reason=body.reason,
        override_payload={"bus_id": body.bus_id, "route_id": body.route_id},
        decided_at=now_dt,
    )
    with state.lock:
        state.decisions.append(dec)
    db.insert_admin_decision(dec)

    await _apply_bus_reassignments(
        request=request,
        bus_ids=[body.bus_id],
        from_route_id=body.from_route_id,
        to_route_id=body.route_id,
        to_pattern_id=None,
        reason=body.reason or "manual_dispatch",
    )

    return AdminDecisionOut(
        decision_id=dec.decision_id,
        recommendation_id=None,
        admin_id=dec.admin_id,
        action="manual_dispatch",
        reason=dec.reason,
        override_payload=dec.override_payload,
        decided_at=now_iso,
    )


@router.get("/driver-assignments")
def list_driver_assignments(
    request: Request,
    active_only: bool = True,
    driver_id: str | None = None,
    _principal: AuthPrincipal = Depends(require_roles("admin")),
) -> dict[str, list[DriverAssignment]]:
    state: RuntimeState = request.app.state.state
    with state.lock:
        rows = list(state.driver_assignments.values())
    items = [
        DriverAssignment(
            assignment_id=a.assignment_id,
            driver_id=a.driver_id,
            bus_id=a.bus_id,
            route_id=a.route_id,
            trip_id=a.trip_id,
            valid_from=format_iso_dt(a.valid_from),
            valid_to=format_iso_dt(a.valid_to) if a.valid_to else None,
        )
        for a in sorted(rows, key=lambda x: x.valid_from, reverse=True)
        if (not active_only or a.valid_to is None) and (driver_id is None or a.driver_id == driver_id)
    ]
    return {"items": items}


@router.post("/driver-assignments", response_model=DriverAssignment, status_code=status.HTTP_201_CREATED)
async def create_driver_assignment(
    body: CreateDriverAssignmentRequest,
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("admin")),
) -> DriverAssignment:
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    ws = request.app.state.ws
    now_dt = state.now()
    now_iso = format_iso_dt(now_dt)

    with state.lock:
        for old in state.driver_assignments.values():
            if (old.driver_id == body.driver_id or old.bus_id == body.bus_id) and old.valid_to is None:
                old.valid_to = now_dt
        new_asgn = db.rotate_driver_assignment(body.driver_id, body.bus_id, body.route_id, body.trip_id, now_dt)
        state.driver_assignments[new_asgn.assignment_id] = new_asgn
        if body.bus_id in state.buses:
            state.buses[body.bus_id].current_route_id = body.route_id
            state.buses[body.bus_id].driver_id = body.driver_id

    out = DriverAssignment(
        assignment_id=new_asgn.assignment_id,
        driver_id=new_asgn.driver_id,
        bus_id=new_asgn.bus_id,
        route_id=new_asgn.route_id,
        trip_id=new_asgn.trip_id,
        valid_from=now_iso,
        valid_to=None,
    )
    await ws.broadcast(
        "driver.assignment.updated",
        {**out.model_dump(), "reason": "shift_change"},
        channels={f"driver:{out.driver_id}", f"bus:{out.bus_id}", "network:all"},
        ts=now_iso,
    )
    return out


@router.get("/anomalies")
def list_anomalies(
    request: Request,
    anom_type: AnomalyType | None = Query(default=None, alias="type"),
    severity: AnomalySeverity | None = None,
    resolved: bool | None = None,
    _principal: AuthPrincipal = Depends(require_roles("admin")),
) -> dict[str, list[AnomalyOut]]:
    """List detector-generated anomalies ONLY (never reads anomaly_ground_truth)."""
    state: RuntimeState = request.app.state.state
    with state.lock:
        rows = list(state.anomalies.values())
    rows.sort(key=lambda a: a.detected_at, reverse=True)
    items = []
    for a in rows:
        if anom_type and a.type != anom_type:
            continue
        if severity and a.severity != severity:
            continue
        if resolved is not None and ((a.resolved_at is not None) != resolved):
            continue
        items.append(
            AnomalyOut(
                anomaly_id=a.anomaly_id,
                type=a.type,  # type: ignore[arg-type]
                bus_id=a.bus_id,
                route_id=a.route_id,
                stop_id=a.stop_id,
                severity=a.severity,  # type: ignore[arg-type]
                confidence=a.confidence,
                detected_at=format_iso_dt(a.detected_at),
                resolved_at=format_iso_dt(a.resolved_at) if a.resolved_at else None,
                details=a.details,
            )
        )
    return {"items": items}


@router.post("/anomalies/{anomaly_id}/resolve", response_model=AnomalyOut)
async def resolve_anomaly(
    anomaly_id: str,
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("admin")),
) -> AnomalyOut:
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    ws = request.app.state.ws
    now_dt = state.now()
    with state.lock:
        a = state.anomalies.get(anomaly_id)
        if a is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Anomaly not found")
        a.resolved_at = now_dt
    db.resolve_anomaly(anomaly_id, now_dt)
    ts_iso = format_iso_dt(now_dt)
    out = AnomalyOut(
        anomaly_id=a.anomaly_id,
        type=a.type,  # type: ignore[arg-type]
        bus_id=a.bus_id,
        route_id=a.route_id,
        stop_id=a.stop_id,
        severity=a.severity,  # type: ignore[arg-type]
        confidence=a.confidence,
        detected_at=format_iso_dt(a.detected_at),
        resolved_at=ts_iso,
        details=a.details,
    )
    await ws.broadcast("anomaly.resolved", out.model_dump(), channels={"network:all"}, ts=ts_iso)
    return out


@router.get("/forecasts", response_model=ForecastResponseOut)
def get_admin_forecasts(
    request: Request,
    stop_id: str | None = None,
    zone_id: str | None = None,
    stop_ids: str | None = None,
    window_minutes: int = Query(default=30, ge=5, le=180),
    _principal: AuthPrincipal = Depends(require_roles("admin")),
) -> ForecastResponseOut:
    state: RuntimeState = request.app.state.state
    hook = request.app.state.forecast_hook
    parsed_stop_ids = [s.strip() for s in stop_ids.split(",") if s.strip()] if stop_ids else None
    try:
        payload = build_forecast_response(
            state=state,
            hook=hook,
            stop_id=stop_id,
            zone_id=zone_id,
            stop_ids=parsed_stop_ids,
            window_minutes=window_minutes,
        )
    except KeyError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Stop {stop_id} not found")
    return ForecastResponseOut(**payload)


@router.get("/flows", response_model=AdminFlowsResponseOut)
def get_admin_flows(
    request: Request,
    window_min: int = Query(default=30, ge=5, le=240),
    _principal: AuthPrincipal = Depends(require_roles("admin")),
) -> AdminFlowsResponseOut:
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    payload = compute_zone_flows(state=state, db=db, window_min=window_min)
    return AdminFlowsResponseOut(**payload)


# ---------------------------------------------------------------------------
# DEMO CONTROLS (ADMIN ONLY)
# ---------------------------------------------------------------------------


@router.get("/demo/status", response_model=DemoStatusResponse)
async def demo_status(
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("admin")),
) -> DemoStatusResponse:
    data = await request.app.state.sim_client.status()
    return DemoStatusResponse(**data)


@router.post("/demo/start", response_model=DemoStatusResponse)
async def demo_start(
    body: DemoStartRequest,
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("admin")),
) -> DemoStatusResponse:
    data = await request.app.state.sim_client.start(
        scenario_name=body.scenario_name,
        speed_factor=body.speed_factor,
        seed=body.seed,
    )
    return DemoStatusResponse(**data)


@router.post("/demo/trigger-fair", response_model=DemoStatusResponse)
async def demo_trigger_fair(
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("admin")),
) -> DemoStatusResponse:
    data = await request.app.state.sim_client.trigger_fair()
    return DemoStatusResponse(**data)


@router.post("/demo/speed", response_model=DemoStatusResponse)
async def demo_speed(
    body: DemoSpeedRequest,
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("admin")),
) -> DemoStatusResponse:
    data = await request.app.state.sim_client.set_speed(body.speed_factor)
    return DemoStatusResponse(**data)


@router.post("/demo/reset", response_model=DemoStatusResponse)
async def demo_reset(
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("admin")),
) -> DemoStatusResponse:
    data = await request.app.state.sim_client.stop()
    request.app.state.state.clear_runtime()
    await asyncio.to_thread(request.app.state.db.reset_runtime_tables)
    return DemoStatusResponse(**data)
