#!/usr/bin/env python3
"""Load data/cleaned/*.csv and data/reference/*.csv into PostgreSQL (idempotent)."""

from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from pathlib import Path
from typing import Any

import psycopg
from dotenv import load_dotenv

DB_DIR = Path(__file__).resolve().parent
ROOT_DIR = DB_DIR.parent
CLEANED_DIR = ROOT_DIR / "data" / "cleaned"
REFERENCE_DIR = ROOT_DIR / "data" / "reference"
VERIFY_SQL = DB_DIR / "verify.sql"
ENV_FILE = ROOT_DIR / ".env"


def load_database_url() -> str:
    """Load DATABASE_URL from root .env (or process environment) without logging secrets."""
    if ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=False)
    database_url = os.environ.get("DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError(f"DATABASE_URL is missing in {ENV_FILE} or environment.")
    return database_url


def opt_int(val: str) -> int | None:
    s = val.strip()
    return int(float(s)) if s else None


def opt_float(val: str) -> float | None:
    s = val.strip()
    return float(s) if s else None


def opt_str(val: str) -> str | None:
    s = val.strip()
    return s if s else None


def opt_bool(val: str) -> bool:
    return val.strip().lower() in {"true", "1", "yes", "t"}


def parse_depots(path: Path) -> tuple[list[tuple[Any, ...]], list[str]]:
    """Read depots.csv (cp1252), normalize NBSPs, and split 'lat, lon' coordinates."""
    rows: list[tuple[Any, ...]] = []
    warnings: list[str] = []

    with path.open("r", encoding="cp1252", newline="") as f:
        reader = csv.DictReader(f)
        for idx, rec in enumerate(reader, start=2):
            depot_id = rec["Depots"].replace("\xa0", " ").strip()
            name = rec["Name"].replace("\xa0", " ").strip()
            mobile = opt_str(rec.get("Mobile_Number", "").replace("\xa0", " "))
            email = opt_str(rec.get("E_mail", "").replace("\xa0", " "))
            coords_raw = rec.get("Coordinates", "").replace("\xa0", " ").strip()

            lat: float | None = None
            lon: float | None = None
            if coords_raw:
                parts = [p.strip() for p in coords_raw.split(",")]
                if len(parts) != 2:
                    raise ValueError(f"depots.csv line {idx}: invalid Coordinates {coords_raw!r}")
                lat = float(parts[0])
                lon = float(parts[1])
            else:
                warnings.append(f"depots.csv line {idx} ({depot_id} - {name}): empty Coordinates -> NULL lat/lon")

            rows.append((depot_id, name, mobile, email, lat, lon, opt_str(coords_raw)))

    return rows, warnings


def parse_fleet_performance(path: Path) -> list[tuple[Any, ...]]:
    """Read fleet_performance.csv (UTF-8 BOM, multiline headers) into (parameter, fiscal_year, value_raw, value_num)."""
    rows: list[tuple[Any, ...]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            return rows
        param_col = reader.fieldnames[0]
        year_cols = reader.fieldnames[1:]

        for rec in reader:
            param = re.sub(r"\s+", " ", (rec.get(param_col) or "").strip())
            if not param:
                continue
            for fy in year_cols:
                raw = (rec.get(fy) or "").strip()
                if not raw:
                    continue
                try:
                    num = float(raw)
                except ValueError:
                    num = None
                rows.append((param, fy.strip(), raw, num))
    return rows


def copy_rows(
    cur: psycopg.Cursor,
    table: str,
    columns: list[str],
    rows: list[tuple[Any, ...]],
) -> int:
    """Bulk load rows into PostgreSQL via COPY FROM STDIN."""
    col_list = ", ".join(columns)
    with cur.copy(f"COPY {table} ({col_list}) FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)
    return len(rows)


def copy_csv_stream(
    cur: psycopg.Cursor,
    table: str,
    columns: list[str],
    csv_path: Path,
    transform,
) -> int:
    """Stream large CSV files directly into PostgreSQL COPY without holding all rows in RAM."""
    col_list = ", ".join(columns)
    count = 0
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        with cur.copy(f"COPY {table} ({col_list}) FROM STDIN") as copy:
            for rec in reader:
                copy.write_row(transform(rec))
                count += 1
    return count


def load_all(conn: psycopg.Connection) -> dict[str, int]:
    """Truncate static/reference tables and reload everything in dependency order."""
    counts: dict[str, int] = {}
    warnings: list[str] = []

    # 1. Read & index wards
    ward_rows: list[tuple[Any, ...]] = []
    ward_name_to_key: dict[str, str] = {}
    with (CLEANED_DIR / "ward_weights.csv").open("r", encoding="utf-8", newline="") as f:
        for rec in csv.DictReader(f):
            wk = rec["ward_key"].strip()
            wname = rec["ward"].strip()
            ward_rows.append((wk, wname, int(rec["population"]), float(rec["weight"])))
            ward_name_to_key[wname] = wk

    # 2. Read & join stops.csv + stop_weights.csv
    stop_weights_map: dict[str, dict[str, str]] = {}
    with (CLEANED_DIR / "stop_weights.csv").open("r", encoding="utf-8", newline="") as f:
        for rec in csv.DictReader(f):
            stop_weights_map[rec["stop_id"].strip()] = rec

    stop_rows: list[tuple[Any, ...]] = []
    seen_stop_ids: set[str] = set()
    with (CLEANED_DIR / "stops.csv").open("r", encoding="utf-8", newline="") as f:
        for rec in csv.DictReader(f):
            sid = rec["stop_id"].strip()
            seen_stop_ids.add(sid)
            sw = stop_weights_map.get(sid)
            if sw is None:
                warnings.append(f"stops.csv stop_id={sid} missing from stop_weights.csv")
                ward_name = None
                ward_key = None
                outside_wards = False
                n_routes = None
                stops_in_ward = None
                dist_centroid = None
                w_ward = None
                w_ward_routes = None
            else:
                ward_name = opt_str(sw["ward"])
                ward_key = ward_name_to_key.get(ward_name) if ward_name else None
                if ward_name and ward_key is None:
                    warnings.append(f"stop_weights.csv stop_id={sid} ward={ward_name!r} not in ward_weights.csv")
                outside_wards = opt_bool(sw["outside_wards"])
                n_routes = opt_float(sw["n_routes"])
                stops_in_ward = opt_int(sw["stops_in_ward"])
                dist_centroid = opt_float(sw["dist_to_ward_centroid_m"])
                w_ward = opt_float(sw["w_ward"])
                w_ward_routes = opt_float(sw["w_ward_routes"])

            stop_rows.append(
                (
                    sid,
                    opt_str(rec["stop_code"]),
                    rec["stop_name"].strip(),
                    opt_str(rec["stop_desc"]),
                    float(rec["stop_lat"]),
                    float(rec["stop_lon"]),
                    opt_str(rec["zone_id"]),
                    opt_str(rec["stop_url"]),
                    opt_int(rec["location_type"]),
                    opt_str(rec["parent_station"]),
                    opt_str(rec["platform_code"]),
                    opt_int(rec["wheelchair_boarding"]),
                    ward_name,
                    ward_key,
                    outside_wards,
                    n_routes,
                    stops_in_ward,
                    dist_centroid,
                    w_ward,
                    w_ward_routes,
                )
            )

    extra_sw = set(stop_weights_map) - seen_stop_ids
    if extra_sw:
        warnings.append(f"stop_weights.csv has {len(extra_sw)} stop_ids absent from stops.csv")

    # 3. Reference files
    depot_rows, depot_warnings = parse_depots(REFERENCE_DIR / "depots.csv")
    warnings.extend(depot_warnings)
    fleet_perf_rows = parse_fleet_performance(REFERENCE_DIR / "fleet_performance.csv")

    with conn.transaction():
        with conn.cursor() as cur:
            # Idempotent reload: clear static/reference tables (and dependent runtime state if any)
            cur.execute(
                """
                TRUNCATE TABLE
                    stop_times,
                    shapes,
                    edges,
                    trips,
                    route_stops,
                    route_patterns,
                    routes,
                    stops,
                    depots,
                    fleet_performance,
                    wards
                RESTART IDENTITY CASCADE;
                """
            )

            counts["wards"] = copy_rows(cur, "wards", ["ward_key", "ward", "population", "weight"], ward_rows)
            counts["depots"] = copy_rows(
                cur,
                "depots",
                ["depot_id", "name", "mobile_number", "email", "lat", "lon", "coordinates_raw"],
                depot_rows,
            )
            counts["fleet_performance"] = copy_rows(
                cur,
                "fleet_performance",
                ["parameter", "fiscal_year", "value_raw", "value_num"],
                fleet_perf_rows,
            )
            counts["stops"] = copy_rows(
                cur,
                "stops",
                [
                    "stop_id",
                    "stop_code",
                    "stop_name",
                    "stop_desc",
                    "stop_lat",
                    "stop_lon",
                    "zone_id",
                    "stop_url",
                    "location_type",
                    "parent_station",
                    "platform_code",
                    "wheelchair_boarding",
                    "ward",
                    "ward_key",
                    "outside_wards",
                    "n_routes",
                    "stops_in_ward",
                    "dist_to_ward_centroid_m",
                    "w_ward",
                    "w_ward_routes",
                ],
                stop_rows,
            )
            counts["routes"] = copy_csv_stream(
                cur,
                "routes",
                ["route_id", "agency_id", "route_short_name", "route_long_name", "route_desc", "route_type", "route_url"],
                CLEANED_DIR / "routes.csv",
                lambda r: (
                    r["route_id"].strip(),
                    r["agency_id"].strip(),
                    r["route_short_name"].strip(),
                    r["route_long_name"].strip(),
                    opt_str(r["route_desc"]),
                    int(r["route_type"]),
                    opt_str(r["route_url"]),
                ),
            )
            counts["route_patterns"] = copy_csv_stream(
                cur,
                "route_patterns",
                ["pattern_id", "route_id", "direction_id", "n_trips"],
                CLEANED_DIR / "route_patterns.csv",
                lambda r: (
                    r["pattern_id"].strip(),
                    r["route_id"].strip(),
                    opt_int(r["direction_id"]),
                    int(r["n_trips"]),
                ),
            )
            counts["route_stops"] = copy_csv_stream(
                cur,
                "route_stops",
                ["route_id", "pattern_id", "stop_id", "stop_sequence"],
                CLEANED_DIR / "route_stops.csv",
                lambda r: (
                    r["route_id"].strip(),
                    r["pattern_id"].strip(),
                    r["stop_id"].strip(),
                    int(r["stop_sequence"]),
                ),
            )
            counts["trips"] = copy_csv_stream(
                cur,
                "trips",
                [
                    "route_id",
                    "pattern_id",
                    "service_id",
                    "trip_id",
                    "trip_headsign",
                    "trip_short_name",
                    "direction_id",
                    "shape_id",
                    "wheelchair_accessible",
                    "bikes_allowed",
                ],
                CLEANED_DIR / "trips.csv",
                lambda r: (
                    r["route_id"].strip(),
                    opt_str(r["pattern_id"]),
                    r["service_id"].strip(),
                    r["trip_id"].strip(),
                    opt_str(r["trip_headsign"]),
                    opt_str(r["trip_short_name"]),
                    opt_int(r["direction_id"]),
                    opt_str(r["shape_id"]),
                    int(r["wheelchair_accessible"]),
                    int(r["bikes_allowed"]),
                ),
            )
            counts["edges"] = copy_csv_stream(
                cur,
                "edges",
                ["route_id", "from_stop", "to_stop", "dist_m"],
                CLEANED_DIR / "edges.csv",
                lambda r: (r["route_id"].strip(), r["from_stop"].strip(), r["to_stop"].strip(), float(r["dist_m"])),
            )
            counts["shapes"] = copy_csv_stream(
                cur,
                "shapes",
                ["shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence", "shape_dist_traveled"],
                CLEANED_DIR / "shapes.csv",
                lambda r: (
                    r["shape_id"].strip(),
                    float(r["shape_pt_lat"]),
                    float(r["shape_pt_lon"]),
                    int(r["shape_pt_sequence"]),
                    opt_float(r["shape_dist_traveled"]),
                ),
            )
            counts["stop_times"] = copy_csv_stream(
                cur,
                "stop_times",
                ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence", "shape_dist_traveled", "timepoint"],
                CLEANED_DIR / "stop_times.csv",
                lambda r: (
                    r["trip_id"].strip(),
                    r["arrival_time"].strip(),
                    r["departure_time"].strip(),
                    r["stop_id"].strip(),
                    int(r["stop_sequence"]),
                    opt_float(r["shape_dist_traveled"]),
                    opt_int(r["timepoint"]),
                ),
            )

    if warnings:
        print(f"Data warnings ({len(warnings)}):")
        for w in warnings:
            print(f"  [WARN] {w}")

    print("Note: data/cleaned/opencity_stops_snapped.csv is a cleaning audit artifact (not loaded into a runtime table).")
    return counts


def run_verify_sql(conn: psycopg.Connection) -> None:
    """Execute each SELECT statement in db/verify.sql and print formatted results."""
    sql_text = VERIFY_SQL.read_text(encoding="utf-8")
    statements = [s.strip() for s in sql_text.split(";") if s.strip() and not all(line.strip().startswith("--") or not line.strip() for line in s.splitlines())]
    print("\n--- db/verify.sql results ---")
    with conn.cursor() as cur:
        for stmt in statements:
            cur.execute(stmt)
            if cur.description is None:
                continue
            headers = [desc[0] for desc in cur.description]
            rows = cur.fetchall()
            print(" | ".join(headers))
            print("-" * (sum(len(h) for h in headers) + 3 * (len(headers) - 1)))
            for row in rows:
                print(" | ".join(str(v) for v in row))
            print()


def main() -> int:
    parser = argparse.ArgumentParser(description="Load cleaned TransitPulse CSVs and reference CSVs into PostgreSQL.")
    parser.add_argument("--verify", action="store_true", help="Also run db/verify.sql after loading.")
    args = parser.parse_args()

    try:
        database_url = load_database_url()
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    with psycopg.connect(database_url) as conn:
        counts = load_all(conn)
        print("\nLoaded row counts:")
        for table, n in counts.items():
            print(f"  - {table}: {n}")
        if args.verify:
            run_verify_sql(conn)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
