# Simulator (`simulator`)

Synthetic passenger demand and scheduled-trip bus simulator for TransitPulse (Phase 2, Steps 1–2).

## Setup (Windows PowerShell)

```powershell
python -m venv simulator\.venv
simulator\.venv\Scripts\python.exe -m pip install -r simulator\requirements.txt
```

## Run Tests

```powershell
simulator\.venv\Scripts\python.exe -m pytest simulator\tests -v
```

## Run Real-Time Simulator Service (Port 8100)

```powershell
simulator\.venv\Scripts\uvicorn.exe simulator.server:app --host 0.0.0.0 --port 8100
```

## Run Weekday Simulation

```powershell
# Stream telemetry to the running Phase 3 backend via ApiSink
simulator\.venv\Scripts\python.exe -m simulator.run --scenario simulator\scenarios\basavanagudi_fair.yaml --sink api --api-url http://127.0.0.1:8000/api/v1

# Run a scenario with sensitivity scaling and JSON report
simulator\.venv\Scripts\python.exe -m simulator.run --scenario simulator\scenarios\basavanagudi_fair.yaml --seed 42 --demand-scale 1.0 --sink null --report

# Held-out test scenarios require --evaluation (audited in simulator/out/test_access.log)
simulator\.venv\Scripts\python.exe -m simulator.run --scenario simulator\scenarios\test_kr_market_surge.yaml --sink null --report --evaluation

# Generate randomized train/val scenarios
simulator\.venv\Scripts\python.exe -m simulator.generate_scenarios --seed 2026

# Write deterministic JSONL event stream + isolated ground-truth labels + detailed JSON report
simulator\.venv\Scripts\python.exe -m simulator.run --sink jsonl --out simulator\out\weekday_sim.jsonl --report

# Or write directly to Neon PostgreSQL (uses DATABASE_URL from .env)
simulator\.venv\Scripts\python.exe -m simulator.run --sink db
```

## Files

- `config.yaml` — Demand curve, priority shares, OD decay, sensor/anomaly placeholders, and calibration target (reads shared constants from `contracts/constants.yaml`).
- `config.py` — Typed config loader merging `config.yaml` and `contracts/constants.yaml`.
- `models.py` — Dataclasses for stops, patterns, scheduled trips, passengers, queue requests, buses, and positions.
- `network.py` — Loads GTFS pilot network from `data/cleaned/*.csv` or PostgreSQL and builds downstream OD CDFs.
- `demand.py` — Seeded Poisson arrival generator and downstream OD sampler.
- `engine.py` — Scheduled-trip runner with `stop_times` travel times, capacity-limited boarding (`fifo` or `priority`), alighting, bypass tracking, and `bus_positions` telemetry.
- `sinks.py` — Pluggable `EventSink` interface (`JsonlSink`, `DbSink`, `NullSink`; `ApiSink` planned for Phase 3).
- `run.py` — CLI runner and summary reporter.
