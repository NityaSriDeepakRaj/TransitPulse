"""Single-run held-out test evaluation (--evaluation) comparing LightGBM vs Naive and Moving-Average baselines."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np

from backend.config import ROOT_DIR
from backend.ml.collect_data import DEFAULT_END_SEC, DEFAULT_START_SEC, collect_split
from backend.ml.features import HORIZONS_MIN
from backend.ml.train import DEFAULT_ARTIFACTS_DIR, DEFAULT_DATA_DIR, load_split_arrays, mae

DEFAULT_REPORT_MD = ROOT_DIR / "docs" / "phase4_forecast_evaluation.md"
DEFAULT_REPORT_JSON = ROOT_DIR / "docs" / "phase4_forecast_evaluation.json"


def _eval_arrays(
    boosters: dict[int, lgb.Booster],
    X: np.ndarray,
    y: np.ndarray,
    cpi_now: np.ndarray,
    ma_15m: np.ndarray,
) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for h_idx, horizon in enumerate(HORIZONS_MIN):
        y_true = y[:, h_idx]
        pred_lgb = np.clip(boosters[horizon].predict(X), 0.0, 100.0)
        lgb_mae = mae(y_true, pred_lgb)
        naive_mae = mae(y_true, cpi_now)
        ma_mae = mae(y_true, ma_15m)
        out[f"{horizon}m"] = {
            "lightgbm_mae": round(lgb_mae, 4),
            "naive_mae": round(naive_mae, 4),
            "moving_avg_15m_mae": round(ma_mae, 4),
            "vs_naive_pct": round(((naive_mae - lgb_mae) / max(naive_mae, 1e-9)) * 100.0, 2),
            "vs_ma15_pct": round(((ma_mae - lgb_mae) / max(ma_mae, 1e-9)) * 100.0, 2),
        }
    return out


def evaluate_once(
    data_dir: Path = DEFAULT_DATA_DIR,
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
    report_md: Path = DEFAULT_REPORT_MD,
    report_json: Path = DEFAULT_REPORT_JSON,
    evaluation: bool = False,
    workers: int = 3,
    skip_collect: bool = False,
) -> dict[str, Any]:
    if not evaluation:
        raise PermissionError(
            "REFUSED: Held-out test evaluation requires --evaluation (logged to simulator/out/test_access.log)."
        )

    boosters: dict[int, lgb.Booster] = {}
    for h in HORIZONS_MIN:
        mp = artifacts_dir / f"lgb_h{h}.txt"
        if not mp.exists():
            raise FileNotFoundError(f"Missing trained LightGBM model: {mp}")
        boosters[h] = lgb.Booster(model_file=str(mp))

    if not skip_collect:
        collect_split(
            split="test",
            out_dir=data_dir,
            workers=workers,
            evaluation=True,
            start_sec=DEFAULT_START_SEC,
            end_sec=DEFAULT_END_SEC,
        )

    test_dir = data_dir / "test"
    X_te, y_te, cpi_te, ma_te, test_files = load_split_arrays(test_dir, max_rows=None)
    overall = _eval_arrays(boosters, X_te, y_te, cpi_te, ma_te)

    # Also report active-stop subset (where current_cpi > 0 or future CPI > 0) for transparency
    active_mask = (cpi_te > 0.0) | (y_te.max(axis=1) > 0.0)
    active_metrics = (
        _eval_arrays(
            boosters,
            X_te[active_mask],
            y_te[active_mask],
            cpi_te[active_mask],
            ma_te[active_mask],
        )
        if np.any(active_mask)
        else {}
    )

    per_scenario: dict[str, Any] = {}
    for fp in sorted(test_dir.glob("*.npz")):
        with np.load(fp) as d:
            per_scenario[fp.stem] = _eval_arrays(boosters, d["X"], d["y"], d["current_cpi"], d["ma_15m"])

    meta_path = artifacts_dir / "metadata.json"
    train_meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}

    summary: dict[str, Any] = {
        "evaluated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "test_files": test_files,
        "test_rows": int(X_te.shape[0]),
        "active_rows": int(np.sum(active_mask)),
        "overall_mae": overall,
        "active_stops_mae": active_metrics,
        "per_scenario_mae": per_scenario,
        "val_mae": train_meta.get("val_metrics", {}),
        "best_params": train_meta.get("best_params", {}),
    }

    report_json.parent.mkdir(parents=True, exist_ok=True)
    report_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    lines = [
        "# Phase 4 LightGBM Queue-Pressure Forecast Evaluation",
        "",
        f"- **Evaluated at:** {summary['evaluated_at']} (single `--evaluation` pass, logged in `simulator/out/test_access.log`)",
        f"- **Test scenarios:** {', '.join(test_files)} (`{summary['test_rows']:,}` total stop-minute rows; `{summary['active_rows']:,}` active stop-minutes)",
        "- **Event-active flag excluded:** Zero scenario/event flags or `anomaly_ground_truth` fields used in training or inference.",
        "",
        "## Held-Out Test Set MAE by Horizon (All Stops)",
        "",
        "| Horizon | LightGBM MAE | Naive (Same as Now) MAE | Moving Average (15m) MAE | Improvement vs Naive | Improvement vs MA15 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for h in HORIZONS_MIN:
        k = f"{h}m"
        m = overall[k]
        lines.append(
            f"| +{h} min | {m['lightgbm_mae']:.4f} | {m['naive_mae']:.4f} | {m['moving_avg_15m_mae']:.4f} | "
            f"{m['vs_naive_pct']:+.2f}% | {m['vs_ma15_pct']:+.2f}% |"
        )

    if active_metrics:
        lines.extend(
            [
                "",
                "## Held-Out Test Set MAE on Active/Queued Stop-Minutes",
                "",
                "| Horizon | LightGBM MAE | Naive (Same as Now) MAE | Moving Average (15m) MAE | Improvement vs Naive | Improvement vs MA15 |",
                "|---|---:|---:|---:|---:|---:|",
            ]
        )
        for h in HORIZONS_MIN:
            k = f"{h}m"
            m = active_metrics[k]
            lines.append(
                f"| +{h} min | {m['lightgbm_mae']:.4f} | {m['naive_mae']:.4f} | {m['moving_avg_15m_mae']:.4f} | "
                f"{m['vs_naive_pct']:+.2f}% | {m['vs_ma15_pct']:+.2f}% |"
            )

    if train_meta.get("val_metrics"):
        lines.extend(
            [
                "",
                "## Validation Set MAE (Hyperparameter Tuning Split Only)",
                "",
                "| Horizon | LightGBM MAE | Naive (Same as Now) MAE | Moving Average (15m) MAE |",
                "|---|---:|---:|---:|",
            ]
        )
        for h in HORIZONS_MIN:
            k = f"{h}m"
            vm = train_meta["val_metrics"].get(k, {})
            if vm:
                lines.append(
                    f"| +{h} min | {vm['lightgbm_mae']:.4f} | {vm['naive_mae']:.4f} | {vm['moving_avg_15m_mae']:.4f} |"
                )

    report_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[evaluate] Wrote {report_md} and {report_json}", flush=True)
    for h in HORIZONS_MIN:
        m = overall[f"{h}m"]
        print(
            f"  [TEST h=+{h:2d}m] LightGBM MAE={m['lightgbm_mae']:.4f} | Naive MAE={m['naive_mae']:.4f} ({m['vs_naive_pct']:+.2f}%) | MA15 MAE={m['moving_avg_15m_mae']:.4f} ({m['vs_ma15_pct']:+.2f}%)",
            flush=True,
        )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate LightGBM forecasters once on held-out test scenarios.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--artifacts-dir", type=Path, default=DEFAULT_ARTIFACTS_DIR)
    parser.add_argument("--report-md", type=Path, default=DEFAULT_REPORT_MD)
    parser.add_argument("--report-json", type=Path, default=DEFAULT_REPORT_JSON)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--evaluation", action="store_true", help="Required acknowledgement for held-out test scenarios.")
    parser.add_argument("--skip-collect", action="store_true", help="Reuse already collected test .npz files.")
    args = parser.parse_args()
    evaluate_once(
        data_dir=args.data_dir,
        artifacts_dir=args.artifacts_dir,
        report_md=args.report_md,
        report_json=args.report_json,
        evaluation=args.evaluation,
        workers=args.workers,
        skip_collect=args.skip_collect,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

