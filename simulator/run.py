#!/usr/bin/env python3
"""CLI entrypoint for running the TransitPulse simulator and scenario suite."""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import replace
from pathlib import Path

from dotenv import load_dotenv

from simulator.config import DEFAULT_CONFIG_PATH, ROOT_DIR, load_config
from simulator.engine import SimulationEngine
from simulator.network import TransitNetwork
from simulator.policies import FixedSchedulePolicy, GreedyPolicy, Policy, TransitPulsePolicy
from simulator.scenarios import ScenarioSpec, load_scenario, log_test_access
from simulator.sinks import ApiSink, DbSink, EventSink, JsonlSink, NullSink


def build_sink(sink_type: str, out_path: Path, api_url: str = "http://127.0.0.1:8000/api/v1") -> EventSink:
    if sink_type == "jsonl":
        return JsonlSink(out_path)
    if sink_type == "null":
        return NullSink()
    if sink_type == "api":
        return ApiSink(api_base_url=api_url)
    if sink_type == "db":
        env_file = ROOT_DIR / ".env"
        if env_file.exists():
            load_dotenv(env_file, override=False)
        db_url = os.environ.get("DATABASE_URL", "").strip()
        if not db_url:
            raise RuntimeError("DATABASE_URL is required for --sink db")
        return DbSink(db_url)
    raise ValueError(f"Unsupported sink {sink_type!r}. Supported: jsonl, db, null, api.")


def print_report(summary, report_path: Path | None) -> None:
    rep = summary.report
    tot = rep["totals"]
    wt = rep["wait_time_overall_sec"]
    ewt = rep["effective_wait_overall_sec"]
    sw = rep["still_waiting_end_breakdown"]
    ts = rep["ticketing_and_sensors"]

    print("\n=== Step 2b & 3b/4 Detailed Report ===")
    print(
        f"Boarded wait (sec):   mean={wt['mean_sec']} p50={wt['p50_sec']} "
        f"p95={wt['p95_sec']} max={wt['max_sec']} (n={wt['count']})"
    )
    print(
        f"Effective wait (sec): mean={ewt['mean_sec']} p50={ewt['p50_sec']} "
        f"p95={ewt['p95_sec']} max={ewt['max_sec']} (n={ewt['count']})"
    )
    print("\nWait time by priority_class (boarded, sec):")
    for pclass, pstats in rep["wait_time_by_priority_sec"].items():
        print(
            f"  {pclass:8s}: n={pstats['count']:6d} mean={pstats['mean_sec']:6.1f} "
            f"p50={pstats['p50_sec']:6.1f} p95={pstats['p95_sec']:6.1f} max={pstats['max_sec']:6.1f}"
        )

    print("\nPer-hour (0-23) load shape, arrivals, skipped, boarded, abandoned, bypassed:")
    for row in rep["per_hour"]:
        sl = row["segment_load"]
        hw = row["wait_time_sec"]
        print(
            f"  h={row['hour']:02d}: segs={sl['segment_count']:5d} mean_lf={sl['mean_load_factor_pct']:5.1f}% "
            f"p90_lf={sl['p90_load_factor_pct']:5.1f}% >=90%={sl['share_ge_90_pct']:5.1f}% | "
            f"arr={row['arrivals']:5d} skip={row['no_service_skipped']:4d} brd={row['boarded']:5d} "
            f"abnd={row['abandoned']:4d} byp={row['bypass_events']:5d} | "
            f"wait_mean={hw['mean_sec']:5.1f}s wait_p95={hw['p95_sec']:5.1f}s"
        )

    print("\nZone Summaries:")
    for zname, zdata in rep["zone_summaries"].items():
        z = zdata["zone"]
        rn = zdata["rest_of_network"]
        print(
            f"  [{zname}] zone({z['stop_count']} stops): arr={z['arrivals']} brd={z['boarded']} "
            f"abnd={z['abandoned']} unserved={z['share_unserved_pct']:.2f}% "
            f"boarded_mean={z['boarded_wait_sec']['mean_sec']}s eff_mean={z['effective_wait_sec']['mean_sec']}s"
        )
        print(
            f"  [{zname}] rest({rn['stop_count']} stops): arr={rn['arrivals']} brd={rn['boarded']} "
            f"abnd={rn['abandoned']} unserved={rn['share_unserved_pct']:.2f}% "
            f"boarded_mean={rn['boarded_wait_sec']['mean_sec']}s eff_mean={rn['effective_wait_sec']['mean_sec']}s"
        )

    if rep.get("route_failure_summaries"):
        print("\nRoute Failure Summaries:")
        for rname, rdata in rep["route_failure_summaries"].items():
            fs = rdata["stops_served_by_failed_route"]
            rn = rdata["rest_of_network"]
            print(
                f"  [{rname}] failed_stops({fs['stop_count']}): arr={fs['arrivals']} brd={fs['boarded']} "
                f"abnd={fs['abandoned']} unserved={fs['share_unserved_pct']:.2f}% "
                f"boarded_mean={fs['boarded_wait_sec']['mean_sec']}s eff_mean={fs['effective_wait_sec']['mean_sec']}s"
            )
            print(
                f"  [{rname}] rest({rn['stop_count']}): arr={rn['arrivals']} brd={rn['boarded']} "
                f"abnd={rn['abandoned']} unserved={rn['share_unserved_pct']:.2f}% "
                f"boarded_mean={rn['boarded_wait_sec']['mean_sec']}s eff_mean={rn['effective_wait_sec']['mean_sec']}s"
            )

    reass = rep.get("reassignment", {})
    print(
        f"\nReassignment: policy={reass.get('policy')} buses_moved={reass.get('buses_moved')} "
        f"deadhead_min={reass.get('total_deadhead_min')}"
    )

    print("\nUnserved & Day-End Waiting:")
    print(
        f"  no_service_skipped={tot['no_service_skipped']} | abandoned={tot['abandoned']} | "
        f"still_waiting_end={sw['total']} | total_unserved={tot['total_unserved']} "
        f"({tot['share_unserved_pct']:.2f}%)"
    )

    print("\nTicketing, Sensors & Injected Ground-Truth Anomalies:")
    print(
        f"  tickets={ts['tickets_issued']} pass_taps={ts['pass_taps_issued']} "
        f"total={ts['total_tickets_and_taps']} missing={ts['missing_tickets_count']} "
        f"coverage={ts['ticket_coverage_pct']:.2f}% slow_tickets={ts['slow_tickets_count']} "
        f"over_travel={ts['over_travel_count']}"
    )
    print(
        f"  sensor_events={ts['sensor_events_emitted']} miscounts={ts['sensor_miscount_events']} "
        f"dropouts={ts['sensor_dropout_events']} noise_rate={ts['sensor_noise_rate_pct']:.2f}% "
        f"fault_events={ts['sensor_fault_events']}"
    )
    print(f"  ground_truth_anomalies_by_type={rep['anomalies_by_type']}")
    if report_path is not None:
        print(f"report_output={report_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run TransitPulse transit & crowd simulator.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--scenario", type=Path, default=None, help="Path to scenario YAML file.")
    parser.add_argument("--sink", choices=["jsonl", "db", "null", "api"], default="jsonl")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000/api/v1", help="Backend API base URL for --sink api.")
    parser.add_argument("--out", type=Path, default=None, help="Output JSONL path (defaults by scenario name).")
    parser.add_argument("--source", choices=["csv", "db"], default="csv")
    parser.add_argument("--seed", type=int, default=None, help="Override seed from scenario/config.yaml")
    parser.add_argument("--demand-scale", type=float, default=1.0, help="Sensitivity multiplier for base_rate (e.g. 0.5, 1.0, 1.5).")
    parser.add_argument("--base-rate", type=float, default=None, help="Override demand.base_rate before demand-scale.")
    parser.add_argument("--boarding-order", choices=["fifo", "priority"], default=None)
    parser.add_argument("--policy", choices=["fixed", "greedy", "transitpulse"], default="fixed", help="Bus reassignment policy.")
    parser.add_argument("--service-date", default="2026-12-12")
    parser.add_argument("--report", action="store_true", help="Write simulator/out/<run>_report.json and print breakdown.")
    parser.add_argument("--evaluation", action="store_true", help="Required to run scenarios with split: test.")
    args = parser.parse_args()

    cfg = load_config(args.config)
    scenario: ScenarioSpec | None = None
    if args.scenario is not None:
        scenario = load_scenario(args.scenario)
        if scenario.split == "test" and not args.evaluation:
            print(
                f"REFUSED: Scenario '{scenario.name}' ({args.scenario}) has split='test'. "
                "Re-run with --evaluation to acknowledge held-out test access (logged to simulator/out/test_access.log).",
                file=sys.stderr,
            )
            return 2

    effective_seed = args.seed if args.seed is not None else (scenario.seed if scenario is not None else cfg.seed)
    base_rate = (args.base_rate if args.base_rate is not None else cfg.base_rate) * float(args.demand_scale)
    cfg = replace(
        cfg,
        seed=effective_seed,
        base_rate=base_rate,
        boarding_order=args.boarding_order if args.boarding_order is not None else cfg.boarding_order,
    )

    if args.policy == "greedy":
        active_policy: Policy = GreedyPolicy()
    elif args.policy == "transitpulse":
        active_policy = TransitPulsePolicy()
    else:
        active_policy = FixedSchedulePolicy()
    run_stem = scenario.name if scenario is not None else "weekday_sim"
    if args.policy != "fixed":
        run_stem = f"{run_stem}_{args.policy}"
    if args.demand_scale != 1.0:
        run_stem = f"{run_stem}_scale{args.demand_scale:g}"
    out_path = args.out if args.out is not None else ROOT_DIR / "simulator" / "out" / f"{run_stem}.jsonl"

    if scenario is not None and scenario.split == "test":
        log_test_access(
            ROOT_DIR / "simulator" / "out" / "test_access.log",
            scenario=scenario,
            scenario_path=args.scenario,
            seed=effective_seed,
            demand_scale=args.demand_scale,
        )

    if args.source == "csv":
        network = TransitNetwork.from_cleaned_csv(cfg)
    else:
        env_file = ROOT_DIR / ".env"
        if env_file.exists():
            load_dotenv(env_file, override=False)
        db_url = os.environ.get("DATABASE_URL", "").strip()
        if not db_url:
            print("ERROR: DATABASE_URL is required for --source db", file=sys.stderr)
            return 1
        network = TransitNetwork.from_db(cfg, db_url)

    sink = build_sink(args.sink, out_path, api_url=args.api_url)
    try:
        engine = SimulationEngine(network=network, config=cfg, sink=sink, service_date=args.service_date)
        summary = engine.run(scenario=scenario, policy=active_policy)
    finally:
        sink.close()

    def hub_peak_waiting(keyword: str) -> tuple[int, list[tuple[str, int]]]:
        matches = [
            (sid, summary.peak_waiting_by_stop.get(sid, 0))
            for sid, s in network.stops.items()
            if keyword in s.stop_name.lower()
        ]
        max_single = max((w for _, w in matches), default=0)
        return max_single, sorted(matches, key=lambda x: -x[1])

    majestic_max, majestic_nodes = hub_peak_waiting("kempegowda bus station")
    krm_max, krm_nodes = hub_peak_waiting("kr market")
    silk_max, silk_nodes = hub_peak_waiting("central silk board")

    print("=== TransitPulse Simulation Summary ===")
    if scenario is not None:
        print(f"scenario={scenario.name} split={scenario.split} cancelled_trips={summary.cancelled_trips}")
    print(f"seed={cfg.seed} day_of_week={cfg.day_of_week} base_rate={cfg.base_rate} demand_scale={args.demand_scale} boarding_order={cfg.boarding_order}")
    print(f"trips_run={summary.trips_run} buses_used={summary.buses_used} bus_positions_emitted={summary.bus_positions_emitted}")
    print(f"total_arrivals={summary.total_arrivals} no_service_skipped={summary.no_service_skipped}")
    print(f"total_boarded={summary.total_boarded} total_abandoned={summary.total_abandoned}")
    print(f"total_alighted={summary.total_alighted} still_waiting_end={summary.still_waiting_end} still_onboard_end={summary.still_onboard_end}")
    print(f"total_bypass_events={summary.total_bypass_events} distinct_bypassed_requests={summary.distinct_bypassed_requests}")
    print(
        f"max_bus_load={summary.max_bus_load}/{cfg.bus_capacity} "
        f"({summary.peak_segment_load_factor_pct:.1f}%) "
        f"[bus={summary.max_bus_load_bus_id}, route={summary.max_bus_load_route_id}]"
    )
    print(f"peak_waiting Majestic (max node): {majestic_max} | nodes={majestic_nodes}")
    print(f"peak_waiting KR Market (max node): {krm_max} | nodes={krm_nodes}")
    print(f"peak_waiting Central Silk Board (max node): {silk_max} | nodes={silk_nodes}")
    if args.sink == "jsonl":
        print(f"jsonl_output={out_path}")
        print(f"ground_truth_output={out_path.with_name(f'{out_path.stem}_ground_truth{out_path.suffix}')}")

    if args.report:
        report_stem = out_path.stem if args.sink == "jsonl" else run_stem
        report_path = ROOT_DIR / "simulator" / "out" / f"{report_stem}_report.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(summary.report, indent=2), encoding="utf-8")
        print_report(summary, report_path)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
