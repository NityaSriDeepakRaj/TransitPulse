"""Offline simulator data collector for Phase 4 1-minute per-stop queue pressure forecasting.

Collects ONLY observable operational telemetry (no event flags, no scenario names in features,
never reads anomaly_ground_truth). Refuses split='test' unless --evaluation is specified and
logs held-out evaluation access via simulator.scenarios.log_test_access.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import math
from pathlib import Path
import time
from typing import Any

import numpy as np

from backend.config import Constants, ROOT_DIR, load_constants
from backend.ml.features import FEATURE_NAMES, HORIZONS_MIN, compute_five_term_cpi
from simulator.config import load_config
from simulator.engine import SimulationEngine
from simulator.models import (
    AnomalyEvent,
    BusPositionEvent,
    BusState,
    PassengerArrival,
    QueueRequest,
    SensorCountEvent,
    TicketEvent,
)
from simulator.network import TransitNetwork
from simulator.scenarios import load_scenario, log_test_access
from simulator.sinks import EventSink

_IST = timezone(timedelta(hours=5, minutes=30))
SCENARIOS_DIR = ROOT_DIR / "simulator" / "scenarios"
DEFAULT_OUT_DIR = ROOT_DIR / "simulator" / "out" / "ml_data"
# 05:00 to 24:00 covers all morning/day/evening peaks and scenario events cleanly
DEFAULT_START_SEC = 5 * 3600
DEFAULT_END_SEC = 24 * 3600


def _iso_to_service_sec(ts_iso: str, service_midnight_utc: datetime) -> float:
    dt = datetime.fromisoformat(ts_iso.replace("Z", "+00:00"))
    return (dt - service_midnight_utc).total_seconds()


class FeatureCollectorSink(EventSink):
    """In-memory EventSink recording exact 1-minute per-stop features without anomaly_ground_truth."""

    def __init__(
        self,
        network: TransitNetwork,
        constants: Constants,
        service_date: str = "2026-12-12",
        start_sec: int = DEFAULT_START_SEC,
        end_sec: int = DEFAULT_END_SEC,
    ) -> None:
        self.network = network
        self.constants = constants
        self.start_sec = int(start_sec)
        self.end_sec = int(end_sec)
        self.n_minutes = max(1, (self.end_sec - self.start_sec) // 60)

        y, m, d = (int(p) for p in service_date.split("-"))
        self._service_midnight_utc = datetime(y, m, d, 0, 0, 0, tzinfo=_IST).astimezone(timezone.utc)

        self.stop_ids = sorted(network.stops.keys())
        self.stop_to_idx = {sid: idx for idx, sid in enumerate(self.stop_ids)}
        self.n_stops = len(self.stop_ids)

        # Static stop attributes + stop -> serving route_ids mapping derived from kept patterns
        stop_routes_map: dict[str, set[str]] = {sid: set() for sid in self.stop_ids}
        for pat in network.patterns.values():
            for sid in pat.stop_ids:
                if sid in stop_routes_map:
                    stop_routes_map[sid].add(pat.route_id)

        self.stop_lats = np.array([network.stops[sid].lat for sid in self.stop_ids], dtype=np.float64)
        self.stop_lons = np.array([network.stops[sid].lon for sid in self.stop_ids], dtype=np.float64)
        self.stop_n_routes = np.array(
            [float(len(stop_routes_map[sid]) or 1.0) for sid in self.stop_ids],
            dtype=np.float32,
        )
        self.stop_w_ward_routes = np.array(
            [float(network.stops[sid].w_ward_routes or 0.0) for sid in self.stop_ids],
            dtype=np.float32,
        )
        self.stop_routes_list: list[set[str]] = [stop_routes_map[sid] for sid in self.stop_ids]
        # Reverse index: route_id -> list of stop indices
        self.route_to_stop_indices: dict[str, list[int]] = {}
        for idx, rset in enumerate(self.stop_routes_list):
            for rid in rset:
                self.route_to_stop_indices.setdefault(rid, []).append(idx)

        # Live tracked queue state per stop_idx: {request_id: (created_at_sec, bypass_count)}
        self._active_queues: list[dict[str, tuple[float, int]]] = [{} for _ in range(self.n_stops)]
        self._bus_state: dict[str, tuple[str, int, int, float, float, str]] = {}
        # (route_id, onboard, capacity, lat, lon, next_stop_id)

        self._minute_arrivals = np.zeros((self.n_minutes, self.n_stops), dtype=np.float32)
        self._minute_cpi = np.zeros((self.n_minutes, self.n_stops), dtype=np.float32)
        self._minute_waiting = np.zeros((self.n_minutes, self.n_stops), dtype=np.float32)
        self._minute_unserved = np.zeros((self.n_minutes, self.n_stops), dtype=np.float32)
        self._minute_wait_p95 = np.zeros((self.n_minutes, self.n_stops), dtype=np.float32)
        self._minute_avg_wait = np.zeros((self.n_minutes, self.n_stops), dtype=np.float32)
        self._minute_max_wait = np.zeros((self.n_minutes, self.n_stops), dtype=np.float32)
        self._minute_growth = np.zeros((self.n_minutes, self.n_stops), dtype=np.float32)
        self._minute_bus_load = np.zeros((self.n_minutes, self.n_stops), dtype=np.float32)
        self._minute_avail_seats = np.zeros((self.n_minutes, self.n_stops), dtype=np.float32)

        self._next_snapshot_min = 0

    def _snapshot_through(self, up_to_min: int) -> None:
        limit = min(up_to_min, self.n_minutes - 1)
        while self._next_snapshot_min <= limit:
            self._capture_minute(self._next_snapshot_min)
            self._next_snapshot_min += 1

    def _capture_minute(self, m_idx: int) -> None:
        t_sec = float(self.start_sec + m_idx * 60)

        # Aggregate active bus load & approaching seat availability once per minute
        route_loads: dict[str, list[float]] = {}
        route_buses: dict[str, list[tuple[int, float, float]]] = {}
        for _bid, (rid, onboard, cap, lat, lon, _next_sid) in self._bus_state.items():
            cap_safe = max(1, cap)
            route_loads.setdefault(rid, []).append((onboard / cap_safe) * 100.0)
            route_buses.setdefault(rid, []).append((max(0, cap_safe - onboard), lat, lon))

        route_mean_load = {rid: sum(v) / len(v) for rid, v in route_loads.items() if v}

        # Approximate 5000 m radius (~900 s @ 20 km/h) vectorized per route
        avail_arr = np.zeros(self.n_stops, dtype=np.float32)
        load_sum = np.zeros(self.n_stops, dtype=np.float32)
        load_cnt = np.zeros(self.n_stops, dtype=np.float32)

        for rid, b_list in route_buses.items():
            s_indices = self.route_to_stop_indices.get(rid)
            if not s_indices:
                continue
            mean_ld = float(route_mean_load.get(rid, 0.0))
            s_arr = np.asarray(s_indices, dtype=np.int32)
            load_sum[s_arr] += mean_ld
            load_cnt[s_arr] += 1.0

            slat = np.radians(self.stop_lats[s_arr])[:, None]
            slon = np.radians(self.stop_lons[s_arr])[:, None]
            blat = np.radians(np.array([b[1] for b in b_list], dtype=np.float64))[None, :]
            blon = np.radians(np.array([b[2] for b in b_list], dtype=np.float64))[None, :]
            bseats = np.array([b[0] for b in b_list], dtype=np.float32)[None, :]

            dlat = blat - slat
            dlon = blon - slon
            a = np.sin(dlat * 0.5) ** 2 + np.cos(slat) * np.cos(blat) * (np.sin(dlon * 0.5) ** 2)
            dist_m = 2.0 * 6371000.0 * np.arcsin(np.minimum(1.0, np.sqrt(a)))
            within = (dist_m <= 5000.0).astype(np.float32)
            avail_arr[s_arr] += (within * bseats).sum(axis=1)

        with np.errstate(divide="ignore", invalid="ignore"):
            mean_load_arr = np.where(load_cnt > 0.0, load_sum / load_cnt, 0.0).astype(np.float32)

        self._minute_bus_load[m_idx, :] = mean_load_arr
        self._minute_avail_seats[m_idx, :] = avail_arr

        prev_m = max(0, m_idx - 5)
        dt_min = max(1.0, float(m_idx - prev_m)) if m_idx > 0 else 5.0

        for s_idx in range(self.n_stops):
            qmap = self._active_queues[s_idx]
            waiting = len(qmap)
            if waiting == 0:
                continue
            unserved = sum(1 for _c, byp in qmap.values() if byp > 0)
            waits = sorted(max(0.0, t_sec - created_sec) for created_sec, _byp in qmap.values())
            w_p95 = float(np.percentile(waits, 95))
            w_avg = float(sum(waits) / waiting)
            w_max = float(waits[-1])

            prev_wait = float(self._minute_waiting[prev_m, s_idx]) if m_idx > 0 else 0.0
            growth = max(0.0, (waiting - prev_wait) / dt_min) if m_idx > 0 else 0.0

            cpi = compute_five_term_cpi(
                waiting=waiting,
                unserved=unserved,
                wait_p95=w_p95,
                growth_rate=growth,
                avail_seats_sum=int(avail_arr[s_idx]),
                constants=self.constants,
            )
            self._minute_waiting[m_idx, s_idx] = float(waiting)
            self._minute_unserved[m_idx, s_idx] = float(unserved)
            self._minute_wait_p95[m_idx, s_idx] = w_p95
            self._minute_avg_wait[m_idx, s_idx] = w_avg
            self._minute_max_wait[m_idx, s_idx] = w_max
            self._minute_growth[m_idx, s_idx] = growth
            self._minute_cpi[m_idx, s_idx] = cpi

    def register_buses(self, buses: list[BusState]) -> None:
        return None

    def emit_passenger(self, passenger: PassengerArrival) -> None:
        return None

    def emit_queue_request(self, req: QueueRequest) -> None:
        s_idx = self.stop_to_idx.get(req.stop_id)
        if s_idx is None:
            return
        m_now = int((req.created_at_sec - self.start_sec) // 60)
        if m_now > self._next_snapshot_min and self._next_snapshot_min < self.n_minutes:
            self._snapshot_through(m_now - 1)
        if 0 <= m_now < self.n_minutes:
            self._minute_arrivals[m_now, s_idx] += 1.0
        self._active_queues[s_idx][req.request_id] = (req.created_at_sec, req.bypass_count)

    def update_queue_request(self, req: QueueRequest) -> None:
        s_idx = self.stop_to_idx.get(req.stop_id)
        if s_idx is None:
            return
        if req.status in {"served", "abandoned", "cancelled"}:
            self._active_queues[s_idx].pop(req.request_id, None)
        else:
            self._active_queues[s_idx][req.request_id] = (req.created_at_sec, req.bypass_count)

    def emit_bus_position(self, pos: BusPositionEvent) -> None:
        t_sec = _iso_to_service_sec(pos.ts_iso, self._service_midnight_utc)
        m_now = int((t_sec - self.start_sec) // 60)
        if m_now > self._next_snapshot_min and self._next_snapshot_min < self.n_minutes:
            self._snapshot_through(m_now - 1)
        self._bus_state[pos.bus_id] = (
            pos.route_id,
            pos.onboard_count,
            pos.capacity,
            pos.lat,
            pos.lon,
            pos.next_stop_id or "",
        )

    def emit_ticket(self, ticket: TicketEvent) -> None:
        return None

    def emit_sensor_count(self, sensor: SensorCountEvent) -> None:
        return None

    def emit_ground_truth_anomaly(self, anomaly: AnomalyEvent) -> None:
        # Strictly ignored: ground-truth labels are never exposed to ML training or inference
        return None

    def close(self) -> None:
        self._snapshot_through(self.n_minutes - 1)

    def build_dataset(self) -> dict[str, np.ndarray]:
        """Convert 1-minute stop matrices into supervised samples X, y (+ baseline arrays)."""
        self.close()
        max_h = max(HORIZONS_MIN)
        t_start = 15  # need 15-min lookback for trailing arrivals and MA15 baseline
        t_end = self.n_minutes - max_h
        if t_end <= t_start:
            raise RuntimeError("Simulation window too short for lookback=15 and max horizon=30")

        # Trailing cumulative sums for 5m, 10m, 15m arrivals (including current minute t)
        cs_arr = np.vstack([np.zeros((1, self.n_stops), dtype=np.float32), np.cumsum(self._minute_arrivals, axis=0)])
        arr_5m = cs_arr[t_start + 1 : t_end + 1] - cs_arr[t_start - 4 : t_end - 4]
        arr_10m = cs_arr[t_start + 1 : t_end + 1] - cs_arr[t_start - 9 : t_end - 9]
        arr_15m = cs_arr[t_start + 1 : t_end + 1] - cs_arr[t_start - 14 : t_end - 14]
        arr_ratio = (arr_5m / 5.0) / np.maximum(0.05, arr_15m / 15.0)

        # 15-minute trailing moving average of CPI (for moving-average baseline evaluation)
        cs_cpi = np.vstack([np.zeros((1, self.n_stops), dtype=np.float32), np.cumsum(self._minute_cpi, axis=0)])
        ma_15m = (cs_cpi[t_start + 1 : t_end + 1] - cs_cpi[t_start - 14 : t_end - 14]) / 15.0

        sl = slice(t_start, t_end)
        cpi_now = self._minute_cpi[sl]
        cpi_delta_5m = cpi_now - self._minute_cpi[t_start - 5 : t_end - 5]

        hours = ((self.start_sec + np.arange(t_start, t_end, dtype=np.float32) * 60.0) / 3600.0)[:, None]
        hour_mat = np.broadcast_to(hours, cpi_now.shape).astype(np.float32)
        n_routes_mat = np.broadcast_to(self.stop_n_routes[None, :], cpi_now.shape).astype(np.float32)
        w_ward_mat = np.broadcast_to(self.stop_w_ward_routes[None, :], cpi_now.shape).astype(np.float32)

        # Match exact FEATURE_NAMES order
        feat_stack = np.stack(
            [
                self._minute_waiting[sl],
                self._minute_unserved[sl],
                self._minute_wait_p95[sl],
                self._minute_avg_wait[sl],
                self._minute_max_wait[sl],
                arr_5m,
                arr_10m,
                arr_15m,
                arr_ratio.astype(np.float32),
                self._minute_growth[sl],
                self._minute_bus_load[sl],
                self._minute_avail_seats[sl],
                cpi_now,
                cpi_delta_5m,
                hour_mat,
                n_routes_mat,
                w_ward_mat,
            ],
            axis=-1,
        ).reshape(-1, len(FEATURE_NAMES)).astype(np.float32)

        y_stack = np.stack(
            [self._minute_cpi[t_start + h : t_end + h] for h in HORIZONS_MIN],
            axis=-1,
        ).reshape(-1, len(HORIZONS_MIN)).astype(np.float32)

        return {
            "X": feat_stack,
            "y": y_stack,
            "current_cpi": cpi_now.reshape(-1).astype(np.float32),
            "ma_15m": ma_15m.reshape(-1).astype(np.float32),
        }


def _run_one_job(job: tuple[str, int, int, int, str]) -> tuple[str, int, str, int]:
    scenario_path_str, seed, start_sec, end_sec, out_path_str = job
    t0 = time.perf_counter()
    cfg = load_config()
    constants = load_constants()
    sc = load_scenario(Path(scenario_path_str))
    run_cfg = replace(cfg, seed=seed, start_sec=start_sec, end_sec=end_sec, simulation_speed=0.0)
    net = TransitNetwork.from_cleaned_csv(run_cfg)
    sink = FeatureCollectorSink(
        network=net,
        constants=constants,
        service_date="2026-12-12",
        start_sec=start_sec,
        end_sec=end_sec,
    )
    engine = SimulationEngine(network=net, config=run_cfg, sink=sink)
    engine.run(scenario=sc)
    ds = sink.build_dataset()
    out_path = Path(out_path_str)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out_path, **ds)
    elapsed = int(round(time.perf_counter() - t0))
    return sc.name, seed, str(out_path), int(ds["X"].shape[0])


def collect_split(
    split: str,
    out_dir: Path = DEFAULT_OUT_DIR,
    workers: int = 6,
    evaluation: bool = False,
    start_sec: int = DEFAULT_START_SEC,
    end_sec: int = DEFAULT_END_SEC,
    extra_seeds: int = 1,
    overwrite: bool = False,
) -> list[Path]:
    if split == "test" and not evaluation:
        raise PermissionError(
            "Refusing split='test' without --evaluation. Pass --evaluation to log held-out test access."
        )

    specs: list[tuple[Path, Any]] = []
    for p in sorted(SCENARIOS_DIR.glob("*.yaml")):
        sc = load_scenario(p)
        if sc.split == split:
            specs.append((p, sc))

    jobs: list[tuple[str, int, int, int, str]] = []
    for p, sc in specs:
        if split == "train":
            n_seeds = 3 if sc.name in {"normal_weekday", "basavanagudi_fair"} else (1 + extra_seeds)
            seeds = [sc.seed + 100 * i for i in range(n_seeds)]
        else:
            seeds = [sc.seed]

        for seed in seeds:
            if split == "test":
                log_test_access(
                    ROOT_DIR / "simulator" / "out" / "test_access.log",
                    scenario=sc,
                    scenario_path=p,
                    seed=seed,
                    demand_scale=1.0,
                )
            out_file = out_dir / split / f"{sc.name}_seed{seed}.npz"
            if out_file.exists() and not overwrite:
                continue
            jobs.append((str(p), seed, start_sec, end_sec, str(out_file)))

    saved: list[Path] = sorted((out_dir / split).glob("*.npz")) if (out_dir / split).exists() else []
    if not jobs:
        print(f"[collect_data] split={split} all {len(saved)} files already exist", flush=True)
        return saved
    print(f"[collect_data] split={split} jobs={len(jobs)} workers={workers}", flush=True)
    with ProcessPoolExecutor(max_workers=max(1, min(workers, len(jobs)))) as pool:
        futs = [pool.submit(_run_one_job, j) for j in jobs]
        for fut in as_completed(futs):
            name, seed, path_str, n_rows = fut.result()
            saved.append(Path(path_str))
            print(f"  saved {name} seed={seed} rows={n_rows} -> {path_str}", flush=True)
    return sorted(saved)


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect 1-minute per-stop feature datasets from simulator.")
    parser.add_argument("--split", choices=["train", "val", "test"], required=True)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--evaluation", action="store_true", help="Required for split='test'.")
    parser.add_argument("--extra-seeds", type=int, default=1, help="Additional seeds per train scenario.")
    parser.add_argument("--start-sec", type=int, default=DEFAULT_START_SEC)
    parser.add_argument("--end-sec", type=int, default=DEFAULT_END_SEC)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    collect_split(
        split=args.split,
        out_dir=args.out_dir,
        workers=args.workers,
        evaluation=args.evaluation,
        start_sec=args.start_sec,
        end_sec=args.end_sec,
        extra_seeds=args.extra_seeds,
        overwrite=args.overwrite,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
