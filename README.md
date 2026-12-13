# TransitPulse

**Real-time, fairness-aware crowd intelligence and fleet-rebalancing decision support for BMTC (Bengaluru Metropolitan Transport Corporation).**

[Tech Stack](#tech-stack) · [Capabilities](#core-capabilities) · [Architecture](#architecture-no-docker--plain-windows-processes) · [Quickstart](#running-transitpulse) · [Testing](#testing--verification) · [Evaluation](#simulation-evaluation-highlights)

TransitPulse keeps fixed public bus routes intact while predicting stop-level crowding across corridors and recommending human-approved fleet shifts from low-pressure routes to congested zones—complete with a 30-minute Digital Twin counterfactual preview, ticket-vs-door-sensor reconciliation, and dedicated web apps for commuters, drivers, and operations staff.

> **Evaluation disclaimer:** Network topology, stop locations, routes, depots, and BBMP ward weights use real Bengaluru datasets; passenger demand, ticketing streams, and sensor counts in the simulator are synthetic and calibrated from documented priors ([`docs/assumptions.md`](docs/assumptions.md)).

---

## Tech Stack

| Layer | Technologies |
|---|---|
| **Backend & Real-Time API** | Python 3.11, **FastAPI** (`>=0.115`), **Uvicorn** (`>=0.32`), **Pydantic v2**, native **WebSockets**, **PyJWT** (HS256 RBAC), **HTTPX** |
| **ML & Forecasting** | **LightGBM** (`>=4.5`, `+5/+10/+15/+30 min` L1 quantile/MAE models + `pred_contrib` SHAP-style drivers), **NumPy** (`>=1.26`) |
| **Database & Persistence** | **PostgreSQL 15+** hosted on **Neon** (TLS), **psycopg v3** & `psycopg_pool` (`>=3.2`), SQL schema (`db/schema.sql`, optional TimescaleDB DDL) |
| **Simulator & Digital Twin** | Python 3.11 discrete-tick engine, **FastAPI** control server (`:8100`), `ProcessPoolExecutor` live-fork twin runner, **PyYAML** |
| **Frontend Apps (`user`, `driver`, `admin`)** | **Next.js 15** (App Router), **React 19**, **TypeScript** (`5.7`/`5.8`), **Tailwind CSS**, **Framer Motion**, **Lucide React** |
| **Maps & Data Visualization** | **Leaflet** (`1.9.4`) + OpenStreetMap tiles (zero paid map keys), **Recharts** (`2.15.0` — forecast lines, Twin comparison charts, Sankey flow) |
| **Contracts, Testing & Runtime** | **OpenAPI 3.1** (`contracts/openapi.yaml`), **pytest** (`>=8.0`), plain Windows PowerShell processes (**no Docker**) |

---

## Core Capabilities

- **5-Term Crowd Pressure Index (CPI):** Continuously scores stops (`0–100`) from waiting density (`0.25`), wait time (`0.25`), incoming seat capacity shortage (`0.20`), queue growth rate (`0.15`), and unserved/bypassed passengers (`0.15`) defined in [`contracts/constants.yaml`](contracts/constants.yaml) and [`contracts/metrics.md`](contracts/metrics.md).
- **LightGBM Crowd Forecasting (`+5 / +10 / +15 / +30 min`):** Predicts upcoming stop pressure using strictly observable 1-minute lag/flow features (zero simulator ground-truth leakage) and surfaces top-3 `pred_contrib` feature drivers ([`docs/phase4_forecast_evaluation.md`](docs/phase4_forecast_evaluation.md)).
- **Fairness-Aware Queueing & Grouped Dispatch:** Serves stop queues with priority classes (`disabled`, `senior`, `student`, `general`) plus time-based aging (`+1.0` per `300 s`), and groups up to `3` pending rebalancing recommendations (`"Move N buses from route X to zone Y"`) respecting minimum route service, deadhead bounds, and bus cooldowns.
- **Digital Twin `"Preview impact"`:** Before accepting a recommendation, operations staff can fork the live simulation state (including live-joined passengers) into an isolated worker process (`POST /api/v1/admin/recommendations/{id}/preview`, `20 s` timeout with LightGBM fallback) to compare **No action** vs **With move** over the next `30` simulated minutes.
- **Passenger Flow Sankey (`GET /api/v1/admin/flows`):** Aggregates observed origin → destination corridor demand over `15m / 30m / 60m` windows (top 12 links + `Other`) colored by zone CPI severity.
- **Ticket vs. Door-Sensor Reconciliation:** Flags `missing_tickets`, `slow_ticketing`, `over_travel`, and `sensor_fault` with confidence scores without reading evaluation-only `anomaly_ground_truth` tables.
- **Privacy by Design:** Anonymous passenger UUIDs only (no facial recognition, no PII); live commuter coordinates are snapped in memory to the nearest stop and never stored.

---

## Architecture (No Docker — Plain Windows Processes)

| Component | Folder | Tech | Default Port | Role |
|---|---|---|---:|---|
| **Database** | [`db/`](db/) | PostgreSQL 15+ (Neon TLS) | `5432` | Canonical 22-table operational & GTFS schema |
| **Simulator Service** | [`simulator/`](simulator/) | Python 3.11, FastAPI | `8100` | Synthetic demand, trips, `ApiSink`, scenarios, Digital Twin fork runner |
| **Backend API & WS** | [`backend/`](backend/) | Python 3.11, FastAPI, LightGBM | `8000` | REST + WebSockets (`/ws/user`, `/ws/driver`, `/ws/admin`), CPI, ML, recommender |
| **User App** | [`apps/user/`](apps/user/) | Next.js 15, TypeScript, Tailwind | `3000` | One-tap guest join, stop search / geo-snap, live queue rank & wait timer |
| **Driver App** | [`apps/driver/`](apps/driver/) | Next.js 15, TypeScript, Tailwind | `3001` | Assigned route & upcoming stops only, boarding counts, dispatch ack |
| **Admin Dashboard** | [`apps/admin/`](apps/admin/) | Next.js 15, TypeScript, Leaflet, Recharts | `3002` | Crowd map, KPI strip, dispatches, Twin preview, forecast chart, anomalies, Sankey |

---

## Pilot Network & Data

- **Pilot network ([`data/cleaned/`](data/cleaned/)):** **24** BMTC routes, **646** merged stops, **47** route patterns, **5,449** trips, **1,366** directed edges, across **129** BBMP wards.
- **Fleet reference ([`data/reference/`](data/reference/)):** `depots.csv` (`42` depots) and `fleet_performance.csv` (2025–26 summary: `50` depots, `6,281` schedules operated, `6,981` vehicles held).
- **Hub focus zones:** Basavanagudi (Bull Temple 2 km radius, 64 pilot stops), Majestic, KR Market, Shivajinagar, Silk Board, Banashankari, Jayanagar, KR Pura, and ITPL / Whitefield.

---

## Repository Structure

```text
TransitPulse/
├── apps/
│   ├── user/               # Commuter PWA (port 3000)
│   ├── driver/             # Driver console (port 3001)
│   └── admin/              # Operations control center (port 3002)
├── backend/                # FastAPI REST/WS server, LightGBM ML module (port 8000), pytest suite
├── contracts/              # OpenAPI spec, WS event envelopes, metric formulas, tunable constants
├── data/
│   ├── cleaned/            # Pilot GTFS CSVs, ward/stop weights, cleaning_report.md
│   ├── reference/          # depots.csv, fleet_performance.csv
│   └── scripts/            # Data inspection and cleaning pipeline
├── db/                     # schema.sql, optional timescale DDL, Neon loaders & verification SQL
├── docs/                   # assumptions.md, phase4_forecast_evaluation.md, results.md, CSV outputs
├── scripts/                # smoke_e2e.py full-stack check
├── simulator/              # Discrete-tick transit simulator, scenarios, policies, Twin preview, evaluate.py
├── cleaning/               # Read-only archive of raw datasets
├── .env.example            # Environment variable template (never commit .env)
└── CONTEXT.md              # Engineering log and architecture decisions
```

---

## Setup & Prerequisites

- **OS:** Windows PowerShell (or compatible Python 3.11 + Node.js LTS environment)
- **Python:** 3.11 (one `.venv` per service: `db/.venv`, `backend/.venv`, `simulator/.venv`)
- **Node.js:** LTS (v20+) + `npm`

### 1. Environment Variables

Copy `.env.example` to `.env` in the repository root and configure your values (keep `.env` private and untracked):

- `DATABASE_URL` — PostgreSQL connection string (`sslmode=require` for Neon)
- `JWT_SECRET` — minimum 32-character secret for HS256 JWT tokens
- `DEMO_ADMIN_PASSWORD`, `DEMO_DRIVER_PASSWORD`, `DEMO_SIMULATOR_PASSWORD` — passwords seeded into `accounts`
- `CORS_ORIGINS`, `SIMULATOR_URL`, `BACKEND_API_URL`, and DB write-throttling intervals

### 2. Install Service Dependencies & Load DB

```powershell
# Database loader & schema
python -m venv db\.venv
db\.venv\Scripts\python.exe -m pip install -r db\requirements.txt
db\.venv\Scripts\python.exe db\apply_schema.py
db\.venv\Scripts\python.exe db\load_cleaned.py --verify

# Backend API + LightGBM
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# Simulator service
python -m venv simulator\.venv
simulator\.venv\Scripts\python.exe -m pip install -r simulator\requirements.txt

# Frontend dependencies (run in apps\user, apps\driver, and apps\admin)
cd apps\user; npm install
cd ..\driver; npm install
cd ..\admin; npm install
```

---

## Running TransitPulse

### Option A: Mock Mode (`NEXT_PUBLIC_MOCK=1`, no backend/DB required)

Each frontend includes an offline mock engine (`NEXT_PUBLIC_MOCK=1`) for rapid UI testing and demos:

```powershell
# Terminal 1 — User app (http://localhost:3000)
cd C:\TransitPulse\apps\user; $env:NEXT_PUBLIC_MOCK="1"; npm run dev

# Terminal 2 — Driver app (http://localhost:3001)
cd C:\TransitPulse\apps\driver; $env:NEXT_PUBLIC_MOCK="1"; npm run dev

# Terminal 3 — Admin dashboard (http://localhost:3002)
cd C:\TransitPulse\apps\admin; $env:NEXT_PUBLIC_MOCK="1"; npm run dev
```

### Option B: Full Live Stack (5 PowerShell Terminals + LAN Phones)

Run all services bound to `0.0.0.0` so phones on the same Wi-Fi network can open `<YOUR_LAN_IP>:3000` (User) and `<YOUR_LAN_IP>:3001` (Driver). When `NEXT_PUBLIC_API_URL` is unset, all three frontends automatically point API/WebSocket calls to port `8000` on the current browser hostname.

```powershell
# Terminal 1 — Backend API & WebSockets (port 8000)
backend\.venv\Scripts\uvicorn.exe backend.app:app --host 0.0.0.0 --port 8000

# Terminal 2 — Real-Time Simulator Service (port 8100)
simulator\.venv\Scripts\uvicorn.exe simulator.server:app --host 0.0.0.0 --port 8100

# Terminal 3 — User App (port 3000)
cd C:\TransitPulse\apps\user; $env:NEXT_PUBLIC_MOCK="0"; npm run dev

# Terminal 4 — Driver App (port 3001)
cd C:\TransitPulse\apps\driver; $env:NEXT_PUBLIC_MOCK="0"; npm run dev

# Terminal 5 — Admin Control Center (port 3002)
cd C:\TransitPulse\apps\admin; $env:NEXT_PUBLIC_MOCK="0"; npm run dev
```

Once signed in to **Admin (`http://localhost:3002`)**, use the top demo bar to start `basavanagudi_fair` or click **Trigger Fair**, inspect recommendations with **Preview impact**, **Accept** a dispatch (live push to **Driver** on `:3001`), and join a stop queue on **User (`:3000`)**.

---

## Testing & Verification

```powershell
# Backend tests (auth, CPI, reconciliation, ML forecaster, passenger/driver, recommender, Twin preview, flows)
backend\.venv\Scripts\pytest.exe backend\tests -v

# Simulator fast tests (excludes 5 slow full-day runs)
simulator\.venv\Scripts\pytest.exe simulator\tests -m "not slow" -v

# End-to-end backend + simulator + Neon DB smoke check
backend\.venv\Scripts\python.exe scripts\smoke_e2e.py

# Frontend typecheck & production build (repeat for apps\user, apps\driver, apps\admin)
cd C:\TransitPulse\apps\admin; npx tsc --noEmit; npm run build
```

---

## Simulation Evaluation Highlights

Results from `160` full-day simulator runs (`n = 5` seeds `42–46` × `8` scenario/scales × `4` policies; `lightgbm_cpi` `+15 min` hook, `0` fleet/passenger conservation violations). Full tables, paired differences, and limitations live in [`docs/results.md`](docs/results.md) and [`docs/evaluation_results.csv`](docs/evaluation_results.csv):

| Scenario (1.0×, n=5) | Policy | Eff. Wait (s) | p95 Wait (s) | Unserved (%) | Approvals/day | vs. Fixed Eff. Wait |
|---|---|---:|---:|---:|---:|---:|
| `basavanagudi_fair` | `fixed` | `566.9 ± 1.1` | `2541.4 ± 2.3` | `6.92 ± 0.01%` | `0.0` | — |
| `basavanagudi_fair` | `transitpulse` (`60 s` delay) | `449.0 ± 2.7` | `2077.3 ± 36.8` | `2.95 ± 0.14%` | `578.8 ± 8.3` | **-20.8%** (`-57.4%` unserved) |
| `basavanagudi_fair` | `transitpulse_limited` (`6/hr` cap) | `498.8 ± 4.7` | `2311.5 ± 16.8` | `4.47 ± 0.12%` | `145.0 ± 1.9` | **-12.0%** (`-35.4%` unserved) |
| `test_majestic_rain_surge` (held-out) | `transitpulse` (`60 s` delay) | `461.3 ± 4.7` | `2088.5 ± 9.6` | `2.45 ± 0.09%` | `569.6 ± 9.7` | **-18.5%** (`-35.3%` focus wait) |
| `test_route_failure_252f` (held-out) | `transitpulse` (`60 s` delay) | `398.2 ± 6.6` | `1609.3 ± 43.8` | `1.64 ± 0.13%` | `573.4 ± 13.0` | **-20.9%** (`-66.5%` unserved) |

> **Honest baseline note:** An unconstrained zero-delay `Greedy` policy (`~920–976` ungrouped 1-bus approvals/day) achieves lower raw wait times than human-delayed `TransitPulse` across all `8` test cells (`409.5 ± 4.5 s` on `basavanagudi_fair@1.0`). TransitPulse's contribution is human-approved, explainable grouped rebalancing that cuts operator approvals by `342–463/day` (and down to `~6/hr` under `TransitPulse-limited`) alongside ML forecasting, reconciliation, and counterfactual impact previews.

To reproduce the 160-run evaluation benchmark:

```powershell
simulator\.venv\Scripts\python.exe -m simulator.evaluate --seeds 5 --workers 6 --admin-delay-sec 60 --evaluation
```

---

## Key Documentation & Contracts

- [`CONTEXT.md`](CONTEXT.md) — Project architecture, design system tokens, phase status, and decisions log
- [`contracts/openapi.yaml`](contracts/openapi.yaml) — Canonical REST API contract
- [`contracts/events.md`](contracts/events.md) — WebSocket event schemas and channels
- [`contracts/metrics.md`](contracts/metrics.md) & [`contracts/constants.yaml`](contracts/constants.yaml) — CPI, priority aging, and operational bounds
- [`docs/results.md`](docs/results.md) & [`docs/phase4_forecast_evaluation.md`](docs/phase4_forecast_evaluation.md) — Evaluation metrics and held-out model benchmarks
- Service guides: [`db/README.md`](db/README.md), [`backend/README.md`](backend/README.md), [`simulator/README.md`](simulator/README.md)
