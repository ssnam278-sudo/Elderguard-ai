"""Integration tests for ELDERGUARD AI FastAPI endpoints."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app


def test_api_health_zones_settings_and_demo(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("YOLO_CONFIG_DIR", str(tmp_path / "yolo_cfg"))
    monkeypatch.setenv("FORCE_DEMO_MODE", "true")
    monkeypatch.setenv("ELDERGUARD_API_KEY", "")
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as client:
        # Health
        r = client.get("/api/health")
        assert r.status_code == 200
        data = r.json()
        assert data["demo_mode"] is True
        assert data["camera"]["status"] == "demo"

        # Zones CRUD
        r_zones = client.get("/api/zones")
        assert r_zones.status_code == 200
        assert len(r_zones.json()) >= 1

        r_create = client.post(
            "/api/zones",
            json={
                "name": "Kitchen Stove",
                "x1": 0.1,
                "y1": 0.2,
                "x2": 0.3,
                "y2": 0.4,
                "severity": "critical",
                "enabled": True,
            },
        )
        assert r_create.status_code == 200
        zone_id = r_create.json()["id"]

        r_del = client.delete(f"/api/zones/{zone_id}")
        assert r_del.status_code == 200

        # Camera toggle ON/OFF
        r_cam_off = client.post("/api/camera/toggle", json={"enabled": False})
        assert r_cam_off.status_code == 200
        assert "standby" in r_cam_off.json()["message"].lower()

        # Demo scenario switch
        r_scen = client.post("/api/demo/scenario/sos_gesture")
        assert r_scen.status_code == 200
        assert "sos_gesture" in r_scen.json()["message"]

        # Settings update
        r_set = client.get("/api/settings")
        assert r_set.status_code == 200
        cfg = r_set.json()
        cfg["inactivity_threshold_sec"] = 45.0
        r_put = client.put("/api/settings", json=cfg)
        assert r_put.status_code == 200
        assert r_put.json()["inactivity_threshold_sec"] == 45.0


def test_api_key_protection_blocks_unauthorized_mutations(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "auth.db"))
    monkeypatch.setenv("YOLO_CONFIG_DIR", str(tmp_path / "yolo_cfg"))
    monkeypatch.setenv("FORCE_DEMO_MODE", "true")
    monkeypatch.setenv("ELDERGUARD_API_KEY", "super-secret-key")
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as client:
        # Unauthenticated mutation must fail with 401
        r_unauth = client.post("/api/demo/scenario/sudden_fall")
        assert r_unauth.status_code == 401

        # Authenticated mutation must succeed
        r_auth = client.post(
            "/api/demo/scenario/sudden_fall",
            headers={"X-API-Key": "super-secret-key"},
        )
        assert r_auth.status_code == 200

    get_settings.cache_clear()
