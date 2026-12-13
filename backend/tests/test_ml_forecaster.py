"""Unit tests for Phase 4 LightGBM forecaster, ForecastHook fallback, pred_contrib reasons, and forecast endpoints."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.ml.collect_data import collect_split
from backend.ml.evaluate import evaluate_once
from backend.ml.features import FEATURE_NAMES, HORIZONS_MIN, extract_live_stop_features
from backend.ml.forecaster import LightGBMForecastHook
from backend.services.cpi import compute_all_cpi_snapshots
from backend.services.recommender import generate_grouped_recommendations
from backend.state import BusRecord, QueueRequestRecord


def _train_tiny_dummy_artifacts(artifacts_dir: Path) -> None:
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    X = rng.uniform(0.0, 20.0, size=(120, len(FEATURE_NAMES))).astype(np.float32)
    # Emphasize arrivals_last_10m (idx=6) and queue_size (idx=0) so pred_contrib highlights them
    y = np.clip(0.9 * X[:, 6] + 0.6 * X[:, 0] + 0.2 * X[:, 12], 0.0, 100.0)
    dtrain = lgb.Dataset(X, label=y, feature_name=list(FEATURE_NAMES))
    for h in HORIZONS_MIN:
        booster = lgb.train(
            {"objective": "regression_l1", "num_leaves": 7, "min_data_in_leaf": 5, "verbosity": -1, "seed": 7 + h},
            dtrain,
            num_boost_round=15,
        )
        booster.save_model(str(artifacts_dir / f"lgb_h{h}.txt"))
    (artifacts_dir / "metadata.json").write_text(
        '{"feature_active_means": {"arrivals_last_10m": 4.0, "queue_size": 3.0, "wait_p95_sec": 180.0}}',
        encoding="utf-8",
    )


def test_eval_and_test_collect_require_evaluation_flag(tmp_path: Path) -> None:
    with pytest.raises(PermissionError):
        collect_split(split="test", out_dir=tmp_path, evaluation=False)
    with pytest.raises(PermissionError):
        evaluate_once(data_dir=tmp_path, artifacts_dir=tmp_path, evaluation=False)


def test_fallback_when_model_files_missing(tmp_path: Path) -> None:
    hook = LightGBMForecastHook(artifacts_dir=tmp_path / "missing_models")
    assert hook.using_fallback is True
    assert hook.name == "current_cpi_trend"
    pred = hook.predict_stop_cpi("S_FAIR_1", current_cpi=20.0, growth_rate=1.5, horizon_min=15)
    assert pred == 35.0


def test_lightgbm_hook_features_pred_contrib_and_admin_endpoint(test_ctx, tmp_path: Path) -> None:
    artifacts_dir = tmp_path / "lgb_models"
    _train_tiny_dummy_artifacts(artifacts_dir)
    hook = LightGBMForecastHook(artifacts_dir=artifacts_dir)
    assert hook.using_fallback is False
    assert hook.name == "lightgbm_cpi"

    client, app, state, _sim = test_ctx
    app.state.forecast_hook = hook

    now_dt = state.now()
    with state.lock:
        for i in range(18):
            created = now_dt - timedelta(seconds=60 + i * 25)
            rid = f"ml-req-{i}"
            state.queue_requests[rid] = QueueRequestRecord(
                request_id=rid,
                passenger_id=f"pax-{i}",
                stop_id="S_FAIR_1",
                route_id="R_FAIR",
                destination_stop_id="S_FAIR_2",
                priority_class="general",
                status="waiting" if i < 14 else "bypassed",
                bypass_count=1 if i >= 14 else 0,
                created_at=created,
            )
            state.record_stop_arrival("S_FAIR_1", rid, created)

        state.buses["B_DONOR_1"] = BusRecord("B_DONOR_1", "D1", "R_DONOR", capacity=50, status="active", lat=12.971, lon=77.594, onboard_count=5)
        state.buses["B_DONOR_2"] = BusRecord("B_DONOR_2", "D1", "R_DONOR", capacity=50, status="active", lat=12.972, lon=77.595, onboard_count=6)
        state.buses["B_FAIR_1"] = BusRecord("B_FAIR_1", "D1", "R_FAIR", capacity=50, status="active", lat=12.942, lon=77.567, onboard_count=46)

    compute_all_cpi_snapshots(state, now_dt=now_dt)

    # Verify zero event-active feature leakage & accurate 5/10/15m arrival counts
    assert all("event" not in f and "ground_truth" not in f for f in FEATURE_NAMES)
    vec = extract_live_stop_features(state, "S_FAIR_1", now_dt=now_dt)
    idx = {name: i for i, name in enumerate(FEATURE_NAMES)}
    assert vec[idx["queue_size"]] == 18.0
    assert vec[idx["unserved_count"]] == 4.0
    assert vec[idx["arrivals_last_5m"]] >= 9.0
    assert vec[idx["arrivals_last_10m"]] == 18.0

    pred_15, drivers = hook.predict_stop_with_state(state, "S_FAIR_1", now_dt=now_dt, horizon_min=15, include_contrib=True)
    assert 0.0 <= pred_15 <= 100.0
    assert len(drivers) == 3

    recs = generate_grouped_recommendations(state, forecast_hook=hook, now_dt=now_dt, min_target_cpi=5.0)
    assert len(recs) == 1
    assert recs[0].forecast_hook_used == "lightgbm_cpi"
    assert "Top drivers (+15m):" in (recs[0].reason or "")

    adm_tok = client.post(
        "/api/v1/auth/login",
        json={"role": "admin", "username": "admin", "password": "admin123"},
    ).json()["access_token"]
    adm_hdr = {"Authorization": f"Bearer {adm_tok}"}

    r_fc = client.get("/api/v1/admin/forecasts?stop_id=S_FAIR_1", headers=adm_hdr)
    assert r_fc.status_code == 200
    body = r_fc.json()
    assert body["model_name"] == "lightgbm_cpi"
    assert body["using_fallback"] is False
    assert [h["horizon_min"] for h in body["horizons"]] == [5, 10, 15, 30]
    assert len(body["top_drivers"]) == 3

    r_stop_fc = client.get("/api/v1/stops/S_FAIR_1/forecast", headers=adm_hdr)
    assert r_stop_fc.status_code == 200
    assert r_stop_fc.json()["target_id"] == "S_FAIR_1"
