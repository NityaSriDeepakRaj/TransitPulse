#!/usr/bin/env python3
"""Apply db/schema.sql (and optionally db/timescale_optional.sql) to PostgreSQL."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import psycopg
from psycopg import sql
from dotenv import load_dotenv

DB_DIR = Path(__file__).resolve().parent
ROOT_DIR = DB_DIR.parent
DEFAULT_SCHEMA = DB_DIR / "schema.sql"
OPTIONAL_TIMESCALE = DB_DIR / "timescale_optional.sql"
ENV_FILE = ROOT_DIR / ".env"

# Explicit allowlist of TransitPulse tables (leaves non-project tables like playing_with_neon untouched).
TRANSITPULSE_TABLES = [
    "anomaly_ground_truth",
    "anomalies",
    "admin_decisions",
    "dispatch_recommendations",
    "crowd_snapshots",
    "sensor_counts",
    "tickets",
    "queue_requests",
    "passengers",
    "bus_positions",
    "driver_assignments",
    "buses",
    "accounts",
    "stop_times",
    "shapes",
    "edges",
    "trips",
    "route_stops",
    "route_patterns",
    "routes",
    "stops",
    "fleet_performance",
    "depots",
    "wards",
]


def load_database_url() -> str:
    """Load DATABASE_URL from root .env (or process environment) without logging secrets."""
    if ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=False)
    database_url = os.environ.get("DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError(f"DATABASE_URL is missing in {ENV_FILE} or environment.")
    return database_url


def list_public_tables(conn: psycopg.Connection) -> list[str]:
    """Return sorted table names in the public schema."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT tablename
            FROM pg_tables
            WHERE schemaname = 'public'
            ORDER BY tablename;
            """
        )
        return [row[0] for row in cur.fetchall()]


def apply_sql_file(conn: psycopg.Connection, sql_path: Path) -> None:
    """Execute a SQL file inside a single transaction."""
    sql_text = sql_path.read_text(encoding="utf-8")
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute(sql_text)


def reset_transitpulse_tables(conn: psycopg.Connection) -> None:
    """Drop only TransitPulse tables in reverse dependency order; preserve other tables."""
    with conn.transaction():
        with conn.cursor() as cur:
            for table in TRANSITPULSE_TABLES:
                cur.execute(
                    sql.SQL("DROP TABLE IF EXISTS {} CASCADE;").format(sql.Identifier(table))
                )


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply TransitPulse SQL schema to PostgreSQL.")
    parser.add_argument(
        "--with-timescale",
        action="store_true",
        help="Also run db/timescale_optional.sql (safe no-op if timescaledb is unavailable).",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop all TransitPulse tables (leaving non-project tables such as playing_with_neon) after typed confirmation.",
    )
    args = parser.parse_args()

    try:
        database_url = load_database_url()
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if not DEFAULT_SCHEMA.exists():
        print(f"ERROR: Schema file not found: {DEFAULT_SCHEMA}", file=sys.stderr)
        return 1

    if args.reset:
        print(
            f"WARNING: This will DROP all {len(TRANSITPULSE_TABLES)} TransitPulse tables "
            "(leaving playing_with_neon and any non-project tables intact)."
        )
        confirmation = input("Type 'RESET' to confirm: ").strip()
        if confirmation != "RESET":
            print("Aborted: confirmation did not match 'RESET'.")
            return 1

        with psycopg.connect(database_url) as conn:
            reset_transitpulse_tables(conn)
            print(f"Dropped {len(TRANSITPULSE_TABLES)} TransitPulse tables.")
            remaining = list_public_tables(conn)
        print(f"Remaining public tables ({len(remaining)}):")
        for table in remaining:
            print(f"  - {table}")
        return 0

    with psycopg.connect(database_url) as conn:
        apply_sql_file(conn, DEFAULT_SCHEMA)
        print(f"Applied {DEFAULT_SCHEMA.relative_to(ROOT_DIR)}")

        if args.with_timescale and OPTIONAL_TIMESCALE.exists():
            apply_sql_file(conn, OPTIONAL_TIMESCALE)
            print(f"Applied {OPTIONAL_TIMESCALE.relative_to(ROOT_DIR)}")

        tables = list_public_tables(conn)

    print(f"Public tables ({len(tables)}):")
    for table in tables:
        print(f"  - {table}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
