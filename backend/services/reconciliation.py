"""Ticket vs door-sensor reconciliation & anomaly detection (never reads anomaly_ground_truth)."""

from __future__ import annotations

import asyncio
import uuid
from collections import defaultdict
from datetime import datetime
from typing import Any

from backend.db import Database
from backend.state import AnomalyRecord, RuntimeState, SensorCountRecord, TicketRecord, format_iso_dt
from backend.ws import WebSocketManager


def reconcile_tickets_and_sensors(
    state: RuntimeState,
    now_dt: datetime | None = None,
) -> list[AnomalyRecord]:
    """Compare tickets vs door-sensor counts per (bus_id, trip_id, stop_id) and emit flagged anomalies."""
    ts = now_dt or state.now()

    with state.lock:
        tickets = list(state.tickets)
        sensors = list(state.sensor_counts)
        reconciled = state.reconciled_keys

    if not sensors and not tickets:
        return []

    # Group sensors and tickets by (bus_id, trip_id)
    sensors_by_trip: dict[tuple[str, str], list[SensorCountRecord]] = defaultdict(list)
    for sc in sensors:
        trip_key = sc.trip_id or "_unassigned_"
        sensors_by_trip[(sc.bus_id, trip_key)].append(sc)

    tickets_by_trip_origin: dict[tuple[str, str, str], list[TicketRecord]] = defaultdict(list)
    tickets_by_trip: dict[tuple[str, str], list[TicketRecord]] = defaultdict(list)
    for tk in tickets:
        trip_key = tk.trip_id or "_unassigned_"
        tickets_by_trip[(tk.bus_id, trip_key)].append(tk)
        tickets_by_trip_origin[(tk.bus_id, trip_key, tk.origin_stop)].append(tk)

    new_anomalies: list[AnomalyRecord] = []

    def add_flag(
        anom_type: str,
        bus_id: str,
        route_id: str | None,
        stop_id: str | None,
        trip_key: str,
        severity: str,
        confidence: float,
        details: dict[str, Any],
    ) -> None:
        key = (anom_type, bus_id, trip_key, stop_id or "")
        if key in reconciled:
            return
        reconciled.add(key)
        conf = round(min(0.99, max(0.1, confidence)), 3)
        rec = AnomalyRecord(
            anomaly_id=str(uuid.uuid4()),
            type=anom_type,
            bus_id=bus_id,
            route_id=route_id,
            stop_id=stop_id,
            severity=severity,
            confidence=conf,
            detected_at=ts,
            resolved_at=None,
            details={**details, "confidence": conf, "trip_id": None if trip_key == "_unassigned_" else trip_key},
        )
        new_anomalies.append(rec)

    all_trips = set(sensors_by_trip.keys()) | set(tickets_by_trip.keys())
    for bus_id, trip_key in sorted(all_trips):
        s_list = sorted(sensors_by_trip.get((bus_id, trip_key), []), key=lambda x: x.ts)
        t_list = sorted(tickets_by_trip.get((bus_id, trip_key), []), key=lambda x: x.issued_at)
        route_id = (
            (s_list[0].route_id if s_list else None)
            or (t_list[0].route_id if t_list else None)
        )

        # 1. Sensor fault detection:
        #    (a) Zero-read fault: >= 2 stops with (0, 0) sensor read while tickets WERE issued at those stops
        #    (b) Stuck-read fault: >= 3 consecutive identical non-zero (boarded, alighted) pairs
        if s_list:
            zero_with_tickets = 0
            for sc in s_list:
                t_at_stop = len(tickets_by_trip_origin.get((bus_id, trip_key, sc.stop_id), []))
                if sc.boarded == 0 and sc.alighted == 0 and t_at_stop >= 2:
                    zero_with_tickets += 1

            stuck_run = 1
            max_stuck_run = 1
            for i in range(1, len(s_list)):
                prev, cur = s_list[i - 1], s_list[i]
                if (
                    cur.boarded == prev.boarded
                    and cur.alighted == prev.alighted
                    and (cur.boarded > 0 or cur.alighted > 0)
                ):
                    stuck_run += 1
                    max_stuck_run = max(max_stuck_run, stuck_run)
                else:
                    stuck_run = 1

            if zero_with_tickets >= 2:
                conf = min(0.98, 0.65 + 0.10 * zero_with_tickets)
                add_flag(
                    "sensor_fault",
                    bus_id,
                    route_id,
                    s_list[0].stop_id,
                    trip_key,
                    "high" if zero_with_tickets >= 3 else "medium",
                    conf,
                    {
                        "fault_mode": "zero_read",
                        "zero_stops_with_tickets": zero_with_tickets,
                        "sensor_events": len(s_list),
                    },
                )
            elif max_stuck_run >= 3:
                conf = min(0.95, 0.60 + 0.08 * max_stuck_run)
                add_flag(
                    "sensor_fault",
                    bus_id,
                    route_id,
                    s_list[0].stop_id,
                    trip_key,
                    "medium",
                    conf,
                    {
                        "fault_mode": "stuck_read",
                        "consecutive_identical_stops": max_stuck_run,
                        "reading": [s_list[-1].boarded, s_list[-1].alighted],
                    },
                )

        # 2. Missing tickets vs Slow ticketing per stop & trip
        if s_list:
            total_sensor_boarded = sum(sc.boarded for sc in s_list)
            total_tickets = len(t_list)
            deficits: list[tuple[int, SensorCountRecord, int, int]] = []
            surpluses: list[tuple[int, SensorCountRecord, int, int]] = []

            for idx, sc in enumerate(s_list):
                t_stop = len(tickets_by_trip_origin.get((bus_id, trip_key, sc.stop_id), []))
                diff = sc.boarded - t_stop
                # Ignore +-1 sensor noise unless persistent
                if diff >= 2:
                    deficits.append((idx, sc, sc.boarded, t_stop))
                elif t_stop - sc.boarded >= 2:
                    surpluses.append((idx, sc, sc.boarded, t_stop))

            # Slow ticketing: ticket timestamps shifted downstream so origin_stop tickets match later timestamps,
            # OR tickets issued later than sensor timestamp at the same origin_stop
            delayed_tickets = 0
            sensor_ts_by_stop = {sc.stop_id: sc.ts for sc in s_list}
            for tk in t_list:
                s_ts = sensor_ts_by_stop.get(tk.origin_stop)
                if s_ts is not None and (tk.issued_at - s_ts).total_seconds() >= 60.0:
                    delayed_tickets += 1

            if delayed_tickets >= 2 or (deficits and surpluses and abs(total_sensor_boarded - total_tickets) <= max(2, int(0.15 * max(1, total_sensor_boarded)))):
                lag_count = max(delayed_tickets, len(deficits))
                conf = min(0.95, 0.55 + 0.08 * lag_count)
                add_flag(
                    "slow_ticketing",
                    bus_id,
                    route_id,
                    deficits[0][1].stop_id if deficits else s_list[0].stop_id,
                    trip_key,
                    "low" if lag_count < 4 else "medium",
                    conf,
                    {
                        "delayed_tickets": delayed_tickets,
                        "sensor_boarded_total": total_sensor_boarded,
                        "tickets_issued_total": total_tickets,
                    },
                )
            elif total_sensor_boarded >= 4 and (total_sensor_boarded - total_tickets) >= 3:
                gap = total_sensor_boarded - total_tickets
                gap_ratio = gap / float(total_sensor_boarded)
                if gap_ratio >= 0.25:
                    conf = min(0.97, 0.50 + 0.45 * min(1.0, gap_ratio))
                    top_def = max(deficits, key=lambda x: x[2] - x[3])[1].stop_id if deficits else s_list[0].stop_id
                    add_flag(
                        "missing_tickets",
                        bus_id,
                        route_id,
                        top_def,
                        trip_key,
                        "high" if gap_ratio >= 0.50 else "medium",
                        conf,
                        {
                            "sensor_boarded": total_sensor_boarded,
                            "ticketed_boarded": total_tickets,
                            "missing_estimated": gap,
                            "gap_ratio": round(gap_ratio, 3),
                        },
                    )

            # 3. Over-travel detection: compare point-to-point ticket destinations vs sensor alighted stops
            p2p_tickets = [tk for tk in t_list if tk.source == "ticket" and tk.destination_stop is not None]
            if len(p2p_tickets) >= 2 and len(s_list) >= 3:
                stop_order = {sc.stop_id: i for i, sc in enumerate(s_list)}
                expected_p2p_alights: dict[str, int] = defaultdict(int)
                for tk in p2p_tickets:
                    expected_p2p_alights[tk.destination_stop] += 1

                p2p_share = len(p2p_tickets) / float(max(1, len(t_list)))
                # Look for an earlier stop where fewer people alighted than point-to-point tickets expected,
                # paired with a later stop where more people alighted than expected.
                short_stops: list[tuple[int, str, int, int]] = []
                excess_later: list[tuple[int, str, int, int]] = []
                for idx, sc in enumerate(s_list):
                    exp_here = expected_p2p_alights.get(sc.stop_id, 0)
                    est_p2p_alighted = sc.alighted * p2p_share
                    if exp_here >= 2 and est_p2p_alighted + 1.5 <= exp_here:
                        short_stops.append((idx, sc.stop_id, exp_here, sc.alighted))
                    elif sc.alighted >= 3 and est_p2p_alighted >= exp_here + 2.0:
                        excess_later.append((idx, sc.stop_id, exp_here, sc.alighted))

                if short_stops and any(later_idx > short_idx for short_idx, *_ in short_stops for later_idx, *_ in excess_later):
                    first_short = short_stops[0]
                    later_match = next(x for x in excess_later if x[0] > first_short[0])
                    discrepancy = first_short[2] - first_short[3]
                    conf = min(0.92, 0.55 + 0.08 * max(1, discrepancy))
                    add_flag(
                        "over_travel",
                        bus_id,
                        route_id,
                        later_match[1],
                        trip_key,
                        "low",
                        conf,
                        {
                            "ticketed_destination_stop": first_short[1],
                            "expected_p2p_alighted": first_short[2],
                            "observed_alighted_at_dest": first_short[3],
                            "excess_alighted_stop": later_match[1],
                            "excess_observed_alighted": later_match[3],
                        },
                    )

    if new_anomalies:
        with state.lock:
            for a in new_anomalies:
                state.anomalies[a.anomaly_id] = a

    return new_anomalies


async def run_reconciliation_cycle(
    state: RuntimeState,
    db: Database,
    ws: WebSocketManager,
    now_dt: datetime | None = None,
) -> list[AnomalyRecord]:
    flags = reconcile_tickets_and_sensors(state, now_dt=now_dt)
    if flags:
        await asyncio.to_thread(db.insert_anomalies, flags)
        for a in flags:
            ts_iso = format_iso_dt(a.detected_at)
            channels = {"network:all"}
            if a.bus_id:
                channels.add(f"bus:{a.bus_id}")
            if a.route_id:
                channels.add(f"route:{a.route_id}")
            await ws.broadcast(
                "anomaly.detected",
                {
                    "anomaly_id": a.anomaly_id,
                    "type": a.type,
                    "bus_id": a.bus_id,
                    "route_id": a.route_id,
                    "stop_id": a.stop_id,
                    "severity": a.severity,
                    "confidence": a.confidence,
                    "detected_at": ts_iso,
                    "resolved_at": None,
                    "details": a.details,
                },
                channels=channels,
                ts=ts_iso,
            )
    return flags
