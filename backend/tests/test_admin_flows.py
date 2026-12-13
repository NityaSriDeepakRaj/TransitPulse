"""Fast tests for GET /api/v1/admin/flows: endpoint shape, top-12 + Other grouping, window filter, and zero ground-truth reads."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from backend.services.cpi import compute_all_cpi_snapshots
from backend.state import QueueRequestRecord, StopRecord, TicketRecord
from backend.tests.conftest import auth_header


def test_admin_flows_endpoint_shape_and_window_filter(test_ctx) -> None:
    client, _app, state, _sim = test_ctx
    adm_hdr = auth_header(client, "admin", "admin", "admin123")
    drv_hdr = auth_header(client, "driver", "driver1", "driver123")

    # Non-admin denied
    r_forbidden = client.get("/api/v1/admin/flows", params={"window_min": 30}, headers=drv_hdr)
    assert r_forbidden.status_code == 403

    now_dt = state.now()
    # In-window ticketed boardings (within 30 min): Majestic -> Basavanagudi (8)
    for i in range(8):
        pax = f"pax-maj-{i}"
        state.tickets.append(
            TicketRecord(
                ticket_id=f"t-maj-{i}",
                origin_stop="S_HOT3_1",  # Majestic
                destination_stop="S_FAIR_1",  # Basavanagudi
                bus_id="BUS-HOT3-01",
                route_id="R_HOT3",
                trip_id="T1",
                passenger_id=pax,
                issued_at=now_dt - timedelta(minutes=10),
                source="ticket",
            )
        )
        # Same passenger's served queue request at S_HOT3_1 must NOT double count
        state.queue_requests[f"q-dup-{i}"] = QueueRequestRecord(
            request_id=f"q-dup-{i}",
            passenger_id=pax,
            stop_id="S_HOT3_1",
            route_id="R_HOT3",
            destination_stop_id="S_FAIR_1",
            priority_class="general",
            status="served",
            bypass_count=0,
            created_at=now_dt - timedelta(minutes=12),
            served_at=now_dt - timedelta(minutes=10),
            served_by_bus_id="BUS-HOT3-01",
        )

    # Active queue requests inside 30-min window: KR Market -> Basavanagudi (5)
    for i in range(5):
        state.queue_requests[f"q-krm-{i}"] = QueueRequestRecord(
            request_id=f"q-krm-{i}",
            passenger_id=None,
            stop_id="S_HOT2_1",  # KR Market
            route_id="R_HOT2",
            destination_stop_id="S_FAIR_1",  # Basavanagudi
            priority_class="senior" if i == 0 else "general",
            status="waiting",
            bypass_count=0,
            created_at=now_dt - timedelta(minutes=8),
        )

    # Outside 30-min window (45 min ago): Shivajinagar -> Silk Board (6) -> excluded for window_min=30, included for window_min=60
    for i in range(6):
        state.queue_requests[f"q-old-{i}"] = QueueRequestRecord(
            request_id=f"q-old-{i}",
            passenger_id=None,
            stop_id="S_HOT4_1",  # Shivajinagar
            route_id="R_HOT4",
            destination_stop_id="S_CORR_1",  # Silk Board
            priority_class="general",
            status="waiting",
            bypass_count=0,
            created_at=now_dt - timedelta(minutes=45),
        )

    # Push Basavanagudi CPI up so node severity band is populated
    for i in range(25):
        state.queue_requests[f"q-fair-wait-{i}"] = QueueRequestRecord(
            request_id=f"q-fair-wait-{i}",
            passenger_id=None,
            stop_id="S_FAIR_1",
            route_id="R_FAIR",
            destination_stop_id="S_CORR_1",
            priority_class="general",
            status="bypassed",
            bypass_count=1,
            created_at=now_dt - timedelta(minutes=20),
        )
    compute_all_cpi_snapshots(state, now_dt=now_dt)

    r30 = client.get("/api/v1/admin/flows", params={"window_min": 30}, headers=adm_hdr)
    assert r30.status_code == 200
    d30 = r30.json()
    assert d30["window_min"] == 30
    assert d30["generated_at"]
    assert d30["total_passengers"] == 8 + 5 + 25
    assert sum(l["count"] for l in d30["links"]) == d30["total_passengers"]

    link_map_30 = {(l["origin_zone"], l["destination_zone"]): l["count"] for l in d30["links"]}
    assert link_map_30[("Majestic", "Basavanagudi")] == 8
    assert link_map_30[("KR Market", "Basavanagudi")] == 5
    assert ("Shivajinagar", "Silk Board") not in link_map_30

    nodes_30 = {n["id"]: n for n in d30["nodes"]}
    assert {"Basavanagudi", "Majestic", "KR Market"} <= set(nodes_30.keys())
    assert nodes_30["Basavanagudi"]["cpi"] > 0
    assert nodes_30["Basavanagudi"]["severity"] in {"calm", "rising", "crowded", "overcrowded"}

    r60 = client.get("/api/v1/admin/flows", params={"window_min": 60}, headers=adm_hdr)
    assert r60.status_code == 200
    d60 = r60.json()
    link_map_60 = {(l["origin_zone"], l["destination_zone"]): l["count"] for l in d60["links"]}
    assert link_map_60[("Shivajinagar", "Silk Board")] == 6
    assert d60["total_passengers"] == 8 + 5 + 25 + 6


def test_admin_flows_keeps_top_12_and_groups_rest_as_other(test_ctx) -> None:
    client, _app, state, _sim = test_ctx
    adm_hdr = auth_header(client, "admin", "admin", "admin123")
    now_dt = state.now()

    # Add extra distinct hotspot stops so we easily generate >12 distinct zone OD links
    extra_stops = [
        ("S_BNK", "Banashankari", 12.9255, 77.5468, "Banashankari"),
        ("S_KRP", "KR Pura", 13.0012, 77.6960, "KR Pura"),
        ("S_ITPL", "ITPL Gate", 12.9850, 77.7360, "ITPL"),
        ("S_KOR", "Koramangala", 12.9352, 77.6245, "Koramangala"),
    ]
    for sid, name, lat, lon, ward in extra_stops:
        state.stops[sid] = StopRecord(sid, sid, name, lat, lon, ward, ward.lower(), False, 1, 0.05, 0.05)

    # 15 distinct (origin_stop -> dest_stop) zone links with decreasing counts 30, 29, ..., 16
    od_stops = [
        ("S_HOT3_1", "S_FAIR_1"),   # 30: Majestic -> Basavanagudi
        ("S_HOT2_1", "S_FAIR_1"),   # 29: KR Market -> Basavanagudi
        ("S_CORR_1", "S_FAIR_1"),   # 28: Silk Board -> Basavanagudi
        ("S_CORR_2", "S_FAIR_1"),   # 27: Jayanagar -> Basavanagudi
        ("S_HOT4_1", "S_FAIR_1"),   # 26: Shivajinagar -> Basavanagudi
        ("S_BNK", "S_FAIR_1"),      # 25: Banashankari -> Basavanagudi
        ("S_KRP", "S_HOT3_1"),      # 24: KR Pura -> Majestic
        ("S_ITPL", "S_CORR_1"),     # 23: ITPL / Whitefield -> Silk Board
        ("S_KOR", "S_CORR_1"),      # 22: Koramangala -> Silk Board
        ("S_HOT3_1", "S_HOT4_1"),   # 21: Majestic -> Shivajinagar
        ("S_HOT2_1", "S_HOT3_1"),   # 20: KR Market -> Majestic
        ("S_BNK", "S_CORR_2"),      # 19: Banashankari -> Jayanagar
        # Tail 3 (ranks 13, 14, 15 -> 18 + 17 + 16 = 51) grouped into "Other"
        ("S_KRP", "S_ITPL"),        # 18
        ("S_KOR", "S_BNK"),         # 17
        ("S_ITPL", "S_HOT4_1"),     # 16
    ]

    expected_total = 0
    idx = 0
    for rank, (orig_sid, dest_sid) in enumerate(od_stops):
        cnt = 30 - rank
        expected_total += cnt
        for _ in range(cnt):
            idx += 1
            state.queue_requests[f"top-{idx}"] = QueueRequestRecord(
                request_id=f"top-{idx}",
                passenger_id=None,
                stop_id=orig_sid,
                route_id=None,
                destination_stop_id=dest_sid,
                priority_class="general",
                status="waiting",
                bypass_count=0,
                created_at=now_dt - timedelta(minutes=5),
            )

    resp = client.get("/api/v1/admin/flows", params={"window_min": 30}, headers=adm_hdr)
    assert resp.status_code == 200
    data = resp.json()

    assert data["total_passengers"] == expected_total
    links = data["links"]
    # Top 12 kept + 1 grouped "Other" -> "Other" summary link
    assert len(links) == 13
    assert links[0] == {"origin_zone": "Majestic", "destination_zone": "Basavanagudi", "count": 30}
    other_links = [l for l in links if l["origin_zone"] == "Other" and l["destination_zone"] == "Other"]
    assert len(other_links) == 1
    assert other_links[0]["count"] == 18 + 17 + 16
    assert sum(l["count"] for l in links) == expected_total

    node_ids = {n["id"] for n in data["nodes"]}
    assert "Other" in node_ids
    for l in links:
        assert l["origin_zone"] in node_ids
        assert l["destination_zone"] in node_ids


def test_flows_sources_never_reference_anomaly_ground_truth() -> None:
    root = Path(__file__).resolve().parents[2]
    flows_text = (root / "backend/services/flows.py").read_text(encoding="utf-8")
    assert "anomaly_ground_truth" not in flows_text

    admin_text = (root / "backend/routers/admin.py").read_text(encoding="utf-8")
    a_idx = admin_text.index("def get_admin_flows")
    assert "anomaly_ground_truth" not in admin_text[a_idx : a_idx + 800]

    db_text = (root / "backend/db.py").read_text(encoding="utf-8")
    idx = db_text.index("def query_flow_pairs")
    block = db_text[idx : idx + 1500]
    assert "anomaly_ground_truth" not in block
