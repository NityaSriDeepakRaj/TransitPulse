"""Tests for auth, role enforcement, privacy invariants, and ground-truth isolation."""

from __future__ import annotations

from pathlib import Path

from backend.tests.conftest import auth_header


def test_login_roles_and_auth_enforcement(test_ctx) -> None:
    client, _app, _state, _sim = test_ctx

    # Unauthenticated access is rejected (401)
    assert client.get("/api/v1/stops").status_code == 401
    assert client.get("/api/v1/admin/overview").status_code == 401

    # Guest endpoint requires no credentials, generates random display name & role 'passenger'
    r_guest = client.post("/api/v1/auth/guest")
    assert r_guest.status_code == 200
    guest_data = r_guest.json()
    assert guest_data["role"] == "passenger"
    assert guest_data["display_name"] and "#" in guest_data["display_name"]
    guest_hdr = {"Authorization": f"Bearer {guest_data['access_token']}"}
    assert client.get("/api/v1/stops", headers=guest_hdr).status_code == 200
    assert client.get("/api/v1/admin/overview", headers=guest_hdr).status_code == 403

    # Passenger alias ('passenger' -> 'user') and 'user' login succeed anonymously
    r_pax = client.post("/api/v1/auth/login", json={"role": "passenger", "priority_class": "senior"})
    assert r_pax.status_code == 200
    assert r_pax.json()["role"] == "user"
    pax_hdr = {"Authorization": f"Bearer {r_pax.json()['access_token']}"}

    # Seeded accounts login cleanly; wrong password is rejected
    assert client.post("/api/v1/auth/login", json={"role": "admin", "username": "admin", "password": "wrong"}).status_code == 401
    drv_hdr = auth_header(client, "driver", "driver1", "driver123")
    adm_hdr = auth_header(client, "admin", "admin", "admin123")
    sim_hdr = auth_header(client, "simulator", "simulator", "sim123")

    # Role boundaries enforced (403)
    assert client.get("/api/v1/admin/overview", headers=pax_hdr).status_code == 403
    assert client.get("/api/v1/admin/overview", headers=drv_hdr).status_code == 403
    assert client.get("/api/v1/driver/assignment", headers=pax_hdr).status_code == 403
    assert client.post("/api/v1/ingest/positions", json={"items": []}, headers=pax_hdr).status_code == 403
    assert client.post("/api/v1/admin/demo/trigger-fair", headers=drv_hdr).status_code == 403

    # Authorized calls succeed
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/stops", headers=pax_hdr).status_code == 200
    assert client.get("/api/v1/driver/assignment", headers=drv_hdr).status_code == 200
    assert client.get("/api/v1/admin/overview", headers=adm_hdr).status_code == 200
    assert client.get("/api/v1/auth/me", headers=sim_hdr).json()["role"] == "simulator"


def test_backend_never_reads_anomaly_ground_truth() -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    for py_file in backend_dir.rglob("*.py"):
        if "tests" in py_file.parts:
            continue
        text = py_file.read_text(encoding="utf-8")
        # Only write-only INSERT INTO anomaly_ground_truth in db.py is allowed by contracts
        assert "FROM anomaly_ground_truth" not in text
        assert "JOIN anomaly_ground_truth" not in text
