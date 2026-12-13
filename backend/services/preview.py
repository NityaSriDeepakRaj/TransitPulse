"""Digital twin recommendation impact preview service with caching and LightGBM fallback."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from typing import Any

import numpy as np

from backend.ml.features import FEATURE_NAMES, HORIZONS_MIN, extract_live_stop_features
from backend.ml.forecaster import LightGBMForecastHook
from backend.ml.hook_base import ForecastHook
from backend.services.sim_client import (
    SimulatorClient,
    SimulatorPreviewTimeoutError,
    SimulatorPreviewUnavailableError,
)
from backend.state import DispatchRecommendationRecord, RuntimeState, haversine_m

BULL_TEMPLE_LAT = 12.9427
BULL_TEMPLE_LON = 77.5678


def _resolve_focus_stops_for_rec(state: RuntimeState, rec: DispatchRecommendationRecord) -> list[str]:
    with state.lock:
        route_stops = list(state.route_stop_ids.get(rec.route_id, set()))
        if not route_stops:
            route_stops = list(state.latest_crowd.keys())[:20]
        if rec.zone_name and "basavanagudi" in rec.zone_name.lower():
            bt_stops = [
                sid
                for sid in route_stops
                if sid in state.stops
                and haversine_m(state.stops[sid].stop_lat, state.stops[sid].stop_lon, BULL_TEMPLE_LAT, BULL_TEMPLE_LON)
                <= 2000.0
            ]
            if bt_stops:
                return sorted(bt_stops)
        return sorted(route_stops)


def _interpolate_horizon_curve(anchors: dict[int, float], step_min: int = 2, horizon_min: int = 30) -> list[float]:
    xs = sorted(anchors.keys())
    ys = [anchors[x] for x in xs]
    out: list[float] = []
    for m in range(0, horizon_min + 1, step_min):
        out.append(float(np.interp(m, xs, ys)))
    return out


def build_forecast_fallback_preview(
    state: RuntimeState,
    hook: ForecastHook,
    rec: DispatchRecommendationRecord,
    focus_stop_ids: list[str],
    warning: str | None = None,
) -> dict[str, Any]:
    """Compute a 30-min forecast-based counterfactual using LightGBMForecastHook with/without capacity bump."""
    now_dt = state.now()
    cap_per_bus = state.constants.default_bus_capacity
    n_buses = max(1, rec.bus_count or len(rec.bus_ids) or 1)
    capacity_bump = n_buses * cap_per_bus

    with state.lock:
        total_buses = len(state.buses)
        snaps = [state.latest_crowd[sid] for sid in focus_stop_ids if sid in state.latest_crowd]
        cur_cpi = float(sum(s.cpi for s in snaps) / len(snaps)) if snaps else 20.0
        cur_waiting = int(sum(s.waiting for s in snaps))
        cur_unserved = int(sum(s.unserved for s in snaps))
        waits = [float(s.avg_wait) for s in snaps if s.avg_wait is not None]
        cur_wait = float(sum(waits) / len(waits)) if waits else 240.0
        cur_gr = float(sum(s.growth_rate for s in snaps) / len(snaps)) if snaps else 0.0

    # Compute LightGBM forecasts at +5/+10/+15/+30m without vs with capacity bump
    no_act_anchors: dict[int, float] = {0: round(cur_cpi, 2)}
    with_move_anchors: dict[int, float] = {0: round(cur_cpi, 2)}

    if isinstance(hook, LightGBMForecastHook) and not hook.using_fallback and focus_stop_ids:
        idx_seats = FEATURE_NAMES.index("available_seats")
        idx_load = FEATURE_NAMES.index("bus_load_mean_pct")
        idx_wait_p95 = FEATURE_NAMES.index("wait_p95_sec")
        idx_q = FEATURE_NAMES.index("queue_size")
        idx_uns = FEATURE_NAMES.index("unserved_count")

        feats_base = np.vstack([extract_live_stop_features(state, sid, now_dt=now_dt) for sid in focus_stop_ids])
        feats_bump = feats_base.copy()
        per_stop_bump = capacity_bump / max(1.0, len(focus_stop_ids) * 0.35)
        feats_bump[:, idx_seats] = feats_bump[:, idx_seats] + per_stop_bump
        feats_bump[:, idx_load] = np.clip(feats_bump[:, idx_load] * 0.78, 0.0, 100.0)
        feats_bump[:, idx_q] = np.maximum(0.0, feats_bump[:, idx_q] - per_stop_bump * 0.35)
        feats_bump[:, idx_uns] = np.maximum(0.0, feats_bump[:, idx_uns] - per_stop_bump * 0.25)
        feats_bump[:, idx_wait_p95] = feats_bump[:, idx_wait_p95] * 0.82

        for h in HORIZONS_MIN:
            pred_base = float(np.mean(hook.predict_batch_cpi(feats_base, horizon_min=h)))
            pred_bump = float(np.mean(hook.predict_batch_cpi(feats_bump, horizon_min=h)))
            # Ensure capacity bump reflects physical relief if booster is flat on small queues
            relief = min(pred_base * 0.35, (capacity_bump / max(50.0, cur_waiting + 50.0)) * 18.0 * (h / 15.0))
            no_act_anchors[h] = round(min(100.0, max(0.0, pred_base)), 2)
            with_move_anchors[h] = round(min(no_act_anchors[h], max(0.0, min(pred_bump, pred_base - relief))), 2)
    else:
        for h in HORIZONS_MIN:
            base_pred = hook.predict_stop_cpi(focus_stop_ids[0] if focus_stop_ids else "zone", cur_cpi, cur_gr, horizon_min=h)
            relief = min(base_pred * 0.4, (capacity_bump / max(50.0, cur_waiting + 50.0)) * 18.0 * (h / 15.0))
            no_act_anchors[h] = round(base_pred, 2)
            with_move_anchors[h] = round(max(0.0, base_pred - relief), 2)

    no_act_cpis = _interpolate_horizon_curve(no_act_anchors, step_min=2, horizon_min=30)
    with_move_cpis = _interpolate_horizon_curve(with_move_anchors, step_min=2, horizon_min=30)

    series: list[dict[str, Any]] = []
    for idx, off_min in enumerate(range(0, 31, 2)):
        c_a = no_act_cpis[idx]
        c_b = with_move_cpis[idx]
        scale_a = (c_a / cur_cpi) if cur_cpi > 1.0 else (1.0 + 0.01 * off_min)
        scale_b = (c_b / cur_cpi) if cur_cpi > 1.0 else max(0.5, scale_a - 0.015 * off_min)
        wait_a = round(max(30.0, cur_wait * (0.35 + 0.65 * scale_a)), 1)
        wait_b = round(max(25.0, cur_wait * (0.35 + 0.65 * scale_b)), 1)
        waiting_a = max(0, int(round(cur_waiting * scale_a)))
        waiting_b = max(0, int(round(min(waiting_a, cur_waiting * scale_b))))
        uns_a = max(0, int(round(cur_unserved * scale_a + max(0.0, c_a - 45.0) * 0.15 * (off_min / 10.0))))
        uns_b = max(0, int(round(min(uns_a, cur_unserved * scale_b))))
        series.append(
            {
                "offset_min": off_min,
                "no_action_cpi": round(c_a, 2),
                "with_move_cpi": round(c_b, 2),
                "no_action_wait_sec": wait_a,
                "with_move_wait_sec": wait_b,
                "no_action_waiting": waiting_a,
                "with_move_waiting": waiting_b,
                "no_action_unserved": uns_a,
                "with_move_unserved": uns_b,
            }
        )

    end_p = series[-1]
    a_wait = float(end_p["no_action_wait_sec"])
    b_wait = float(end_p["with_move_wait_sec"])
    avg_wait_delta_pct = round(((b_wait - a_wait) / a_wait) * 100.0, 1) if a_wait > 0 else 0.0

    return {
        "recommendation_id": rec.recommendation_id,
        "estimate_mode": "forecast_fallback",
        "estimate_label": "forecast-based estimate",
        "cached": False,
        "horizon_min": 30,
        "sample_interval_min": 2,
        "focus_zone_label": rec.zone_name or rec.route_id,
        "focus_stop_count": len(focus_stop_ids),
        "series": series,
        "summary": {
            "avg_wait_delta_pct": avg_wait_delta_pct,
            "waiting_now_delta": int(end_p["with_move_waiting"]) - int(end_p["no_action_waiting"]),
            "unserved_delta": int(end_p["with_move_unserved"]) - int(end_p["no_action_unserved"]),
            "cpi_delta": round(float(end_p["with_move_cpi"]) - float(end_p["no_action_cpi"]), 2),
            "no_action_end_wait_sec": a_wait,
            "with_move_end_wait_sec": b_wait,
            "no_action_end_waiting": int(end_p["no_action_waiting"]),
            "with_move_end_waiting": int(end_p["with_move_waiting"]),
            "no_action_end_unserved": int(end_p["no_action_unserved"]),
            "with_move_end_unserved": int(end_p["with_move_unserved"]),
        },
        "conservation": {
            "bus_count_conserved": True,
            "no_action_buses": total_buses,
            "with_move_buses": total_buses,
            "max_bus_load_with_move": cap_per_bus,
            "buses_moved": n_buses,
        },
        "warning": warning,
    }


async def generate_recommendation_preview(
    state: RuntimeState,
    sim_client: SimulatorClient,
    forecast_hook: ForecastHook,
    recommendation_id: str,
    allow_fallback: bool = True,
    force_refresh: bool = False,
    timeout_sec: float = 20.0,
) -> dict[str, Any]:
    """Run or return cached 30-min digital twin counterfactual preview for `recommendation_id`."""
    with state.lock:
        if not force_refresh and recommendation_id in state.preview_cache:
            cached_res = deepcopy(state.preview_cache[recommendation_id])
            cached_res["cached"] = True
            return cached_res
        rec = state.recommendations.get(recommendation_id)

    if rec is None:
        raise KeyError(recommendation_id)

    focus_stop_ids = _resolve_focus_stops_for_rec(state, rec)
    bus_ids = list(rec.bus_ids or [rec.bus_id])
    actions = [
        {
            "bus_id": bid,
            "from_route_id": rec.from_route_id or "",
            "to_route_id": rec.route_id,
            "to_pattern_id": rec.to_pattern_id or "",
            "reason": rec.reason or "twin_preview",
        }
        for bid in bus_ids
    ]

    try:
        raw = await asyncio.wait_for(
            sim_client.preview_recommendation(
                recommendation_id=recommendation_id,
                to_route_id=rec.route_id,
                actions=actions,
                focus_stop_ids=focus_stop_ids,
                timeout_sec=timeout_sec,
            ),
            timeout=float(timeout_sec) + 0.5,
        )
        result = {
            "recommendation_id": recommendation_id,
            "estimate_mode": raw.get("estimate_mode", "simulation"),
            "estimate_label": raw.get("estimate_label", "Simulated estimate over the next 30 min"),
            "cached": False,
            "horizon_min": int(raw.get("horizon_min", 30)),
            "sample_interval_min": int(raw.get("sample_interval_min", 2)),
            "focus_zone_label": rec.zone_name or rec.route_id,
            "focus_stop_count": int(raw.get("focus_stop_count", len(focus_stop_ids))),
            "series": list(raw.get("series") or []),
            "summary": dict(raw.get("summary") or {}),
            "conservation": dict(raw.get("conservation") or {}),
            "warning": None,
        }
    except asyncio.TimeoutError as exc:
        if not allow_fallback:
            raise SimulatorPreviewTimeoutError(
                f"Digital twin preview timed out after {timeout_sec:.1f}s"
            ) from exc
        result = build_forecast_fallback_preview(
            state=state,
            hook=forecast_hook,
            rec=rec,
            focus_stop_ids=focus_stop_ids,
            warning=f"Twin simulation exceeded {timeout_sec:.0f}s timeout; showing LightGBM forecast-based estimate.",
        )
    except SimulatorPreviewTimeoutError:
        if not allow_fallback:
            raise
        result = build_forecast_fallback_preview(
            state=state,
            hook=forecast_hook,
            rec=rec,
            focus_stop_ids=focus_stop_ids,
            warning=f"Twin simulation exceeded {timeout_sec:.0f}s timeout; showing LightGBM forecast-based estimate.",
        )
    except SimulatorPreviewUnavailableError as exc:
        if not allow_fallback:
            raise
        result = build_forecast_fallback_preview(
            state=state,
            hook=forecast_hook,
            rec=rec,
            focus_stop_ids=focus_stop_ids,
            warning=f"Live simulator unavailable ({exc}); showing LightGBM forecast-based estimate.",
        )

    with state.lock:
        state.preview_cache[recommendation_id] = deepcopy(result)
    return result
