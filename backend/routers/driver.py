"""Driver endpoints (/driver/assignment, /driver/trips/current, /driver/boarding, /driver/dispatches/{id}/ack)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status

from backend.auth import AuthPrincipal, require_roles
from backend.models import (
    BusLiveStateOut,
    DispatchRecommendationOut,
    DriverAssignment,
    DriverBoardingRequest,
    DriverStopQueueSummaryOut,
    DriverTripContextOut,
    PriorityBreakdownOut,
)
from backend.state import RuntimeState, SensorCountRecord, format_iso_dt, parse_iso_dt

router = APIRouter(prefix="/driver", tags=["Driver"])


@router.get("/assignment", response_model=DriverAssignment)
def get_driver_assignment(
    request: Request,
    driver_id: str | None = None,
    principal: AuthPrincipal = Depends(require_roles("driver", "admin")),
) -> DriverAssignment:
    state: RuntimeState = request.app.state.state
    target_driver = driver_id if (principal.role == "admin" and driver_id) else principal.subject_id
    assignment = state.active_assignment_for_driver(target_driver)
    if assignment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active assignment found")
    return DriverAssignment(
        assignment_id=assignment.assignment_id,
        driver_id=assignment.driver_id,
        bus_id=assignment.bus_id,
        route_id=assignment.route_id,
        trip_id=assignment.trip_id,
        valid_from=format_iso_dt(assignment.valid_from),
        valid_to=format_iso_dt(assignment.valid_to) if assignment.valid_to else None,
    )


@router.get("/trips/current", response_model=DriverTripContextOut)
def get_driver_trip_context(
    request: Request,
    bus_id: str | None = None,
    principal: AuthPrincipal = Depends(require_roles("driver", "admin")),
) -> DriverTripContextOut:
    state: RuntimeState = request.app.state.state
    assignment = None
    if principal.role == "driver":
        assignment = state.active_assignment_for_driver(principal.subject_id)
        target_bus_id = assignment.bus_id if assignment else principal.bus_id
    else:
        if not bus_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="bus_id query param is required for admin")
        target_bus_id = bus_id

    if not target_bus_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver has no assigned bus")

    with state.lock:
        bus = state.buses.get(target_bus_id)
        if bus is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Bus {target_bus_id} not found")
        cap = max(1, bus.capacity)
        bus_out = BusLiveStateOut(
            bus_id=bus.bus_id,
            depot_id=bus.depot_id,
            current_route_id=bus.current_route_id,
            current_trip_id=bus.current_trip_id,
            capacity=cap,
            status=bus.status,  # type: ignore[arg-type]
            lat=bus.lat,
            lon=bus.lon,
            speed_kmh=bus.speed_kmh,
            heading_deg=bus.heading_deg,
            next_stop_id=bus.next_stop_id,
            onboard_count=bus.onboard_count,
            load_factor_pct=round((bus.onboard_count / cap) * 100.0, 2),
            ts=format_iso_dt(bus.ts) if bus.ts else None,
        )

        # Upcoming stops for assigned route (starting from bus.next_stop_id when available)
        route_id = assignment.route_id if assignment else bus.current_route_id
        upcoming: list[DriverStopQueueSummaryOut] = []
        if route_id:
            r_stops = state.route_stops.get(route_id, [])
            selected_stops = r_stops
            if bus.next_stop_id:
                match_pat = next(
                    (rs.pattern_id for rs in r_stops if rs.stop_id == bus.next_stop_id),
                    None,
                )
                if match_pat is not None:
                    pat_stops = [rs for rs in r_stops if rs.pattern_id == match_pat]
                    start_idx = next(
                        (i for i, rs in enumerate(pat_stops) if rs.stop_id == bus.next_stop_id),
                        0,
                    )
                    selected_stops = pat_stops[start_idx:]
            seen_sids: set[str] = set()
            for rs in selected_stops:
                if rs.stop_id in seen_sids:
                    continue
                seen_sids.add(rs.stop_id)
                reqs = [
                    r
                    for r in state.queue_requests.values()
                    if r.stop_id == rs.stop_id and r.status in {"waiting", "bypassed"}
                ]
                pb = {"general": 0, "senior": 0, "disabled": 0, "student": 0}
                for r in reqs:
                    pb[r.priority_class] = pb.get(r.priority_class, 0) + 1
                snap = state.latest_crowd.get(rs.stop_id)
                upcoming.append(
                    DriverStopQueueSummaryOut(
                        stop_id=rs.stop_id,
                        stop_name=rs.stop_name,
                        stop_sequence=rs.stop_sequence,
                        waiting=len(reqs),
                        cpi=snap.cpi if snap else 0.0,
                        priority_breakdown=PriorityBreakdownOut(**pb),
                    )
                )

        active_dispatches = [
            DispatchRecommendationOut(
                recommendation_id=rec.recommendation_id,
                route_id=rec.route_id,
                from_route_id=rec.from_route_id,
                depot_id=rec.depot_id,
                bus_id=rec.bus_id,
                bus_ids=rec.bus_ids,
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
            for rec in state.recommendations.values()
            if target_bus_id in (rec.bus_ids or [rec.bus_id]) and rec.status in {"approved", "executed"}
        ]

    asgn_out = (
        DriverAssignment(
            assignment_id=assignment.assignment_id,
            driver_id=assignment.driver_id,
            bus_id=assignment.bus_id,
            route_id=assignment.route_id,
            trip_id=assignment.trip_id,
            valid_from=format_iso_dt(assignment.valid_from),
            valid_to=format_iso_dt(assignment.valid_to) if assignment.valid_to else None,
        )
        if assignment
        else None
    )
    return DriverTripContextOut(
        bus=bus_out,
        assignment=asgn_out,
        upcoming_stops=upcoming[:20],
        active_dispatches=active_dispatches,
    )


@router.post("/boarding")
async def record_driver_boarding(
    body: DriverBoardingRequest,
    request: Request,
    principal: AuthPrincipal = Depends(require_roles("driver", "admin")),
) -> dict:
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    ws = request.app.state.ws

    if principal.role == "driver":
        asgn = state.active_assignment_for_driver(principal.subject_id)
        if asgn and asgn.bus_id != body.bus_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver not assigned to this bus")

    ts = parse_iso_dt(body.ts) if body.ts else state.now()
    sensor_id = str(uuid.uuid4())
    served_ids: list[str] = []
    updated_reqs = []

    with state.lock:
        bus = state.buses.get(body.bus_id)
        if bus is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Bus {body.bus_id} not found")
        bus.onboard_count = max(0, min(bus.capacity, bus.onboard_count - body.alighted + body.boarded))
        bus.ts = ts

        for rid in body.served_request_ids:
            req = state.queue_requests.get(rid)
            if req is not None and req.status in {"waiting", "bypassed"}:
                req.status = "served"
                req.served_at = ts
                req.served_by_bus_id = bus.bus_id
                served_ids.append(rid)
                updated_reqs.append(req)

        sc = SensorCountRecord(
            sensor_event_id=sensor_id,
            bus_id=bus.bus_id,
            stop_id=body.stop_id,
            route_id=bus.current_route_id,
            trip_id=bus.current_trip_id,
            boarded=body.boarded,
            alighted=body.alighted,
            ts=ts,
        )
        state.sensor_counts.append(sc)
        new_onboard = bus.onboard_count

    db.insert_sensor_counts([sc])
    if updated_reqs:
        db.upsert_queue_requests(updated_reqs)

    ts_iso = format_iso_dt(ts)
    await ws.broadcast(
        "sensor.count.recorded",
        {
            "sensor_event_id": sensor_id,
            "bus_id": body.bus_id,
            "stop_id": body.stop_id,
            "route_id": sc.route_id,
            "trip_id": sc.trip_id,
            "boarded": body.boarded,
            "alighted": body.alighted,
            "ts": ts_iso,
        },
        channels={f"bus:{body.bus_id}", "network:all"},
        ts=ts_iso,
    )
    return {
        "sensor_event_id": sensor_id,
        "served_request_ids": served_ids,
        "onboard_count": new_onboard,
    }


@router.post("/dispatches/{recommendation_id}/ack", response_model=DispatchRecommendationOut)
def ack_driver_dispatch(
    recommendation_id: str,
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("driver", "admin")),
) -> DispatchRecommendationOut:
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    with state.lock:
        rec = state.recommendations.get(recommendation_id)
        if rec is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recommendation not found")
        rec.status = "executed"
    db.update_recommendation_status(recommendation_id, "executed")
    return DispatchRecommendationOut(
        recommendation_id=rec.recommendation_id,
        route_id=rec.route_id,
        from_route_id=rec.from_route_id,
        depot_id=rec.depot_id,
        bus_id=rec.bus_id,
        bus_ids=rec.bus_ids,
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
