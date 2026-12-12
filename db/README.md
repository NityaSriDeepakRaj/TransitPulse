# Database (`db`)

TransitPulse PostgreSQL setup using hosted **Neon** (plain PostgreSQL 15+, no Docker).

## Files

- `schema.sql` — Canonical plain-PostgreSQL DDL (22 TransitPulse tables).
- `timescale_optional.sql` — Optional TimescaleDB extension and hypertable conversion (safe no-op if `timescaledb` is unavailable).
- `apply_schema.py` — Applies `schema.sql` (and optionally `timescale_optional.sql` with `--with-timescale`) using `DATABASE_URL` from root `.env`; supports `--reset` with typed `RESET` confirmation (leaves non-project tables such as `playing_with_neon` intact).
- `load_cleaned.py` — Idempotent `TRUNCATE ... CASCADE` + `COPY` loader for `data/cleaned/*.csv` and `data/reference/*.csv` (normalizes `depots.csv` cp1252 encoding, non-breaking spaces, and `"lat, lon"` coordinates).
- `verify.sql` — Verification queries for row counts, weight sums (`= 1.0`), missing depot coordinates, and 2025-26 fleet figures.
- `requirements.txt` — Python dependencies (`psycopg[binary]`, `python-dotenv`).

## Quickstart (Windows PowerShell)

1. Set `DATABASE_URL` in root `.env` (`postgresql://...?sslmode=require`).
2. Create the service venv and install dependencies:
   ```powershell
   python -m venv db\.venv
   db\.venv\Scripts\python.exe -m pip install -r db\requirements.txt
   ```
3. Apply schema and load data:
   ```powershell
   db\.venv\Scripts\python.exe db\apply_schema.py
   db\.venv\Scripts\python.exe db\load_cleaned.py --verify
   ```

## Multi-Device Access

All services (backend, simulator, and local dev scripts) connect directly to the hosted Neon `DATABASE_URL` over TLS, so no local PostgreSQL port forwarding or firewall rules are required.
