"""Grouped dispatch recommender with forecast hook interface (Phase 3)."""

from __future__ import annotations

import asyncio
import uuid
from abc import abstractmethod
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from backend.config import Constants
from backend.db import Database
from backend.ml.hook_base import CurrentTrendForecastHook, ForecastHook
from backend.state import DispatchRecommendationRecord, RuntimeState, format_iso_dt, haversine_m
from backend.ws import WebSocketManager

MAX_PENDING_RECOMMENDATIONS = 3
BULL_TEMPLE_LAT = 12.9427
BULL_TEMPLE_LON = 77.5678


def _zone_label_for_stops(state: RuntimeState, stop_ids: list[str], route_long_name: str) -> str:
    """Derive a concise area/zone label from the top hotspot stops (never an arbitrary terminal stop)."""
    focus_ids = stop_ids[:3] or stop_ids
    for sid in focus_ids:
        st = state.stops.get(sid)
        if st is None:
            continue
        if haversine_m(st.stop_lat, st.stop_lon, BULL_TEMPLE_LAT, BULL_TEMPLE_LON) <= 2000.0:
            return "Basavanagudi"

    wards = [state.stops[s].ward for s in focus_ids if s in state.stops and state.stops[s].ward]
    if wards:
        counts: dict[str, int] = defaultdict(int)
        for w in wards:
            counts[w] += 1
        return max(wards, key=lambda w: (counts[w], w == wards[0]))

    known_areas = (
        ("Majestic", ("majestic", "kempegowda")),
        ("Silk Board", ("silk board",)),
        ("KR Market", ("kr market", "k.r. market")),
        ("Shivajinagara", ("shivajinagara", "shivajinagar")),
        ("Banashankari", ("banashankari",)),
        ("Jayanagara", ("jayanagar",)),
        ("ITPL / Whitefield", ("itpl", "whitefield")),
    )
    for sid in focus_ids:
        st = state.stops.get(sid)
        if not st:
            continue
        lname = st.stop_name.lower()
        for area, keys in known_areas:
            if any(k in lname for k in keys):
                return area

    if "⇔" in route_long_name:
        return route_long_name.split("⇔")[0].strip()
    return route_long_name[:32]


def generate_grouped_recommendations(
    state: RuntimeState,
    forecast_hook: ForecastHook | None = None,
    now_dt: datetime | None = None,
    min_target_cpi: float = 25.0,
    min_pressure_ratio: float = 1.5,
) -> list[DispatchRecommendationRecord]:
    """Generate grouped 'move N buses from route X to zone Y' recommendations, capped at 3 pending."""
    hook = forecast_hook or CurrentTrendForecastHook()
    ts = now_dt or state.now()
    constants: Constants = state.constants

    with state.lock:
        # Expire stale pending recommendations
        active_pending: list[DispatchRecommendationRecord] = []
        for rec in state.recommendations.values():
            if rec.status == "pending":
                if rec.expires_at is not None and rec.expires_at <= ts:
                    rec.status = "expired"
                else:
                    active_pending.append(rec)

        slots_available = max(0, MAX_PENDING_RECOMMENDATIONS - len(active_pending))
        if slots_available == 0:
            return []

        existing_pairs = {(r.from_route_id, r.route_id) for r in active_pending}
        reserved_buses = {
            bid
            for r in active_pending
            for bid in (r.bus_ids or [r.bus_id])
        }
        reserved_from_route: dict[str, int] = defaultdict(int)
        for r in active_pending:
            if r.from_route_id:
                reserved_from_route[r.from_route_id] += len(r.bus_ids or [r.bus_id])

        # 1. Score every route/pattern using current CPI + forecast hook
        route_pressure: dict[str, float] = {}
        route_bus_counts: dict[str, int] = defaultdict(int)
        for bus in state.buses.values():
            if bus.current_route_id and bus.status in {"active", "reassigned"}:
                route_bus_counts[bus.current_route_id] += 1

        target_candidates: list[tuple[float, float, str, str, list[str], int, float]] = []
        pred_cache: dict[str, float] = {}
        has_state_hook = hasattr(hook, "predict_stop_with_state")
        for rid, route in state.routes.items():
            if state.buses and route_bus_counts.get(rid, 0) <= 0:
                continue
            sids = list(state.route_stop_ids.get(rid, set()))
            if not sids:
                continue
            stop_scores: list[tuple[float, str, int, float]] = []
            for sid in sids:
                snap = state.latest_crowd.get(sid)
                if snap is None:
                    continue
                if sid in pred_cache:
                    pred_cpi = pred_cache[sid]
                else:
                    if has_state_hook:
                        pred_cpi, _ = hook.predict_stop_with_state(
                            state,
                            sid,
                            now_dt=ts,
                            horizon_min=15,
                            current_cpi_override=snap.cpi,
                            growth_rate_override=snap.growth_rate,
                            include_contrib=False,
                        )
                    else:
                        pred_cpi = hook.predict_stop_cpi(sid, snap.cpi, snap.growth_rate, horizon_min=15)
                    pred_cache[sid] = pred_cpi
                if pred_cpi > 0 or snap.waiting > 0:
                    stop_scores.append((pred_cpi, sid, snap.waiting, snap.wait_p95))

            if not stop_scores:
                route_pressure[rid] = 0.0
                continue

            stop_scores.sort(key=lambda x: (-x[0], -x[2], x[1]))
            top_stops = stop_scores[:5]
            avg_top_cpi = sum(x[0] for x in top_stops) / len(top_stops)
            max_cpi = top_stops[0][0]
            max_stop_waiting = max(x[2] for x in stop_scores)
            route_pressure[rid] = round(avg_top_cpi, 2)

            total_waiting = sum(x[2] for x in stop_scores)
            max_wait_p95 = max(x[3] for x in stop_scores)
            if max_cpi >= min_target_cpi or max_stop_waiting >= 18:
                # Pick dominant pattern for target route
                pat_id = next(
                    (
                        p.pattern_id
                        for p in sorted(state.patterns.values(), key=lambda x: (-x.n_trips, x.pattern_id))
                        if p.route_id == rid
                    ),
                    None,
                )
                if pat_id is not None:
                    hot_stop_ids = [x[1] for x in top_stops]
                    target_candidates.append(
                        (max_cpi, avg_top_cpi, rid, pat_id, hot_stop_ids, total_waiting, max_wait_p95)
                    )

        if not target_candidates:
            return []

        target_candidates.sort(key=lambda item: (-item[0], -item[5], item[2]))

        # 2. Gather eligible donor buses respecting min_buses_per_route and cooldown
        # Check how many spare buses each route currently has above min_buses_per_route
        route_spare_left: dict[str, int] = {
            rid: max(0, cnt - constants.min_buses_per_route - reserved_from_route.get(rid, 0))
            for rid, cnt in route_bus_counts.items()
        }
        eligible_donors = []
        for bus in sorted(state.buses.values(), key=lambda b: b.bus_id):
            rid = bus.current_route_id
            if not rid or bus.status not in {"active", "reassigned"}:
                continue
            if bus.bus_id in reserved_buses:
                continue
            if route_spare_left.get(rid, 0) <= 0:
                continue
            if bus.cooldown_until is not None and bus.cooldown_until > ts:
                continue
            eligible_donors.append(bus)

        if not eligible_donors:
            return []

        active_driver_buses = {
            a.bus_id for a in state.driver_assignments.values() if a.valid_to is None
        }

        created: list[DispatchRecommendationRecord] = []
        used_buses: set[str] = set()

        for max_cpi, avg_top_cpi, to_rid, to_pat_id, hot_stop_ids, total_waiting, max_wait_p95 in target_candidates:
            if len(created) >= slots_available:
                break

            to_route = state.routes[to_rid]
            pat_stops = state.pattern_stops.get(to_pat_id, [])
            if pat_stops:
                t_lat, t_lon = pat_stops[0].stop_lat, pat_stops[0].stop_lon
            else:
                st0 = state.stops[hot_stop_ids[0]]
                t_lat, t_lon = st0.stop_lat, st0.stop_lon

            # Group eligible donors by donor route_id (move N buses from route X -> zone Y)
            donors_by_route: dict[str, list[tuple[int, Any]]] = defaultdict(list)
            for b in eligible_donors:
                if b.bus_id in used_buses or b.current_route_id == to_rid:
                    continue
                from_rid = b.current_route_id
                assert from_rid is not None
                if route_spare_left.get(from_rid, 0) <= 0:
                    continue
                if (from_rid, to_rid) in existing_pairs:
                    continue
                if route_pressure.get(from_rid, 0.0) * min_pressure_ratio >= max(max_cpi, 1.0):
                    continue
                if b.lat is not None and b.lon is not None:
                    dist_km = haversine_m(b.lat, b.lon, t_lat, t_lon) / 1000.0
                    dh_sec = max(
                        constants.min_deadhead_sec,
                        int(round((dist_km / constants.deadhead_speed_kmh) * 3600.0)),
                    )
                else:
                    dh_sec = max(constants.min_deadhead_sec, 300)
                if dh_sec <= constants.max_headway_sec:
                    donors_by_route[from_rid].append((dh_sec, b))

            if not donors_by_route:
                continue

            # Desired buses N based on waiting demand & CPI pressure (2-4 buses when pressure justifies it)
            demand_buses = max(1, (total_waiting + 24) // constants.default_bus_capacity + 1)
            if max_cpi >= 40.0 or total_waiting >= 50:
                demand_buses = max(demand_buses, 3 if (max_cpi >= 60.0 or total_waiting >= 100) else 2)
            needed_buses = max(1, min(constants.max_moves_per_interval, demand_buses))

            def _donor_rank(fr: str) -> tuple[int, float, int, int, int, str]:
                avail = min(route_spare_left.get(fr, 0), len(donors_by_route[fr]))
                can_multi = 0 if (needed_buses == 1 or avail >= min(needed_buses, 2)) else 1
                has_drv = 0 if any((b.driver_id or b.bus_id in active_driver_buses) for _, b in donors_by_route[fr]) else 1
                min_dh = min(dh for dh, _ in donors_by_route[fr])
                return (can_multi, round(route_pressure.get(fr, 0.0), 1), has_drv, -avail, min_dh, fr)

            best_from_rid = min(donors_by_route.keys(), key=_donor_rank)
            donor_list = sorted(
                donors_by_route[best_from_rid],
                key=lambda item: (
                    0 if (item[1].driver_id or item[1].bus_id in active_driver_buses) else 1,
                    item[0],
                    item[1].bus_id,
                ),
            )

            max_from_donor = min(route_spare_left.get(best_from_rid, 0), len(donor_list), needed_buses)
            if max_from_donor <= 0:
                continue

            chosen = donor_list[:max_from_donor]
            chosen_buses = [b for _, b in chosen]
            avg_dh_sec = int(round(sum(dh for dh, _ in chosen) / len(chosen)))
            for b in chosen_buses:
                used_buses.add(b.bus_id)
            route_spare_left[best_from_rid] -= len(chosen_buses)
            existing_pairs.add((best_from_rid, to_rid))

            from_route = state.routes.get(best_from_rid)
            from_short = from_route.route_short_name if from_route else best_from_rid
            zone_name = _zone_label_for_stops(state, hot_stop_ids, to_route.route_long_name)
            hotspot_stop = (
                state.stops[hot_stop_ids[0]].stop_name
                if hot_stop_ids and hot_stop_ids[0] in state.stops
                else zone_name
            )

            # Score components from contracts/metrics.md
            target_cpi_norm = round(min(1.0, max(0.0, max_cpi / 100.0)), 4)
            headway_gap_norm = round(min(1.0, max(0.0, max_wait_p95 / float(constants.horizon_sec))), 4)
            eta_proximity_norm = round(max(0.0, 1.0 - (avg_dh_sec / float(constants.max_headway_sec))), 4)
            donor_slack_norm = round(
                min(1.0, max(0.0, 1.0 - (route_pressure.get(best_from_rid, 0.0) / max(max_cpi, 1.0)))),
                4,
            )

            sw = constants.dispatch_score_weights
            score = round(
                100.0
                * (
                    sw["target_cpi_norm"] * target_cpi_norm
                    + sw["headway_gap_norm"] * headway_gap_norm
                    + sw["eta_proximity_norm"] * eta_proximity_norm
                    + sw["donor_slack_norm"] * donor_slack_norm
                ),
                2,
            )

            relieved = min(total_waiting, len(chosen_buses) * constants.default_bus_capacity)
            crowd_red_pct = round(min(60.0, (relieved / max(1, total_waiting)) * 45.0), 2)
            cpi_delta = round(-min(max_cpi, (crowd_red_pct / 100.0) * max_cpi), 2)
            wait_red_sec = round(min(600.0, max(60.0, max_wait_p95 * 0.30)), 1)

            n_buses = len(chosen_buses)
            bus_word = "bus" if n_buses == 1 else "buses"
            summary_str = f"Move {n_buses} {bus_word} from route {from_short} to {zone_name} ({to_route.route_short_name})"
            drivers_clause = ""
            if has_state_hook and hot_stop_ids:
                hot_snap = state.latest_crowd.get(hot_stop_ids[0])
                _, drivers = hook.predict_stop_with_state(
                    state,
                    hot_stop_ids[0],
                    now_dt=ts,
                    horizon_min=15,
                    current_cpi_override=hot_snap.cpi if hot_snap else None,
                    growth_rate_override=hot_snap.growth_rate if hot_snap else None,
                    include_contrib=True,
                )
                if drivers:
                    drivers_clause = f" Top drivers (+15m): {', '.join(drivers)}."
            reason_str = (
                f"{zone_name} hotspot ({hotspot_stop}, route {to_route.route_short_name}) projected CPI {max_cpi:.1f} with "
                f"{total_waiting} waiting; donor route {from_short} has low CPI "
                f"{route_pressure.get(best_from_rid, 0.0):.1f} and {route_spare_left[best_from_rid] + n_buses} spare above min service."
                f"{drivers_clause}"
            )

            constraints_checked = {
                "min_service": True,
                "min_buses_remaining_on_donor": route_bus_counts[best_from_rid] - n_buses,
                "max_headway": True,
                "deadhead": True,
                "avg_deadhead_sec": avg_dh_sec,
                "cooldown": True,
            }

            rec = DispatchRecommendationRecord(
                recommendation_id=str(uuid.uuid4()),
                route_id=to_rid,
                from_route_id=best_from_rid,
                depot_id=chosen_buses[0].depot_id,
                bus_id=chosen_buses[0].bus_id,
                bus_ids=[b.bus_id for b in chosen_buses],
                bus_count=n_buses,
                to_pattern_id=to_pat_id,
                zone_name=zone_name,
                summary=summary_str,
                reason=reason_str,
                constraints_checked=constraints_checked,
                forecast_hook_used=hook.name,
                score=score,
                score_breakdown={
                    "target_cpi_norm": target_cpi_norm,
                    "headway_gap_norm": headway_gap_norm,
                    "eta_proximity_norm": eta_proximity_norm,
                    "donor_slack_norm": donor_slack_norm,
                },
                expected_impact={
                    "expected_cpi_delta": cpi_delta,
                    "expected_crowd_reduction_pct": crowd_red_pct,
                    "expected_wait_reduction_sec": wait_red_sec,
                    "passengers_relieved": relieved,
                },
                status="pending",
                created_at=ts,
                expires_at=ts + timedelta(seconds=constants.recommendation_ttl_sec),
            )
            state.recommendations[rec.recommendation_id] = rec
            created.append(rec)

    return created


async def run_recommender_cycle(
    state: RuntimeState,
    db: Database,
    ws: WebSocketManager,
    forecast_hook: ForecastHook | None = None,
    now_dt: datetime | None = None,
) -> list[DispatchRecommendationRecord]:
    recs = generate_grouped_recommendations(state, forecast_hook=forecast_hook, now_dt=now_dt)
    if recs:
        await asyncio.to_thread(db.save_recommendations, recs)
        for rec in recs:
            ts_iso = format_iso_dt(rec.created_at)
            await ws.broadcast(
                "dispatch.recommended",
                {
                    "recommendation_id": rec.recommendation_id,
                    "route_id": rec.route_id,
                    "from_route_id": rec.from_route_id,
                    "depot_id": rec.depot_id,
                    "bus_id": rec.bus_id,
                    "bus_ids": rec.bus_ids,
                    "bus_count": rec.bus_count,
                    "to_pattern_id": rec.to_pattern_id,
                    "zone_name": rec.zone_name,
                    "summary": rec.summary,
                    "reason": rec.reason,
                    "constraints_checked": rec.constraints_checked,
                    "forecast_hook_used": rec.forecast_hook_used,
                    "score": rec.score,
                    "score_breakdown": rec.score_breakdown,
                    "expected_impact": rec.expected_impact,
                    "status": rec.status,
                    "created_at": ts_iso,
                    "expires_at": format_iso_dt(rec.expires_at) if rec.expires_at else None,
                },
                channels={"network:all"},
                ts=ts_iso,
            )
    return recs
