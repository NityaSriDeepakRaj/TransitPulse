"""Scenario definitions, time/zone helpers, and test-split access logging."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from simulator.network import TransitNetwork, haversine_km


def parse_clock_sec(val: str | int | float) -> int:
    """Parse 'HH:MM', 'HH:MM:SS', or integer seconds into seconds since midnight."""
    if isinstance(val, (int, float)):
        return int(val)
    parts = str(val).strip().split(":")
    if len(parts) == 2:
        return int(parts[0]) * 3600 + int(parts[1]) * 60
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    raise ValueError(f"Invalid time specification: {val!r}")


@dataclass(frozen=True)
class ZoneSurgeEvent:
    name: str
    lat: float
    lon: float
    radius_km: float
    multiplier: float
    start_sec: int
    end_sec: int


@dataclass(frozen=True)
class RouteFailureEvent:
    route: str
    start_sec: int
    end_sec: int


@dataclass(frozen=True)
class CitySurgeEvent:
    name: str
    multiplier: float
    speed_factor: float
    start_sec: int
    end_sec: int


@dataclass(frozen=True)
class ScenarioSpec:
    name: str
    split: str  # train | val | test
    seed: int
    description: str = ""
    zone_surges: tuple[ZoneSurgeEvent, ...] = ()
    route_failures: tuple[RouteFailureEvent, ...] = ()
    city_surges: tuple[CitySurgeEvent, ...] = ()
    raw: dict[str, Any] = field(default_factory=dict)


def load_scenario(path: Path) -> ScenarioSpec:
    """Parse and validate a scenario YAML file."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    split = str(data["split"]).strip().lower()
    if split not in {"train", "val", "test"}:
        raise ValueError(f"Scenario {path} has invalid split {split!r}; expected train|val|test")

    zone_surges: list[ZoneSurgeEvent] = []
    route_failures: list[RouteFailureEvent] = []
    city_surges: list[CitySurgeEvent] = []

    for idx, ev in enumerate(data.get("events") or []):
        etype = str(ev["type"]).strip().lower()
        start_sec = parse_clock_sec(ev["start_sec"] if "start_sec" in ev else ev["start_time"])
        end_sec = parse_clock_sec(ev["end_sec"] if "end_sec" in ev else ev["end_time"])
        if end_sec <= start_sec:
            raise ValueError(f"Scenario {path} event #{idx} has end <= start ({end_sec} <= {start_sec})")

        if etype == "zone_surge":
            zone_surges.append(
                ZoneSurgeEvent(
                    name=str(ev.get("name", f"zone_{idx}")),
                    lat=float(ev["lat"]),
                    lon=float(ev["lon"]),
                    radius_km=float(ev["radius_km"]),
                    multiplier=float(ev["multiplier"]),
                    start_sec=start_sec,
                    end_sec=end_sec,
                )
            )
        elif etype == "route_failure":
            route_failures.append(
                RouteFailureEvent(
                    route=str(ev["route"]).strip(),
                    start_sec=start_sec,
                    end_sec=end_sec,
                )
            )
        elif etype == "city_surge":
            sf = float(ev.get("speed_factor", 1.0))
            if sf <= 0.0 or sf > 1.0:
                raise ValueError(f"city_surge speed_factor must be in (0, 1], got {sf}")
            city_surges.append(
                CitySurgeEvent(
                    name=str(ev.get("name", f"city_{idx}")),
                    multiplier=float(ev.get("multiplier", 1.0)),
                    speed_factor=sf,
                    start_sec=start_sec,
                    end_sec=end_sec,
                )
            )
        else:
            raise ValueError(f"Unsupported scenario event type: {etype!r}")

    return ScenarioSpec(
        name=str(data["name"]),
        split=split,
        seed=int(data["seed"]),
        description=str(data.get("description", "")),
        zone_surges=tuple(zone_surges),
        route_failures=tuple(route_failures),
        city_surges=tuple(city_surges),
        raw=data,
    )


def select_stops_in_radius(
    network: TransitNetwork,
    lat: float,
    lon: float,
    radius_km: float,
) -> set[str]:
    """Return all stop_ids within radius_km of (lat, lon)."""
    return {
        sid
        for sid, stop in network.stops.items()
        if haversine_km(lat, lon, stop.lat, stop.lon) <= radius_km
    }


def log_test_access(
    log_path: Path,
    scenario: ScenarioSpec,
    scenario_path: Path,
    seed: int,
    demand_scale: float,
) -> None:
    """Append an evaluation audit record whenever a held-out test scenario runs."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    line = (
        f"{ts}\tsplit=test\tname={scenario.name}\tfile={scenario_path}\t"
        f"seed={seed}\tdemand_scale={demand_scale}\n"
    )
    with log_path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(line)
