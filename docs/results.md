# TransitPulse Phase 6 Evaluation Results

- **Source dataset:** `docs/evaluation_results.csv` (`160` full-day simulation runs across `8` scenario/scale cells × `4` policies × `5` seeds)
- **Seeds:** `n = 5` per scenario/policy (`[42, 43, 44, 45, 46]`)
- **Forecast hook used:** Trained LightGBM (`+15 min` CPI horizon, `lightgbm_cpi`, zero fallback) for `TransitPulse` and `TransitPulse-limited`; `none` for `FixedSchedule` and `Greedy`.
- **Policies compared:**
  1. `fixed` (`FixedSchedulePolicy`, hook=`none`): rigid static GTFS timetable, zero reassignments (`0` approvals, `0` buses moved).
  2. `greedy` (`GreedyPolicy`, hook=`none`): non-ML queue heuristic dispatching `1` bus per instant decision (zero approval delay, unbounded human approvals).
  3. `transitpulse` (`TransitPulsePolicy`, hook=`lightgbm_cpi`): 5-term CPI + trained LightGBM (`+15 min`) forecaster + grouped dispatch (up to `4` buses/approval), simulated auto-accept delay `60 s`.
  4. `transitpulse_limited` (`TransitPulseLimitedPolicy`, hook=`lightgbm_cpi`): same LightGBM forecaster, human throughput capped at **6 grouped approvals/hour**, up to **4 buses/approval**, random approval delay **60–180 s**.
- **Fleet & passenger conservation check (`capacity = 50`, `fifo` boarding):** **PASS** — `0` conservation violations across all `160` runs (`buses_used` matches `fixed` per `(scenario, scale, seed)` and `boarded + abandoned + still_waiting_end + still_onboard_end == arrivals` with `0` remainder).

---

## 1. Per-Scenario & Per-Policy Results (`mean ± std`, `n = 5` seeds per row)

| Scenario (split) | Scale | Policy | Hook | n | Eff. Wait (s) | p95 Wait (s) | Unserved (%) | Focus Zone Eff. Wait (s) | Rest Network Eff. Wait (s) | Gini | Buses Moved/day | Approvals/day | Deadhead (min) |
|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `basavanagudi_fair` (train) | 0.5× | `fixed` | `none` | 5 | 417.5 ± 1.9 | 2034.6 ± 29.0 | 3.19 ± 0.07 | 979.4 ± 16.6 | 352.2 ± 1.4 | 0.5984 ± 0.0016 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `basavanagudi_fair` (train) | 0.5× | `greedy` | `none` | 5 | 315.9 ± 2.6 | 1091.2 ± 22.9 | 1.06 ± 0.03 | 483.8 ± 22.4 | 296.3 ± 1.5 | 0.5561 ± 0.0023 | 768.6 ± 14.9 | 768.6 ± 14.9 | 3690.7 ± 380.2 |
| `basavanagudi_fair` (train) | 0.5× | `transitpulse` | `lightgbm_cpi` | 5 | 322.7 ± 2.4 | 1132.3 ± 17.7 | 0.80 ± 0.04 | 561.7 ± 21.6 | 294.9 ± 2.1 | 0.5553 ± 0.0022 | 1097.0 ± 4.4 | 870.4 ± 19.6 | 4427.1 ± 284.8 |
| `basavanagudi_fair` (train) | 0.5× | `transitpulse_limited` | `lightgbm_cpi` | 5 | 380.0 ± 2.1 | 1515.9 ± 27.0 | 1.94 ± 0.12 | 760.5 ± 20.0 | 335.8 ± 2.7 | 0.5794 ± 0.0023 | 295.0 ± 17.0 | 144.4 ± 1.7 | 1613.0 ± 43.3 |
| `basavanagudi_fair` (train) | 1.0× | `fixed` | `none` | 5 | 566.9 ± 1.1 | 2541.4 ± 2.3 | 6.92 ± 0.01 | 1445.0 ± 8.5 | 464.3 ± 1.5 | 0.6252 ± 0.0004 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `basavanagudi_fair` (train) | 1.0× | `greedy` | `none` | 5 | 409.5 ± 4.5 | 1824.7 ± 45.8 | 2.40 ± 0.06 | 984.9 ± 14.9 | 342.2 ± 3.7 | 0.6030 ± 0.0018 | 924.0 ± 12.6 | 924.0 ± 12.6 | 4628.5 ± 334.0 |
| `basavanagudi_fair` (train) | 1.0× | `transitpulse` | `lightgbm_cpi` | 5 | 449.0 ± 2.7 | 2077.3 ± 36.8 | 2.95 ± 0.14 | 1020.3 ± 36.7 | 382.2 ± 2.7 | 0.6015 ± 0.0021 | 1115.6 ± 7.1 | 578.8 ± 8.3 | 5617.2 ± 208.2 |
| `basavanagudi_fair` (train) | 1.0× | `transitpulse_limited` | `lightgbm_cpi` | 5 | 498.8 ± 4.7 | 2311.5 ± 16.8 | 4.47 ± 0.12 | 1239.9 ± 18.5 | 412.1 ± 3.3 | 0.6109 ± 0.0013 | 408.0 ± 10.7 | 145.0 ± 1.9 | 2296.0 ± 231.1 |
| `basavanagudi_fair` (train) | 1.5× | `fixed` | `none` | 5 | 761.6 ± 2.1 | 2755.6 ± 4.4 | 11.53 ± 0.06 | 1757.7 ± 7.1 | 645.2 ± 1.8 | 0.6074 ± 0.0003 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `basavanagudi_fair` (train) | 1.5× | `greedy` | `none` | 5 | 576.2 ± 6.0 | 2448.8 ± 8.3 | 5.30 ± 0.07 | 1390.2 ± 8.2 | 481.1 ± 6.5 | 0.6165 ± 0.0010 | 976.0 ± 18.0 | 976.0 ± 18.0 | 5435.7 ± 412.0 |
| `basavanagudi_fair` (train) | 1.5× | `transitpulse` | `lightgbm_cpi` | 5 | 622.4 ± 6.1 | 2519.6 ± 6.4 | 6.38 ± 0.15 | 1393.4 ± 18.7 | 532.3 ± 8.3 | 0.6096 ± 0.0016 | 1123.8 ± 14.3 | 513.4 ± 17.2 | 7066.7 ± 828.7 |
| `basavanagudi_fair` (train) | 1.5× | `transitpulse_limited` | `lightgbm_cpi` | 5 | 688.1 ± 3.9 | 2634.3 ± 6.7 | 8.41 ± 0.09 | 1576.5 ± 15.6 | 584.3 ± 3.8 | 0.6069 ± 0.0011 | 434.0 ± 8.9 | 146.2 ± 1.8 | 2984.5 ± 147.1 |
| `normal_weekday` (train) | 1.0× | `fixed` | `none` | 5 | 477.9 ± 2.1 | 2276.3 ± 10.0 | 4.01 ± 0.05 | 721.4 ± 12.1 | 461.6 ± 2.9 | 0.6122 ± 0.0006 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `normal_weekday` (train) | 1.0× | `greedy` | `none` | 5 | 331.7 ± 3.4 | 1188.2 ± 21.2 | 1.05 ± 0.03 | 503.0 ± 8.5 | 320.2 ± 3.2 | 0.5658 ± 0.0021 | 926.4 ± 15.4 | 926.4 ± 15.4 | 4261.4 ± 461.1 |
| `normal_weekday` (train) | 1.0× | `transitpulse` | `lightgbm_cpi` | 5 | 376.4 ± 3.1 | 1469.5 ± 17.4 | 1.19 ± 0.10 | 593.6 ± 12.3 | 361.9 ± 3.8 | 0.5737 ± 0.0029 | 1121.4 ± 5.4 | 584.2 ± 9.3 | 5716.6 ± 120.5 |
| `normal_weekday` (train) | 1.0× | `transitpulse_limited` | `lightgbm_cpi` | 5 | 418.1 ± 3.6 | 1800.2 ± 45.5 | 2.21 ± 0.13 | 668.9 ± 16.7 | 401.3 ± 4.5 | 0.5880 ± 0.0021 | 398.0 ± 5.8 | 145.8 ± 2.9 | 2180.6 ± 193.0 |
| `route_failure_401k` (train) | 1.0× | `fixed` | `none` | 5 | 519.6 ± 1.8 | 2408.5 ± 5.6 | 5.52 ± 0.04 | 823.2 ± 4.8 | 485.3 ± 2.1 | 0.6200 ± 0.0004 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `route_failure_401k` (train) | 1.0× | `greedy` | `none` | 5 | 352.8 ± 3.8 | 1323.1 ± 27.9 | 1.40 ± 0.04 | 527.4 ± 9.0 | 333.1 ± 3.3 | 0.5757 ± 0.0018 | 920.8 ± 22.0 | 920.8 ± 22.0 | 4247.8 ± 396.2 |
| `route_failure_401k` (train) | 1.0× | `transitpulse` | `lightgbm_cpi` | 5 | 408.7 ± 7.5 | 1695.3 ± 51.9 | 1.98 ± 0.13 | 666.4 ± 25.0 | 379.6 ± 6.9 | 0.5865 ± 0.0029 | 1124.4 ± 5.8 | 570.6 ± 12.6 | 5726.7 ± 224.6 |
| `route_failure_401k` (train) | 1.0× | `transitpulse_limited` | `lightgbm_cpi` | 5 | 453.7 ± 6.3 | 2088.4 ± 52.6 | 3.19 ± 0.16 | 726.4 ± 15.5 | 423.0 ± 6.5 | 0.5991 ± 0.0022 | 409.4 ± 8.7 | 145.8 ± 2.9 | 2140.7 ± 143.3 |
| `test_majestic_rain_surge` (test) | 1.0× | `fixed` | `none` | 5 | 566.2 ± 2.0 | 2497.8 ± 4.4 | 5.96 ± 0.07 | 1174.0 ± 12.2 | 508.8 ± 2.9 | 0.6189 ± 0.0004 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `test_majestic_rain_surge` (test) | 1.0× | `greedy` | `none` | 5 | 428.1 ± 6.2 | 1879.2 ± 108.3 | 2.10 ± 0.12 | 788.1 ± 23.4 | 394.1 ± 6.5 | 0.5986 ± 0.0032 | 919.6 ± 20.6 | 919.6 ± 20.6 | 4765.8 ± 420.7 |
| `test_majestic_rain_surge` (test) | 1.0× | `transitpulse` | `lightgbm_cpi` | 5 | 461.3 ± 4.7 | 2088.5 ± 9.6 | 2.45 ± 0.09 | 759.4 ± 38.6 | 433.1 ± 6.8 | 0.5966 ± 0.0009 | 1121.8 ± 6.1 | 569.6 ± 9.7 | 6121.0 ± 346.9 |
| `test_majestic_rain_surge` (test) | 1.0× | `transitpulse_limited` | `lightgbm_cpi` | 5 | 506.3 ± 3.4 | 2283.3 ± 13.4 | 3.80 ± 0.12 | 952.7 ± 22.2 | 464.2 ± 4.3 | 0.6062 ± 0.0011 | 409.0 ± 6.9 | 145.4 ± 1.1 | 2518.0 ± 259.0 |
| `test_route_failure_252f` (test) | 1.0× | `fixed` | `none` | 5 | 503.5 ± 1.9 | 2358.3 ± 6.7 | 4.89 ± 0.05 | 666.0 ± 5.5 | 491.3 ± 2.1 | 0.6172 ± 0.0004 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `test_route_failure_252f` (test) | 1.0× | `greedy` | `none` | 5 | 349.6 ± 7.1 | 1311.1 ± 59.9 | 1.22 ± 0.04 | 417.7 ± 11.0 | 344.5 ± 7.2 | 0.5739 ± 0.0035 | 926.8 ± 16.6 | 926.8 ± 16.6 | 4217.5 ± 439.8 |
| `test_route_failure_252f` (test) | 1.0× | `transitpulse` | `lightgbm_cpi` | 5 | 398.2 ± 6.6 | 1609.3 ± 43.8 | 1.64 ± 0.13 | 511.5 ± 18.0 | 389.8 ± 7.9 | 0.5820 ± 0.0034 | 1123.8 ± 6.3 | 573.4 ± 13.0 | 5551.0 ± 336.9 |
| `test_route_failure_252f` (test) | 1.0× | `transitpulse_limited` | `lightgbm_cpi` | 5 | 442.1 ± 2.6 | 2032.6 ± 29.5 | 2.88 ± 0.09 | 574.3 ± 18.6 | 432.3 ± 2.8 | 0.5967 ± 0.0010 | 402.4 ± 8.2 | 145.8 ± 2.9 | 2091.5 ± 236.5 |
| `test_itpl_surge` (test — weak surge) | 1.0× | `fixed` | `none` | 5 | 476.8 ± 2.4 | 2271.5 ± 6.4 | 4.00 ± 0.05 | 428.1 ± 12.4 | 477.2 ± 2.5 | 0.6118 ± 0.0005 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| `test_itpl_surge` (test — weak surge) | 1.0× | `greedy` | `none` | 5 | 332.3 ± 3.4 | 1196.3 ± 28.5 | 1.04 ± 0.03 | 377.0 ± 22.5 | 331.9 ± 3.3 | 0.5657 ± 0.0031 | 921.6 ± 15.4 | 921.6 ± 15.4 | 4196.4 ± 351.6 |
| `test_itpl_surge` (test — weak surge) | 1.0× | `transitpulse` | `lightgbm_cpi` | 5 | 379.6 ± 3.8 | 1491.7 ± 21.2 | 1.26 ± 0.12 | 404.4 ± 11.7 | 379.4 ± 3.7 | 0.5755 ± 0.0028 | 1123.2 ± 7.7 | 580.0 ± 9.4 | 5635.1 ± 190.5 |
| `test_itpl_surge` (test — weak surge) | 1.0× | `transitpulse_limited` | `lightgbm_cpi` | 5 | 418.2 ± 1.6 | 1802.0 ± 23.4 | 2.25 ± 0.06 | 417.2 ± 10.1 | 418.2 ± 1.6 | 0.5883 ± 0.0009 | 392.8 ± 6.6 | 145.0 ± 2.0 | 2109.4 ± 221.5 |

> **Focus-zone definitions:** `basavanagudi_fair` & `normal_weekday` → `Bull Temple 2km zone`; `route_failure_401k` → `Failed 401-K stops`; `test_majestic_rain_surge` → `Majestic hub zone`; `test_route_failure_252f` → `Failed 252-F stops`; `test_itpl_surge` → `ITPL surge zone`. Note also `normal_weekday` already cuts effective wait by **21.2%** (`-35.4%` p95, `-70.3%` unserved) under `TransitPulse` (vs `-20.8%` on `basavanagudi_fair@1.0`), showing that much of the network-wide wait reduction comes from dynamically redeploying slack buses on normal demand while event scenarios concentrate gains in the focus zone (**-29.4%** at Basavanagudi, **-35.3%** on held-out Majestic rain surge).

---

## 2. Reductions vs `FixedSchedule` (`mean` over `n = 5` seeds)

| Scenario (split) | Scale | Policy | Eff. Wait Red. | p95 Wait Red. | Unserved Red. | Focus Zone Wait Red. |
|---|---:|---|---:|---:|---:|---:|
| `basavanagudi_fair` (train) | 0.5× | `transitpulse` | +22.7% | +44.3% | +74.8% | +42.6% |
| `basavanagudi_fair` (train) | 0.5× | `transitpulse_limited` | +9.0% | +25.5% | +39.1% | +22.3% |
| `basavanagudi_fair` (train) | 1.0× | `transitpulse` | +20.8% | +18.3% | +57.4% | +29.4% |
| `basavanagudi_fair` (train) | 1.0× | `transitpulse_limited` | +12.0% | +9.0% | +35.4% | +14.2% |
| `basavanagudi_fair` (train) | 1.5× | `transitpulse` | +18.3% | +8.6% | +44.7% | +20.7% |
| `basavanagudi_fair` (train) | 1.5× | `transitpulse_limited` | +9.7% | +4.4% | +27.0% | +10.3% |
| `normal_weekday` (train) | 1.0× | `transitpulse` | +21.2% | +35.4% | +70.3% | +17.7% |
| `normal_weekday` (train) | 1.0× | `transitpulse_limited` | +12.5% | +20.9% | +44.9% | +7.3% |
| `route_failure_401k` (train) | 1.0× | `transitpulse` | +21.3% | +29.6% | +64.2% | +19.0% |
| `route_failure_401k` (train) | 1.0× | `transitpulse_limited` | +12.7% | +13.3% | +42.3% | +11.8% |
| `test_majestic_rain_surge` (test) | 1.0× | `transitpulse` | +18.5% | +16.4% | +58.9% | +35.3% |
| `test_majestic_rain_surge` (test) | 1.0× | `transitpulse_limited` | +10.6% | +8.6% | +36.2% | +18.8% |
| `test_route_failure_252f` (test) | 1.0× | `transitpulse` | +20.9% | +31.8% | +66.5% | +23.2% |
| `test_route_failure_252f` (test) | 1.0× | `transitpulse_limited` | +12.2% | +13.8% | +41.0% | +13.8% |
| `test_itpl_surge` (test) | 1.0× | `transitpulse` | +20.4% | +34.3% | +68.5% | +5.5% |
| `test_itpl_surge` (test) | 1.0× | `transitpulse_limited` | +12.3% | +20.7% | +43.7% | +2.6% |

---

## 3. Paired Per-Seed Differences: `TransitPulse − Greedy` (`mean ± std`, `n = 5`)

*(Negative values indicate `TransitPulse` is lower/better than `Greedy` on wait, unserved share, Gini, approvals, or deadhead.)*

| Scenario (split) | Scale | n | Δ Eff. Wait (s) | Δ p95 Wait (s) | Δ Unserved (pp) | Δ Focus Wait (s) | Δ Rest Wait (s) | Δ Gini | Δ Buses Moved | Δ Approvals | Δ Deadhead (min) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `basavanagudi_fair` (train) | 0.5× | 5 | +6.8 ± 3.3 | +41.2 ± 27.5 | -0.26 ± 0.05 | +77.9 ± 35.4 | -1.4 ± 3.1 | -0.0008 ± 0.0038 | +328.4 ± 18.1 | +101.8 ± 31.9 | +736.4 ± 292.0 |
| `basavanagudi_fair` (train) | 1.0× | 5 | +39.5 ± 2.1 | +252.5 ± 35.5 | +0.55 ± 0.12 | +35.4 ± 23.9 | +40.0 ± 4.6 | -0.0015 ± 0.0024 | +191.6 ± 16.9 | -345.2 ± 17.8 | +988.8 ± 421.8 |
| `basavanagudi_fair` (train) | 1.5× | 5 | +46.2 ± 7.0 | +70.8 ± 11.7 | +1.08 ± 0.17 | +3.2 ± 21.8 | +51.2 ± 9.0 | -0.0069 ± 0.0008 | +147.8 ± 30.5 | -462.6 ± 31.4 | +1631.0 ± 455.2 |
| `normal_weekday` (train) | 1.0× | 5 | +44.8 ± 5.9 | +281.3 ± 34.0 | +0.14 ± 0.12 | +90.5 ± 16.6 | +41.7 ± 6.3 | +0.0079 ± 0.0042 | +195.0 ± 17.2 | -342.2 ± 21.6 | +1455.3 ± 415.1 |
| `route_failure_401k` (train) | 1.0× | 5 | +55.9 ± 11.0 | +372.1 ± 74.8 | +0.58 ± 0.16 | +139.1 ± 32.8 | +46.5 ± 10.0 | +0.0107 ± 0.0041 | +203.6 ± 22.4 | -350.2 ± 31.5 | +1478.9 ± 443.8 |
| `test_majestic_rain_surge` (test) | 1.0× | 5 | +33.2 ± 8.9 | +209.3 ± 101.7 | +0.35 ± 0.18 | -28.6 ± 39.2 | +39.0 ± 10.4 | -0.0020 ± 0.0037 | +202.2 ± 23.8 | -350.0 ± 25.8 | +1355.2 ± 519.2 |
| `test_route_failure_252f` (test) | 1.0× | 5 | +48.6 ± 12.7 | +298.2 ± 86.8 | +0.42 ± 0.12 | +93.8 ± 17.5 | +45.3 ± 14.4 | +0.0082 ± 0.0042 | +197.0 ± 21.4 | -353.4 ± 23.6 | +1333.5 ± 339.5 |
| `test_itpl_surge` (test — weak) | 1.0× | 5 | +47.3 ± 6.2 | +295.4 ± 43.8 | +0.22 ± 0.13 | +27.4 ± 18.9 | +47.5 ± 6.2 | +0.0097 ± 0.0048 | +201.6 ± 19.4 | -341.6 ± 19.6 | +1438.7 ± 334.4 |

### Plain Statement: Where `TransitPulse` Is **NOT** Better Than `Greedy`

- **Network-wide mean effective wait & p95 wait:** `TransitPulse` is **worse** than instantaneous `Greedy` across **all 8 scenarios/scales** (`+6.8 ± 3.3 s` to `+55.9 ± 11.0 s` higher mean wait; `+41.2 ± 27.5 s` to `+372.1 ± 74.8 s` higher p95 wait).
- **Unserved share & rest-of-network wait:** `TransitPulse` is **worse** than `Greedy` on **7 of 8** scenario/scales (`1.0×` and `1.5×`, by `+0.14` to `+1.08 pp` unserved and `+39.0` to `+51.2 s` rest-of-network wait; only better at `basavanagudi_fair@0.5` with `-0.26 ± 0.05 pp` unserved and `-1.4 ± 3.1 s` rest-of-network wait).
- **Focus-zone wait:** `TransitPulse` is **worse** than `Greedy` on **7 of 8** scenario/scales (`+3.2 s` to `+139.1 s` slower), winning only on held-out `test_majestic_rain_surge` (`-28.6 ± 39.2 s`).
- **Wait inequality (Gini):** `TransitPulse` is marginally **worse** on `normal_weekday`, `route_failure_401k`, `test_route_failure_252f`, and `test_itpl_surge` (`+0.0079` to `+0.0107`), while slightly better on all three `basavanagudi_fair` scales and `test_majestic_rain_surge` (`-0.0008` to `-0.0069`).
- **Fleet churn & deadhead:** `TransitPulse` moves more buses (`+147.8` to `+328.4`/day) and incurs more deadhead minutes (`+736.4` to `+1631.0 min`/day) than `Greedy` in all 8 cases.
- **Where `TransitPulse` clearly improves operational feasibility:** At `1.0×` and `1.5×` demand, grouped recommendations cut required admin approvals by **341.6 to 462.6 decisions/day** (`513–584` vs `920–976`), and `TransitPulse-limited` lowers human approvals to **`144–146/day` (`~6/hr`)** while cutting deadhead below `Greedy` (`~2,092–2,985 min` vs `~4,196–5,436 min`).

---

## 4. Limitations

- **Rigid baseline timetable:** `FixedSchedulePolicy` executes static GTFS trips with zero headway control or holding, so percentage gains measure improvement over an unreactive fixed timetable rather than a modern dynamic CAD/AVL controller. `GreedyPolicy` outperforms `TransitPulse` on raw wait times when allowed ~920+ instant approvals/day without operator delay.
- **Simulated human approval:** `TransitPulse` assumes a uniform `60 s` auto-accept delay (`~570–870` approvals/day, still above realistic single-operator capacity), and `TransitPulse-limited` models bounded operator capacity (`6` grouped approvals/hour, `60–180 s` delay) via simulation rather than live dispatcher trials measuring cognitive load, declines, or overrides.
- **Synthetic demand model:** Passenger arrivals, destination choice, priority class proportions (`78%/10%/8%/4%`), and patience (`2700 s ± 600 s`) are generated from calibrated assumptions (`simulator/config.yaml`) and 2011 BBMP ward weights rather than empirical BMTC farebox/AFC logs.
- **Single pilot network:** All 160 runs cover only the 24-route, 646-stop Bengaluru pilot subnetwork (`~2,153–2,208` bus blocks); scaling to the full BMTC fleet (`6,981` vehicles across `50` depots) and multi-depot pull-out constraints is unverified.
- **Route failure recovery:** Under abrupt service loss, approval latency (`60 s`) and donor-route headway/minimum-service constraints slow backfill on sole-route stops:
  - In `route_failure_401k` (`08:00–11:00`, failed `401-K` stops), `TransitPulse` lowers focus-zone effective wait from `823.2 ± 4.8 s` (`fixed`) to **`666.4 ± 25.0 s`** (**-19.0%**, network eff. wait `-21.3%`, unserved `-64.2%`), which remains **`+139.1 ± 32.8 s` slower** than `Greedy`'s `527.4 ± 9.0 s`; `TransitPulse-limited` achieves **`726.4 ± 15.5 s`** (**-11.8%**).
  - In held-out `test_route_failure_252f` (`failed 252-F stops`), `TransitPulse` lowers focus-zone wait from `666.0 ± 5.5 s` (`fixed`) to **`511.5 ± 18.0 s`** (**-23.2%**, network eff. wait `-20.9%`, unserved `-66.5%`), **`+93.8 ± 17.5 s` slower** than `Greedy`'s `417.7 ± 11.0 s`; `TransitPulse-limited` reaches **`574.3 ± 18.6 s`** (**-13.8%**).
- **Weak test scenario note (`test_itpl_surge`):** `test_itpl_surge` starts at only `428.1 ± 12.4 s` focus-zone wait under `FixedSchedule` (below the network mean `476.8 ± 2.4 s`), yielding only a `-5.5%` focus-zone reduction under `TransitPulse` (`404.4 ± 11.7 s`).

---

## 5. Reproducibility Reference

```powershell
simulator\.venv\Scripts\python.exe -m simulator.evaluate --seeds 5 --workers 6 --admin-delay-sec 60 --evaluation
```

- Raw CSV (`160` rows): `docs/evaluation_results.csv`
- Summary JSON: `simulator/out/phase6_summary.json`
