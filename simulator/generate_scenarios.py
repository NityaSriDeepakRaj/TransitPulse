#!/usr/bin/env python3
"""Generate randomized train and val scenario YAML files and enforce <=30% overlap with test split."""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import yaml

from simulator.config import load_config
from simulator.network import TransitNetwork
from simulator.scenarios import load_scenario, select_stops_in_radius

SCENARIOS_DIR = Path(__file__).resolve().parent / "scenarios"
MAX_TEST_OVERLAP_SHARE = 0.30

# Train/Val landmark pool — disjoint from held-out test zones (Majestic, ITPL)
TRAIN_VAL_ZONES = [
    ("silk_board", 12.9174, 77.6236),
    ("shivajinagara", 12.9840, 77.6032),
    ("banashankari", 12.9178, 77.5727),
    ("jayanagara", 12.9167, 77.5986),
    ("kr_pura", 13.0002, 77.6760),
    ("bull_temple", 12.9427, 77.5678),
]

# Train/Val failure route pool — disjoint from held-out test failure route (252-F)
TRAIN_VAL_FAILURE_ROUTES = ["500-D", "401-K", "375-D", "410-FA", "143", "144-E"]


def _fmt_hhmm(hour: int) -> str:
    return f"{hour:02d}:00"


def compute_test_overlaps(scenarios_dir: Path = SCENARIOS_DIR) -> list[tuple[str, str, int, int, float]]:
    """Compute stop overlap of every test zone/failure event against union of all train+val event stops."""
    cfg = load_config()
    net = TransitNetwork.from_cleaned_csv(cfg)

    route_stops: dict[str, set[str]] = defaultdict(set)
    for pat in net.patterns.values():
        route_stops[pat.route_id].update(pat.stop_ids)
    short_to_id = {v.lower(): k for k, v in net.route_short_names.items()}

    train_val_stops: set[str] = set()
    test_events: list[tuple[str, str, set[str]]] = []

    for path in sorted(scenarios_dir.glob("*.yaml")):
        sc = load_scenario(path)
        for zs in sc.zone_surges:
            zset = select_stops_in_radius(net, zs.lat, zs.lon, zs.radius_km)
            if sc.split in {"train", "val"}:
                train_val_stops |= zset
            else:
                test_events.append((sc.name, f"zone:{zs.name}", zset))
        for rf in sc.route_failures:
            rid = short_to_id.get(rf.route.lower(), rf.route)
            rset = route_stops.get(rid, set())
            if sc.split in {"train", "val"}:
                train_val_stops |= rset
            else:
                test_events.append((sc.name, f"route:{rf.route}", rset))

    results: list[tuple[str, str, int, int, float]] = []
    for sc_name, ev_name, eset in test_events:
        ov = len(eset & train_val_stops)
        tot = len(eset)
        share = (ov / tot) if tot > 0 else 0.0
        results.append((sc_name, ev_name, ov, tot, share))
    return results


def generate(seed: int, n_train: int = 6, n_val: int = 4, out_dir: Path = SCENARIOS_DIR) -> list[Path]:
    rng = np.random.default_rng(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    specs = [("train", i + 1) for i in range(n_train)] + [("val", i + 1) for i in range(n_val)]
    for split, idx in specs:
        sc_seed = int(rng.integers(1000, 99999))
        events: list[dict] = []

        kind = str(rng.choice(["zone_surge", "route_failure", "city_surge", "zone_plus_rain"], p=[0.40, 0.25, 0.20, 0.15]))

        if kind in {"zone_surge", "zone_plus_rain"}:
            zname, zlat, zlon = TRAIN_VAL_ZONES[int(rng.integers(0, len(TRAIN_VAL_ZONES)))]
            start_h = int(rng.choice([7, 8, 9, 11, 16, 17, 18]))
            dur_h = int(rng.choice([2, 3, 4]))
            radius = round(float(rng.uniform(1.2, 2.2)), 2)
            mult = round(float(rng.uniform(2.2, 4.6)), 2)
            events.append(
                {
                    "type": "zone_surge",
                    "name": f"{zname}_surge",
                    "lat": zlat,
                    "lon": zlon,
                    "radius_km": radius,
                    "multiplier": mult,
                    "start_time": _fmt_hhmm(start_h),
                    "end_time": _fmt_hhmm(min(23, start_h + dur_h)),
                }
            )

        if kind in {"city_surge", "zone_plus_rain"}:
            start_h = int(rng.choice([7, 8, 12, 16, 17, 18]))
            dur_h = int(rng.choice([2, 3, 4]))
            events.append(
                {
                    "type": "city_surge",
                    "name": "monsoon_rain",
                    "multiplier": round(float(rng.uniform(1.15, 1.50)), 2),
                    "speed_factor": round(float(rng.uniform(0.68, 0.85)), 2),
                    "start_time": _fmt_hhmm(start_h),
                    "end_time": _fmt_hhmm(min(23, start_h + dur_h)),
                }
            )

        if kind == "route_failure":
            route = TRAIN_VAL_FAILURE_ROUTES[int(rng.integers(0, len(TRAIN_VAL_FAILURE_ROUTES)))]
            start_h = int(rng.choice([7, 8, 9, 13, 17, 18]))
            dur_h = int(rng.choice([2, 3]))
            events.append(
                {
                    "type": "route_failure",
                    "route": route,
                    "start_time": _fmt_hhmm(start_h),
                    "end_time": _fmt_hhmm(min(23, start_h + dur_h)),
                }
            )

        name = f"{split}_{idx:02d}_{kind}"
        doc = {
            "name": name,
            "split": split,
            "seed": sc_seed,
            "description": f"Generated {split} scenario ({kind}) from generator seed {seed}.",
            "events": events,
        }
        out_path = out_dir / f"{name}.yaml"
        out_path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
        written.append(out_path)

    return written


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate randomized train/val scenarios and verify test split overlap.")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--n-train", type=int, default=6)
    parser.add_argument("--n-val", type=int, default=4)
    parser.add_argument("--check-only", action="store_true", help="Only verify overlap without rewriting YAML files.")
    args = parser.parse_args()

    if not args.check_only:
        paths = generate(seed=args.seed, n_train=args.n_train, n_val=args.n_val)
        print(f"Generated {len(paths)} train/val scenarios (seed={args.seed}):")
        for p in paths:
            print(f"  - {p.name}")

    overlaps = compute_test_overlaps(SCENARIOS_DIR)
    print("\nTest event stop overlap vs union(train+val) event stops:")
    violations = []
    for sc_name, ev_name, ov, tot, share in overlaps:
        status = "OK" if share <= MAX_TEST_OVERLAP_SHARE else "FAIL (>30%)"
        print(f"  - {sc_name} ({ev_name}): {ov}/{tot} stops ({share * 100.0:.1f}%) [{status}]")
        if share > MAX_TEST_OVERLAP_SHARE:
            violations.append((sc_name, ev_name, share))

    if violations:
        print(f"ERROR: {len(violations)} test event(s) exceed {MAX_TEST_OVERLAP_SHARE * 100:.0f}% overlap with train+val!", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
