# Phase 4 LightGBM Queue-Pressure Forecast Evaluation

- **Evaluated at:** 2026-12-12T21:12:23Z (single `--evaluation` pass, logged in `simulator/out/test_access.log`)
- **Test scenarios:** test_itpl_surge_seed901.npz, test_majestic_rain_surge_seed902.npz, test_route_failure_252f_seed903.npz (`2,036,838` total stop-minute rows; `1,835,490` active stop-minutes)
- **Event-active flag excluded:** Zero scenario/event flags or `anomaly_ground_truth` fields used in training or inference.

## Held-Out Test Set MAE by Horizon (All Stops)

| Horizon | LightGBM MAE | Naive (Same as Now) MAE | Moving Average (15m) MAE | Improvement vs Naive | Improvement vs MA15 |
|---|---:|---:|---:|---:|---:|
| +5 min | 1.3886 | 1.7505 | 1.7257 | +20.67% | +19.53% |
| +10 min | 1.5357 | 1.8722 | 1.8669 | +17.97% | +17.74% |
| +15 min | 1.6149 | 2.0583 | 1.9919 | +21.54% | +18.93% |
| +30 min | 1.7305 | 2.3206 | 2.2253 | +25.43% | +22.24% |

## Held-Out Test Set MAE on Active/Queued Stop-Minutes

| Horizon | LightGBM MAE | Naive (Same as Now) MAE | Moving Average (15m) MAE | Improvement vs Naive | Improvement vs MA15 |
|---|---:|---:|---:|---:|---:|
| +5 min | 1.5351 | 1.9425 | 1.8691 | +20.97% | +17.87% |
| +10 min | 1.6995 | 2.0775 | 2.0259 | +18.20% | +16.11% |
| +15 min | 1.7849 | 2.2841 | 2.1645 | +21.86% | +17.54% |
| +30 min | 1.9115 | 2.5752 | 2.4236 | +25.77% | +21.13% |

## Validation Set MAE (Hyperparameter Tuning Split Only)

| Horizon | LightGBM MAE | Naive (Same as Now) MAE | Moving Average (15m) MAE |
|---|---:|---:|---:|
| +5 min | 1.3842 | 1.7502 | 1.7311 |
| +10 min | 1.5280 | 1.8735 | 1.8765 |
| +15 min | 1.6020 | 2.0653 | 2.0022 |
| +30 min | 1.7188 | 2.3335 | 2.2480 |
