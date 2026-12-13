"""LightGBM ForecastHook implementation with pred_contrib explanations and stub fallback."""

from __future__ import annotations

from datetime import datetime
import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from backend.config import ROOT_DIR
from backend.ml.features import (
    FEATURE_NAMES,
    HORIZONS_MIN,
    extract_live_stop_features,
    format_top_contributions,
)
from backend.ml.hook_base import CurrentTrendForecastHook, ForecastHook

if TYPE_CHECKING:
    from backend.state import RuntimeState

logger = logging.getLogger(__name__)
DEFAULT_ARTIFACTS_DIR = ROOT_DIR / "backend" / "ml" / "artifacts"


def _nearest_horizon(horizon_min: int) -> int:
    return min(HORIZONS_MIN, key=lambda h: abs(h - horizon_min))


class LightGBMForecastHook(ForecastHook):
    """LightGBM multi-horizon CPI forecaster (+5/+10/+15/+30m) with pred_contrib explanations & stub fallback."""

    def __init__(self, artifacts_dir: Path | None = None) -> None:
        self.artifacts_dir = Path(artifacts_dir or DEFAULT_ARTIFACTS_DIR)
        self._fallback = CurrentTrendForecastHook()
        self._boosters: dict[int, Any] = {}
        self._baselines: dict[str, float] = {}
        self.using_fallback: bool = True
        self.name: str = self._fallback.name
        self._load_models()

    def _load_models(self) -> None:
        try:
            import lightgbm as lgb
        except Exception as exc:
            logger.warning("lightgbm unavailable (%s); falling back to %s", exc, self._fallback.name)
            return

        loaded: dict[int, Any] = {}
        for h in HORIZONS_MIN:
            mp = self.artifacts_dir / f"lgb_h{h}.txt"
            if not mp.exists():
                logger.warning("Model file missing (%s); falling back to %s", mp, self._fallback.name)
                return
            loaded[h] = lgb.Booster(model_file=str(mp))

        meta_path = self.artifacts_dir / "metadata.json"
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                self._baselines = {
                    str(k): float(v)
                    for k, v in (meta.get("feature_active_means") or {}).items()
                }
            except Exception:
                self._baselines = {}

        self._boosters = loaded
        self.using_fallback = False
        self.name = "lightgbm_cpi"

    def predict_stop_cpi(
        self,
        stop_id: str,
        current_cpi: float,
        growth_rate: float,
        horizon_min: int = 15,
    ) -> float:
        """Fallback/summary prediction when full RuntimeState is not supplied."""
        if self.using_fallback:
            return self._fallback.predict_stop_cpi(stop_id, current_cpi, growth_rate, horizon_min)

        # Construct lightweight minimal feature row from scalar inputs
        vec = np.zeros((1, len(FEATURE_NAMES)), dtype=np.float32)
        idx = {name: i for i, name in enumerate(FEATURE_NAMES)}
        vec[0, idx["current_cpi"]] = float(current_cpi)
        vec[0, idx["growth_rate"]] = float(max(0.0, growth_rate))
        vec[0, idx["arrival_rate_ratio"]] = 1.0 + max(0.0, growth_rate) * 0.25
        vec[0, idx["hour_of_day"]] = 18.0
        vec[0, idx["n_routes"]] = 2.0
        h = _nearest_horizon(horizon_min)
        pred = float(self._boosters[h].predict(vec)[0])
        return round(min(100.0, max(0.0, pred)), 2)

    def predict_batch_cpi(self, X: np.ndarray, horizon_min: int = 15) -> np.ndarray:
        """Vectorized batch stop-CPI prediction on shape (N, 17) feature matrix."""
        if self.using_fallback:
            raise RuntimeError(
                f"LightGBMForecastHook cannot run batch inference while in fallback mode ({self.name})"
            )
        if X.shape[0] == 0:
            return np.zeros((0,), dtype=np.float32)
        h = _nearest_horizon(horizon_min)
        preds = self._boosters[h].predict(X)
        return np.round(np.clip(preds, 0.0, 100.0), 2).astype(np.float32)

    def predict_stop_with_state(
        self,
        state: RuntimeState,
        stop_id: str,
        now_dt: datetime | None = None,
        horizon_min: int = 15,
        current_cpi_override: float | None = None,
        growth_rate_override: float | None = None,
        include_contrib: bool = True,
    ) -> tuple[float, list[str]]:
        """Predict stop CPI at `horizon_min` and optionally return top-3 LightGBM pred_contrib drivers."""
        snap = state.latest_crowd.get(stop_id)
        cur_cpi = float(current_cpi_override if current_cpi_override is not None else (snap.cpi if snap else 0.0))
        gr = float(growth_rate_override if growth_rate_override is not None else (snap.growth_rate if snap else 0.0))

        if self.using_fallback:
            pred = self._fallback.predict_stop_cpi(stop_id, cur_cpi, gr, horizon_min)
            return pred, ([f"current trend growth {gr:+.2f} pax/min"] if include_contrib else [])

        feat = extract_live_stop_features(
            state=state,
            stop_id=stop_id,
            now_dt=now_dt,
            current_cpi_override=cur_cpi,
            growth_rate_override=gr,
        )
        X = feat.reshape(1, -1)
        h = _nearest_horizon(horizon_min)
        booster = self._boosters[h]
        pred = float(booster.predict(X)[0])
        pred_clamped = round(min(100.0, max(0.0, pred)), 2)
        if not include_contrib:
            return pred_clamped, []
        contrib = booster.predict(X, pred_contrib=True)[0]
        top_reasons = format_top_contributions(feat, contrib, feature_baselines=self._baselines, top_k=3)
        return pred_clamped, top_reasons

    def predict_stop_horizons(
        self,
        state: RuntimeState,
        stop_id: str,
        now_dt: datetime | None = None,
    ) -> tuple[dict[int, float], list[str]]:
        """Return CPI forecasts for +5/+10/+15/+30 min and top-3 pred_contrib drivers for +15m."""
        preds: dict[int, float] = {}
        top_reasons: list[str] = []
        if self.using_fallback:
            snap = state.latest_crowd.get(stop_id)
            cur_cpi = float(snap.cpi if snap else 0.0)
            gr = float(snap.growth_rate if snap else 0.0)
            for h in HORIZONS_MIN:
                preds[h] = self._fallback.predict_stop_cpi(stop_id, cur_cpi, gr, h)
            return preds, [f"current trend fallback ({gr:+.2f} pax/min)"]

        feat = extract_live_stop_features(state=state, stop_id=stop_id, now_dt=now_dt)
        X = feat.reshape(1, -1)
        for h in HORIZONS_MIN:
            raw = float(self._boosters[h].predict(X)[0])
            preds[h] = round(min(100.0, max(0.0, raw)), 2)
        contrib_15 = self._boosters[15].predict(X, pred_contrib=True)[0]
        top_reasons = format_top_contributions(feat, contrib_15, feature_baselines=self._baselines, top_k=3)
        return preds, top_reasons


_ZONE_PRESETS: dict[str, tuple[str, dict[str, Any]]] = {
    "zone:basavanagudi": ("Basavanagudi Fair Zone", {"lat": 12.9427, "lon": 77.5678, "radius_m": 2000.0}),
    "zone:majestic": ("Majestic Hub", {"keyword": "kempegowda bus station"}),
    "zone:silkboard": ("Central Silk Board", {"keyword": "central silk board"}),
    "zone:kr_market": ("KR Market Hub", {"keyword": "kr market"}),
    "zone:banashankari": ("Banashankari TTMC", {"keyword": "banashankari"}),
    "zone:kr_pura": ("KR Pura Corridor", {"keyword": "kr pura"}),
}


def resolve_zone_stops(state: RuntimeState, zone_id: str | None) -> tuple[str, str, list[str]]:
    """Resolve a zone_id to (resolved_zone_id, label, stop_ids) using static network stops."""
    from backend.state import haversine_m

    zid = zone_id or "zone:basavanagudi"
    label, spec = _ZONE_PRESETS.get(zid, ("Pilot Network Hotspots", {}))
    with state.lock:
        if "lat" in spec:
            matched = [
                sid
                for sid, s in state.stops.items()
                if haversine_m(s.stop_lat, s.stop_lon, spec["lat"], spec["lon"]) <= spec["radius_m"]
            ]
        elif "keyword" in spec:
            kw = spec["keyword"]
            matched = [sid for sid, s in state.stops.items() if kw in s.stop_name.lower()]
        else:
            matched = []

        if not matched:
            # Fallback to currently observed stops or top stops
            matched = list(state.latest_crowd.keys()) or list(state.stops.keys())[:25]
    return zid, label, sorted(matched)


def build_forecast_response(
    state: RuntimeState,
    hook: ForecastHook,
    stop_id: str | None = None,
    zone_id: str | None = None,
    stop_ids: list[str] | None = None,
    window_minutes: int = 30,
) -> dict[str, Any]:
    """Build real-time +5/+10/+15/+30 min ForecastResponse payload from ForecastHook + RuntimeState."""
    from backend.state import format_iso_dt

    now_dt = state.now()
    now_iso = format_iso_dt(now_dt)

    if stop_id:
        with state.lock:
            st = state.stops.get(stop_id)
            if st is None:
                raise KeyError(stop_id)
            target_label = st.stop_name
            target_stop_ids = [stop_id]
            target_type = "stop"
            target_id = stop_id
    else:
        target_type = "zone"
        if stop_ids:
            with state.lock:
                target_stop_ids = [sid for sid in stop_ids if sid in state.stops]
            target_id = zone_id or "zone:custom"
            target_label = _ZONE_PRESETS.get(target_id, ("Selected Zone", {}))[0]
        else:
            target_id, target_label, target_stop_ids = resolve_zone_stops(state, zone_id)

    with state.lock:
        active_reassigned = sum(
            1
            for b in state.buses.values()
            if b.status == "reassigned"
            and (
                not target_stop_ids
                or (b.current_route_id in {rid for sid in target_stop_ids for rid in state.stop_routes.get(sid, set())})
            )
        )
        # Active/observed stops inside target (or all target stops)
        observed = [sid for sid in target_stop_ids if sid in state.latest_crowd]
        eval_stops = observed if observed else target_stop_ids[:15]

        cur_cpis = [state.latest_crowd[sid].cpi for sid in eval_stops if sid in state.latest_crowd]
        current_cpi = round(sum(cur_cpis) / len(cur_cpis), 2) if cur_cpis else 0.0

        # Build historical timeline (-window_minutes .. 0)
        history: list[dict[str, Any]] = []
        if stop_id:
            hist = list(state.crowd_history.get(stop_id, []))
            tail = hist[-max(1, window_minutes // 5 + 1) :]
            for idx, snap in enumerate(tail):
                off = -5 * (len(tail) - 1 - idx)
                history.append({"ts": format_iso_dt(snap.ts), "offset_min": off, "cpi": round(snap.cpi, 2)})
        else:
            # Bucket zone crowd_history by offset window
            offsets = [-30, -25, -20, -15, -10, -5, 0]
            for off in offsets:
                if abs(off) > window_minutes:
                    continue
                target_t = now_dt.timestamp() + off * 60.0
                vals: list[float] = []
                for sid in eval_stops:
                    hlist = state.crowd_history.get(sid)
                    if not hlist:
                        continue
                    best = min(hlist, key=lambda s: abs(s.ts.timestamp() - target_t))
                    vals.append(best.cpi)
                cpi_val = round(sum(vals) / len(vals), 2) if vals else current_cpi
                history.append(
                    {
                        "ts": format_iso_dt(datetime.fromtimestamp(target_t, tz=now_dt.tzinfo)),
                        "offset_min": off,
                        "cpi": cpi_val,
                    }
                )

    if not history:
        history = [{"ts": now_iso, "offset_min": 0, "cpi": current_cpi}]

    # Predict horizons (+5/+10/+15/+30) per stop using ForecastHook
    horizon_sums: dict[int, float] = {h: 0.0 for h in HORIZONS_MIN}
    hottest_sid: str | None = None
    hottest_cpi = -1.0
    for sid in eval_stops:
        snap = state.latest_crowd.get(sid)
        scpi = snap.cpi if snap else 0.0
        sgr = snap.growth_rate if snap else 0.0
        if scpi > hottest_cpi:
            hottest_cpi = scpi
            hottest_sid = sid
        if isinstance(hook, LightGBMForecastHook):
            preds_s, _ = hook.predict_stop_horizons(state, sid, now_dt=now_dt)
            for h in HORIZONS_MIN:
                horizon_sums[h] += preds_s[h]
        else:
            for h in HORIZONS_MIN:
                horizon_sums[h] += hook.predict_stop_cpi(sid, scpi, sgr, horizon_min=h)

    denom = max(1, len(eval_stops))
    top_drivers: list[str] = []
    if hottest_sid is not None and isinstance(hook, LightGBMForecastHook):
        _, top_drivers = hook.predict_stop_with_state(state, hottest_sid, now_dt=now_dt, horizon_min=15, include_contrib=True)

    relief_boost = min(18.0, active_reassigned * 4.2)
    horizons: list[dict[str, Any]] = []
    for h in HORIZONS_MIN:
        pred_val = round(min(100.0, max(0.0, horizon_sums[h] / denom)), 2)
        with_dispatch = round(min(100.0, max(0.0, pred_val - relief_boost * (h / 15.0))), 2)
        horizons.append(
            {
                "horizon_min": h,
                "predicted_cpi": pred_val,
                "baseline_cpi": pred_val if active_reassigned == 0 else round(min(100.0, pred_val + relief_boost * (h / 30.0)), 2),
                "with_dispatch_cpi": with_dispatch,
            }
        )

    using_fallback = getattr(hook, "using_fallback", hook.name == "current_cpi_trend")
    return {
        "target_type": target_type,
        "target_id": target_id,
        "target_label": target_label,
        "model_name": hook.name,
        "using_fallback": bool(using_fallback),
        "generated_at": now_iso,
        "current_cpi": current_cpi,
        "horizons": horizons,
        "history": history,
        "top_drivers": top_drivers,
    }
