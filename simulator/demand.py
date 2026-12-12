"""Seeded Poisson arrival generator and downstream OD sampler."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import numpy as np

from simulator.config import SimConfig
from simulator.models import PassengerArrival, QueueRequest
from simulator.network import TransitNetwork

_IST = timezone(timedelta(hours=5, minutes=30))


@lru_cache(maxsize=16)
def _service_base_dt(service_date: str) -> datetime:
    return datetime.strptime(service_date, "%Y-%m-%d").replace(tzinfo=_IST)


def format_sim_ts(service_date: str, sec_from_midnight: float) -> str:
    """Convert service_date (YYYY-MM-DD) + seconds since midnight (IST +05:30 -> UTC) to ISO-8601 UTC."""
    dt = (_service_base_dt(service_date) + timedelta(seconds=float(sec_from_midnight))).astimezone(timezone.utc)
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


class DemandGenerator:
    """Generates seeded Poisson passenger arrivals and downstream OD destinations."""

    def __init__(
        self,
        network: TransitNetwork,
        config: SimConfig,
        rng: np.random.Generator,
        service_date: str = "2026-12-12",
    ) -> None:
        self.network = network
        self.config = config
        self.rng = rng
        self.service_date = service_date

        # Origin-eligible stops: stops that have >= 1 downstream stop on at least one kept pattern
        self.origin_stop_ids = sorted(network.od_choices.keys())
        raw_w = np.array(
            [max(network.stops[sid].w_ward_routes, 0.0) for sid in self.origin_stop_ids],
            dtype=np.float64,
        )
        total_w = float(raw_w.sum())
        if total_w <= 0.0:
            raise ValueError("Total origin stop weight must be positive.")
        # Normalize across origin-eligible stops so base_rate maps cleanly across active stops
        self.origin_weights = raw_w / total_w

        # Optional per-stop interchange multiplier (default 1.0)
        self.interchange_mults = np.array(
            [config.interchange_multiplier_for(network.stops[sid].stop_name) for sid in self.origin_stop_ids],
            dtype=np.float64,
        )

        # Priority class CDF
        self.priority_classes = list(config.priority_shares.keys())
        p_probs = np.array([config.priority_shares[k] for k in self.priority_classes], dtype=np.float64)
        self.priority_cdf = np.cumsum(p_probs)
        self.priority_cdf[-1] = 1.0

        self._seq_counter = 0

    def _next_uuid(self) -> str:
        raw = self.rng.bytes(16)
        return str(uuid.UUID(bytes=raw, version=4))

    def _sample_priority(self) -> str:
        u = float(self.rng.random())
        idx = int(np.searchsorted(self.priority_cdf, u, side="right"))
        idx = min(idx, len(self.priority_classes) - 1)
        return self.priority_classes[idx]

    def _sample_destination(self, origin_stop_id: str) -> tuple[str, str]:
        cdf = self.network.od_cdfs[origin_stop_id]
        choices = self.network.od_choices[origin_stop_id]
        u = float(self.rng.random())
        idx = int(np.searchsorted(cdf, u, side="right"))
        idx = min(idx, len(choices) - 1)
        route_id, _pattern_id, dest_stop_id = choices[idx]
        return route_id, dest_stop_id

    def expected_stop_rate_per_hour(self, stop_id: str, hour: int, event_multiplier: float | None = None) -> float:
        """Expected Poisson rate (passengers/hour) for a given origin stop and hour."""
        try:
            idx = self.origin_stop_ids.index(stop_id)
        except ValueError:
            return 0.0
        ev = self.config.event_multiplier if event_multiplier is None else event_multiplier
        return float(
            self.config.base_rate
            * self.origin_weights[idx]
            * self.interchange_mults[idx]
            * self.config.hourly_multiplier(hour)
            * ev
        )

    def sample_tick(
        self,
        t_sec: int,
        dt_sec: int,
        event_multiplier_by_stop: dict[str, float] | None = None,
    ) -> list[tuple[PassengerArrival, QueueRequest]]:
        """Sample Poisson arrivals during [t_sec, t_sec + dt_sec) sorted chronologically."""
        hour = (t_sec // 3600) % 24
        h_mult = self.config.hourly_multiplier(hour)
        default_ev = self.config.event_multiplier

        if event_multiplier_by_stop:
            ev_vec = np.array(
                [event_multiplier_by_stop.get(sid, default_ev) for sid in self.origin_stop_ids],
                dtype=np.float64,
            )
        else:
            ev_vec = default_ev

        lam = (
            self.config.base_rate
            * self.origin_weights
            * self.interchange_mults
            * h_mult
            * ev_vec
            * (dt_sec / 3600.0)
        )
        counts = self.rng.poisson(lam)

        out: list[tuple[PassengerArrival, QueueRequest]] = []
        nonzero_indices = np.flatnonzero(counts)
        for idx in nonzero_indices:
            sid = self.origin_stop_ids[int(idx)]
            n = int(counts[int(idx)])
            for _ in range(n):
                t_arr = t_sec + float(self.rng.uniform(0.0, dt_sec))
                ts_iso = format_sim_ts(self.service_date, t_arr)
                pid = self._next_uuid()
                rid = self._next_uuid()
                pclass = self._sample_priority()
                _route_id, dest_id = self._sample_destination(sid)
                self._seq_counter += 1

                jitter = self.config.patience_jitter_sec
                patience_sec = max(
                    self.config.patience_min_sec,
                    self.config.patience_mean_sec + (float(self.rng.uniform(-jitter, jitter)) if jitter > 0 else 0.0),
                )

                pax = PassengerArrival(
                    passenger_id=pid,
                    priority_class=pclass,
                    created_at_sec=t_arr,
                    created_at_iso=ts_iso,
                )
                req = QueueRequest(
                    request_id=rid,
                    passenger_id=pid,
                    stop_id=sid,
                    route_id=None,  # Passenger boards the first bus serving their destination on any route
                    destination_stop_id=dest_id,
                    priority_class=pclass,
                    status="waiting",
                    bypass_count=0,
                    created_at_sec=t_arr,
                    created_at_iso=ts_iso,
                    seq_order=self._seq_counter,
                    abandon_at_sec=t_arr + patience_sec,
                )
                out.append((pax, req))

        out.sort(key=lambda pair: (pair[0].created_at_sec, pair[1].seq_order))
        return out
