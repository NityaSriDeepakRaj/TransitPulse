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

## Run Fast Tests

```powershell
backend\.venv\Scripts\pytest.exe backend\tests -v
```

## Seeded Demo Accounts

| Role | Username | Password |
|---|---|---|
| `admin` | `admin` | `admin123` |
| `simulator` | `simulator` | `sim123` |
| `driver` | `driver1` .. `driver5` | `driver123` |
| `user` / `passenger` | *(anonymous, no username/password)* | — |
