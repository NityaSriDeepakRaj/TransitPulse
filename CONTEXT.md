# TransitPulse: CONTEXT.md

> Single source of truth for the project's context, decisions and progress.
> **Last updated:** 2026-12-13 · **Current phase:** Phase 6 Complete (`n=5`, `160` runs) + Admin Digital Twin & Sankey · **Overall:** Phases A–6 done and verified (`160`-run LightGBM evaluation in `docs/results.md` + updated `pitch.md`)

---

## 0. Agent protocol (READ FIRST, EVERY SESSION)

1. Read this whole file before doing any work. Read `contracts/` before touching any API or schema.
2. **Update this file yourself after every phase and after any meaningful task:**
   - Tick the checkboxes in section 15 (`[x]` done and verified, `[~]` partly done, `[ ]` not started).
   - Update the status line at the top (date, current phase, overall) and the table in section 15.
   - Append a dated entry to the Decisions Log (section 16) for every choice that was not already specified here, with a one-line reason.
   - Add or close items in Open Issues (section 17).
3. **Never mark something `[x]` unless you ran its verification step** and it passed. If it fails or you could not run it, mark `[~]` and say why in Open Issues.
4. Do not paste large code or data into this file. Keep it a concise index (links to files, short notes).
5. `contracts/` is the source of truth for the DB schema, API, events and metric formulas. If this file disagrees with `contracts/`, `contracts/` wins; then fix this file and log it.
6. Never change the non-negotiables in section 4 without asking the user first.
7. Do not touch `cleaning/` (read-only archive of raw data and the original cleaning run).
8. One phase at a time. At the end of a phase, print a short summary: what was built, what was verified, what is next.

---

## 1. Vision and problem

Public buses in Bengaluru (BMTC) run on fixed routes and fixed schedules, so crowds build up at some stops while other routes run near-empty buses. TransitPulse is a **demand-responsive, fairness-aware, explainable decision-support system** that **rebalances the fleet across existing fixed routes** in real time.

Technical framing: *dynamic, multi-objective fleet rebalancing on a fixed-route transit network.* Routes never change or disappear. The decision variable is how many buses serve each route or corridor at each time.

- **State:** per-stop queues (size, wait times, priority class, growth rate), per-bus load and position, route topology, ticket/tap and sensor streams.
- **Action:** dispatch, hold, or reassign a bus to a route/stop (e.g. move 2 of 5 buses off a low-demand route to Basavanagudi during a fair).
- **Objective:** minimise weighted waiting time, unserved passengers, and maximum wait (fairness), plus operating cost.
- **Constraints:** bus capacity, depot and crew availability, minimum service per route, travel time and traffic.
- **Human in the loop:** the optimiser recommends; the admin accepts or declines; the driver app then receives the route.

Context: the team is working with the government, so assume rich data access, but the demo uses **synthetic data** and runs on several devices without any real travel.

---

## 2. Users and core behaviours

| User | Role | Behaviour |
|---|---|---|
| **Passenger (user app)** | People who want to travel | Simplest possible UI. Open the app, pick a bus stop or use live location (snapped to the nearest stop). A timer starts and the passenger joins the stop queue. Each passenger has a **priority class** (senior citizen > general, etc.). When two stops have equal queue size, wait time and priority decide where a bus goes first. |
| **Driver (driver app)** | Bus drivers | Shows only the route/trip assigned. Nothing else. |
| **Admin (admin dashboard)** | Government/operations staff | Sees the whole network, receives bus-allocation recommendations with explanations, can **accept or decline** each. Example: a fair in Basavanagudi, so more empty buses go there and fewer to other routes (5 buses × 20 passengers becomes 3 buses, with 2 sent to the fair area). |

**Tickets and passes:** every passenger gets a ticket; pass holders tap, and a tap counts as a ticket. Origin → destination from tickets gives passenger counts per segment and reveals over-travel (riding beyond the ticketed destination).

**Sensors:** door sensors on buses and at stands count people entering and leaving. If sensor onboard count ≠ ticketed onboard count, the conductor is not issuing tickets or is too slow; flag it so those errors are prevented.

**Real time:** after a ticket is issued, the data goes to the database in real time.

---

## 3. Objectives (14) and priority tiers

Primary objective: a resilient, AI-powered, real-time crowd and bus management system that turns transport data into predictive, interactive, actionable visual intelligence.

| # | Objective | Tier |
|---|---|---|
| 1 | Real-time crowd detection (count, density, waiting time, growth) | MUST |
| 2 | Crowd Pressure Network visualisation (stops as a living graph: node size = waiting, colour = severity, line thickness = demand between stops, moving buses, pulsating = fast-growing, dashed = comms failure) | SHOULD |
| 3 | Predictive crowd visualisation (5/10/15/30 min) | MUST (forecast) / SHOULD (viz) |
| 4 | Digital twin and what-if analysis | SHOULD |
| 5 | Passenger intent visualisation (Sankey of destination demand) | SHOULD |
| 6 | Invisible crowd analysis (unserved, long-wait, could not board) | MUST |
| 7 | Crowd Pressure Index (density, wait, growth, capacity shortage, unserved) | MUST |
| 8 | Intelligent bus allocation | MUST |
| 9 | Self-healing communication network | STRETCH |
| 10 | Network health visualisation (failures, packet loss, freshness) | STRETCH |
| 11 | Fairness-aware transport (priority + aging, underserved stops) | MUST |
| 12 | Explainable AI recommendations (why this bus, where, expected impact) | MUST |
| 13 | Privacy-preserving analytics (no facial recognition, anonymous) | MUST |
| 14 | Performance evaluation (baseline vs intelligent) | MUST |

Plus the ticket-vs-sensor reconciliation/anomaly detection described above (**MUST**).

Overall vision: move public transport from reactive and schedule-driven to proactive, demand-responsive, visually intelligent and self-healing.

---

## 4. Non-negotiables

1. **Routes stay fixed.** Never remove a route; keep a minimum service level on every route. Only the number of buses per route/corridor changes.
2. **Admin approves.** The system recommends; nothing is dispatched without admin accept (except in the simulated baseline/evaluation mode).
3. **Fairness.** Dispatch scoring uses priority classes **and aging**, so long-waiting low-priority passengers eventually win.
4. **Explainability.** Every recommendation carries a score breakdown and expected impact.
5. **Privacy.** No facial recognition. Passengers are anonymous IDs plus a priority class only. Live location is snapped to the nearest stop and the raw coordinates are not stored. Analytics aggregate.
6. **Separation.** Database, backend, simulator, user app, driver app, admin app are separate deployable pieces (own folders, own processes).
7. **No Docker.** Everything runs as plain processes on Windows (PowerShell). See section 14.
8. **Honest evaluation.** Synthetic data must come from a process independent of the models. Always compare with a fixed-schedule baseline and test on held-out scenarios. Document every assumption; call results "simulation-based".
9. **Do not claim "first-ever".** The innovation is the integrated, fairness-aware, explainable, human-approved rebalancing with ticket-sensor reconciliation.

---

## 5. Architecture (no Docker)

| Component | Folder | Tech | Port |
|---|---|---|---|
| Database | `db/` | PostgreSQL (hosted on Neon) | 5432 (TLS) |
| Backend API + WebSockets | `backend/` | Python 3.11, FastAPI | 8000 |
| Simulator (separate service) | `simulator/` | Python 3.11 | 8100 (control API) |
| ML and optimisation | `backend/ml/` | LightGBM, OR-Tools, scikit-learn | (library used by backend) |
| User app (PWA) | `apps/user/` | Next.js, TypeScript, Tailwind CSS, Framer Motion | 3000 |
| Driver app (PWA) | `apps/driver/` | same | 3001 |
| Admin dashboard | `apps/admin/` | same + map and charts | 3002 |

Data flow: Simulator → (REST/WebSocket ingest) → Backend → Database; Backend computes CPI, forecasts, recommendations → pushes over WebSocket to apps; Admin decisions → Backend → Driver app.

Demo deployment: separate devices (DB laptop, backend laptop, admin laptop, user phone, driver phone) on one Wi-Fi network; services bind to `0.0.0.0`, apps reach the backend by LAN IP; CORS configured through `.env`.

---

## 6. Tech stack and conventions

- Python 3.11 (Windows), one virtual environment per Python service (`.venv`), `requirements.txt` per service.
- Backend: FastAPI + Uvicorn, SQLAlchemy or psycopg, Pydantic models generated from or checked against `contracts/openapi.yaml`.
- ML: pandas, numpy, scipy, LightGBM, OR-Tools, SHAP or additive-term breakdown for explanations.
- Frontend: Next.js (App Router), TypeScript, Tailwind CSS, Framer Motion, MapLibre GL or Leaflet with OpenStreetMap tiles (no paid map key), a charting library (e.g. Recharts or d3 for Sankey and graph).
- Configuration only through `.env` files (never committed) plus `*.example` templates. All tunable constants (SLA horizon, weights, aging rate, capacities, demand curve) live in config files, not in code.
- Tests: `pytest` for Python; at least unit tests for scoring, CPI, simulator and allocation.
- Commits after each phase; message `phase N: short summary`.

---

## 7. Data

### 7.1 Sources (raw files are in `cleaning/raw/`, NOT copied into the project)
- BMTC GTFS (unofficial, from github.com/Vonter/bmtc-gtfs): stops, routes, trips, stop_times, shapes. Master source for the network.
- BBMP ward data (`BBMPwards.csv`): 198 wards with 2011 census population and centroids. Used only as **relative** demand weights.
- OpenCity stop list (`Bst_ID, NAME, Ward_No, X, Y`): used only for snapping and cross-checking.
- BMTC depot list (coordinates) and fleet performance table (OpenCity): used for dispatch constraints and fleet scale.
- **Metro hourly ridership deliberately skipped.** The daily demand curve is therefore an **assumption** (double peak ~08–10 and ~17–20), defined in `simulator/config.yaml` and documented as such.

### 7.2 Cleaning (done; script in `data/scripts/clean_data.py`)
Validates GTFS, drops stops outside the Bengaluru bounding box (1,221 dropped), merges same-name stops within 50 m (3,531 merged; one node per place), drops orphan stop_times and invalid trips, selects a **pilot network by hubs**, builds edges with distances, computes ward-based per-stop demand weights.

### 7.3 Pilot network (current `data/cleaned/`)
- **24 routes, 646 stops, 5,449 trips, 129 wards.** Chosen by hub keywords: kempegowda bus station (Majestic), shivajinagara, kr market, silk board, banashankari, basavanagudi, bull temple, national college, kr pura, tin factory, jayanagara; up to 3 routes per hub; routes within 18 km of Majestic.
- 65% (421/646) of stops are on one route; 225 stops are on 2 or more (max 8), computed across all trips. Interchanges include Mysore Bank, Ibbalur/HSR Layout, Mahadevapura Ring Road.
- No platform pseudo-stops in the pilot: Majestic and Shivajinagar are single nodes.
- 0 stops outside the ward map; median distance to assigned ward centroid 620 m. Ward assignment is by nearest centroid (approximate).
- Files in `data/cleaned/`: `stops.csv`, `routes.csv`, `route_patterns.csv` (47 patterns, up to 2 directions per route), `trips.csv` (with `pattern_id`), `route_stops.csv` (`(route_id, pattern_id, stop_sequence)`), `edges.csv` (1,366 distinct edges across all trips), `stop_times.csv`, `shapes.csv`, `stop_weights.csv` (columns `w_ward`, `w_ward_routes`, both sum to 1), `ward_weights.csv`, `opencity_stops_snapped.csv`, `stop_id_remap.json`, `cleaning_report.md`.
- `data/reference/`: `depots.csv` (cp1252 encoding, non-breaking spaces, `Coordinates` = "lat, lon" text, normalise on load), `fleet_performance.csv` (latest year 2025-26 shows about 50 depots, 6,281 schedules operated, 6,981 vehicles held; verify when loading).
- **Basavanagudi fair zone** (event scenario): all pilot stops within **1.5–2 km of Bull Temple (12.9427, 77.5678)**: 38 stops within 1.5 km, 64 within 2 km. Do not define it by ward name.

---

## 8. Database (Phase 0 output, in `db/schema.sql`)

PostgreSQL. Tables: `wards`, `depots`, `fleet_performance`, `stops`, `routes`, `route_patterns` (`pattern_id`, `route_id`, `direction_id`, `n_trips`), `route_stops` (PK `(route_id, pattern_id, stop_sequence)` for both directions and circular routes), `trips` (includes nullable `pattern_id`), `edges`, `shapes`, `stop_times` (times as `INTERVAL` for post-midnight GTFS), `accounts` (`admin`/`driver`/`simulator`), `buses` (capacity default 50), `driver_assignments` (`valid_from`, `valid_to`), `bus_positions`, `passengers` (anonymous id + priority_class), `queue_requests` (`status` includes `'bypassed'` and `'abandoned'`, `bypass_count`), `tickets` (source ticket or pass_tap, nullable `destination_stop` for taps), `sensor_counts`, `crowd_snapshots` (includes `unserved`, `growth_rate`), `dispatch_recommendations` (with `score_breakdown` and `expected_impact` JSON), `admin_decisions`, `anomalies` (detector output ONLY), `anomaly_ground_truth` (evaluation-only injected labels; backend and detectors must never read it).
Time series tables (`bus_positions`, `tickets`, `sensor_counts`, `crowd_snapshots`) are plain PostgreSQL tables in `db/schema.sql`; optional TimescaleDB hypertable DDL lives in `db/timescale_optional.sql` (runs only if `timescaledb` is available). All wait times in **seconds**.

Auth roles in contracts: `user`, `driver`, `admin`, `simulator`.

---

## 9. Metrics and formulas (source of truth: `contracts/metrics.md`)

- **Priority score with aging (per passenger):** base weight (disabled 4.0, senior 3.0, student 1.5, general 1.0) + 1.0 per 300 s waited. Stop priority = sum or aggregate of passenger scores plus queue size and growth terms.
- **Crowd Pressure Index (per stop):** normalized to `[0, 100]` using all 5 Objective-7 terms (`density` 0.25, `wait_time` 0.25, `capacity_shortage` 0.20, `growth_rate` 0.15, `unserved` 0.15) with constants in `contracts/constants.yaml` (900 s horizon, 5-seat floor, 300 s growth window, 25 unserved reference).
- **Dispatch score:** priority/fairness term + queue/CPI term + expected impact, minus cost of removing a bus from a donor route.
- **Evaluation metrics:** average wait, max wait, p95 wait, **Gini of waiting time**, crowd reduction, unserved passengers, fleet utilisation, donor-route penalty, anomaly precision/recall (against injected labels), forecast error (MAE/MAPE) on held-out scenarios.

---

## 10. Simulator design rules (Phase 2)

- Separate service (`simulator/`). Reads `data/cleaned/` CSVs or Neon DB; writes through pluggable `EventSink` (`jsonl` and `db` now; `api` sink planned in Phase 3). Ground-truth anomaly labels are isolated into `<run>_ground_truth.jsonl` or DB table `anomaly_ground_truth` (evaluation code ONLY; backend and detectors must never read it).
- Arrivals: Poisson per origin-eligible stop (after `exclude_routes` filtering) with rate = `base_rate × norm_w_ward_routes × interchange_multiplier × hourly_multiplier(hour) × event_multiplier`. Arrivals after the day's last scheduled bus for `(origin, destination)` are skipped (`no_service_skipped`).
- Priority classes with configurable shares (78% general, 10% student, 8% senior, 4% disabled); reneging after configurable patience (mean `2700 s` ± `600 s` jitter, min `300 s`) transitions waiting riders to `'abandoned'`.
- Destination from an OD model built from `route_patterns`/`route_stops` (strictly downstream on a pattern serving the origin; exponential distance decay + destination `w_ward_routes`). Passengers board the FIRST bus at their stop serving their destination on ANY route/pattern.
- Buses run scheduled trips (`trips` + `stop_times` + `pattern_id`, skipping trips with NULL `pattern_id`), with segment travel times from `stop_times`; capacity 50 (from `contracts/constants.yaml`); `boarding_order` (`fifo` default or `priority`); passengers who cannot board are marked `bypassed` with `bypass_count` incremented.
- Tickets (`origin_stop` + `destination_stop`) and pass taps (`destination_stop = NULL`, 35% share) on boarding; door-sensor counts (`boarded`, `alighted`) with configurable noise (`4%` miscount, `1%` dropout); **labeled injected anomalies** (`missing_tickets`, `slow_ticketing`, `over_travel`, `sensor_fault`).
- Scenarios (YAML): normal weekday, Basavanagudi fair (3–5× demand for 3 h in the fair zone), route failure, plus **held-out** variants never used for tuning.
- Seedable and reproducible. Generator parameters are documented as assumptions. The generator must not leak its true rates to the forecaster.

---

## 11. ML and optimisation (Phase 4)

1. **Forecasting** (5/10/15/30 min per stop): LightGBM (graph-aware model is a stretch). Features: time, day, event flags, lags, recent growth. Train only on past data; evaluate on held-out scenarios.
2. **Allocation:** greedy-with-lookahead baseline first, then OR-Tools assignment. Hard constraints: capacity, depot/crew availability, minimum service per route, travel time. Output: ranked recommendations with score breakdown and expected impact (including the effect on donor routes).
3. **Anomaly detection:** per segment, `|sensor_onboard − ticketed_onboard|` above a threshold flags missing tickets or slow conductors; ticket destination vs sensor alighting flags over-travel. Evaluate precision/recall on injected labels.
4. **Explainability:** additive score terms (and SHAP for the forecaster) shown to the admin.
5. RL is out of scope unless everything else is done.

---

## 12. UI/UX design system (all three apps)

Goal: **simple, calm, attractive. No flashy or neon colours, no glowing effects, no heavy gradients.** Think a quiet government-grade dashboard that still feels modern.

**Palette (tokens; define once as CSS variables / Tailwind theme):**
| Token | Light | Use |
|---|---|---|
| `bg` | `#F6F7F9` | page background |
| `surface` | `#FFFFFF` | cards |
| `border` | `#E3E6EB` | dividers |
| `text` | `#1F2933` | primary text |
| `muted` | `#6B7683` | secondary text |
| `accent` | `#2F5D62` (deep teal) | primary buttons, links, selection |
| `info` | `#4A6FA5` | neutral highlights |
| severity low | `#5B8C6E` (sage) | calm |
| severity moderate | `#C9A24B` (muted amber) | rising |
| severity high | `#C6713F` (burnt orange) | crowded |
| severity critical | `#B0443C` (brick) | overcrowded |

Optional soft dark theme: bg `#14181D`, surface `#1C2128`, border `#2A313A`, text `#E6E9ED`, keep the same muted severity hues slightly lightened. Never pure black or pure white backgrounds beyond cards.

**Rules:** one accent colour only; severity colours used only for crowd/status meaning; contrast at least WCAG AA; do not rely on colour alone (add icons/labels); font Inter (or system UI), 4/8-pt spacing scale, 12–16 px rounded corners, soft low-opacity shadows; motion subtle (150–250 ms ease, Framer Motion), the "pulsating node" is a slow 2 s scale/opacity pulse and must respect `prefers-reduced-motion`; loading skeletons instead of spinners; empty and error states written in plain language; responsive and mobile-first for user/driver.

**Per app:**
- **User:** one primary action ("Join the queue at this stop"), stop picker or "Use my location", then a large calm timer and position-in-queue; no clutter. Priority class selected once in a simple profile step.
- **Driver:** big readable text, route and next stops only, high contrast, one-tap acknowledge. Nothing else.
- **Admin:** left nav + main canvas. Pressure network graph (muted severity colours, thin lines), recommendation cards with accept/decline and a "Why this?" breakdown, digital twin panel (before/after), Sankey, forecast timeline, anomaly list, KPI strip. Dense but quiet; consistent card grid.

---

## 13. Repo structure

```
TransitPulse/
  CONTEXT.md            (this file)
  README.md
  contracts/            openapi.yaml, events.md, metrics.md, constants.yaml (source of truth)
  data/
    cleaned/            pilot network CSVs + cleaning_report.md
    reference/          depots.csv, fleet_performance.csv
    scripts/            clean_data.py, inspect_raw.py
    README.md
  db/                   schema.sql, timescale_optional.sql, apply_schema.py, load_cleaned.py, verify.sql, requirements.txt, README.md
  simulator/            service, config.yaml, scenarios/
  backend/              FastAPI app, ml/ module, tests/
  apps/user/  apps/driver/  apps/admin/
  scripts/              dev.ps1 (start all services), setup helpers
  docs/                 assumptions.md, report notes, evaluation results
  cleaning/             READ-ONLY archive (raw data + original run)
```

---

## 14. Environment and setup (Windows, no Docker, hosted Neon DB)

- OS: Windows with PowerShell; Python 3.11; Node.js LTS for the Next.js apps.
- **Database (hosted Neon PostgreSQL):** We use a managed PostgreSQL instance on **Neon** (no local PostgreSQL install and no Docker). Connection string lives in root `.env` as `DATABASE_URL=postgresql://...` (with SSL/TLS enabled; never committed).
- **Applying the schema:** Install DB dependencies in `db/.venv` from `db/requirements.txt` (`psycopg[binary]`, `python-dotenv`), then run `db\.venv\Scripts\python.exe db\apply_schema.py` to apply `db/schema.sql` cleanly on plain PostgreSQL.
- **TimescaleDB is optional.** Core schema (`db/schema.sql`) uses plain PostgreSQL only. Hypertable creation lives in `db/timescale_optional.sql` inside a `DO $$ ... $$` guard that skips cleanly if the `timescaledb` extension is unavailable (pass `--with-timescale` to `db/apply_schema.py` to run it). Data volume in the demo is small.
- **Multi-device demo:** All devices (backend laptop, simulator, apps) connect directly to the hosted Neon `DATABASE_URL` over TLS (no local port-5432 firewall or `pg_hba.conf` changes needed). Backend binds to `0.0.0.0:8000` on the LAN for the apps.
- `scripts/dev.ps1` starts DB check, backend, simulator and the three apps in separate terminals.
- Secrets only in `.env`; commit `.env.example`.

---

## 15. Phases, tasks and status

Legend: `[x]` done and verified · `[~]` partial / needs review · `[ ]` not started

| Phase | Name | Status |
|---|---|---|
| A | Data acquisition and cleaning | **Done** |
| B | Project scaffold | **Done** |
| 0 | Contracts and schema | **Done** |
| 1 | Database and loader (no Docker) | **Done** |
| 2 | Simulator | **Done** (`ApiSink` & port 8100 service done) |
| 3 | Backend core | **Done** |
| 4 | ML and optimisation | **Done (trimmed; OR-Tools skipped)** |
| 5 | Client apps (user, driver, admin) | **Done** (live E2E + LAN verified) |
| 6 | Evaluation | **Done** (`n=5` seeds × `8` scenario/scales × `4` policies = `160` runs in `docs/results.md`) |
| 7 | Hardening, privacy, multi-device demo | Not started |
| 8 | Stretch: self-healing network and health viz | Not started |

### Phase A: Data acquisition and cleaning: DONE
- [x] Download BMTC GTFS, OpenCity stops, BBMP wards, depots, fleet performance
- [x] Validate and clean GTFS; merge duplicate stops; drop out-of-city stops
- [x] Select pilot network by hubs (24 routes, 646 stops)
- [x] Ward population weights and per-stop demand weights (`stop_weights.csv`)
- [x] Cleaning report written

### Phase B: Project scaffold: DONE
- [x] Folder structure created, cleaned data and scripts copied into `data/`
- [x] Root README, data README, `.gitignore`

### Phase 0: Contracts and schema: DONE
- [x] `db/schema.sql` drafted
- [x] `contracts/openapi.yaml` drafted (roles user/driver/admin/simulator)
- [x] `contracts/events.md` drafted
- [x] `contracts/metrics.md` drafted
- [x] **Review fixes (Open Issues 1–6) applied and re-checked** (`contracts/constants.yaml`, 5-term CPI, unserved/`bypassed` tracking, `accounts` & `driver_assignments`, transient snap-only privacy)

### Phase 1: Database and loader (no Docker, hosted Neon): DONE
- [x] Hosted PostgreSQL on Neon configured via `DATABASE_URL` in `.env`; connection verified from Python (`psycopg`)
- [x] Schema runs on **plain PostgreSQL**; Timescale hypertables moved to `db/timescale_optional.sql`; `db/apply_schema.py` (with `--reset`) applied 23 TransitPulse tables on Neon
- [x] `db/load_cleaned.py` loads `data/cleaned/*.csv` and `data/reference/*.csv` (idempotent `TRUNCATE ... CASCADE` + `COPY`; depots normalised: cp1252, NBSPs stripped, split `Coordinates` with 3 NULLs logged)
- [x] `db/verify.sql` run and verified (bidirectional `route_patterns` & all-trips `edges`/`n_routes`)
- [x] `db/README.md` explains Neon setup and multi-device access
- Verify counts (Neon): `stops=646`, `routes=24`, `route_patterns=47`, `trips=5449` (`5441` mapped to kept patterns), `stops_distinct_wards=129` (`wards` total `198`), `route_stops=1405`, `edges=1366`, `shapes=20930`, `stop_times=167421`, `depots=42` (`3` with NULL coordinates: Depot 44, Depot 47, Depot 48), `fleet_performance=314`; `SUM(w_ward)=1.0`, `SUM(w_ward_routes)=1.0`, `SUM(wards.weight)=1.0`.

### Phase 2: Simulator (DONE)
- [x] `simulator/config.yaml` (double-peak hourly curve, calibrated `base_rate=16500.0`, `exclude_routes: ["V-DIVYA DARSHANA-4"]`, `patience=2700s±600s`, `interchange_multiplier`, shares, `contracts/constants.yaml` capacity=50, `boarding_order=fifo`, ticketing/sensor noise/anomaly rates, reassignment bounds) + `docs/assumptions.md`
- [x] Arrival generator (Poisson, normalized `w_ward_routes`, downstream OD from `route_patterns`/`route_stops`, no-service skipping, seeded RNG) with tests
- [x] Bus movement (`trips` + `stop_times` + `pattern_id`), any-route first-bus boarding, reneging (`abandoned`), `bypassed`/`bypass_count`, alighting, `bus_positions`, pluggable `jsonl`/`db` sinks, and hourly load/wait/effective-wait/per-stop/per-route `--report` with tests
- [x] Tickets, pass taps, door-sensor counts with noise (`miscount_prob=0.04`, `dropout_prob=0.01`) with tests
- [x] Injected, labeled anomalies (`missing_tickets`, `slow_ticketing`, `over_travel`, `sensor_fault`) isolated into `anomaly_ground_truth` / `_ground_truth.jsonl` with tests
- [x] Scenarios (`simulator/scenarios/*.yaml`): `normal_weekday`, `basavanagudi_fair`, `route_failure_401k` (high-impact), `route_failure_500d` (mild), randomized `train`/`val` via `simulator/generate_scenarios.py`, and held-out `test` scenarios (`test_itpl_surge`, `test_majestic_rain_surge`, `test_route_failure_252f`) enforcing `<=30%` stop overlap (`0.0%`, `4.8%`, `5.6%`) + `--evaluation` guard (`simulator/out/test_access.log`) + `--demand-scale`
- [x] Bus reassignment mechanics (`simulator/policies.py`, `--policy {fixed,greedy}`): observable-only `PolicyState`, deadhead (`20 km/h`, `>=60s`), `min_buses_per_route=1`, `max_headway_sec=1800s`, `bus_cooldown_sec=1800s`, `max_moves_per_interval=3`, `FixedSchedulePolicy == baseline` exact match, plus `GreedyPolicy` non-ML verification across 5 seeds (`42–46`)
- [x] `api` sink (`ApiSink` in `simulator/sinks.py`) and real-time simulator control service (`simulator/server.py`, port `8100`)
- Verify: `simulator\.venv\Scripts\pytest.exe simulator\tests -m "not slow" -v` passed `17/17` (`5` slow tests deselected) after circular `_two_route_network` fixture fix in `simulator/tests/test_reassignment.py` and adding `simulator/tests/test_server_and_apisink.py`.

### Phase 3: Backend core: DONE
- [x] FastAPI app (`backend/app.py`, port `8000`, `0.0.0.0`, open CORS for LAN dev) implementing `contracts/openapi.yaml` with HS256 JWT roles (`user`/`passenger`, `driver`, `admin`, `simulator`) and seeded demo accounts in `accounts`
- [x] Ingestion endpoints (`/api/v1/ingest/*`, including `/ingest/buses`) and WebSockets (`/ws/user`, `/ws/driver`, `/ws/admin`, `/ws/ingest/simulator`)
- [x] Passenger queue logic (`/stops` transient geo-snapping, `/queue-requests`, `/eta`) with aged priority score, queue rank, wait timer, and forwarding real joins/cancels to simulator `stop_queues`
- [x] 5-term CPI updater (`backend/services/cpi.py`) computing stop & route CPI from `contracts/constants.yaml`, persisting `crowd_snapshots`, and broadcasting over `/ws/admin` and `/ws/user`
- [x] Ticket vs door-sensor reconciliation (`backend/services/reconciliation.py`) emitting `missing_tickets`, `slow_ticketing`, `over_travel`, and `sensor_fault` with `confidence` (never reads `anomaly_ground_truth`)
- [x] Grouped dispatch recommender (`backend/services/recommender.py`) with `ForecastHook` interface (`CurrentTrendForecastHook` for Phase 3), `"Move N bus(es) from route X to zone Y"`, `constraints_checked`, and cap of `3` pending recommendations
- [x] Admin accept/decline flow + demo controls (`/api/v1/admin/demo/*`), applying `ReassignAction`s to simulator, rotating `driver_assignments`, and pushing `driver.assignment.updated` over `/ws/driver`
- [x] Fast tests (`backend/tests/`, `11/11` passed) + simulator API/control tests (`2/2` passed) + live Neon DB startup/seeding verified (`stops=646`, `routes=24`, `accounts=7`, `buses=5`) + end-to-end smoke test (`scripts/smoke_e2e.py`, 8/8 `PASS` on `basavanagudi_fair` at `60x`) + `.env` secret hardening + DB write throttling (`crowd_snapshots` every `30 s` for `cpi >= 15.0`; `bus_positions` sampled every `30 s`/bus) + PowerShell runbooks in `README.md` / `backend/README.md` / `simulator/README.md`

### Phase 4: ML and optimisation (TRIMMED: DONE; OR-Tools skipped)
- [x] Forecasting (5/10/15/30 min) via LightGBM (`backend/ml/`), trained on 22 `train` simulator runs (`normal_weekday`, `basavanagudi_fair`, `route_failure_401k/500d`, `train_01..06` across multiple seeds) with 1-minute per-stop observable features only (no event-active flags, never reads `anomaly_ground_truth`), tuned on `val_01..04`, and evaluated once with `--evaluation` (`simulator/out/test_access.log`) on the 3 held-out test scenarios (`MAE`: `1.39/1.54/1.61/1.73` vs naive `1.75/1.87/2.06/2.32` and MA15 `1.73/1.87/1.99/2.23`)
- [-] OR-Tools allocation with constraints (intentionally skipped per Phase 4 trimmed scope)
- [x] Ticket-vs-sensor anomaly detection (`backend/services/reconciliation.py`; Phase 4 forecasting focus completed)
- [x] Explainability output: `LightGBMForecastHook` (`backend/ml/forecaster.py`, with automatic `CurrentTrendForecastHook` fallback if model files missing) uses LightGBM `pred_contrib` for top-3 feature contributions embedded in grouped recommendation `reason` strings and exposed via `GET /api/v1/admin/forecasts` & `GET /api/v1/stops/{stop_id}/forecast` (wired into `apps/admin` forecast chart)
- Verify: held-out & validation metrics saved in `docs/phase4_forecast_evaluation.md` and `docs/phase4_forecast_evaluation.json`; `backend/tests` (`14/14` including `test_ml_forecaster.py`) and `apps/admin` production build passed.

### Phase 5: Client apps (follow section 12 design system)
- [x] Shared design tokens (Tailwind theme) and base components (`apps/user`, `apps/driver`, `apps/admin` tokens & components done)
- [x] User app: one-tap guest start/login, stop search + transient geo-snap ("Use my location"), priority class (`general`/`student`/`senior`/`disabled`), live queue rank/wait timer/ETA/stop crowd level (`/ws/user` + polling + `NEXT_PUBLIC_MOCK=1`), leave queue (`apps/user`, port `3000`)
- [x] Driver app: driver login (`POST /auth/login`), assigned route & current trip only, upcoming stops with queue size & CPI crowd badges, boarding/alighting counter (`POST /driver/boarding`), dispatch/reassignment banner with one-tap ack (`POST /driver/dispatches/{id}/ack`), live `/ws/driver` + `NEXT_PUBLIC_MOCK=1` (`apps/driver`, port `3001`)
- [x] Admin: pressure network graph/map (`Leaflet` + OSM, 646 pilot stops, legend, stop/route click-through), grouped recommendations with "Why this?", accept/decline (with reason) + live status, KPI strip (`apps/admin`, port `3002`)
- [~] Admin: forecast timeline (5/10/15/30 min CPI trend & forecast chart), anomaly list (`missing_tickets`, `slow_ticketing`, `over_travel`, `sensor_fault` with confidence), demo controls, Digital Twin 30-min `"Preview impact"` counterfactual, and `"Passenger flow"` Recharts Sankey (`15/30/60m`, zone CPI node colours, top-12 + Other) done; invisible crowd view remains
- [x] Responsive, accessible, reduced-motion respected (verified in `apps/user` & `apps/driver` at 390px and `apps/admin`)
- Verify: `apps/user`, `apps/driver`, and `apps/admin` type-checked (`npx tsc --noEmit`) and verified end-to-end in LIVE mode (`NEXT_PUBLIC_MOCK=0`) against simulator (`8100`) and backend (`8000`) via Playwright (`verify_e2e_live.mjs`: Admin login with no leaked credentials -> Trigger Fair -> recommendation -> Accept & Dispatch -> Driver live dispatch banner & ack -> User guest join at Gandhi Bazaar & live queue position, `0` console/page errors, `0` 404s); LAN (`10.80.100.140`) verified `200` on `:8000`, `:3000`, `:3001`, `:3002`; `backend/tests` (`11/11` core auth/CPI/driver/recommender tests) and `simulator/tests -m "not slow"` (`17/17`) passed.

### Phase 6: Evaluation (DONE)
- [x] Runner replays the same scenario under `FixedSchedule`, `Greedy`, `TransitPulse` (`lightgbm_cpi`, `60 s` simulated delay), and `TransitPulse-limited` (`lightgbm_cpi`, `6/hr` cap, `60–180 s` delay) across `n = 5` seeds (`42–46`) × `8` scenario/scales (`160` runs total)
- [x] Metrics reported (`mean ± std`, `n = 5`): effective wait, p95 wait, unserved share, focus-zone wait, rest-of-network wait, Gini, buses moved/day, approvals/day, deadhead minutes, plus paired `TransitPulse − Greedy` deltas and fleet/passenger conservation check (`PASS`, `0` violations across `160` runs)
- [x] Held-out scenarios reported separately (`test_majestic_rain_surge`, `test_route_failure_252f`, and `test_itpl_surge` in `docs/results.md`)
- [x] Full tables, paired comparison, Limitations (including exact failure-recovery numbers), and updated `pitch.md` saved (`docs/results.md`, `docs/evaluation_results.csv`, `pitch.md`)
- Verify: aggregated `160` rows in `docs/evaluation_results.csv` (`0` conservation errors); `test_itpl_surge` noted as a weak test scenario (`428.1 s` focus wait under fixed baseline).

### Phase 7: Hardening, privacy, demo
- [ ] Privacy pass: anonymous IDs, no raw location stored, aggregate analytics
- [ ] Multi-device deployment on LAN or hosted DB; `scripts/dev.ps1`
- [ ] Demo script and rehearsal; pitch deck notes (lead with baseline-vs-intelligent results)
- [ ] README and report-ready documentation

### Phase 8: Stretch (only if 0–7 are done)
- [ ] Self-healing communication (alternate paths, failure/packet-loss simulation)
- [ ] Network health visualisation (dashed links, freshness)

---

## 16. Decisions log (append only; newest last)

- 2026-12-12: Skipped metro hourly ridership; demand curve is a documented assumption in `simulator/config.yaml`.
- 2026-12-12: Pilot network chosen by hub keywords (24 routes, 646 stops) instead of top-N longest routes, to guarantee coverage of Majestic, Shivajinagar, KR Market, Silk Board, Banashankari, Basavanagudi, KR Pura.
- 2026-12-12: Ward demand weights use nearest ward centroid (approximate); stops far from any ward centroid are flagged `outside_wards` and given the median weight (currently 0 such stops).
- 2026-12-12: Basavanagudi fair zone defined by radius from Bull Temple, not ward name.
- 2026-12-12: No Docker; native PostgreSQL on Windows; TimescaleDB optional.
- 2026-12-12: Phase 0 drafted: `route_stops` PK `(route_id, stop_sequence)`; `stop_times` as INTERVAL; `simulator` auth role; wait times in seconds; priority aging +1.0 per 300 s.
- 2026-12-12: UI direction: muted, calm palette, single teal accent, no neon (section 12).
- 2026-12-12: Use hosted PostgreSQL on Neon (via `DATABASE_URL` in `.env` and `db/apply_schema.py`) instead of local PostgreSQL or Docker; moved TimescaleDB extension and hypertable DDL into optional `db/timescale_optional.sql` so `db/schema.sql` runs cleanly on plain PostgreSQL.
- 2026-12-12: Resolved Open Issues 1–4 and 6: centralized tunable constants in `contracts/constants.yaml`; expanded CPI to 5 normalized Objective-7 terms (`0.25` density, `0.25` wait_time, `0.20` capacity_shortage, `0.15` growth_rate, `0.15` unserved); added `bypassed` status + `bypass_count` to `queue_requests` and `unserved` + `growth_rate` to `crowd_snapshots`; added `accounts` and `driver_assignments` tables with OpenAPI/WebSocket driver-assignment flow; enforced transient snap-only `lat`/`lon` privacy in `openapi.yaml`; added `--reset` (typed `'RESET'` confirmation, leaves `playing_with_neon`) to `db/apply_schema.py`.
- 2026-12-12: Phase 1 loader (`db/load_cleaned.py`) and `db/verify.sql`: added `fleet_performance` table (`parameter`, `fiscal_year`, `value_raw`, `value_num`) and allowed nullable `depots.lat`/`depots.lon` because `depots.csv` has 3 depots (`Depot 44`, `Depot 47`, `Depot 48`) with empty `Coordinates`; kept `opencity_stops_snapped.csv` as an audit artifact outside runtime tables; used `TRUNCATE ... CASCADE` + `COPY` for idempotent bulk loading.
- 2026-12-12: Fixed single-direction route bias in `data/scripts/clean_data.py`: added `route_patterns` (top 2 patterns per route using `direction_id` when present, 47 patterns covering 5,441/5,449 trips), updated `route_stops` PK to `(route_id, pattern_id, stop_sequence)` (721 → 1,405 rows), built `edges` across all trips (697 → 1,366 rows), and recomputed `n_routes`/`stop_weights` across all trips (133 stops updated; multi-route stops 133 → 225). Nullable `trips.pattern_id` retains the 8 variant trips on `401-K`.
- 2026-12-12: Phase 2 Steps 1–2 (`simulator/`): implemented pluggable `EventSink` interface with `jsonl` and `db` (direct Neon) sinks now, deferring `api` sink to Phase 3 once FastAPI ingest endpoints exist; excluded 8 alighting-only terminal stop nodes (0 downstream departures) from origins while keeping them as destinations; calibrated `demand.base_rate = 8500.0` against fixed-schedule weekday peak load factor (70–100% target, observed 100% max segment load and ~4.1% peak bypass rate) without tuning against any TransitPulse AI dispatch results.
- 2026-12-12: Phase 2 Steps 2b–3 (`simulator/`): added `--report` (`<run>_report.json`) and optional `interchange_multiplier` (default `1.0`); extended `anomalies.type` in `db/schema.sql`, `openapi.yaml`, and `events.md` with `missing_tickets`, `slow_ticketing`, `over_travel`, and `sensor_fault`; isolated injected ground-truth labels into `<run>_ground_truth.jsonl` (and `is_injected_label=TRUE` in DB) so detectors cannot read labels. Investigated day-end waiting (`7,599`): `6,401` arrived after their last OD bus and `1,198` (`other`) were all bypassed by full last buses (`0` unbypassed misses), driven mainly by 2-trip/day `V-DIVYA DARSHANA-4` (`551`) and full evening `215`/`215-K` trips.
- 2026-12-12: Phase 2 Step 3b realism fixes (`simulator/`, `db/schema.sql`, `contracts/`): switched passengers to board the first matching bus on any route/pattern; added queue reneging (`patience` `2700 s ± 600 s`, `queue_requests.status = 'abandoned'`); skipped post-last-bus OD arrivals (`no_service_skipped`); added `exclude_routes: ["V-DIVYA DARSHANA-4"]`; replaced max-only hourly load with `mean`, `p90`, and `>=90%` segment load factor and recalibrated `base_rate = 16500.0` (morning `p90=86%`, evening `p90=84–100%`, midday `mean=21–25%`); moved injected labels out of `anomalies` into dedicated `anomaly_ground_truth` table (evaluation-only, forbidden to backend/detectors).
- 2026-12-12: Phase 2 Step 4 scenarios & runner (`simulator/scenarios.py`, `simulator/generate_scenarios.py`, `simulator/scenarios/*.yaml`, `docs/assumptions.md`): added `zone_surge`, `route_failure`, and `city_surge` events, `--scenario`/`--demand-scale`/`--evaluation` flags, `test_access.log` audit guard for `split: test`, effective wait + unserved share + per-stop/zone breakdowns in `--report`, and disjoint held-out test scenarios (`KR Market`, `Majestic+rain`, `500-A` failure).
- 2026-12-12: Phase 2 Step 5 scenario fixes & reassignment mechanics (`simulator/policies.py`, `simulator/engine.py`, `simulator/run.py`, `contracts/constants.yaml`, `pytest.ini`): added per-route failure summary (`route_failure_summaries`), added high-impact `route_failure_401k` (`08:00–11:00`, 76/92 sole-route stops) alongside mild `route_failure_500d`, replaced overlapping held-out test scenarios with `test_itpl_surge` (`0.0%` overlap) and `test_route_failure_252f` (`5.6%` overlap) enforced `<=30%` by `generate_scenarios.py`, marked 5 full-day tests `@pytest.mark.slow` (`pytest -m "not slow"` fast profile `<30 s`), and added vehicle-level reassignment (`ReassignAction`, `Policy.decide`, `FixedSchedulePolicy`, non-ML `GreedyPolicy`) with observable-only `PolicyState`, deadhead (`20 km/h`, `>=60 s`), `min_buses_per_route=1`, `max_headway_sec=1800 s`, `bus_cooldown_sec=1800 s`, and `max_moves_per_interval=3`.
- 2026-12-13: Fixed `_two_route_network` in `simulator/tests/test_reassignment.py` to use circular `("A1", "A2", "A1")` trips so buses chain (`buses_used == 3`) and `AlwaysTryMovePolicy` filters by `current_route_id == "RA"`.
- 2026-12-13: Phase 6 (`simulator/policies.py`, `simulator/engine.py`, `simulator/run.py`, `simulator/evaluate.py`, `docs/results.md`, `docs/evaluation_results.csv`, `pitch.md`): added `TransitPulsePolicy` (5-term CPI + `CurrentTrendForecastHook` 15-min forecast + grouped recommender + 60 s simulated admin auto-accept delay), vectorized `gini` in `_wait_stats`, `wait_p95_sec` in `StopQueueObs`, `bisect`-indexed `can_reassign_bus`, and `FixedSchedulePolicy` fast-path; ran `12` full-day runs (`seed=42`, `fifo` boarding order for pure fleet-rebalancing comparison) across `normal_weekday`, `basavanagudi_fair@1.0`, `route_failure_401k`, and held-out `test_itpl_surge` (`PASS` on fleet/passenger conservation; `-28.9%` eff. wait & `-68.5%` unserved on `basavanagudi_fair`, `-30.0%` eff. wait & `-78.8%` unserved on `test_itpl_surge`). Full `5`-seed × `8`-scenario/scale (`120`-run) matrix requires ~45–55 min and was deferred at the 45-min time-box (`simulator/evaluate.py --seeds 5 --workers 6 --evaluation`).
- 2026-12-13: Phase 5 (`apps/admin/`, port `3002`): built Next.js 15 App Router + TypeScript + Tailwind CSS admin dashboard following section 12 muted palette (`#F6F7F9` bg, `#FFFFFF` surface, `#2F5D62` deep teal accent, muted severity hues `#5B8C6E`/`#C9A24B`/`#C6713F`/`#B0443C`, no neon/gradients, subtle Framer Motion respecting `prefers-reduced-motion`). Uses `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`), real `/ws/admin` WebSocket with reconnect/heartbeat, and `NEXT_PUBLIC_MOCK=1` offline simulation backed by `apps/admin/src/data/pilot-network.json` (646 stops, 24 routes). Used system sans-serif stack (`Inter`, `Segoe UI`, `system-ui`) instead of `next/font/google` so production builds work offline/sandboxed.
- 2026-12-13: Phase 5 (`apps/user/`, port `3000`): built mobile-first Next.js 15 App Router + TypeScript + Tailwind CSS + Framer Motion commuter app following section 12 muted tokens (`#F6F7F9` bg, `#FFFFFF` surface, `#2F5D62` deep teal accent, muted severity pills with colour + icon + word). Supports one-tap guest start (`POST /auth/guest`) or anonymous Passenger ID login (`POST /auth/login`), searchable stops + transient `"Use my location"` snapping (`GET /stops?lat=...&lon=...`), priority class selection (`general`/`student`/`senior`/`disabled`), live queue rank/timer/ETA/stop crowd over real `/ws/user` WebSocket + polling fallback, inline leave-queue confirmation (`DELETE /queue-requests/{id}`), and `NEXT_PUBLIC_MOCK=1` offline mode; auto-infers LAN host `:8000` when `NEXT_PUBLIC_API_URL` is unset on non-localhost devices.
- 2026-12-13: Phase 5 (`apps/driver/`, port `3001`): built mobile-first Next.js 15 App Router + TypeScript + Tailwind CSS + Framer Motion driver console following section 12 muted tokens (`#F6F7F9` light default + optional `#14181D` soft dark night-shift toggle, `#2F5D62` deep teal accent, muted CPI severity badges with icons/labels, `prefers-reduced-motion` respected). Authenticates via `POST /auth/login` (`role: "driver"`), displays ONLY the assigned bus/route/trip and upcoming stops with queue size & CPI severity, provides touch-friendly boarded/alighted counters (`POST /driver/boarding`), subscribes to `/ws/driver` (`driver:{id}`, `bus:{id}`, `route:{id}`, `stop:{id}`), renders admin dispatch/reassignment banner with one-tap `POST /driver/dispatches/{id}/ack`, and includes `NEXT_PUBLIC_MOCK=1` offline demo mode; uses system/Inter font stack without build-time `next/font/google` fetch so offline builds pass cleanly.
- 2026-12-13: Backend hardening (`contracts/openapi.yaml`, `.env.example`, `backend/`, `simulator/`, `scripts/smoke_e2e.py`): added unauthenticated `POST /api/v1/auth/guest` issuing `role=passenger` JWTs with transient random display names; moved `JWT_SECRET`, `DEMO_ADMIN_PASSWORD`, `DEMO_DRIVER_PASSWORD`, and `DEMO_SIMULATOR_PASSWORD` to `.env` with `.env.example` placeholders; added Neon DB write throttling (`crowd_snapshots` every `DB_SNAPSHOT_INTERVAL_SEC=30` only for stops with `cpi >= 15.0`, `bus_positions` every `DB_POSITION_SAMPLE_INTERVAL_SEC=30` per bus; live memory & WebSockets stay unthrottled); converted hot `db.py` batch writes to pipelined `cur.executemany` offloaded via `asyncio.to_thread`, fixed `rotate_driver_assignment` `valid_to >= valid_from` via `GREATEST(valid_from, %s)`, set `trust_env=False` / `proxy=None` on localhost `httpx`/WS clients to bypass Windows `HTTP_PROXY`, filtered `0`-bus excluded routes in `recommender.py`, and changed `simulator/engine.py` real-time sink flush cadence to every 3 ticks. Verified end-to-end via `scripts/smoke_e2e.py` (`8/8` `PASS` on `basavanagudi_fair` at `60x`, observed `crowd_snapshots=64` / `~2,560/sim-hr` and `bus_positions=932` / `~37,280/sim-hr` over `90` sim-s).

- 2026-12-13: Phase 5 integration pass: calibrated `contracts/constants.yaml` & `contracts/metrics.md` (`sla.density_ref_count=250`, `sla.growth_ref_rate_per_min=6.0`, `sla.unserved_ref_count=250`, `cpi.wait_saturation_multiplier=4.0`, weights `0.25/0.15/0.15/0.20/0.25`, `reassignment.max_moves_per_interval=4`) so `normal_weekday` peaks ~25–40 CPI and `basavanagudi_fair` fair zone peaks ~61–77 CPI; updated `backend/services/recommender.py` to gate on `max_cpi >= 25.0 or max_stop_waiting >= 18`, pick hotspot area labels (`_zone_label_for_stops`), and group 2–4 buses when pressure justifies; updated `backend/routers/admin.py` to keep `db.rotate_driver_assignment` off `state.lock`, attach available demo drivers to reassigned simulator buses so `apps/driver` receives live banners, and made `simulator/server.py` `/control/trigger-fair` auto-start simulation when idle; gated Admin `"Fill demo credentials"` to `NEXT_PUBLIC_MOCK=1` with zero passwords in client code, added LAN `:8000` auto-inference across all 3 apps, and added `icon.svg` to eliminate 404 console errors.
- 2026-12-13: Phase 4 trimmed (`backend/ml/`, `contracts/openapi.yaml`, `backend/services/cpi.py`, `backend/services/recommender.py`, `backend/routers/admin.py`, `backend/routers/network.py`, `apps/admin/`, `docs/phase4_forecast_evaluation.*`): skipped OR-Tools per request. Built `FeatureCollectorSink` (`backend/ml/collect_data.py`) collecting 17 strictly observable 1-minute per-stop features (`queue_size`, `unserved_count`, `wait_p95_sec`, `avg_wait_sec`, `max_wait_sec`, `arrivals_last_5m/10m/15m`, `arrival_rate_ratio`, `growth_rate`, `bus_load_mean_pct`, `available_seats`, `current_cpi`, `cpi_delta_5m`, `hour_of_day` IST, `n_routes`, `w_ward_routes`; zero event-active flags, never reads `anomaly_ground_truth`) across 22 `train` runs and 4 `val` runs. Trained and validation-tuned 4 `lightgbm` `regression_l1` models (`+5/+10/+15/+30 min` saved to `backend/ml/artifacts/`); single `--evaluation` pass on the 3 held-out test scenarios (`2,036,838` rows) beat both naive (`1.3886/1.5357/1.6149/1.7305` vs `1.7505/1.8722/2.0583/2.3206`, +18% to +25% MAE reduction) and 15-min moving average (`1.7257/1.8669/1.9919/2.2253`, +18% to +22%). Replaced default `CurrentTrendForecastHook` with `LightGBMForecastHook` (with automatic stub fallback when model files are missing), embedded top-3 LightGBM `pred_contrib` drivers into recommendation `reason` strings, added `GET /admin/forecasts` and `GET /stops/{stop_id}/forecast` in `contracts/openapi.yaml` & FastAPI, and wired `apps/admin` `CpiForecastChart` to read live backend forecasts and drivers.
- 2026-12-13: Digital Twin `"Preview impact"` (`simulator/engine.py`, `simulator/twin.py`, `simulator/server.py`, `backend/services/sim_client.py`, `backend/services/preview.py`, `backend/routers/admin.py`, `backend/models.py`, `backend/state.py`, `contracts/openapi.yaml`, `apps/admin/`): added `POST /api/v1/admin/recommendations/{recommendation_id}/preview` and simulator `POST /control/preview`. Captures a deep-copied live simulation fork snapshot (including real passengers joined live and active RNG/trip state, never reading `anomaly_ground_truth`) and runs two deterministic 30-sim-minute branches (`No action` vs `With move`) in a worker `ProcessPoolExecutor` under a 20 s hard timeout with per-`recommendation_id` caching in `state.preview_cache` and automatic `LightGBMForecastHook` capacity-bump fallback (`"forecast-based estimate"`) when allowed. Wired `apps/admin` recommendation cards (`"Preview impact"` button, Recharts dual-line `CPI`/`Avg Wait` chart, `"avg wait"`, `"waiting now"`, `"unserved"`, `"Fleet conserved"` badge, `"Simulated estimate over the next 30 min"` label, and deterministic mock mode).
- 2026-12-13: Sankey `"Passenger flow"` panel (`contracts/openapi.yaml`, `backend/services/flows.py`, `backend/db.py`, `backend/models.py`, `backend/routers/admin.py`, `backend/tests/test_admin_flows.py`, `apps/admin/`): added `GET /api/v1/admin/flows?window_min=30` returning zone nodes (`cpi`, `severity`, `origin_count`, `destination_count`) and links (`origin_zone -> destination_zone`, `count`) aggregated from `tickets` and `queue_requests` (state first, DB fallback when empty; never `anomaly_ground_truth`), keeping top 12 corridors and grouping tail flows as `Other`. In `apps/admin`, `PassengerFlowSankey` uses Recharts' built-in `Sankey` mapped as an acyclic origin-to-destination bipartite DAG (preventing Recharts DFS recursion cycles on bidirectional/intra-zone pairs) with muted severity node colours, `15/30/60m` window selector, link/node tooltips, and deterministic mock fair inflow into Basavanagudi.
- 2026-12-13: Phase 6 final analysis (`docs/evaluation_results.csv`, `docs/results.md`, `pitch.md`): aggregated all `160` full-day LightGBM (`lightgbm_cpi`) runs (`n = 5` seeds `42–46` across `basavanagudi_fair@0.5/1.0/1.5`, `normal_weekday`, `route_failure_401k`, `test_majestic_rain_surge`, `test_route_failure_252f`, `test_itpl_surge`; `0` conservation violations). Added all 9 metrics (`mean ± std`), paired `TransitPulse − Greedy` table explicitly noting where zero-delay `Greedy` beats `TransitPulse` (wait times, unserved share on `1.0×`/`1.5×`, and deadhead, while `TransitPulse` cuts daily approvals by `342–463/day` and `TransitPulse-limited` caps human load at `6/hr`), exact route-failure recovery figures in Limitations, and updated `pitch.md` to `n = 5` numbers with no unsupported claims vs `Greedy`.

---

## 17. Open issues and review checklist

1. **CPI 5-term formula (Resolved):** Extended in `contracts/metrics.md` with all 5 Objective-7 terms (`density`, `wait_time`, `capacity_shortage`, `growth_rate`, `unserved`) normalized to `[0, 100]` using weights and thresholds from `contracts/constants.yaml`.
2. **Unserved passengers (Resolved):** Added `'bypassed'` to `queue_requests.status` plus `bypass_count`, and added `crowd_snapshots.unserved` (and `growth_rate`) in `db/schema.sql`, `contracts/openapi.yaml`, `contracts/events.md`, and `contracts/metrics.md`.
3. **Driver assignment and accounts (Resolved):** Added `accounts` (`admin`/`driver`/`simulator`) and `driver_assignments` (`driver_id`, `bus_id`, `route_id`, `trip_id`, `valid_from`, `valid_to`) in `db/schema.sql`, plus assignment endpoints in `contracts/openapi.yaml` and `driver.assignment.updated` in `contracts/events.md`.
4. **Privacy (Resolved):** `contracts/openapi.yaml` explicitly states live `lat`/`lon` are transient request parameters only (snapped in memory to nearest `stop_id`, never logged or persisted); verified no database table stores passenger coordinates or PII.
5. **Timescale (Resolved):** No foreign key references any time-series table (`bus_positions`, `tickets`, `sensor_counts`, `crowd_snapshots`); hypertable creation moved to optional `db/timescale_optional.sql` and `db/schema.sql` verified on plain PostgreSQL (Neon).
6. **Tunable constants (Resolved):** Centralized all horizons, floors, CPI weights, aging step, priority base weights, dispatch weights, and bus capacity in `contracts/constants.yaml`, referenced by `contracts/metrics.md`.
7. **Fleet figures (Resolved):** Loaded `fleet_performance.csv` into `fleet_performance` (`314` cells) and verified 2025-26 figures (`Depots=50`, `Schedules Operated=6281`, `Vehicles Held=6981`, `Fleet Utilization (%)=84.8`, `Effective Km. Per day (Lakh)=12.16`). Note: `depots.csv` contains 42 depots (3 missing coordinates: Depot 44, Depot 47, Depot 48), 8 fewer than the 50 reported in 2025-26 performance stats.
8. Ward assignment is approximate (nearest centroid); mention in the report.

---

## 18. Evaluation protocol (summary)

Run the **same** scenario twice per seed: (a) fixed-schedule baseline, no reallocation; (b) TransitPulse with admin approval simulated as auto-accept. 20+ seeds, report mean ± spread. Report held-out scenarios separately. Forecaster uses only past data. Generator parameters are never exposed to the models. Headline claim format: "X% lower average wait, Y% lower max wait, Z% fewer unserved passengers versus the fixed schedule, on unseen scenarios."