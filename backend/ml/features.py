"""Observable per-stop 1-minute feature extraction and 5-term CPI math (zero event flags or ground-truth reads)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Iterable

import numpy as np

from backend.config import Constants

_IST = timezone(timedelta(hours=5, minutes=30))

if TYPE_CHECKING:
    from backend.state import RuntimeState

HORIZONS_MIN: tuple[int, ...] = (5, 10, 15, 30)

FEATURE_NAMES: tuple[str, ...] = (
    "queue_size",
    "unserved_count",
    "wait_p95_sec",
    "avg_wait_sec",
    "max_wait_sec",
    "arrivals_last_5m",
    "arrivals_last_10m",
    "arrivals_last_15m",
    "arrival_rate_ratio",
    "growth_rate",
    "bus_load_mean_pct",
    "available_seats",
    "current_cpi",
    "cpi_delta_5m",
    "hour_of_day",
    "n_routes",
    "w_ward_routes",
)

FEATURE_LABELS: dict[str, str] = {
    "queue_size": "queue size",
    "unserved_count": "unserved bypassed riders",
    "wait_p95_sec": "95th-pct wait time",
    "avg_wait_sec": "average wait time",
    "max_wait_sec": "max wait time",
    "arrivals_last_5m": "arrivals in last 5 min",
    "arrivals_last_10m": "arrival rate in last 10 min",
    "arrivals_last_15m": "arrivals in last 15 min",
    "arrival_rate_ratio": "short-term arrival surge ratio",
    "growth_rate": "queue growth rate",
    "bus_load_mean_pct": "approaching bus load",
    "available_seats": "available seats arriving",
    "current_cpi": "current stop CPI",
    "cpi_delta_5m": "5-min CPI change",
    "hour_of_day": "time of day",
    "n_routes": "serving route count",
    "w_ward_routes": "corridor demand weight",
}


def compute_five_term_cpi(
    waiting: int,
    unserved: int,
    wait_p95: float,
    growth_rate: float,
    avail_seats_sum: int,
    constants: Constants,
) -> float:
    """Compute the normalized 5-term Crowd Pressure Index in [0, 100] from contracts/constants.yaml."""
    if waiting <= 0 and unserved <= 0:
        return 0.0
    c_avail = max(constants.min_available_seats_floor, int(avail_seats_sum))
    t_density = min(1.0, max(0.0, waiting / float(constants.default_bus_capacity)))
    t_wait = min(
        1.0,
        max(0.0, wait_p95 / (constants.wait_saturation_multiplier * float(constants.horizon_sec))),
    )
    t_shortage = (
        min(1.0, max(0.0, max(0.0, waiting - c_avail) / float(waiting)))
        if waiting > 0
        else 0.0
    )
    t_growth = min(1.0, max(0.0, growth_rate / float(constants.growth_ref_rate_per_min)))
    t_unserved = min(1.0, max(0.0, unserved / float(constants.unserved_ref_count)))

    w = constants.cpi_weights
    cpi = 100.0 * (
        w["density"] * t_density
        + w["wait_time"] * t_wait
        + w["capacity_shortage"] * t_shortage
        + w["growth_rate"] * t_growth
        + w["unserved"] * t_unserved
    )
    return round(min(100.0, max(0.0, float(cpi))), 2)


def extract_live_stop_features(
    state: RuntimeState,
    stop_id: str,
    now_dt: datetime | None = None,
    current_cpi_override: float | None = None,
    growth_rate_override: float | None = None,
) -> np.ndarray:
    """Build the 17-dim float32 feature vector for `stop_id` strictly from observable RuntimeState."""
    ts = now_dt or state.now()
    cut_5m = ts - timedelta(minutes=5)
    cut_10m = ts - timedelta(minutes=10)
    cut_15m = ts - timedelta(minutes=15)

    with state.lock:
        stop = state.stops.get(stop_id)
        n_routes = float(len(state.stop_routes.get(stop_id, set())) or (stop.n_routes if stop else 1.0) or 1.0)
        w_ward_routes = float(stop.w_ward_routes or 0.0) if stop else 0.0

        active_reqs = [
            r
            for r in state.queue_requests.values()
            if r.stop_id == stop_id and r.status in {"waiting", "bypassed"} and r.created_at <= ts
        ]
        queue_size = len(active_reqs)
        unserved_count = sum(1 for r in active_reqs if r.status == "bypassed" or r.bypass_count > 0)
        if active_reqs:
            waits = sorted(max(0.0, (ts - r.created_at).total_seconds()) for r in active_reqs)
            wait_p95_sec = float(np.percentile(waits, 95))
            avg_wait_sec = float(sum(waits) / len(waits))
            max_wait_sec = float(waits[-1])
        else:
            wait_p95_sec = 0.0
            avg_wait_sec = 0.0
            max_wait_sec = 0.0

        arr_times = state.stop_arrival_times.get(stop_id)
        if arr_times:
            arr_5m = sum(1 for t in arr_times if cut_5m < t <= ts)
            arr_10m = sum(1 for t in arr_times if cut_10m < t <= ts)
            arr_15m = sum(1 for t in arr_times if cut_15m < t <= ts)
        else:
            # Fallback to active/recent queue_requests in memory if stop_arrival_times was not populated directly
            arr_5m = sum(
                1 for r in state.queue_requests.values() if r.stop_id == stop_id and cut_5m < r.created_at <= ts
            )
            arr_10m = sum(
                1 for r in state.queue_requests.values() if r.stop_id == stop_id and cut_10m < r.created_at <= ts
            )
            arr_15m = sum(
                1 for r in state.queue_requests.values() if r.stop_id == stop_id and cut_15m < r.created_at <= ts
            )

        snap = state.latest_crowd.get(stop_id)
        current_cpi = float(current_cpi_override if current_cpi_override is not None else (snap.cpi if snap else 0.0))
        growth_rate = float(growth_rate_override if growth_rate_override is not None else (snap.growth_rate if snap else 0.0))

        hist = state.crowd_history.get(stop_id)
        cpi_delta_5m = 0.0
        if hist:
            best_snap = None
            best_diff = float("inf")
            for h in hist:
                diff = abs((h.ts - cut_5m).total_seconds())
                if diff < best_diff and h.ts <= ts:
                    best_diff = diff
                    best_snap = h
            if best_snap is not None:
                cpi_delta_5m = current_cpi - float(best_snap.cpi)

        serving_routes = state.stop_routes.get(stop_id, set())
        serving_buses = [
            b
            for b in state.buses.values()
            if b.status in {"active", "reassigned"}
            and (b.current_route_id in serving_routes or b.next_stop_id == stop_id)
        ]
        if serving_buses:
            bus_load_mean_pct = float(
                sum((b.onboard_count / max(1, b.capacity)) * 100.0 for b in serving_buses) / len(serving_buses)
            )
        else:
            bus_load_mean_pct = 0.0

    etas = state.estimate_bus_etas_for_stop(stop_id)
    avail_seats = sum(
        max(0, int(e["capacity"]) - int(e["onboard_count"]))
        for e in etas
        if int(e["eta_sec"]) <= state.constants.horizon_sec
    )
    arrival_rate_ratio = (arr_5m / 5.0) / max(0.05, arr_15m / 15.0)
    local_ts = ts.astimezone(_IST) if ts.tzinfo else ts.replace(tzinfo=_IST)
    hour_of_day = local_ts.hour + (local_ts.minute / 60.0) + (local_ts.second / 3600.0)

    return np.array(
        [
            float(queue_size),
            float(unserved_count),
            float(wait_p95_sec),
            float(avg_wait_sec),
            float(max_wait_sec),
            float(arr_5m),
            float(arr_10m),
            float(arr_15m),
            float(arrival_rate_ratio),
            float(max(0.0, growth_rate)),
            float(bus_load_mean_pct),
            float(avail_seats),
            float(current_cpi),
            float(cpi_delta_5m),
            float(hour_of_day),
            float(n_routes),
            float(w_ward_routes),
        ],
        dtype=np.float32,
    )


def format_top_contributions(
    feature_vec: Iterable[float],
    shap_values: Iterable[float],
    feature_baselines: dict[str, float] | None = None,
    top_k: int = 3,
) -> list[str]:
    """Format top-k LightGBM pred_contrib features as human-readable strings."""
    vals = list(feature_vec)
    contribs = list(shap_values)[: len(FEATURE_NAMES)]
    baselines = feature_baselines or {}

    ranked = sorted(
        zip(FEATURE_NAMES, vals, contribs),
        key=lambda item: (item[2] > 0.0, abs(item[2])),
        reverse=True,
    )

    out: list[str] = []
    for fname, val, shap in ranked:
        if len(out) >= top_k:
            break
        if fname == "hour_of_day":
            hh = int(val) % 24
            mm = int(round((val - int(val)) * 60)) % 60
            out.append(f"time of day {hh:02d}:{mm:02d} ({shap:+.1f} CPI)")
            continue
        label = FEATURE_LABELS.get(fname, fname.replace("_", " "))
        base = baselines.get(fname)
        if base is not None and base > 1e-3 and val >= 0.0:
            pct = ((val - base) / base) * 100.0
            if abs(pct) >= 15.0:
                out.append(f"{label} {pct:+.0f}% ({shap:+.1f} CPI)")
                continue
        if fname in {"bus_load_mean_pct", "current_cpi", "cpi_delta_5m"}:
            unit = "%" if "pct" in fname else ""
            out.append(f"{label} {val:.1f}{unit} ({shap:+.1f} CPI)")
        elif fname in {"wait_p95_sec", "avg_wait_sec", "max_wait_sec"}:
            out.append(f"{label} {val / 60.0:.1f}m ({shap:+.1f} CPI)")
        else:
            out.append(f"{label} {val:.1f} ({shap:+.1f} CPI)")
    return out
