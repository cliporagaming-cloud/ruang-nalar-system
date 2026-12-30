from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "orchestrator"))

from backend.app.config import Settings
from backend.app.db.database import db_session, init_db
from backend.app.deps import get_cfg
from backend.app.main import create_app
from backend.app.services import analytics_service, notification_service, workspace_service
from backend.app.worker import run_worker_once
from publishing.adapters import get_adapter
from publishing.adapters.base import PublishRequest


@pytest.fixture()
def app_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    db_path = data_dir / "ruang_nalar.db"
    cfg = Settings(
        data_dir=data_dir,
        db_path=db_path,
        remotion_dir=REPO_ROOT / "engine" / "remotion",
        admin_username="owner",
        admin_password="StrongTestPass!2026",
        session_secret="0123456789abcdef0123456789abcdef",
        publishing_dry_run=True,
        enable_live_publishing=False,
    )
    init_db(cfg)
    monkeypatch.setattr("backend.app.config.get_settings", lambda: cfg)
    monkeypatch.setattr("backend.app.main.get_settings", lambda: cfg)
    app = create_app()
    app.dependency_overrides[get_cfg] = lambda: cfg
    with TestClient(app) as client:
        yield client, cfg


def test_spa_serving_and_security_headers(app_client):
    client, _ = app_client
    r = client.get("/")
    assert r.status_code == 200
    assert "RUANG NALAR SYSTEM" in r.text
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "SAMEORIGIN"


def test_all_four_platform_adapters_constraints_and_mocked_live(tmp_path: Path):
    mp4 = tmp_path / "short.mp4"
    mp4.write_bytes(b"ftypmp42" + b"\x00" * 64)

    base_kwargs = dict(
        content_id="20261229_RN010_SHORT",
        format="short",
        video_path=mp4,
        cover_path=None,
        title="Judul Uji",
        description_or_caption="Pembahasan lengkapnya ada di link pin komentar. Klik link yang sudah kami sematkan di komentar.",
        tags=["ruang nalar"],
        hashtags=["#RuangNalar"],
        pinned_comment_draft="Pin komentar",
        parent_long_url="https://youtu.be/long1",
        story_poll={"question": "Relate?", "options": ["Ya", "Tidak"]},
        scheduled_at_jakarta="2026-12-30T06:00:00+07:00",
        idempotency_key="idem-all-1",
        approved_version_hash="verhash1",
        dry_run=True,
    )

    for plat in ("youtube", "instagram", "facebook", "tiktok"):
        ad = get_adapter(plat)
        res = ad.publish(PublishRequest(**base_kwargs))
        assert res.ok and res.dry_run and res.status == "DRY_RUN_OK"
        assert res.api_response["external_request_sent"] is False
        assert any(t.task_type == "PIN_COMMENT" for t in res.manual_tasks)

    # Instagram caption limit validation
    ig = get_adapter("instagram")
    bad_ig = ig.publish(PublishRequest(**{**base_kwargs, "description_or_caption": "x" * 2300}))
    assert not bad_ig.ok and "2200" in bad_ig.error

    # Mocked TikTok live publish
    tt = get_adapter("tiktok")
    with patch.dict(
        os.environ,
        {"TIKTOK_CLIENT_KEY": "k", "TIKTOK_CLIENT_SECRET": "s", "TIKTOK_ACCESS_TOKEN": "t"},
    ):
        class FakeResp:
            def __init__(self, data):
                self._data = data
            def raise_for_status(self):
                return None
            def json(self):
                return self._data

        with patch("httpx.post", return_value=FakeResp({"data": {"upload_url": "https://tt.mock/up", "publish_id": "tt_123"}})), \
             patch("httpx.put", return_value=FakeResp({})):
            live_tt = tt.publish(PublishRequest(**{**base_kwargs, "dry_run": False}))
            assert live_tt.ok and live_tt.platform_post_id == "tt_123"


def test_analytics_notifications_redaction_and_workspace_conflicts(app_client):
    client, cfg = app_client
    assert client.post("/api/v1/auth/login", json={"username": "owner", "password": "StrongTestPass!2026"}).status_code == 200

    c = client.post("/api/v1/content", json={"format": "long", "title": "Topik Analitik"}).json()
    cid = c["item"]["content_id"]

    # Record observed analytics
    snap = client.post(
        f"/api/v1/analytics/{cid}",
        json={"platform": "youtube", "views": 1250, "retention_pct": 48.5, "metric_source": "youtube_studio_manual"},
    )
    assert snap.status_code == 200
    ov = client.get("/api/v1/analytics").json()
    assert ov["snapshots"][0]["views"] == 1250
    assert any("48.5%" in r for r in ov["recommendations"])

    # Notification secret redaction
    with db_session(cfg) as conn:
        n = notification_service.queue_notification(
            conn,
            "system_error",
            "Test Redaction",
            "Authorization: Bearer SECRET_ABC_TOKEN_999 failed",
            severity="ERROR",
            dispatch_now=False,
        )
        assert "SECRET_ABC_TOKEN_999" not in n["message"]

    # Workspace CSV import conflict policy (db_wins keeps canonical DB state)
    csv_data = (
        "Content ID,Tanggal,Format,Judul / Topik,Pilar,Status Produksi,Slot WIB,VO MP3,Video Final,QC,Status Publikasi,Catatan\n"
        f"{cid},2026-12-29,Long,Judul Berubah Dari Sheet,Psikologi Diri,PUBLISHED,07:00,ADA,ADA,LOLOS,TERBIT,\n"
        "20261229_RN088_SHORT,2026-12-29,Short,Topik Baru Dari CSV,Emosi,IDE,06:00,BELUM,BELUM,BELUM QC,BELUM DIJADWALKAN,\n"
    )
    imp = client.post("/api/v1/workspace/import", json={"csv_text": csv_data, "conflict_policy": "db_wins"})
    assert imp.status_code == 200
    res = imp.json()
    assert res["imported"] == 1
    assert len(res["conflicts"]) == 1
    assert res["conflicts"][0]["resolution"] == "db_wins"

    # Worker loop runs cleanly without pending failures
    w_res = run_worker_once(cfg, logging.getLogger("test_worker"))
    assert w_res == {"renders_done": 0, "publishes_done": 0}
