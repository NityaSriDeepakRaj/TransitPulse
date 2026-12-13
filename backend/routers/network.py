"""Shared network endpoints (/health, /routes, /stops, /buses)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from backend.auth import AuthPrincipal, require_roles
from backend.ml.forecaster import build_forecast_response
from backend.models import (
    BusLiveStateOut,
    BusStatus,
    CrowdSnapshotOut,
    EdgeOut,
    ForecastResponseOut,
    RouteDetailOut,
    RouteOut,
    RoutePatternOut,
    RouteStopOut,
    StopWithCrowdOut,
)
from backend.state import CrowdSnapshotRecord, RuntimeState, format_iso_dt, haversine_m

router = APIRouter(tags=["Network"])


def _snap_to_model(snap: CrowdSnapshotRecord | None) -> CrowdSnapshotOut | None:
    if snap is None:
        return None
    return CrowdSnapshotOut(
        stop_id=snap.stop_id,
        ts=format_iso_dt(snap.ts),
        waiting=snap.waiting,
        unserved=snap.unserved,
        growth_rate=snap.growth_rate,
        cpi=snap.cpi,
        wait_p95=snap.wait_p95,
        avg_wait=snap.avg_wait,
        max_wait=snap.max_wait,
        wait_gini=snap.wait_gini,
    )


@router.get("/health")
def health(request: Request) -> dict:
    db = request.app.state.db
    db_ok = db.ping() if db.pool is not None else False
    return {
        "status": "ok" if (db.pool is None or db_ok) else "degraded",
        "db_connected": db_ok,
        "ts": format_iso_dt(),
    }


@router.get("/routes")
def list_routes(
    request: Request,
    search: str | None = None,
    _principal: AuthPrincipal = Depends(require_roles("user", "driver", "admin")),
) -> dict[str, list[RouteOut]]:
    state: RuntimeState = request.app.state.state
    q = search.strip().lower() if search else None
    with state.lock:
        routes = list(state.routes.values())
    items = [
        RouteOut(
            route_id=r.route_id,
            agency_id=r.agency_id,
            route_short_name=r.route_short_name,
            route_long_name=r.route_long_name,
            route_desc=r.route_desc,
            route_type=r.route_type,
        )
        for r in sorted(routes, key=lambda x: x.route_short_name)
        if q is None or q in r.route_short_name.lower() or q in r.route_long_name.lower()
    ]
    return {"items": items}


@router.get("/routes/{route_id}", response_model=RouteDetailOut)
def get_route_detail(
    route_id: str,
    request: Request,
    pattern_id: str | None = None,
    _principal: AuthPrincipal = Depends(require_roles("user", "driver", "admin")),
) -> RouteDetailOut:
    state: RuntimeState = request.app.state.state
    with state.lock:
        r = state.routes.get(route_id)
        if r is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Route {route_id} not found")
        pats = [p for p in state.patterns.values() if p.route_id == route_id]
        stops = [
            s
            for s in state.route_stops.get(route_id, [])
            if pattern_id is None or s.pattern_id == pattern_id
        ]
        edges = list(state.edges.get(route_id, []))

    return RouteDetailOut(
        route_id=r.route_id,
        agency_id=r.agency_id,
        route_short_name=r.route_short_name,
        route_long_name=r.route_long_name,
        route_desc=r.route_desc,
        route_type=r.route_type,
        patterns=[
            RoutePatternOut(pattern_id=p.pattern_id, route_id=p.route_id, direction_id=p.direction_id, n_trips=p.n_trips)
            for p in sorted(pats, key=lambda x: x.pattern_id)
        ],
        stops=[
            RouteStopOut(
                route_id=s.route_id,
                pattern_id=s.pattern_id,
                stop_id=s.stop_id,
                stop_sequence=s.stop_sequence,
                stop_name=s.stop_name,
                stop_lat=s.stop_lat,
                stop_lon=s.stop_lon,
            )
            for s in stops
        ],
        edges=[
            EdgeOut(route_id=e.route_id, from_stop=e.from_stop, to_stop=e.to_stop, dist_m=e.dist_m)
            for e in edges
        ],
    )


@router.get("/stops")
def list_stops(
    request: Request,
    search: str | None = None,
    ward_key: str | None = None,
    route_id: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    radius_m: float = Query(default=1000.0, ge=10.0),
    _principal: AuthPrincipal = Depends(require_roles("user", "driver", "admin")),
) -> dict[str, list[StopWithCrowdOut]]:
    """List stops or transiently snap lat/lon in memory without ever persisting or logging coordinates."""
    state: RuntimeState = request.app.state.state
    q = search.strip().lower() if search else None
    with state.lock:
        allowed_by_route = state.route_stop_ids.get(route_id) if route_id else None
        candidates = []
        for s in state.stops.values():
            if ward_key and s.ward_key != ward_key:
                continue
            if allowed_by_route is not None and s.stop_id not in allowed_by_route:
                continue
            if q and q not in s.stop_name.lower() and q not in s.stop_id.lower():
                continue
            dist = None
            if lat is not None and lon is not None:
                dist = haversine_m(lat, lon, s.stop_lat, s.stop_lon)
                if dist > radius_m:
                    continue
            candidates.append((dist if dist is not None else 0.0, s, state.latest_crowd.get(s.stop_id)))

    if lat is not None and lon is not None:
        candidates.sort(key=lambda item: (item[0], item[1].stop_name))
    else:
        candidates.sort(key=lambda item: item[1].stop_name)

    items = [
        StopWithCrowdOut(
            stop_id=s.stop_id,
            stop_code=s.stop_code,
            stop_name=s.stop_name,
            stop_lat=s.stop_lat,
            stop_lon=s.stop_lon,
            ward=s.ward,
            ward_key=s.ward_key,
            outside_wards=s.outside_wards,
            n_routes=s.n_routes,
            w_ward=s.w_ward,
            w_ward_routes=s.w_ward_routes,
            latest_crowd=_snap_to_model(snap),
        )
        for _, s, snap in candidates
    ]
    return {"items": items}


@router.get("/stops/{stop_id}/crowd")
def get_stop_crowd(
    stop_id: str,
    request: Request,
    window_minutes: int = Query(default=60, ge=5, le=1440),
    _principal: AuthPrincipal = Depends(require_roles("user", "driver", "admin")),
) -> dict:
    state: RuntimeState = request.app.state.state
    with state.lock:
        if stop_id not in state.stops:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Stop {stop_id} not found")
        latest = state.latest_crowd.get(stop_id)
        hist = list(state.crowd_history.get(stop_id, []))

    if latest is None:
        latest = CrowdSnapshotRecord(
            stop_id=stop_id,
            ts=state.now(),
            waiting=0,
            unserved=0,
            growth_rate=0.0,
            cpi=0.0,
            wait_p95=0.0,
            avg_wait=0.0,
            max_wait=0.0,
            wait_gini=0.0,
        )

    return {
        "stop_id": stop_id,
        "current": _snap_to_model(latest),
        "history": [_snap_to_model(h) for h in hist[-window_minutes:]],
    }


@router.get("/stops/{stop_id}/forecast", response_model=ForecastResponseOut)
def get_stop_forecast(
    stop_id: str,
    request: Request,
    window_minutes: int = Query(default=30, ge=5, le=180),
    _principal: AuthPrincipal = Depends(require_roles("user", "driver", "admin")),
) -> ForecastResponseOut:
    state: RuntimeState = request.app.state.state
    hook = request.app.state.forecast_hook
    try:
        payload = build_forecast_response(
            state=state,
            hook=hook,
            stop_id=stop_id,
            window_minutes=window_minutes,
        )
    except KeyError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Stop {stop_id} not found")
    return ForecastResponseOut(**payload)


@router.get("/buses")
def list_buses(
    request: Request,
    route_id: str | None = None,
    bus_status: BusStatus | None = Query(default=None, alias="status"),
    _principal: AuthPrincipal = Depends(require_roles("user", "driver", "admin")),
) -> dict[str, list[BusLiveStateOut]]:
    state: RuntimeState = request.app.state.state
    with state.lock:
        buses = list(state.buses.values())
    items = []
    for b in sorted(buses, key=lambda x: x.bus_id):
        if route_id and b.current_route_id != route_id:
            continue
        if bus_status and b.status != bus_status:
            continue
        cap = max(1, b.capacity)
        items.append(
            BusLiveStateOut(
                bus_id=b.bus_id,
                depot_id=b.depot_id,
                current_route_id=b.current_route_id,
                current_trip_id=b.current_trip_id,
                capacity=cap,
                status=b.status,  # type: ignore[arg-type]
                lat=b.lat,
                lon=b.lon,
                speed_kmh=b.speed_kmh,
                heading_deg=b.heading_deg,
                next_stop_id=b.next_stop_id,
                onboard_count=b.onboard_count,
                load_factor_pct=round((b.onboard_count / cap) * 100.0, 2),
                ts=format_iso_dt(b.ts) if b.ts else None,
            )
        )
    return {"items": items}


@router.get("/buses/{bus_id}", response_model=BusLiveStateOut)
def get_bus(
    bus_id: str,
    request: Request,
    _principal: AuthPrincipal = Depends(require_roles("user", "driver", "admin")),
) -> BusLiveStateOut:
    state: RuntimeState = request.app.state.state
    with state.lock:
        b = state.buses.get(bus_id)
        if b is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Bus {bus_id} not found")
        cap = max(1, b.capacity)
        return BusLiveStateOut(
            bus_id=b.bus_id,
            depot_id=b.depot_id,
            current_route_id=b.current_route_id,
            current_trip_id=b.current_trip_id,
            capacity=cap,
            status=b.status,  # type: ignore[arg-type]
            lat=b.lat,
            lon=b.lon,
            speed_kmh=b.speed_kmh,
            heading_deg=b.heading_deg,
            next_stop_id=b.next_stop_id,
            onboard_count=b.onboard_count,
            load_factor_pct=round((b.onboard_count / cap) * 100.0, 2),
            ts=format_iso_dt(b.ts) if b.ts else None,
        )
