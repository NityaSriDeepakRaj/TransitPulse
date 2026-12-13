# Backend (`backend`)

FastAPI API server, WebSocket hub, 5-term CPI updater, ticket-vs-sensor reconciliation detector, grouped dispatch recommender, and admin demo controls (Phase 3).

## Setup (Windows PowerShell)

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

## Run Server (Port 8000)

```powershell
backend\.venv\Scripts\uvicorn.exe backend.app:app --host 0.0.0.0 --port 8000
```

## Run Fast Tests & End-to-End Smoke Test

```powershell
backend\.venv\Scripts\pytest.exe backend\tests -v
backend\.venv\Scripts\python.exe scripts\smoke_e2e.py
```

## Demo Accounts & Guest Auth

- Credentials for `admin`, `simulator`, and `driver1`–`driver5` are read from `.env` (`DEMO_ADMIN_PASSWORD`, `DEMO_SIMULATOR_PASSWORD`, `DEMO_DRIVER_PASSWORD`, templated in `.env.example`).
- Commuters can obtain a zero-credential guest JWT with a random display name and `passenger` role via `POST /api/v1/auth/guest`.
