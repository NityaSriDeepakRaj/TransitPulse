# TransitPulse

TransitPulse is an AI bus crowd-management system for BMTC (Bengaluru Metropolitan Transport Corporation). It models and forecasts passenger crowding across Bengaluru's bus network, provides live occupancy and trip guidance to commuters, gives drivers real-time route assignments, and equips transit administrators with corridor analytics, ticket-vs-sensor reconciliation alerts, and grouped fleet dispatch recommendations.

## Repository Structure

```text
TransitPulse/
├── contracts/       # Shared OpenAPI spec, event schemas, DB schema, and metric definitions
├── data/
│   ├── cleaned/     # Cleaned pilot GTFS, stop weights, ward weights, and cleaning report
│   ├── reference/   # BMTC depot directory and historical fleet performance CSVs
│   └── scripts/     # Data inspection and cleaning scripts
├── db/              # Database schema migrations, seeders, and persistence setup
├── simulator/       # Synthetic demand, bus movement, ApiSink, and control service (port 8100)
├── backend/         # FastAPI backend API, WebSockets, CPI updater, reconciliation, recommender (port 8000)
├── apps/
│   ├── user/        # Commuter-facing web/mobile app (Phase 5)
│   ├── driver/      # Driver console app (Phase 5)
│   └── admin/       # Operations dashboard (Phase 5)
├── docs/            # Architecture diagrams, assumptions, and evaluation results
└── cleaning/        # Original read-only data cleaning workspace (archived/source)
```

## Exact Windows PowerShell Run Commands

Run all commands from the repository root (`C:\TransitPulse`).

### 1. Environment & Database (`db/`)

Copy `.env.example` to `.env` and fill in `DATABASE_URL`, `JWT_SECRET`, and demo passwords (never commit `.env`).

```powershell
# Setup db/.venv (Python 3.11)
python -m venv db\.venv
db\.venv\Scripts\python.exe -m pip install -r db\requirements.txt

# Apply schema (if fresh DB) and load cleaned data
db\.venv\Scripts\python.exe db\apply_schema.py
db\.venv\Scripts\python.exe db\load_cleaned.py --verify
```

### 2. Backend API & WebSockets (`backend/`, port `8000`)

```powershell
# Setup backend/.venv (Python 3.11)
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# Run backend bound to 0.0.0.0:8000 (LAN-accessible)
backend\.venv\Scripts\uvicorn.exe backend.app:app --host 0.0.0.0 --port 8000

# Run fast backend tests
backend\.venv\Scripts\pytest.exe backend\tests -v
```

### 3. Simulator Service (`simulator/`, port `8100`)

Start this in a second PowerShell terminal after the backend is running on port `8000`.

```powershell
# Setup simulator/.venv (Python 3.11)
python -m venv simulator\.venv
simulator\.venv\Scripts\python.exe -m pip install -r simulator\requirements.txt

# Run simulator control service on 0.0.0.0:8100 (controlled by admin demo endpoints or /control/*)
simulator\.venv\Scripts\uvicorn.exe simulator.server:app --host 0.0.0.0 --port 8100

# Or run a standalone CLI simulation streaming directly to the backend API sink
simulator\.venv\Scripts\python.exe -m simulator.run --scenario simulator\scenarios\basavanagudi_fair.yaml --sink api --api-url http://127.0.0.1:8000/api/v1

# Run fast simulator tests (excludes 5 slow full-day tests)
simulator\.venv\Scripts\pytest.exe simulator\tests -m "not slow" -v

# Run end-to-end smoke test (launches backend 8000 + simulator 8100 + Neon DB)
backend\.venv\Scripts\python.exe scripts\smoke_e2e.py
```
