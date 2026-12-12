# TransitPulse Simulation & Modeling Assumptions

Every synthetic demand, passenger behavior, and operational assumption in the TransitPulse simulator is documented below and kept outside application code in [`simulator/config.yaml`](../simulator/config.yaml) and [`contracts/constants.yaml`](../contracts/constants.yaml). All evaluation results are **simulation-based**.

---

## 1. Passenger Behavioral Assumptions

1. **First-Bus Any-Route Boarding**
   - A waiting passenger at `origin_stop` with destination `destination_stop_id` is **not** tied to a single pre-selected route.
   - Instead, they board the **first arriving bus** (on any active route/pattern) whose remaining downstream `stop_sequence` includes `destination_stop_id`.
   - Rationale: reflects real commuter behavior on overlapping BMTC corridors (e.g., Majestic, Silk Board, KR Market).

2. **Patience & Queue Reneging (`abandoned`)**
   - Passengers abandon a stop queue (`status = 'abandoned'`) if their wait exceeds a stop-level patience threshold drawn per rider:
     $$\text{patience}_i = \max\!\bigl(300\text{ s},\ 2700\text{ s} + \mathcal{U}(-600, +600)\bigr)$$
     (mean **45 minutes**, uniform `±10 min` jitter, minimum `5 min`).
   - Abandoned passengers leave the queue and are counted as **unserved** (`share_unserved_pct`) and in **effective wait** (up to the timestamp they abandoned).

3. **Boarding Discipline (`boarding_order`)**
   - **Baseline fixed-schedule mode** (`boarding_order: "fifo"`): passengers eligible for the arriving bus board in strict arrival order (`created_at`, tie-broken by sequence).
   - **TransitPulse priority mode** (`boarding_order: "priority"`): passengers are ordered by `base_weight(priority_class) + wait_sec / aging_step_sec` using constants from `contracts/constants.yaml` (`disabled: 4.0`, `senior: 3.0`, `student: 1.5`, `general: 1.0`, aging `+1.0` per `300 s`).

4. **Bus Capacity**
   - Every bus has nominal capacity **`50` passengers** (seated + standing combined), read from `contracts/constants.yaml#fleet.default_bus_capacity`.
   - When `onboard_count == capacity`, remaining eligible riders at the stop cannot board, transition to `status = 'bypassed'`, and increment `bypass_count`.

5. **No-Service Arrival Suppression (`no_service_skipped`)**
   - Arrivals sampled after the day's final scheduled departure serving `(origin_stop, destination_stop)` are not admitted to queues (counted separately as `no_service_skipped`), preventing synthetic overnight stranded riders after transit closes.

---

## 2. Demand, Network & GTFS Assumptions

1. **Double-Peak Daily Demand Curve (`hourly_multipliers`)**
   - Metro hourly ridership was intentionally skipped (`CONTEXT.md` Section 7.1). The 24-hour shape is modeled explicitly as a normalized double-peak urban commute curve (mean = `1.00`), peaking in the morning (`08:00–10:00`, up to `2.00×`) and evening (`17:00–20:00`, up to `2.10×`).

2. **Fixed-Schedule Calibration (`base_rate = 16,500 pax/hr`)**
   - `base_rate` was calibrated solely on the fixed-schedule weekday baseline (`fifo`, `seed=42`) so morning and evening peaks reach **80–100% `p90` segment load factor** (`86.0%` morning `08–10h`, `84.4%–100.0%` evening `17–20h`) while midday off-peak mean load stays clearly lower (`20.6%–25.3%`). Never tuned against TransitPulse AI dispatch results.

3. **Ward & Stop Demand Weights**
   - Derived from BBMP 2011 census ward populations (`ward_weights.csv`) split across nearest-centroid stops and weighted by route count across all trips (`w_ward_routes`). Normalized over the origin-eligible stops (excluding the 8 pure alighting-only terminal nodes that have zero departing trips).
   - Optional `interchange_multiplier` defaults to `1.0` (no overrides in baseline).

4. **Excluded Special Routes (`exclude_routes`)**
   - `V-DIVYA DARSHANA-4` (a 2-trip/day special circular sightseeing route ending before 11:00 AM) is excluded from OD and scheduled arrivals so its 100-seat daily supply does not distort regular commuter corridor unserved metrics.

5. **Downstream OD Model**
   - Destinations are strictly downstream along an active pattern serving the origin, weighted by $\exp(-\text{dist\_km} / 4.0) \cdot \max(w_{\text{ward\_routes}}, 10^{-5}) \cdot n_{\text{trips}}$.

6. **Scheduled Travel Times**
   - Bus segment travel times come directly from GTFS `stop_times.csv` (`departure_time` → next `arrival_time`), stretched proportionally (`1 / speed_factor`) during `city_surge` rain/congestion events.

---

## 3. Ticketing, Sensors & Ground-Truth Isolation

1. **Priority Shares**: `78%` `general`, `10%` `student`, `8%` `senior`, `4%` `disabled`.
2. **Ticketing & Pass Taps**: `35%` of valid boardings use a smartcard `pass_tap` (`destination_stop = NULL`); `65%` receive a point-to-point `ticket`.
3. **Door APC Sensor Noise**: Non-faulty sensors experience `4%` per-direction `±1` miscount probability and `1%` transient `(0, 0)` dropout probability.
4. **Injected Anomalies & Strict Evaluation Isolation**:
   - `missing_tickets` (`5%` of trips, `60%` boardings unticketed), `slow_ticketing` (`3%` of trips, `2–4` stop timestamp lag), `over_travel` (`4%` of tickets printed short of actual alighting stop), and `sensor_fault` (`3%` of buses, 1-trip zero or stuck reads).
   - Ground-truth labels are written exclusively to `anomaly_ground_truth` (DB) or `<run>_ground_truth.jsonl` (JSONL). Backend services and anomaly detectors must never read them.

---

## 4. Scenario Splits & Held-Out Guard

- **`train` / `val` splits**: Include `normal_weekday`, `basavanagudi_fair` (64 stops within `2.0 km` of Bull Temple `12.9427, 77.5678`, `4.0×`, `17:00–20:00`), `route_failure_401k` (high-impact 08:00–11:00 cancellation; 76/92 sole-route stops), `route_failure_500d` (mild redundant-corridor case), and randomized scenarios generated by `simulator/generate_scenarios.py` over non-test hubs/routes.
- **`test` split (held-out)**: Unseen zones, magnitudes, and failure routes (`test_itpl_surge`, `test_majestic_rain_surge`, `test_route_failure_252f`), each verified by `generate_scenarios.py` to have `<= 30%` stop overlap against all `train + val` events (`0.0%`, `4.8%`, `5.6%`). Execution is blocked unless `--evaluation` is explicitly passed and every run is audited in `simulator/out/test_access.log`.

---

## 5. Bus Modeling & Reassignment Mechanics

- **Vehicle Trip Chaining**: Buses are modeled as persistent physical vehicles (`bus_id`, e.g., `BUS-401-K-01`) deterministically chained across scheduled trips on their home route (`end_stop == next_start_stop` with `turnaround_buffer_sec = 120 s`), retaining `capacity = 50` across all trips.
- **Reassignment Granularity**: Actions operate at vehicle-trip level via `ReassignAction(bus_id, from_route_id, to_route_id, to_pattern_id, effective_time_sec, duration_sec, deadhead_sec, reason)`, cancelling overlapping unstarted donor trips (if any) and dispatching a synthetic trip on `to_pattern_id` once deadhead travel completes.
- **Operational Constraints** (`contracts/constants.yaml`):
  - Fixed route network (patterns/stops never altered); only buses move between routes.
  - Minimum route service: `min_buses_per_route = 1` and `max_headway_sec = 1800 s` enforced per direction on donor routes before cancelling any scheduled trip.
  - Deadhead travel time: `max(min_deadhead_sec=60 s, round(haversine_km / 20.0 km/h * 3600))` from the bus's current coordinates to `to_pattern_id`'s start stop.
  - Throttling & cooldown: `decision_interval_sec = 300 s`, `max_moves_per_interval = 3`, `bus_cooldown_sec = 1800 s`.
- **Policy Isolation**: `Policy.decide(state, t)` receives strictly observable `PolicyState` (current stop queues/waits, active/idle bus coordinates/loads/cooldowns, recent APC sensor events, pattern templates, and eligible donors) with zero future-arrival or `anomaly_ground_truth` visibility.
- **`GreedyPolicy` Disclaimer**: The Step 5 `GreedyPolicy` is a simple non-ML queue-pressure heuristic built solely to verify dispatch mechanics; ML demand forecasting and OR-Tools optimization arrive in Phase 3/4.
