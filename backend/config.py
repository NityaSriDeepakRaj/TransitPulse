"""Backend configuration loaded from .env and contracts/constants.yaml."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent
ROOT_DIR = BACKEND_DIR.parent
CONSTANTS_PATH = ROOT_DIR / "contracts" / "constants.yaml"
ENV_PATH = ROOT_DIR / ".env"


@dataclass(frozen=True)
class Constants:
    default_bus_capacity: int
    min_buses_per_route: int
    max_headway_sec: int
    decision_interval_sec: int
    bus_cooldown_sec: int
    max_moves_per_interval: int
    deadhead_speed_kmh: float
    min_deadhead_sec: int
    horizon_sec: int
    min_available_seats_floor: int
    density_ref_count: int
    growth_window_sec: int
    growth_ref_rate_per_min: float
    unserved_ref_count: int
    cpi_weights: dict[str, float]
    wait_saturation_multiplier: float
    severity_bands: dict[str, float]
    priority_base_weights: dict[str, float]
    aging_step_sec: float
    dispatch_score_weights: dict[str, float]
    recommendation_ttl_sec: int
    snapshot_interval_sec: int


@dataclass(frozen=True)
class Settings:
    database_url: str
    jwt_secret: str
    jwt_exp_minutes: int
    cors_origins: list[str]
    simulator_url: str
    cpi_interval_sec: int
    db_snapshot_interval_sec: int
    db_snapshot_cpi_threshold: float
    db_position_sample_interval_sec: int
    demo_admin_password: str
    demo_driver_password: str
    demo_simulator_password: str
    constants: Constants


def load_constants(path: Path = CONSTANTS_PATH) -> Constants:
    raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    fleet = raw["fleet"]
    reass = raw["reassignment"]
    sla = raw["sla"]
    cpi = raw["cpi"]
    prio = raw["priority"]
    disp = raw["dispatch"]
    snaps = raw["snapshots"]

    return Constants(
        default_bus_capacity=int(fleet["default_bus_capacity"]),
        min_buses_per_route=int(fleet["min_buses_per_route"]),
        max_headway_sec=int(fleet["max_headway_sec"]),
        decision_interval_sec=int(reass["decision_interval_sec"]),
        bus_cooldown_sec=int(reass["bus_cooldown_sec"]),
        max_moves_per_interval=int(reass["max_moves_per_interval"]),
        deadhead_speed_kmh=float(reass["deadhead_speed_kmh"]),
        min_deadhead_sec=int(reass["min_deadhead_sec"]),
        horizon_sec=int(sla["horizon_sec"]),
        min_available_seats_floor=int(sla["min_available_seats_floor"]),
        density_ref_count=int(sla.get("density_ref_count", 250)),
        growth_window_sec=int(sla["growth_window_sec"]),
        growth_ref_rate_per_min=float(sla["growth_ref_rate_per_min"]),
        unserved_ref_count=int(sla["unserved_ref_count"]),
        cpi_weights={str(k): float(v) for k, v in cpi["weights"].items()},
        wait_saturation_multiplier=float(cpi["wait_saturation_multiplier"]),
        severity_bands={str(k): float(v) for k, v in cpi["severity_bands"].items()},
        priority_base_weights={str(k): float(v) for k, v in prio["base_weights"].items()},
        aging_step_sec=float(prio["aging_step_sec"]),
        dispatch_score_weights={str(k): float(v) for k, v in disp["score_weights"].items()},
        recommendation_ttl_sec=int(disp["recommendation_ttl_sec"]),
        snapshot_interval_sec=int(snaps["interval_sec"]),
    )


def load_settings() -> Settings:
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=False)

    cors_raw = os.environ.get("CORS_ORIGINS", "*").strip()
    cors_origins = ["*"] if cors_raw == "*" else [o.strip() for o in cors_raw.split(",") if o.strip()]

    constants = load_constants()
    jwt_secret = os.environ.get("JWT_SECRET", "").strip() or secrets.token_hex(32)
    return Settings(
        database_url=os.environ.get("DATABASE_URL", "").strip(),
        jwt_secret=jwt_secret,
        jwt_exp_minutes=int(os.environ.get("JWT_EXP_MINUTES", "720")),
        cors_origins=cors_origins,
        simulator_url=os.environ.get("SIMULATOR_URL", "http://127.0.0.1:8100").strip().rstrip("/"),
        cpi_interval_sec=int(os.environ.get("CPI_INTERVAL_SEC", str(constants.snapshot_interval_sec))),
        db_snapshot_interval_sec=int(os.environ.get("DB_SNAPSHOT_INTERVAL_SEC", "30")),
        db_snapshot_cpi_threshold=float(os.environ.get("DB_SNAPSHOT_CPI_THRESHOLD", "15.0")),
        db_position_sample_interval_sec=int(os.environ.get("DB_POSITION_SAMPLE_INTERVAL_SEC", "30")),
        demo_admin_password=os.environ.get("DEMO_ADMIN_PASSWORD", "").strip(),
        demo_driver_password=os.environ.get("DEMO_DRIVER_PASSWORD", "").strip(),
        demo_simulator_password=os.environ.get("DEMO_SIMULATOR_PASSWORD", "").strip(),
        constants=constants,
    )
