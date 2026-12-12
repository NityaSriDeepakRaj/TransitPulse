#!/usr/bin/env python3
"""
TransitPulse data cleaning.

Steps (run any subset):
  gtfs    Validate + clean BMTC GTFS, optionally filter to a pilot subset
  snap    Snap old OpenCity stop list onto the cleaned GTFS stops (adds depots/extra stops only if far away)
  wards   Normalize ward population into relative weights (sum = 1)
  metro   Normalize hourly metro ridership into weekday/weekend 24h curves (each sums to 1)

Every step appends what it changed to out/cleaning_report.md, so you can cite it in the report.

Examples:
  python clean_data.py gtfs --gtfs-zip raw/bmtc.zip --pilot-routes 500D,335E,KBS-4 --out out
  python clean_data.py gtfs --gtfs-zip raw/bmtc.zip --pilot-n 15 --out out
  python clean_data.py snap --stops-csv raw/opencity_stops.csv --lat-col lat --lon-col lon --out out
  python clean_data.py wards --csv raw/wards.csv --name-col "Ward Name" --pop-col Population --out out
  python clean_data.py metro --csv raw/metro_hourly.csv --time-col timestamp --count-col riders --out out
"""
import argparse
import io
import json
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

# Rough bounding box for Bengaluru + outskirts (lon/lat)
BLR_BBOX = dict(lat_min=12.70, lat_max=13.25, lon_min=77.35, lon_max=77.85)
DEDUP_RADIUS_M = 50
SNAP_RADIUS_M = 50


# ---------------------------------------------------------------- helpers
def log(out: Path, title: str, lines: list[str]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "cleaning_report.md", "a", encoding="utf-8") as f:
        f.write(f"\n## {title}  ({datetime.now():%Y-%m-%d %H:%M})\n")
        for ln in lines:
            f.write(f"- {ln}\n")
    for ln in lines:
        print(f"[{title}] {ln}")


def to_xy_m(lat, lon):
    """Equirectangular projection to metres (fine at city scale)."""
    lat0 = np.deg2rad(np.mean(lat))
    x = np.deg2rad(lon) * 6371000 * np.cos(lat0)
    y = np.deg2rad(lat) * 6371000
    return np.column_stack([x, y])


def read_gtfs_table(z: zipfile.ZipFile, name: str) -> pd.DataFrame:
    """Read a required GTFS file from the zip (exits with a clear message if it is missing)."""
    if name not in z.namelist():
        sys.exit(f"GTFS zip is missing required file: {name}")
    with z.open(name) as f:
        return pd.read_csv(io.TextIOWrapper(f, encoding="utf-8-sig"), dtype=str, low_memory=False)


def read_gtfs_optional(z: zipfile.ZipFile, name: str) -> pd.DataFrame | None:
    """Read an optional GTFS file, or None if the zip does not have it."""
    return read_gtfs_table(z, name) if name in z.namelist() else None


def gtfs_time_to_sec(s: pd.Series) -> pd.Series:
    """GTFS times can exceed 24:00:00. Returns seconds (NaN if invalid)."""
    parts = s.str.strip().str.extract(r"^(\d+):(\d{2}):(\d{2})$").astype(float)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


# ---------------------------------------------------------------- GTFS
def clean_gtfs(a) -> None:
    out = Path(a.out)
    report = []
    with zipfile.ZipFile(a.gtfs_zip) as z:
        stops = read_gtfs_table(z, "stops.txt")
        routes = read_gtfs_table(z, "routes.txt")
        trips = read_gtfs_table(z, "trips.txt")
        st = read_gtfs_table(z, "stop_times.txt")
        shapes = read_gtfs_optional(z, "shapes.txt")

    report.append(f"Loaded: {len(stops)} stops, {len(routes)} routes, {len(trips)} trips, {len(st)} stop_times")

    # --- stops: coordinates valid and inside Bengaluru
    stops["stop_lat"] = pd.to_numeric(stops["stop_lat"], errors="coerce")
    stops["stop_lon"] = pd.to_numeric(stops["stop_lon"], errors="coerce")
    n0 = len(stops)
    stops = stops.dropna(subset=["stop_id", "stop_lat", "stop_lon"])
    stops = stops[
        stops.stop_lat.between(BLR_BBOX["lat_min"], BLR_BBOX["lat_max"])
        & stops.stop_lon.between(BLR_BBOX["lon_min"], BLR_BBOX["lon_max"])
    ]
    report.append(f"Dropped {n0 - len(stops)} stops with missing or out-of-Bengaluru coordinates")
    stops = stops.drop_duplicates(subset="stop_id")

    # --- stops: merge near-duplicates (same normalized name within DEDUP_RADIUS_M)
    stops["_name"] = stops["stop_name"].fillna("").str.lower().str.replace(r"[^a-z0-9]+", " ", regex=True).str.strip()
    xy = to_xy_m(stops.stop_lat.values, stops.stop_lon.values)
    stops = stops.reset_index(drop=True)
    from scipy.spatial import cKDTree

    tree = cKDTree(xy)
    pairs = tree.query_pairs(DEDUP_RADIUS_M)
    remap: dict[str, str] = {}
    names = stops["_name"].values
    ids = stops["stop_id"].values
    for i, j in pairs:
        if names[i] and names[i] == names[j]:
            keep, drop = sorted([ids[i], ids[j]])
            remap[drop] = remap.get(keep, keep)
    # resolve chains
    for k in list(remap):
        while remap[k] in remap:
            remap[k] = remap[remap[k]]
    stops = stops[~stops.stop_id.isin(remap)].drop(columns="_name")
    report.append(f"Merged {len(remap)} duplicate stops (same name within {DEDUP_RADIUS_M} m)")

    # --- stop_times: remap, drop orphans, fix ordering
    st["stop_id"] = st["stop_id"].replace(remap)
    n0 = len(st)
    st = st[st.stop_id.isin(stops.stop_id) & st.trip_id.isin(trips.trip_id)]
    report.append(f"Dropped {n0 - len(st)} stop_times pointing to removed stops or unknown trips")
    st["stop_sequence"] = pd.to_numeric(st["stop_sequence"], errors="coerce")
    st = st.dropna(subset=["stop_sequence"])
    st["arr_s"] = gtfs_time_to_sec(st["arrival_time"])
    st["dep_s"] = gtfs_time_to_sec(st["departure_time"])
    st = st.sort_values(["trip_id", "stop_sequence"])
    # remove consecutive repeats of the same stop within a trip
    n0 = len(st)
    st = st[~((st.trip_id == st.trip_id.shift()) & (st.stop_id == st.stop_id.shift()))]
    report.append(f"Removed {n0 - len(st)} consecutive repeated stops inside trips")
    # flag trips whose times go backwards
    bad_time = st.groupby("trip_id")["arr_s"].apply(lambda s: s.dropna().diff().lt(0).any())
    bad_trips = set(bad_time[bad_time].index)
    st = st[~st.trip_id.isin(bad_trips)]
    report.append(f"Dropped {len(bad_trips)} trips with decreasing arrival times")
    # trips need at least 2 stops
    cnt = st.groupby("trip_id").size()
    short = set(cnt[cnt < 2].index)
    st = st[~st.trip_id.isin(short)]
    report.append(f"Dropped {len(short)} trips with fewer than 2 valid stops")

    # --- trips / routes: keep only consistent ones
    trips = trips[trips.trip_id.isin(st.trip_id)]
    routes = routes[routes.route_id.isin(trips.route_id)]
    report.append(f"After cleaning: {len(routes)} routes, {len(trips)} trips, {len(st)} stop_times")

    # --- pilot filter
    if a.pilot_routes:
        wanted = {r.strip().lower() for r in a.pilot_routes.split(",")}
        col = routes.get("route_short_name", routes["route_id"]).fillna("").str.lower()
        routes = routes[col.isin(wanted) | routes.route_id.str.lower().isin(wanted)]
        report.append(f"Pilot filter by name: kept {len(routes)} routes (requested {len(wanted)})")
    elif a.pilot_hubs:
        hubs = [h.strip().lower() for h in a.pilot_hubs.split(",") if h.strip()]
        ts = st.merge(trips[["trip_id", "route_id"]], on="trip_id")[["route_id", "stop_id"]].drop_duplicates()
        sidx = stops.set_index("stop_id")
        ts["name"] = ts.stop_id.map(sidx["stop_name"]).fillna("").str.lower()
        allowed = set(ts.route_id)
        if a.core_radius_km:
            lat = ts.stop_id.map(sidx["stop_lat"]).astype(float)
            lon = ts.stop_id.map(sidx["stop_lon"]).astype(float)
            dkm = np.hypot((lon - 77.572) * 111.32 * np.cos(np.deg2rad(lat)), (lat - 12.977) * 110.57)
            far = ts.assign(dkm=dkm).groupby("route_id")["dkm"].max()
            allowed = set(far[far <= a.core_radius_km].index)
            report.append(f"Core filter: {len(allowed)} routes stay within {a.core_radius_km} km of Majestic")
        n_trips = trips.groupby("route_id").size()
        chosen: set[str] = set()
        for h in hubs:
            cand = [r for r in ts[ts.name.str.contains(h, regex=False)].route_id.unique() if r in allowed]
            cand = sorted(cand, key=lambda r: -n_trips.get(r, 0))[: a.per_hub]
            report.append(f"Hub '{h}': {len(cand)} routes chosen" + ("  <-- WARNING: no match, check the spelling with the 'find' command" if not cand else ""))
            chosen.update(cand)
        routes = routes[routes.route_id.isin(chosen)]
        report.append(f"Pilot by hubs: {len(routes)} routes in total")
    elif a.pilot_n:
        trip_stops = st.merge(trips[["trip_id", "route_id"]], on="trip_id")
        score = trip_stops.groupby("route_id").agg(n_stops=("stop_id", "nunique"), n_trips=("trip_id", "nunique"))
        # prefer routes with many stops and many trips; take the top N
        score["rank"] = score.n_stops.rank(pct=True) + score.n_trips.rank(pct=True)
        keep = score.sort_values("rank", ascending=False).head(a.pilot_n).index
        routes = routes[routes.route_id.isin(keep)]
        report.append(f"Pilot filter: kept the top {len(routes)} routes by stop count and trip count")
    if a.pilot_routes or a.pilot_n or a.pilot_hubs:
        trips = trips[trips.route_id.isin(routes.route_id)]
        st = st[st.trip_id.isin(trips.trip_id)]
        stops = stops[stops.stop_id.isin(st.stop_id)]
        report.append(f"Pilot network: {len(routes)} routes, {len(stops)} stops, {len(trips)} trips")

    # --- derived tables for the DB: route patterns (top 2 per route), route_stops, and edges from ALL trips
    st_sorted = st.sort_values(["trip_id", "stop_sequence"]).copy()
    trip_seqs = st_sorted.groupby("trip_id")["stop_id"].apply(tuple).rename("stop_seq")

    trips = trips.copy()
    trips["_dir_key"] = trips["direction_id"].fillna("").astype(str).str.strip()
    trips = trips.merge(trip_seqs, on="trip_id", how="left")

    pattern_counts = (
        trips.groupby(["route_id", "_dir_key", "stop_seq"], as_index=False)
        .agg(n_trips=("trip_id", "size"))
    )

    kept_patterns_rows: list[dict] = []
    route_stops_rows: list[dict] = []
    pattern_lookup: dict[tuple[str, str, tuple[str, ...]], str] = {}

    for rid, grp in pattern_counts.groupby("route_id", sort=True):
        non_empty_dirs = [d for d in grp["_dir_key"].unique() if d != ""]
        if len(non_empty_dirs) >= 2:
            # One dominant pattern per direction_id (up to 2 directions)
            selected = (
                grp[grp["_dir_key"] != ""]
                .sort_values(["_dir_key", "n_trips", "stop_seq"], ascending=[True, False, True])
                .drop_duplicates(subset=["_dir_key"], keep="first")
                .sort_values(["n_trips", "_dir_key"], ascending=[False, True])
                .head(2)
            )
        else:
            # Single/missing direction_id: top 2 most frequent stop sequences for the route
            selected = (
                grp.sort_values(["n_trips", "_dir_key", "stop_seq"], ascending=[False, True, True])
                .head(2)
            )

        selected = selected.sort_values(["_dir_key", "n_trips"], ascending=[True, False]).reset_index(drop=True)
        for idx, prow in selected.iterrows():
            pid = f"{rid}:p{idx + 1}"
            dkey = prow["_dir_key"]
            seq_tuple = prow["stop_seq"]
            kept_patterns_rows.append(
                {
                    "pattern_id": pid,
                    "route_id": rid,
                    "direction_id": dkey if dkey != "" else None,
                    "n_trips": int(prow["n_trips"]),
                }
            )
            pattern_lookup[(rid, dkey, seq_tuple)] = pid
            for seq_pos, sid in enumerate(seq_tuple, start=1):
                route_stops_rows.append(
                    {
                        "route_id": rid,
                        "pattern_id": pid,
                        "stop_id": sid,
                        "stop_sequence": seq_pos,
                    }
                )

    trips["pattern_id"] = [
        pattern_lookup.get((r, d, s))
        for r, d, s in zip(trips["route_id"], trips["_dir_key"], trips["stop_seq"])
    ]
    trips = trips.drop(columns=["_dir_key", "stop_seq"])

    route_patterns = pd.DataFrame(kept_patterns_rows, columns=["pattern_id", "route_id", "direction_id", "n_trips"])
    route_stops = pd.DataFrame(route_stops_rows, columns=["route_id", "pattern_id", "stop_id", "stop_sequence"])

    # edges between every distinct consecutive stop pair across ALL of the route's trips
    s = stops.set_index("stop_id")[["stop_lat", "stop_lon"]]
    st_edges = st_sorted.merge(trips[["trip_id", "route_id"]], on="trip_id")
    st_edges["next_stop"] = st_edges.groupby("trip_id")["stop_id"].shift(-1)
    edges = (
        st_edges.dropna(subset=["next_stop"])[["route_id", "stop_id", "next_stop"]]
        .drop_duplicates()
        .reset_index(drop=True)
    )
    a_ll = s.loc[edges.stop_id].values
    b_ll = s.loc[edges.next_stop].values
    xy_a = to_xy_m(a_ll[:, 0], a_ll[:, 1])
    xy_b = to_xy_m(b_ll[:, 0], b_ll[:, 1])
    edges = edges.assign(dist_m=np.linalg.norm(xy_a - xy_b, axis=1).round(1))
    edges = edges.rename(columns={"stop_id": "from_stop", "next_stop": "to_stop"})[["route_id", "from_stop", "to_stop", "dist_m"]]
    far = (edges.dist_m > 5000).sum()
    if far:
        report.append(f"WARNING: {far} consecutive-stop edges are longer than 5 km. Inspect edges.csv for bad coordinates.")
    report.append(
        f"Built {len(route_patterns)} route_patterns ({trips['pattern_id'].notna().sum()}/{len(trips)} trips mapped), "
        f"{len(route_stops)} route_stops, {len(edges)} distinct edges across all trips"
    )

    out.mkdir(parents=True, exist_ok=True)
    stops.drop(columns=[c for c in ["_name"] if c in stops]).to_csv(out / "stops.csv", index=False)
    routes.to_csv(out / "routes.csv", index=False)
    trips.to_csv(out / "trips.csv", index=False)
    route_patterns.to_csv(out / "route_patterns.csv", index=False)
    route_stops.to_csv(out / "route_stops.csv", index=False)
    edges.to_csv(out / "edges.csv", index=False)
    st.drop(columns=["arr_s", "dep_s"]).to_csv(out / "stop_times.csv", index=False)
    if shapes is not None:
        shapes = shapes[shapes.shape_id.isin(trips.get("shape_id", pd.Series(dtype=str)))]
        shapes.to_csv(out / "shapes.csv", index=False)
        report.append(f"Kept {shapes.shape_id.nunique()} shapes")
    json.dump(remap, open(out / "stop_id_remap.json", "w"), indent=1)
    log(out, "GTFS", report)


# ---------------------------------------------------------------- snap OpenCity stops
def snap_stops(a) -> None:
    out = Path(a.out)
    from scipy.spatial import cKDTree

    master = pd.read_csv(out / "stops.csv", dtype={"stop_id": str})
    other = pd.read_csv(a.stops_csv)
    other = other.rename(columns={a.lat_col: "lat", a.lon_col: "lon"})
    other["lat"] = pd.to_numeric(other["lat"], errors="coerce")
    other["lon"] = pd.to_numeric(other["lon"], errors="coerce")
    other = other.dropna(subset=["lat", "lon"])
    other = other[other.lat.between(BLR_BBOX["lat_min"], BLR_BBOX["lat_max"]) & other.lon.between(BLR_BBOX["lon_min"], BLR_BBOX["lon_max"])]

    all_lat = np.concatenate([master.stop_lat.values, other.lat.values])
    all_lon = np.concatenate([master.stop_lon.values, other.lon.values])
    xy = to_xy_m(all_lat, all_lon)
    xy_m, xy_o = xy[: len(master)], xy[len(master):]
    dist, idx = cKDTree(xy_m).query(xy_o)
    other["snapped_stop_id"] = np.where(dist <= SNAP_RADIUS_M, master.stop_id.values[idx], None)
    other["snap_dist_m"] = dist.round(1)
    other.to_csv(out / "opencity_stops_snapped.csv", index=False)
    matched = other.snapped_stop_id.notna().sum()
    log(out, "Snap", [
        f"{len(other)} OpenCity stops in Bengaluru bbox",
        f"{matched} matched to a GTFS stop within {SNAP_RADIUS_M} m (GTFS is the master)",
        f"{len(other) - matched} unmatched (old or removed stops; ignore, or review manually)",
    ])


# ---------------------------------------------------------------- ward weights
def ward_weights(a) -> None:
    out = Path(a.out)
    df = pd.read_csv(a.csv)
    df = df.rename(columns={a.name_col: "ward", a.pop_col: "population"})
    df["population"] = pd.to_numeric(df["population"].astype(str).str.replace(",", ""), errors="coerce")
    n0 = len(df)
    df = df.dropna(subset=["ward", "population"])
    df = df[df.population > 0]
    df["ward_key"] = df["ward"].astype(str).str.lower().str.replace(r"[^a-z0-9]+", " ", regex=True).str.strip()
    df = df.groupby("ward_key", as_index=False).agg(ward=("ward", "first"), population=("population", "sum"))
    df["weight"] = df.population / df.population.sum()
    df[["ward_key", "ward", "population", "weight"]].to_csv(out / "ward_weights.csv", index=False)
    log(out, "Wards", [
        f"{n0} rows in, {len(df)} wards out (dropped blanks, zero populations, merged duplicate names)",
        "Weights normalized to sum to 1. Census 2011 is outdated, so use them as RELATIVE demand only.",
        f"Weight range: {df.weight.min():.5f} to {df.weight.max():.5f}",
    ])


# ---------------------------------------------------------------- find stop names
def find_stops(a) -> None:
    with zipfile.ZipFile(a.gtfs_zip) as z:
        stops = read_gtfs_table(z, "stops.txt")
    m = stops[stops["stop_name"].fillna("").str.contains(a.q, case=False, regex=False)]
    print(f"{len(m)} stops match '{a.q}'")
    print(m[["stop_id", "stop_name", "stop_lat", "stop_lon"]].head(40).to_string(index=False))


# ---------------------------------------------------------------- per-stop demand weights
def stop_weights(a) -> None:
    """Assign each pilot stop to its nearest ward centroid, then split ward demand across the stops in it."""
    from scipy.spatial import cKDTree

    out = Path(a.out)
    stops = pd.read_csv(out / "stops.csv", dtype={"stop_id": str})
    # Recompute n_routes across ALL trips (not just a single trip/pattern)
    if (out / "stop_times.csv").exists() and (out / "trips.csv").exists():
        trips_df = pd.read_csv(out / "trips.csv", dtype={"trip_id": str, "route_id": str})
        st_df = pd.read_csv(out / "stop_times.csv", dtype={"trip_id": str, "stop_id": str})
        all_ts = st_df[["trip_id", "stop_id"]].drop_duplicates().merge(trips_df[["trip_id", "route_id"]], on="trip_id")
        route_counts = all_ts.groupby("stop_id")["route_id"].nunique()
    else:
        rs = pd.read_csv(out / "route_stops.csv", dtype={"stop_id": str, "route_id": str})
        route_counts = rs.groupby("stop_id")["route_id"].nunique()

    w = pd.read_csv(a.wards_csv).rename(
        columns={a.name_col: "ward", a.pop_col: "population", a.lat_col: "wlat", a.lon_col: "wlon"}
    )
    w["population"] = pd.to_numeric(w["population"], errors="coerce")
    w = w.dropna(subset=["population", "wlat", "wlon"])
    w = w[w.population > 0].reset_index(drop=True)
    w["ward_share"] = w.population / w.population.sum()

    xy_all = to_xy_m(np.concatenate([stops.stop_lat.values, w.wlat.values]), np.concatenate([stops.stop_lon.values, w.wlon.values]))
    xy_s, xy_w = xy_all[: len(stops)], xy_all[len(stops):]
    dist, idx = cKDTree(xy_w).query(xy_s)
    stops["ward"] = w.ward.values[idx]
    stops["ward_share"] = w.ward_share.values[idx]
    stops["dist_to_ward_centroid_m"] = dist.round(0)
    stops["stops_in_ward"] = stops.groupby("ward")["stop_id"].transform("size")
    stops["n_routes"] = stops.stop_id.map(route_counts).fillna(1)

    # Stops far from every ward centroid lie outside the BBMP ward map (outskirts), so a ward match would be wrong.
    outside = stops.dist_to_ward_centroid_m > a.max_ward_dist_m
    stops["outside_wards"] = outside
    inside = stops[~outside]
    stops["stops_in_ward"] = inside.groupby("ward")["stop_id"].transform("size").reindex(stops.index)
    raw1 = stops.ward_share / stops.stops_in_ward            # ward demand split evenly among pilot stops in that ward
    raw1 = raw1.where(~outside, raw1[~outside].median())      # outskirts: use the typical inside-ward stop weight
    raw2 = raw1 * stops.n_routes                             # busier interchanges get more demand
    stops["w_ward"] = raw1 / raw1.sum()
    stops["w_ward_routes"] = raw2 / raw2.sum()
    keep = ["stop_id", "stop_name", "stop_lat", "stop_lon", "ward", "outside_wards", "n_routes", "stops_in_ward", "dist_to_ward_centroid_m", "w_ward", "w_ward_routes"]
    stops.loc[outside, "ward"] = "(outside BBMP wards)"
    stops[keep].to_csv(out / "stop_weights.csv", index=False)
    log(out, "Stop weights", [
        f"{len(stops)} pilot stops; {int(outside.sum())} lie more than {a.max_ward_dist_m} m from any ward centroid and are marked outside_wards (given the median stop weight)",
        f"Other {len(stops) - int(outside.sum())} stops assigned to {stops.loc[~outside, 'ward'].nunique()} wards by nearest ward centroid (approximate: wards are irregular shapes)",
        "w_ward = ward population share split evenly across pilot stops in the ward; w_ward_routes also multiplies by routes through the stop",
        "Both weight columns sum to 1 across the pilot network. Use as RELATIVE demand; scale to real daily riders in the simulator.",
        f"Median distance to assigned ward centroid: {stops.dist_to_ward_centroid_m.median():.0f} m (large values mean a shaky ward match)",
    ])


# ---------------------------------------------------------------- metro hourly curve
def metro_curve(a) -> None:
    out = Path(a.out)
    df = pd.read_csv(a.csv)
    t = pd.to_datetime(df[a.time_col], errors="coerce")
    c = pd.to_numeric(df[a.count_col], errors="coerce")
    ok = t.notna() & c.notna() & (c >= 0)
    df = pd.DataFrame({"t": t[ok], "n": c[ok]})
    df["hour"] = df.t.dt.hour
    df["daytype"] = np.where(df.t.dt.dayofweek >= 5, "weekend", "weekday")
    # total per (date, hour), then average across days so partial days do not bias the shape
    per_day = df.groupby([df.t.dt.date, "daytype", "hour"], as_index=False)["n"].sum()
    curve = per_day.groupby(["daytype", "hour"], as_index=False)["n"].mean()
    full = pd.MultiIndex.from_product([["weekday", "weekend"], range(24)], names=["daytype", "hour"])
    curve = curve.set_index(["daytype", "hour"]).reindex(full, fill_value=0.0).reset_index()
    curve["share"] = curve.groupby("daytype")["n"].transform(lambda s: s / s.sum() if s.sum() else s)
    curve["multiplier"] = curve["share"] * 24  # 1.0 = average hour; use directly as f(hour)
    curve.to_csv(out / "hourly_curve.csv", index=False)
    pk = curve[curve.daytype == "weekday"].sort_values("share", ascending=False).head(3).hour.tolist()
    log(out, "Metro curve", [
        f"{ok.sum()} valid rows from {len(ok)}",
        f"Days covered: {df.t.dt.date.nunique()} (short window, so use the SHAPE only, not the volume)",
        f"Weekday peak hours: {pk}",
    ])


# ---------------------------------------------------------------- CLI
def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("gtfs")
    g.add_argument("--gtfs-zip", required=True)
    g.add_argument("--pilot-routes", help="Comma separated route_short_name values")
    g.add_argument("--pilot-n", type=int, help="Keep the top N routes by stops and trips")
    g.add_argument("--pilot-hubs", help="Comma separated stop-name keywords; keeps the busiest routes through each hub")
    g.add_argument("--per-hub", type=int, default=3, help="Routes to keep per hub (default 3)")
    g.add_argument("--core-radius-km", type=float, help="With --pilot-hubs: only routes whose stops all lie within this distance of Majestic")
    g.add_argument("--out", default="out")
    g.set_defaults(fn=clean_gtfs)

    s = sub.add_parser("snap")
    s.add_argument("--stops-csv", required=True)
    s.add_argument("--lat-col", default="lat")
    s.add_argument("--lon-col", default="lon")
    s.add_argument("--out", default="out")
    s.set_defaults(fn=snap_stops)

    w = sub.add_parser("wards")
    w.add_argument("--csv", required=True)
    w.add_argument("--name-col", required=True)
    w.add_argument("--pop-col", required=True)
    w.add_argument("--out", default="out")
    w.set_defaults(fn=ward_weights)

    sw = sub.add_parser("weights")
    sw.add_argument("--wards-csv", required=True)
    sw.add_argument("--name-col", required=True)
    sw.add_argument("--pop-col", required=True)
    sw.add_argument("--lat-col", default="LAT")
    sw.add_argument("--lon-col", default="LON")
    sw.add_argument("--max-ward-dist-m", type=float, default=3000, help="Stops farther than this from every ward centroid count as outside the ward map")
    sw.add_argument("--out", default="out")
    sw.set_defaults(fn=stop_weights)

    f = sub.add_parser("find", help="Search stop names in the raw GTFS zip")
    f.add_argument("--gtfs-zip", required=True)
    f.add_argument("--q", required=True, help="Text to look for in stop names, case-insensitive")
    f.set_defaults(fn=find_stops)

    m = sub.add_parser("metro")
    m.add_argument("--csv", required=True)
    m.add_argument("--time-col", required=True)
    m.add_argument("--count-col", required=True)
    m.add_argument("--out", default="out")
    m.set_defaults(fn=metro_curve)

    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()