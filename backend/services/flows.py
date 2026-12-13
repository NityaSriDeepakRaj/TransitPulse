"""Zone-to-zone passenger flow aggregation for the Admin Sankey panel."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Literal

from backend.state import RuntimeState, StopRecord, format_iso_dt, haversine_m

BULL_TEMPLE_LAT = 12.9427
BULL_TEMPLE_LON = 77.5678

HOTSPOT_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Majestic", ("majestic", "kempegowda")),
    ("Silk Board", ("silk board",)),
    ("KR Market", ("kr market", "k.r. market", "kalasipalya")),
    ("Shivajinagar", ("shivajinagara", "shivajinagar")),
    ("Banashankari", ("banashankari",)),
    ("Jayanagar", ("jayanagara", "jayanagar")),
    ("KR Pura", ("kr pura", "k.r. pura", "tin factory")),
    ("ITPL / Whitefield", ("itpl", "whitefield")),
)

HOTSPOT_CENTERS: tuple[tuple[str, float, float, float], ...] = (
    ("Basavanagudi", BULL_TEMPLE_LAT, BULL_TEMPLE_LON, 2000.0),
    ("Majestic", 12.9774, 77.5713, 1200.0),
    ("KR Market", 12.9634, 77.5754, 1000.0),
    ("Shivajinagar", 12.9857, 77.6057, 1000.0),
    ("Silk Board", 12.9177, 77.6233, 1200.0),
)


def resolve_stop_zone(stop: StopRecord | None) -> str:
    """Map a pilot stop to the canonical area/hotspot zone used by recommendations."""
    if stop is None:
        return "Other"
    if haversine_m(stop.stop_lat, stop.stop_lon, BULL_TEMPLE_LAT, BULL_TEMPLE_LON) <= 2000.0:
        return "Basavanagudi"

    lname = (stop.stop_name or "").lower()
    for zone_name, keys in HOTSPOT_KEYWORDS:
        if any(k in lname for k in keys):
            return zone_name

    for zone_name, lat, lon, radius_m in HOTSPOT_CENTERS[1:]:
        if haversine_m(stop.stop_lat, stop.stop_lon, lat, lon) <= radius_m:
            return zone_name

    if stop.ward and stop.ward.strip():
        return stop.ward.strip()
    return "Other"


def cpi_to_severity(cpi: float) -> Literal["calm", "rising", "crowded", "overcrowded"]:
    if cpi >= 80.0:
        return "overcrowded"
    if cpi >= 60.0:
        return "crowded"
    if cpi >= 30.0:
        return "rising"
    return "calm"


def compute_zone_flows(
    state: RuntimeState,
    db: Any | None = None,
    window_min: int = 30,
    now_dt: datetime | None = None,
    max_links: int = 12,
) -> dict[str, Any]:
    """Aggregate (origin_zone -> destination_zone) flows over the last `window_min` sim-minutes.

    Reads ONLY operational queue requests and ticket boardings.
    Keeps the top `max_links` (12) OD zone pairs and groups all remaining flows under `"Other"`.
    """
    ts = now_dt or state.now()
    cutoff = ts - timedelta(minutes=max(1, int(window_min)))

    pair_counts: dict[tuple[str, str], int] = defaultdict(int)
    seen_ticket_pax: set[tuple[str, str]] = set()
    zone_all_cpis: dict[str, list[float]] = defaultdict(list)
    zone_nonzero_cpis: dict[str, list[float]] = defaultdict(list)

    with state.lock:
        stop_zone_cache: dict[str, str] = {
            sid: resolve_stop_zone(st) for sid, st in state.stops.items()
        }

        for sid, snap in state.latest_crowd.items():
            z = stop_zone_cache.get(sid, "Other")
            zone_all_cpis[z].append(float(snap.cpi))
            if snap.cpi > 0.0:
                zone_nonzero_cpis[z].append(float(snap.cpi))

        for t in state.tickets:
            if not (t.origin_stop and t.destination_stop):
                continue
            if t.issued_at < cutoff or t.issued_at > ts:
                continue
            oz = stop_zone_cache.get(t.origin_stop, "Other")
            dz = stop_zone_cache.get(t.destination_stop, "Other")
            pair_counts[(oz, dz)] += 1
            if t.passenger_id:
                seen_ticket_pax.add((t.passenger_id, t.origin_stop))

        for req in state.queue_requests.values():
            if not (req.stop_id and req.destination_stop_id):
                continue
            if req.status == "abandoned":
                continue
            if req.created_at < cutoff or req.created_at > ts:
                continue
            if req.passenger_id and (req.passenger_id, req.stop_id) in seen_ticket_pax:
                continue
            oz = stop_zone_cache.get(req.stop_id, "Other")
            dz = stop_zone_cache.get(req.destination_stop_id, "Other")
            pair_counts[(oz, dz)] += 1

    if not pair_counts and db is not None and getattr(db, "pool", None) is not None:
        ticket_rows, queue_rows = db.query_flow_pairs(cutoff, ts)
        for origin_stop, dest_stop, pax_id in ticket_rows:
            oz = stop_zone_cache.get(origin_stop, "Other")
            dz = stop_zone_cache.get(dest_stop, "Other")
            pair_counts[(oz, dz)] += 1
            if pax_id:
                seen_ticket_pax.add((pax_id, origin_stop))
        for origin_stop, dest_stop, pax_id in queue_rows:
            if pax_id and (pax_id, origin_stop) in seen_ticket_pax:
                continue
            oz = stop_zone_cache.get(origin_stop, "Other")
            dz = stop_zone_cache.get(dest_stop, "Other")
            pair_counts[(oz, dz)] += 1

    sorted_pairs = sorted(
        ((o, d, cnt) for (o, d), cnt in pair_counts.items() if cnt > 0),
        key=lambda item: (-item[2], item[0], item[1]),
    )
    total_passengers = sum(c for _, _, c in sorted_pairs)

    if len(sorted_pairs) > max_links:
        kept_list = sorted_pairs[:max_links]
        tail_sum = sum(c for _, _, c in sorted_pairs[max_links:])
        merged: dict[tuple[str, str], int] = {}
        for o, d, c in kept_list:
            merged[(o, d)] = merged.get((o, d), 0) + c
        if tail_sum > 0:
            merged[("Other", "Other")] = merged.get(("Other", "Other"), 0) + tail_sum
        # Preserve top-12 descending order and keep the grouped "Other" bucket after top links
        final_links = sorted(
            ((o, d, c) for (o, d), c in merged.items() if c > 0),
            key=lambda item: (1 if (item[0] == "Other" and item[1] == "Other") else 0, -item[2], item[0], item[1]),
        )
    else:
        final_links = sorted_pairs

    origin_totals: dict[str, int] = defaultdict(int)
    dest_totals: dict[str, int] = defaultdict(int)
    active_zones: set[str] = set()
    for o, d, c in final_links:
        origin_totals[o] += c
        dest_totals[d] += c
        active_zones.add(o)
        active_zones.add(d)

    nodes_out: list[dict[str, Any]] = []
    for z in sorted(
        active_zones,
        key=lambda name: (-(origin_totals[name] + dest_totals[name]), name),
    ):
        vals = zone_nonzero_cpis.get(z) or zone_all_cpis.get(z) or []
        zone_cpi = round(sum(vals) / len(vals), 1) if vals else 0.0
        nodes_out.append(
            {
                "id": z,
                "name": z,
                "cpi": zone_cpi,
                "severity": cpi_to_severity(zone_cpi),
                "origin_count": int(origin_totals[z]),
                "destination_count": int(dest_totals[z]),
            }
        )

    links_out = [
        {
            "origin_zone": o,
            "destination_zone": d,
            "count": int(c),
        }
        for o, d, c in final_links
    ]

    return {
        "window_min": int(window_min),
        "generated_at": format_iso_dt(ts),
        "total_passengers": int(total_passengers),
        "nodes": nodes_out,
        "links": links_out,
    }
