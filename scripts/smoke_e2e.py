#!/usr/bin/env python3
"""End-to-end smoke test for TransitPulse: Backend (8000) + Simulator (8100) + Neon PostgreSQL."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
import httpx
import psycopg
import websockets

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_PY = ROOT_DIR / "backend" / ".venv" / "Scripts" / "python.exe"
SIM_PY = ROOT_DIR / "simulator" / ".venv" / "Scripts" / "python.exe"
BACKEND_URL = "http://127.0.0.1:8000"
API_URL = f"{BACKEND_URL}/api/v1"
SIM_URL = "http://127.0.0.1:8100"


def _port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex((host, port)) == 0


def _wait_ready(url: str, timeout_s: float = 45.0) -> None:
    deadline = time.monotonic() + timeout_s
    with httpx.Client(timeout=5.0, trust_env=False) as probe:
        while time.monotonic() < deadline:
            try:
                r = probe.get(url)
                if r.status_code == 200:
                    return
            except Exception:
                pass
            time.sleep(0.5)
    raise RuntimeError(f"Service did not become ready at {url} within {timeout_s}s")


def _record(results: list[tuple[str, bool, str]], name: str, ok: bool, detail: str) -> None:
    results.append((name, ok, detail))
    tag = "PASS" if ok else "FAIL"
    print(f"[{tag}] {name}: {detail}", flush=True)


async def run_e2e() -> int:
    load_dotenv(ROOT_DIR / ".env", override=False)
    admin_pw = os.environ["DEMO_ADMIN_PASSWORD"]
    driver_pw = os.environ["DEMO_DRIVER_PASSWORD"]
    db_url = os.environ["DATABASE_URL"]

    procs: list[subprocess.Popen] = []
    results: list[tuple[str, bool, str]] = []

    log_dir = ROOT_DIR / "simulator" / "out"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_files = []

    try:
        if not _port_open("127.0.0.1", 8000):
            bf = (log_dir / "smoke_backend.log").open("w", encoding="utf-8")
            log_files.append(bf)
            procs.append(
                subprocess.Popen(
                    [str(BACKEND_PY), "-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1", "--port", "8000"],
                    cwd=str(ROOT_DIR),
                    stdout=bf,
                    stderr=subprocess.STDOUT,
                )
            )
        if not _port_open("127.0.0.1", 8100):
            sf = (log_dir / "smoke_sim.log").open("w", encoding="utf-8")
            log_files.append(sf)
            procs.append(
                subprocess.Popen(
                    [str(SIM_PY), "-m", "uvicorn", "simulator.server:app", "--host", "127.0.0.1", "--port", "8100"],
                    cwd=str(ROOT_DIR),
                    stdout=sf,
                    stderr=subprocess.STDOUT,
                )
            )

        _wait_ready(f"{API_URL}/health", timeout_s=45.0)
        _wait_ready(f"{SIM_URL}/health", timeout_s=45.0)

        with httpx.Client(timeout=15.0, trust_env=False) as client:
            # 1. Health & DB connected
            h_back = client.get(f"{API_URL}/health").json()
            h_sim = client.get(f"{SIM_URL}/health").json()
            _record(
                results,
                "1. Services healthy & DB connected",
                bool(h_back.get("db_connected")) and h_sim.get("status") == "ok",
                f"backend_db={h_back.get('db_connected')}, sim={h_sim.get('status')}",
            )

            # 2. Auth: guest token + admin login + reset
            g_resp = client.post(f"{API_URL}/auth/guest", json={"priority_class": "senior"})
            guest = g_resp.json()
            _record(
                results,
                "2. Guest passenger token (POST /auth/guest)",
                g_resp.status_code == 200 and guest.get("role") == "passenger" and bool(guest.get("display_name")),
                f"role={guest.get('role')}, display_name={guest.get('display_name')}",
            )

            adm_login = client.post(
                f"{API_URL}/auth/login",
                json={"role": "admin", "username": "admin", "password": admin_pw},
            )
            adm_login.raise_for_status()
            adm_hdr = {"Authorization": f"Bearer {adm_login.json()['access_token']}"}

            client.post(f"{API_URL}/admin/demo/reset", headers=adm_hdr).raise_for_status()

            # 3. Start basavanagudi_fair at 60x & trigger fair
            start_r = client.post(
                f"{API_URL}/admin/demo/start",
                json={"scenario_name": "basavanagudi_fair", "speed_factor": 60.0},
                headers=adm_hdr,
            )
            start_r.raise_for_status()
            fair_r = client.post(f"{API_URL}/admin/demo/trigger-fair", headers=adm_hdr)
            fair_r.raise_for_status()
            sim_st = fair_r.json()
            _record(
                results,
                "3. Start basavanagudi_fair (60x) & trigger fair",
                bool(sim_st.get("running")) and bool(sim_st.get("fair_triggered")),
                f"scenario={sim_st.get('scenario_name')}, speed={sim_st.get('speed_factor')}",
            )

            # 4. Wait for fair-zone CPI to rise (max_cpi >= 15.0 & waiting >= 50)
            fair_max_cpi = 0.0
            fair_avg_cpi = 0.0
            fair_waiting = 0
            deadline = time.monotonic() + 65.0
            while time.monotonic() < deadline:
                stops = client.get(
                    f"{API_URL}/stops",
                    params={"lat": 12.9427, "lon": 77.5678, "radius_m": 2000},
                    headers=adm_hdr,
                ).json()["items"]
                cpis = [s["latest_crowd"]["cpi"] for s in stops if s.get("latest_crowd")]
                waits = [s["latest_crowd"]["waiting"] for s in stops if s.get("latest_crowd")]
                fair_max_cpi = max(cpis, default=0.0)
                fair_avg_cpi = (sum(cpis) / len(cpis)) if cpis else 0.0
                fair_waiting = sum(waits)
                if fair_max_cpi >= 15.0 and fair_waiting >= 50:
                    break
                await asyncio.sleep(1.5)

            _record(
                results,
                "4. Fair-zone CPI rises",
                fair_max_cpi >= 15.0 and fair_waiting >= 50,
                f"max_cpi={fair_max_cpi:.2f}, avg_cpi={fair_avg_cpi:.2f}, waiting={fair_waiting}",
            )

            # 5. Wait for grouped recommendation
            rec = None
            deadline = time.monotonic() + 30.0
            while time.monotonic() < deadline:
                recs = client.get(
                    f"{API_URL}/admin/dispatches",
                    params={"status": "pending"},
                    headers=adm_hdr,
                ).json()["items"]
                if recs:
                    rec = recs[0]
                    break
                await asyncio.sleep(1.5)

            _record(
                results,
                "5. Grouped recommendation appears",
                rec is not None and len(rec.get("bus_ids", [])) >= 1,
                rec.get("summary", "none") if rec else "none",
            )
            if rec is None:
                return 1

            # 6. Attach driver1 to recommended primary bus, connect /ws/driver, accept recommendation
            target_bus = rec["bus_id"]
            client.post(
                f"{API_URL}/admin/driver-assignments",
                json={"driver_id": "drv-01", "bus_id": target_bus, "route_id": rec["from_route_id"] or rec["route_id"]},
                headers=adm_hdr,
            ).raise_for_status()

            drv_login = client.post(
                f"{API_URL}/auth/login",
                json={"role": "driver", "username": "driver1", "password": driver_pw},
            )
            drv_login.raise_for_status()
            drv_token = drv_login.json()["access_token"]

            ws_received = None
            ws_uri = f"ws://127.0.0.1:8000/ws/driver?token={drv_token}"
            async with websockets.connect(ws_uri, proxy=None) as ws:
                dec_resp = client.post(
                    f"{API_URL}/admin/dispatches/{rec['recommendation_id']}/decision",
                    json={"action": "approve", "reason": "E2E fair surge test"},
                    headers=adm_hdr,
                )
                dec_resp.raise_for_status()

                for _ in range(10):
                    raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
                    msg = json.loads(raw)
                    if msg.get("event_type") == "driver.assignment.updated":
                        ws_received = msg
                        break

            _record(
                results,
                "6. Accept recommendation & driver WS assignment push",
                ws_received is not None
                and ws_received["payload"]["bus_id"] == target_bus
                and ws_received["payload"]["route_id"] == rec["route_id"],
                f"bus={target_bus}, new_route={ws_received['payload']['route_id'] if ws_received else None}",
            )

            # 7. Verify bus reassigned in backend AND applied in simulator
            bus_state: dict = {}
            sim_st_after: dict = {}
            step7_ok = False
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                bus_state = client.get(f"{API_URL}/buses/{target_bus}", headers=adm_hdr).json()
                sim_st_after = client.get(f"{SIM_URL}/control/status").json()
                step7_ok = (
                    bus_state.get("status") == "reassigned"
                    and bus_state.get("current_route_id") == rec["route_id"]
                    and int(sim_st_after.get("actions_applied_count", 0)) >= 1
                )
                if step7_ok:
                    break
                await asyncio.sleep(0.5)

            _record(
                results,
                "7. Buses reassigned in backend & simulator",
                step7_ok,
                f"bus_status={bus_state.get('status')}, route={bus_state.get('current_route_id')}, sim_actions_applied={sim_st_after.get('actions_applied_count')}",
            )

            # 8. Speed up simulator (240x) so reassigned buses complete deadhead & serve fair-zone stops
            client.post(f"{API_URL}/admin/demo/speed", json={"speed_factor": 240.0}, headers=adm_hdr)
            target_route_stops = {
                rs["stop_id"]
                for rs in client.get(f"{API_URL}/routes/{rec['route_id']}", headers=adm_hdr).json()["stops"]
            }
            fair_stops_all = client.get(
                f"{API_URL}/stops",
                params={"lat": 12.9427, "lon": 77.5678, "radius_m": 2000},
                headers=adm_hdr,
            ).json()["items"]
            fair_stop_ids = {s["stop_id"] for s in fair_stops_all}
            target_fair_ids = (target_route_stops & fair_stop_ids) or fair_stop_ids

            def _target_cpi(items: list[dict]) -> tuple[float, float]:
                vals = [
                    s["latest_crowd"]["cpi"]
                    for s in items
                    if s["stop_id"] in target_fair_ids and s.get("latest_crowd")
                ]
                return (max(vals, default=0.0), (sum(vals) / len(vals)) if vals else 0.0)

            peak_target_max, peak_target_avg = _target_cpi(fair_stops_all)
            min_target_max, min_target_avg = peak_target_max, peak_target_avg
            dropped = False
            deadline = time.monotonic() + 75.0
            while time.monotonic() < deadline:
                await asyncio.sleep(2.5)
                stops = client.get(
                    f"{API_URL}/stops",
                    params={"lat": 12.9427, "lon": 77.5678, "radius_m": 2000},
                    headers=adm_hdr,
                ).json()["items"]
                cur_max, cur_avg = _target_cpi(stops)
                peak_target_max = max(peak_target_max, cur_max)
                peak_target_avg = max(peak_target_avg, cur_avg)
                min_target_max = min(min_target_max, cur_max)
                min_target_avg = min(min_target_avg, cur_avg)
                if cur_avg < peak_target_avg - 0.5 or cur_max < peak_target_max - 1.0:
                    dropped = True
                    break

            _record(
                results,
                "8. Fair-zone CPI falls after intervention/service",
                dropped,
                f"target_fair_peak_avg={peak_target_avg:.2f}->min={min_target_avg:.2f}, peak_max={peak_target_max:.2f}->min={min_target_max:.2f}",
            )

            # 9. Report throttled DB row counts & approx rows/sim-hour
            sim_status = client.get(f"{SIM_URL}/control/status").json()
            client.post(f"{SIM_URL}/control/stop")
            sim_elapsed_sec = max(1, (sim_status.get("sim_time_sec") or 60300) - 60300)
            sim_hours = sim_elapsed_sec / 3600.0
            with psycopg.connect(db_url) as conn:
                with conn.cursor() as cur:
                    snap_cnt = cur.execute("SELECT COUNT(*) FROM crowd_snapshots;").fetchone()[0]
                    pos_cnt = cur.execute("SELECT COUNT(*) FROM bus_positions;").fetchone()[0]
            print(
                f"DB_THROTTLE_OBSERVED crowd_snapshots={snap_cnt} (~{snap_cnt/sim_hours:.0f}/sim-hr), "
                f"bus_positions={pos_cnt} (~{pos_cnt/sim_hours:.0f}/sim-hr), "
                f"sim_elapsed_sec={sim_elapsed_sec}",
                flush=True,
            )

        all_ok = all(ok for _, ok, _ in results)
        return 0 if all_ok else 1
    finally:
        for p in procs:
            try:
                p.terminate()
                p.wait(timeout=5)
            except Exception:
                p.kill()
        for f in log_files:
            try:
                f.close()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_e2e()))
