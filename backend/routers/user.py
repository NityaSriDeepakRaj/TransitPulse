"""Passenger / User endpoints (/queue-requests, /eta)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from backend.auth import AuthPrincipal, require_roles
from backend.models import BusArrivalEtaOut, CreateQueueRequest, QueueRequestView
from backend.state import QueueRequestRecord, RuntimeState, format_iso_dt

router = APIRouter(tags=["User"])


def _build_queue_view(state: RuntimeState, req: QueueRequestRecord) -> QueueRequestView:
    now_dt = state.now()
    ranks = state.compute_queue_ranks(req.stop_id, at_time=now_dt)
    score, rank = ranks.get(req.request_id, (state.priority_score(req, now_dt), None))
    wait_sec = round(max(0.0, (now_dt - req.created_at).total_seconds()), 1)
    etas = state.estimate_bus_etas_for_stop(req.stop_id)
    next_eta = etas[0]["eta_sec"] if etas else None
    return QueueRequestView(
        request_id=req.request_id,
        passenger_id=req.passenger_id,
        stop_id=req.stop_id,
        route_id=req.route_id,
        destination_stop_id=req.destination_stop_id,
        priority_class=req.priority_class,  # type: ignore[arg-type]
        status=req.status,  # type: ignore[arg-type]
        bypass_count=req.bypass_count,
        priority_score=score,
        queue_rank=rank if req.status in {"waiting", "bypassed"} else None,
        wait_sec=wait_sec,
        next_bus_eta_sec=next_eta,
        created_at=format_iso_dt(req.created_at),
        served_at=format_iso_dt(req.served_at) if req.served_at else None,
        served_by_bus_id=req.served_by_bus_id,
    )


@router.post("/queue-requests", response_model=QueueRequestView, status_code=status.HTTP_201_CREATED)
async def create_queue_request(
    body: CreateQueueRequest,
    request: Request,
    lat: float | None = None,
    lon: float | None = None,
    principal: AuthPrincipal = Depends(require_roles("user", "admin")),
) -> QueueRequestView:
    """Join a stop queue directly or via transient lat/lon snapped in memory (coordinates never stored)."""
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    ws = request.app.state.ws
    sim_client = request.app.state.sim_client

    stop_id = body.stop_id
    if not stop_id:
        if lat is None or lon is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Either stop_id or transient lat/lon query parameters must be provided",
            )
        snapped = state.snap_nearest_stop(lat, lon)
        if snapped is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No stop found to snap coordinates")
        stop_id = snapped.stop_id
    elif stop_id not in state.stops:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unknown stop_id: {stop_id}")

    if body.destination_stop_id and body.destination_stop_id not in state.stops:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown destination_stop_id: {body.destination_stop_id}",
        )

    passenger_id = body.passenger_id or (principal.subject_id if principal.role == "user" else str(uuid.uuid4()))
    now_dt = state.now()
    req_id = str(uuid.uuid4())
    req = QueueRequestRecord(
        request_id=req_id,
        passenger_id=passenger_id,
        stop_id=stop_id,
        route_id=body.route_id,
        destination_stop_id=body.destination_stop_id,
        priority_class=body.priority_class,
        status="waiting",
        bypass_count=0,
        created_at=now_dt,
    )

    with state.lock:
        state.passengers[passenger_id] = body.priority_class
        state.queue_requests[req_id] = req
    state.record_stop_arrival(stop_id, req_id, now_dt)

    db.upsert_queue_requests([req])

    # Forward real join to simulator service so real passengers enter the same stop queue as simulated riders
    await sim_client.submit_queue_request(
        {
            "request_id": req.request_id,
            "passenger_id": req.passenger_id,
            "stop_id": req.stop_id,
            "route_id": req.route_id,
            "destination_stop_id": req.destination_stop_id,
            "priority_class": req.priority_class,
            "created_at": format_iso_dt(req.created_at),
        }
    )

    view = _build_queue_view(state, req)
    await ws.broadcast(
        "queue.request.created",
        view.model_dump(),
        channels={f"request:{req.request_id}", f"stop:{req.stop_id}", "network:all"},
        ts=view.created_at,
    )
    return view


@router.get("/queue-requests/{request_id}", response_model=QueueRequestView)
def get_queue_request(
    request_id: str,
    request: Request,
    principal: AuthPrincipal = Depends(require_roles("user", "admin")),
) -> QueueRequestView:
    state: RuntimeState = request.app.state.state
    with state.lock:
        req = state.queue_requests.get(request_id)
    if req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Queue request not found")
    if principal.role == "user" and req.passenger_id and req.passenger_id != principal.subject_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot view another passenger's request")
    return _build_queue_view(state, req)


@router.delete("/queue-requests/{request_id}", response_model=QueueRequestView)
async def leave_queue_request(
    request_id: str,
    request: Request,
    principal: AuthPrincipal = Depends(require_roles("user", "admin")),
) -> QueueRequestView:
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    ws = request.app.state.ws
    sim_client = request.app.state.sim_client

    with state.lock:
        req = state.queue_requests.get(request_id)
        if req is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Queue request not found")
        if principal.role == "user" and req.passenger_id and req.passenger_id != principal.subject_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot cancel another passenger's request")
        if req.status in {"waiting", "bypassed"}:
            req.status = "cancelled"

    db.upsert_queue_requests([req])
    await sim_client.cancel_queue_request(req.request_id)

    view = _build_queue_view(state, req)
    await ws.broadcast(
        "queue.request.updated",
        view.model_dump(),
        channels={f"request:{req.request_id}", f"stop:{req.stop_id}", "network:all"},
    )
    return view


@router.get("/eta")
def get_stop_eta(
    request: Request,
    stop_id: str = Query(...),
    route_id: str | None = None,
    _principal: AuthPrincipal = Depends(require_roles("user", "admin")),
) -> dict:
    state: RuntimeState = request.app.state.state
    if stop_id not in state.stops:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Stop {stop_id} not found")
    arrivals = state.estimate_bus_etas_for_stop(stop_id)
    if route_id:
        arrivals = [a for a in arrivals if a["route_id"] == route_id]
    return {
        "stop_id": stop_id,
        "arrivals": [BusArrivalEtaOut(**a) for a in arrivals],
    }
