"""5-term Crowd Pressure Index (CPI) updater per stop and per route."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any

import numpy as np

from backend.config import Constants
from backend.db import Database
from backend.ml.features import compute_five_term_cpi
from backend.state import CrowdSnapshotRecord, RuntimeState, format_iso_dt
from backend.ws import WebSocketManager


def compute_gini(sorted_waits: list[float]) -> float:
    n = len(sorted_waits)
    if n <= 1:
        return 0.0
    total = sum(sorted_waits)
    if total <= 0.0:
        return 0.0
    num = sum((2 * (i + 1) - n - 1) * w for i, w in enumerate(sorted_waits))
    return max(0.0, min(0.999999, num / (n * total)))


def compute_stop_snapshot(
    state: RuntimeState,
    stop_id: str,
    now_dt: datetime,
    constants: Constants,
) -> CrowdSnapshotRecord:
    """Compute a 5-term CPI CrowdSnapshotRecord for `stop_id` at `now_dt`."""
    with state.lock:
        active_reqs = [
            r
            for r in state.queue_requests.values()
            if r.stop_id == stop_id and r.status in {"waiting", "bypassed"} and r.created_at <= now_dt
        ]
        waiting = len(active_reqs)
        unserved = sum(1 for r in active_reqs if r.status == "bypassed" or r.bypass_count > 0)

        # Growth rate over sla.growth_window_sec (300 s)
        hist = state.crowd_history.get(stop_id)
        prev_waiting = 0
        if hist:
            target_t = now_dt - timedelta(seconds=constants.growth_window_sec)
            best_snap = None
            best_diff = float("inf")
            for snap in hist:
                diff = abs((snap.ts - target_t).total_seconds())
                if diff < best_diff and snap.ts <= now_dt:
                    best_diff = diff
                    best_snap = snap
            if best_snap is not None and best_snap.ts < now_dt:
                dt_min = max(1.0, (now_dt - best_snap.ts).total_seconds() / 60.0)
                growth_rate = max(0.0, (waiting - best_snap.waiting) / dt_min)
            else:
                growth_rate = max(0.0, (waiting - prev_waiting) / (constants.growth_window_sec / 60.0))
        else:
            growth_rate = 0.0

    # Available seats arriving within horizon_sec (900 s)
    etas = state.estimate_bus_etas_for_stop(stop_id)
    avail_seats_sum = sum(
        max(0, int(e["capacity"]) - int(e["onboard_count"]))
        for e in etas
        if int(e["eta_sec"]) <= constants.horizon_sec
    )
    if waiting == 0 and unserved == 0:
        return CrowdSnapshotRecord(
            stop_id=stop_id,
            ts=now_dt,
            waiting=0,
            unserved=0,
            growth_rate=0.0,
            cpi=0.0,
            wait_p95=0.0,
            avg_wait=0.0,
            max_wait=0.0,
            wait_gini=0.0,
        )

    waits = sorted(max(0.0, (now_dt - r.created_at).total_seconds()) for r in active_reqs)
    if waits:
        wait_p95 = float(np.percentile(waits, 95))
        avg_wait = float(sum(waits) / len(waits))
        max_wait = float(waits[-1])
        wait_gini = compute_gini(waits)
    else:
        wait_p95 = avg_wait = max_wait = wait_gini = 0.0

    cpi = compute_five_term_cpi(
        waiting=waiting,
        unserved=unserved,
        wait_p95=wait_p95,
        growth_rate=growth_rate,
        avail_seats_sum=avail_seats_sum,
        constants=constants,
    )

    return CrowdSnapshotRecord(
        stop_id=stop_id,
        ts=now_dt,
        waiting=waiting,
        unserved=unserved,
        growth_rate=round(growth_rate, 4),
        cpi=cpi,
        wait_p95=round(wait_p95, 2),
        avg_wait=round(avg_wait, 2),
        max_wait=round(max_wait, 2),
        wait_gini=round(wait_gini, 4),
    )


def compute_all_cpi_snapshots(
    state: RuntimeState,
    now_dt: datetime | None = None,
    persist_all: bool = False,
) -> tuple[list[CrowdSnapshotRecord], list[dict[str, Any]]]:
    """Compute latest CPI snapshots for active/observed stops and route-level summaries."""
    ts = now_dt or state.now()
    constants = state.constants

    with state.lock:
        candidate_stops = set(state.latest_crowd.keys()) | {
            r.stop_id for r in state.queue_requests.values() if r.status in {"waiting", "bypassed"}
        }
        if persist_all:
            candidate_stops |= set(state.stops.keys())
        elif not candidate_stops:
            candidate_stops = set(list(state.stops.keys())[:25])

    snapshots: list[CrowdSnapshotRecord] = []
    for sid in sorted(candidate_stops):
        if sid not in state.stops:
            continue
        snap = compute_stop_snapshot(state, sid, ts, constants)
        snapshots.append(snap)

    with state.lock:
        for snap in snapshots:
            state.latest_crowd[snap.stop_id] = snap
            state.crowd_history[snap.stop_id].append(snap)

        if snapshots and state.baseline_avg_cpi is None:
            non_zero = [s.cpi for s in snapshots if s.cpi > 0]
            if non_zero:
                state.baseline_avg_cpi = sum(non_zero) / len(non_zero)

        route_summaries: list[dict[str, Any]] = []
        for rid, route in sorted(state.routes.items()):
            sids = state.route_stop_ids.get(rid, set())
            snaps_r = [state.latest_crowd[s] for s in sids if s in state.latest_crowd]
            avg_cpi = round(sum(s.cpi for s in snaps_r) / len(snaps_r), 2) if snaps_r else 0.0
            max_cpi = round(max((s.cpi for s in snaps_r), default=0.0), 2)
            tot_wait = sum(s.waiting for s in snaps_r)
            tot_uns = sum(s.unserved for s in snaps_r)
            active_buses = sum(
                1
                for b in state.buses.values()
                if b.current_route_id == rid and b.status in {"active", "reassigned"}
            )
            summary = {
                "route_id": rid,
                "route_short_name": route.route_short_name,
                "avg_cpi": avg_cpi,
                "max_cpi": max_cpi,
                "total_waiting": tot_wait,
                "total_unserved": tot_uns,
                "active_buses": active_buses,
            }
            state.latest_route_cpi[rid] = summary
            route_summaries.append(summary)

    return snapshots, route_summaries


async def run_cpi_update_cycle(
    state: RuntimeState,
    db: Database,
    ws: WebSocketManager,
    now_dt: datetime | None = None,
    db_interval_sec: int = 30,
    db_cpi_threshold: float = 15.0,
) -> tuple[list[CrowdSnapshotRecord], list[dict[str, Any]]]:
    """Compute CPI per stop and route, persist throttled snapshots to DB, and broadcast live via WebSocket."""
    ts = now_dt or state.now()
    snapshots, route_summaries = compute_all_cpi_snapshots(state, now_dt=ts)

    # Throttle DB writes: only every `db_interval_sec` (e.g. 30s) and only for stops >= `db_cpi_threshold`
    to_persist: list[CrowdSnapshotRecord] = []
    with state.lock:
        for snap in snapshots:
            if snap.cpi < db_cpi_threshold:
                continue
            last_ts = state.last_db_snapshot_ts.get(snap.stop_id)
            if last_ts is None or (ts - last_ts).total_seconds() >= db_interval_sec:
                state.last_db_snapshot_ts[snap.stop_id] = ts
                to_persist.append(snap)
    if to_persist:
        await asyncio.to_thread(db.insert_crowd_snapshots, to_persist)

    ts_iso = format_iso_dt(ts)
    for snap in snapshots:
        if snap.waiting == 0 and snap.cpi == 0:
            continue
        with state.lock:
            reqs = [
                r
                for r in state.queue_requests.values()
                if r.stop_id == snap.stop_id and r.status in {"waiting", "bypassed"}
            ]
            prio_counts = {"general": 0, "senior": 0, "disabled": 0, "student": 0}
            for r in reqs:
                prio_counts[r.priority_class] = prio_counts.get(r.priority_class, 0) + 1
            routes_for_stop = {f"route:{rid}" for rid in state.stop_routes.get(snap.stop_id, set())}

        payload = {
            "stop_id": snap.stop_id,
            "ts": ts_iso,
            "waiting": snap.waiting,
            "unserved": snap.unserved,
            "growth_rate": snap.growth_rate,
            "cpi": snap.cpi,
            "wait_p95": snap.wait_p95,
            "avg_wait": snap.avg_wait,
            "max_wait": snap.max_wait,
            "wait_gini": snap.wait_gini,
            "priority_breakdown": prio_counts,
        }
        channels = {f"stop:{snap.stop_id}", "network:all"} | routes_for_stop
        await ws.broadcast("stop.crowd.updated", payload, channels=channels, ts=ts_iso)

    await ws.broadcast(
        "route.cpi.updated",
        {"ts": ts_iso, "routes": route_summaries},
        channels={"network:all"},
        ts=ts_iso,
    )
    return snapshots, route_summaries
