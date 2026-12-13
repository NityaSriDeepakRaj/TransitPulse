"""Train and tune LightGBM stop-CPI forecasters (+5, +10, +15, +30 min) on TRAIN/VAL splits only."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import time
from typing import Any

import lightgbm as lgb
import numpy as np

from backend.config import Constants, ROOT_DIR, load_constants
from backend.ml.features import FEATURE_NAMES, HORIZONS_MIN

DEFAULT_DATA_DIR = ROOT_DIR / "simulator" / "out" / "ml_data"
DEFAULT_ARTIFACTS_DIR = ROOT_DIR / "backend" / "ml" / "artifacts"


def _vectorized_cpi(X_seq: np.ndarray, constants: Constants) -> np.ndarray:
    """Vectorized 5-term CPI computation on shape (T, S, F) matching compute_five_term_cpi."""
    waiting = X_seq[..., 0]
    unserved = X_seq[..., 1]
    wait_p95 = X_seq[..., 2]
    growth = X_seq[..., 9]
    avail_seats = X_seq[..., 11]

    c_avail = np.maximum(float(constants.min_available_seats_floor), avail_seats)
    t_density = np.clip(waiting / float(constants.density_ref_count), 0.0, 1.0)
    t_wait = np.clip(wait_p95 / (constants.wait_saturation_multiplier * float(constants.horizon_sec)), 0.0, 1.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        t_shortage = np.where(waiting > 0.0, np.clip(np.maximum(0.0, waiting - c_avail) / waiting, 0.0, 1.0), 0.0)
    t_growth = np.clip(growth / float(constants.growth_ref_rate_per_min), 0.0, 1.0)
    t_unserved = np.clip(unserved / float(constants.unserved_ref_count), 0.0, 1.0)

    w = constants.cpi_weights
    cpi = 100.0 * (
        w["density"] * t_density
        + w["wait_time"] * t_wait
        + w["capacity_shortage"] * t_shortage
        + w["growth_rate"] * t_growth
        + w["unserved"] * t_unserved
    )
    cpi = np.where((waiting <= 0.0) & (unserved <= 0.0), 0.0, cpi)
    return np.round(np.clip(cpi, 0.0, 100.0), 2).astype(np.float32)


def load_split_arrays(
    split_dir: Path,
    max_rows: int | None = None,
    seed: int = 42,
    recalibrate_cpi: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[str]]:
    files = sorted(split_dir.glob("*.npz"))
    if not files:
        raise FileNotFoundError(f"No .npz datasets found in {split_dir}")

    constants = load_constants() if recalibrate_cpi else None
    xs, ys, cpis, mas = [], [], [], []
    per_file_cap = max(1, max_rows // len(files)) if max_rows else None
    rng = np.random.default_rng(seed)

    for fp in files:
        with np.load(fp) as d:
            X = d["X"]
            y = d["y"]
            c = d["current_cpi"]
            m = d["ma_15m"]
            if recalibrate_cpi and constants is not None and X.shape[0] % 646 == 0:
                n_t = X.shape[0] // 646
                max_h = max(HORIZONS_MIN)
                if n_t > 14 + max_h:
                    X_seq = X.reshape(n_t, 646, len(FEATURE_NAMES)).copy()
                    cpi_seq = _vectorized_cpi(X_seq, constants)
                    t0, t1 = 14, n_t - max_h
                    X_seq[t0:t1, :, 12] = cpi_seq[t0:t1]
                    X_seq[t0:t1, :, 13] = cpi_seq[t0:t1] - cpi_seq[t0 - 5 : t1 - 5]
                    cs = np.vstack([np.zeros((1, 646), dtype=np.float32), np.cumsum(cpi_seq, axis=0)])
                    ma_seq = (cs[t0 + 1 : t1 + 1] - cs[t0 - 14 : t1 - 14]) / 15.0
                    y_seq = np.stack([cpi_seq[t0 + h : t1 + h] for h in HORIZONS_MIN], axis=-1)
                    X = X_seq[t0:t1].reshape(-1, len(FEATURE_NAMES))
                    y = y_seq.reshape(-1, len(HORIZONS_MIN))
                    c = cpi_seq[t0:t1].reshape(-1)
                    m = ma_seq.reshape(-1).astype(np.float32)

            if per_file_cap is not None and X.shape[0] > per_file_cap:
                idx = np.sort(rng.choice(X.shape[0], size=per_file_cap, replace=False))
                X, y, c, m = X[idx], y[idx], c[idx], m[idx]
            xs.append(X)
            ys.append(y)
            cpis.append(c)
            mas.append(m)

    return (
        np.concatenate(xs, axis=0),
        np.concatenate(ys, axis=0),
        np.concatenate(cpis, axis=0),
        np.concatenate(mas, axis=0),
        [f.name for f in files],
    )


def mae(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(np.mean(np.abs(y_true - y_pred)))


def train_and_tune(
    data_dir: Path = DEFAULT_DATA_DIR,
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
    max_train_rows: int = 2_400_000,
    max_val_rows: int = 1_200_000,
    seed: int = 42,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    print(f"[train] Loading train from {data_dir / 'train'} (cap={max_train_rows})...", flush=True)
    X_tr, y_tr, _c_tr, _m_tr, train_files = load_split_arrays(data_dir / "train", max_rows=max_train_rows, seed=seed)
    print(f"[train] Loading val from {data_dir / 'val'} (cap={max_val_rows})...", flush=True)
    X_va, y_va, cpi_va, ma_va, val_files = load_split_arrays(data_dir / "val", max_rows=max_val_rows, seed=seed + 1)

    print(f"[train] Shapes: X_tr={X_tr.shape}, X_va={X_va.shape}", flush=True)

    # Compute active-state reference baselines for human-readable % feature contributions
    active_mask = (X_tr[:, 0] > 0.0) | (X_tr[:, 6] > 0.0)
    ref_slice = X_tr[active_mask] if np.any(active_mask) else X_tr
    feature_active_means = {
        name: round(float(np.mean(ref_slice[:, i])), 4)
        for i, name in enumerate(FEATURE_NAMES)
    }

    # Tuning candidates (MAE / L1 objective tuned strictly on val split)
    candidates = [
        {"num_leaves": 31, "learning_rate": 0.08, "min_child_samples": 60, "feature_fraction": 0.85, "bagging_fraction": 0.85, "bagging_freq": 1},
        {"num_leaves": 63, "learning_rate": 0.06, "min_child_samples": 100, "feature_fraction": 0.85, "bagging_fraction": 0.85, "bagging_freq": 1},
        {"num_leaves": 95, "learning_rate": 0.05, "min_child_samples": 120, "feature_fraction": 0.80, "bagging_fraction": 0.85, "bagging_freq": 1},
    ]

    # Tune candidate config using horizon +15 min on validation set only
    h15_idx = HORIZONS_MIN.index(15)
    dtrain_tune = lgb.Dataset(X_tr, label=y_tr[:, h15_idx], feature_name=list(FEATURE_NAMES), free_raw_data=False)
    dval_tune = lgb.Dataset(X_va, label=y_va[:, h15_idx], feature_name=list(FEATURE_NAMES), reference=dtrain_tune, free_raw_data=False)

    best_cfg = candidates[0]
    best_tune_mae = float("inf")
    tuning_results: list[dict[str, Any]] = []
    for idx, cand in enumerate(candidates):
        params = {
            "objective": "regression_l1",
            "metric": "l1",
            "boosting_type": "gbdt",
            "seed": seed,
            "n_jobs": -1,
            "verbosity": -1,
            **cand,
        }
        booster = lgb.train(
            params,
            dtrain_tune,
            num_boost_round=450,
            valid_sets=[dval_tune],
            callbacks=[lgb.early_stopping(stopping_rounds=35, verbose=False)],
        )
        preds = np.clip(booster.predict(X_va, num_iteration=booster.best_iteration), 0.0, 100.0)
        val_m = mae(y_va[:, h15_idx], preds)
        tuning_results.append({"candidate": idx, "params": cand, "best_iteration": booster.best_iteration, "val_mae_h15": round(val_m, 4)})
        print(f"  [tune h=15m] cand={idx} leaves={cand['num_leaves']} lr={cand['learning_rate']} best_iter={booster.best_iteration} val_mae={val_m:.4f}", flush=True)
        if val_m < best_tune_mae:
            best_tune_mae = val_m
            best_cfg = cand

    artifacts_dir.mkdir(parents=True, exist_ok=True)
    val_metrics: dict[str, dict[str, float]] = {}

    for h_idx, horizon in enumerate(HORIZONS_MIN):
        dtrain = lgb.Dataset(X_tr, label=y_tr[:, h_idx], feature_name=list(FEATURE_NAMES), free_raw_data=False)
        dval = lgb.Dataset(X_va, label=y_va[:, h_idx], feature_name=list(FEATURE_NAMES), reference=dtrain, free_raw_data=False)
        params = {
            "objective": "regression_l1",
            "metric": "l1",
            "boosting_type": "gbdt",
            "seed": seed + h_idx,
            "n_jobs": -1,
            "verbosity": -1,
            **best_cfg,
        }
        booster = lgb.train(
            params,
            dtrain,
            num_boost_round=600,
            valid_sets=[dval],
            callbacks=[lgb.early_stopping(stopping_rounds=40, verbose=False)],
        )
        model_path = artifacts_dir / f"lgb_h{horizon}.txt"
        booster.save_model(str(model_path), num_iteration=booster.best_iteration)

        y_true = y_va[:, h_idx]
        pred_lgb = np.clip(booster.predict(X_va, num_iteration=booster.best_iteration), 0.0, 100.0)
        lgb_mae = mae(y_true, pred_lgb)
        naive_mae = mae(y_true, cpi_va)
        ma15_mae = mae(y_true, ma_va)

        val_metrics[f"{horizon}m"] = {
            "lightgbm_mae": round(lgb_mae, 4),
            "naive_mae": round(naive_mae, 4),
            "moving_avg_15m_mae": round(ma15_mae, 4),
            "best_iteration": int(booster.best_iteration),
        }
        print(
            f"  [val h=+{horizon:2d}m] LightGBM MAE={lgb_mae:.4f} | Naive MAE={naive_mae:.4f} | MA15 MAE={ma15_mae:.4f}",
            flush=True,
        )

    metadata = {
        "feature_names": list(FEATURE_NAMES),
        "horizons_min": list(HORIZONS_MIN),
        "train_files": train_files,
        "val_files": val_files,
        "train_rows": int(X_tr.shape[0]),
        "val_rows": int(X_va.shape[0]),
        "best_params": best_cfg,
        "tuning_results_h15": tuning_results,
        "val_metrics": val_metrics,
        "feature_active_means": feature_active_means,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
    }
    (artifacts_dir / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"[train] Saved 4 LightGBM models + metadata.json in {artifacts_dir} ({metadata['elapsed_sec']}s)", flush=True)
    return metadata


def main() -> int:
    parser = argparse.ArgumentParser(description="Train LightGBM CPI forecasters on train/val splits.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--artifacts-dir", type=Path, default=DEFAULT_ARTIFACTS_DIR)
    parser.add_argument("--max-train-rows", type=int, default=2_400_000)
    parser.add_argument("--max-val-rows", type=int, default=1_200_000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    train_and_tune(
        data_dir=args.data_dir,
        artifacts_dir=args.artifacts_dir,
        max_train_rows=args.max_train_rows,
        max_val_rows=args.max_val_rows,
        seed=args.seed,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
