"""Configuration loader for simulator/config.yaml and contracts/constants.yaml."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

SIM_DIR = Path(__file__).resolve().parent
ROOT_DIR = SIM_DIR.parent
DEFAULT_CONFIG_PATH = SIM_DIR / "config.yaml"
DEFAULT_CONSTANTS_PATH = ROOT_DIR / "contracts" / "constants.yaml"


@dataclass(frozen=True)
class SimConfig:
    seed: int
    day_of_week: int
    start_sec: int
    end_sec: int
    tick_sec: int
    bus_position_interval_sec: int
    simulation_speed: float
    boarding_order: str
    exclude_routes: tuple[str, ...]
    base_rate: float
    hourly_multipliers: dict[int, float]
    event_multiplier: float
    interchange_default_multiplier: float
    interchange_per_stop_name: dict[str, float]
    priority_shares: dict[str, float]
    patience_mean_sec: float
    patience_jitter_sec: float
    patience_min_sec: float
    distance_decay_km: float
    min_downstream_hops: int
    dest_weight_floor: float
    bus_capacity: int
    min_buses_per_route: int
    max_headway_sec: int
    decision_interval_sec: int
    bus_cooldown_sec: int
    max_moves_per_interval: int
    deadhead_speed_kmh: float
    min_deadhead_sec: int
    turnaround_buffer_sec: int
    priority_base_weights: dict[str, float]
    aging_step_sec: float
    pass_holder_share: float
    sensor_miscount_prob: float
    sensor_dropout_prob: float
    missing_tickets_trip_share: float
    missing_ticket_boarding_prob: float
    slow_ticketing_trip_share: float
    slow_ticketing_delay_stops_min: int
    slow_ticketing_delay_stops_max: int
    over_travel_passenger_share: float
    sensor_fault_bus_share: float
    raw: dict[str, Any]

    def hourly_multiplier(self, hour: int) -> float:
        return float(self.hourly_multipliers[hour % 24])

    def interchange_multiplier_for(self, stop_name: str) -> float:
        lname = stop_name.lower()
        for key, mult in self.interchange_per_stop_name.items():
            if key.lower() in lname:
                return float(mult)
        return float(self.interchange_default_multiplier)


def load_config(
    config_path: Path = DEFAULT_CONFIG_PATH,
    constants_path: Path = DEFAULT_CONSTANTS_PATH,
) -> SimConfig:
    """Load simulator/config.yaml merged with shared constants from contracts/constants.yaml."""
    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    consts = yaml.safe_load(constants_path.read_text(encoding="utf-8"))

    sim = cfg["simulation"]
    dem = cfg["demand"]
    od = cfg["od_model"]
    fleet = cfg["fleet"]
    ic = dem.get("interchange_multiplier", {})
    pat = dem.get("patience", {})
    tkt = cfg.get("ticketing", {})
    sen = cfg.get("sensors", {})
    anom = cfg.get("anomalies", {})
    reass_const = consts.get("reassignment", {})

    boarding_order = str(sim.get("boarding_order", "fifo")).lower()
    if boarding_order not in {"fifo", "priority"}:
        raise ValueError(f"Unsupported boarding_order: {boarding_order!r}")

    shares = {str(k): float(v) for k, v in dem["priority_shares"].items()}
    if abs(sum(shares.values()) - 1.0) > 1e-6:
        raise ValueError(f"priority_shares must sum to 1.0, got {sum(shares.values())}")

    hourly = {int(k): float(v) for k, v in dem["hourly_multipliers"].items()}
    if set(hourly.keys()) != set(range(24)):
        raise ValueError("hourly_multipliers must define keys 0..23")

    return SimConfig(
        seed=int(sim["seed"]),
        day_of_week=int(sim["day_of_week"]),
        start_sec=int(sim["start_sec"]),
        end_sec=int(sim["end_sec"]),
        tick_sec=int(sim["tick_sec"]),
        bus_position_interval_sec=int(sim["bus_position_interval_sec"]),
        simulation_speed=float(sim["simulation_speed"]),
        boarding_order=boarding_order,
        exclude_routes=tuple(str(r).strip() for r in (sim.get("exclude_routes") or []) if str(r).strip()),
        base_rate=float(dem["base_rate"]),
        hourly_multipliers=hourly,
        event_multiplier=float(dem.get("event_multiplier", 1.0)),
        interchange_default_multiplier=float(ic.get("default", 1.0)),
        interchange_per_stop_name={str(k): float(v) for k, v in (ic.get("per_stop_name") or {}).items()},
        priority_shares=shares,
        patience_mean_sec=float(pat.get("mean_sec", 2700.0)),
        patience_jitter_sec=float(pat.get("jitter_sec", 600.0)),
        patience_min_sec=float(pat.get("min_sec", 300.0)),
        distance_decay_km=float(od["distance_decay_km"]),
        min_downstream_hops=int(od.get("min_downstream_hops", 1)),
        dest_weight_floor=float(od.get("dest_weight_floor", 1e-5)),
        bus_capacity=int(consts["fleet"]["default_bus_capacity"]),
        min_buses_per_route=int(consts["fleet"].get("min_buses_per_route", 1)),
        max_headway_sec=int(consts["fleet"].get("max_headway_sec", 1800)),
        decision_interval_sec=int(reass_const.get("decision_interval_sec", 300)),
        bus_cooldown_sec=int(reass_const.get("bus_cooldown_sec", 1800)),
        max_moves_per_interval=int(reass_const.get("max_moves_per_interval", 3)),
        deadhead_speed_kmh=float(reass_const.get("deadhead_speed_kmh", 20.0)),
        min_deadhead_sec=int(reass_const.get("min_deadhead_sec", 60)),
        turnaround_buffer_sec=int(fleet.get("turnaround_buffer_sec", 120)),
        priority_base_weights={str(k): float(v) for k, v in consts["priority"]["base_weights"].items()},
        aging_step_sec=float(consts["priority"]["aging_step_sec"]),
        pass_holder_share=float(tkt.get("pass_holder_share", 0.35)),
        sensor_miscount_prob=float(sen.get("miscount_prob", 0.04)),
        sensor_dropout_prob=float(sen.get("dropout_prob", 0.01)),
        missing_tickets_trip_share=float(anom.get("missing_tickets_trip_share", 0.05)),
        missing_ticket_boarding_prob=float(anom.get("missing_ticket_boarding_prob", 0.60)),
        slow_ticketing_trip_share=float(anom.get("slow_ticketing_trip_share", 0.03)),
        slow_ticketing_delay_stops_min=int(anom.get("slow_ticketing_delay_stops_min", 2)),
        slow_ticketing_delay_stops_max=int(anom.get("slow_ticketing_delay_stops_max", 4)),
        over_travel_passenger_share=float(anom.get("over_travel_passenger_share", 0.04)),
        sensor_fault_bus_share=float(anom.get("sensor_fault_bus_share", 0.03)),
        raw=cfg,
    )
