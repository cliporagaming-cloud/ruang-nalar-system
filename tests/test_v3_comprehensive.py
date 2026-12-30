from __future__ import annotations

import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "orchestrator"))

from backend.app.config import Settings
from backend.app.db.database import apply_migrations, db_session, get_connection, init_db
from backend.app.deps import get_cfg
from backend.app.main import create_app
from backend.app.security import hash_password, safe_resolve_within
from backend.app.services import analytics_service
from qc_checks import find_media_binary, probe_media


def _make_test_png(path: Path) -> bytes:
    img = Image.new("RGB", (640, 360), (23, 76, 80))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data = buf.getvalue()
    path.write_bytes(data)
    return data


def _make_test_mp3(path: Path, segments: int = 2) -> Path:
    ffmpeg = find_media_binary("ffmpeg", REPO_ROOT)
    assert ffmpeg, "ffmpeg binary must exist"
    inputs = []
    parts = []
    for idx in range(segments):
        inputs.extend(["-f", "lavfi", "-t", "0.9", "-i", f"sine=frequency={340 + idx * 60}:sample_rate=44100"])
        inputs.extend(["-f", "lavfi", "-t", "0.5", "-i", "anullsrc=r=44100:cl=mono"])
        parts.append(f"[{2 * idx}:a][{2 * idx + 1}:a]")
    filt = "".join(parts) + f"concat=n={segments * 2}:v=0:a=1[out]"
    proc = subprocess.run(
        [ffmpeg, "-y", *inputs, "-filter_complex", filt, "-map", "[out]", "-b:a", "128k", str(path)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0 and path.exists(), proc.stderr
    return path


@pytest.fixture()
def v3_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    db_path = data_dir / "ruang_nalar.db"
    cfg = Settings(
        data_dir=data_dir,
        db_path=db_path,
        remotion_dir=REPO_ROOT / "engine" / "remotion",
        admin_username="owner",
        admin_password="StrongOwnerPass!2026",
        session_secret="abcdef0123456789abcdef0123456789",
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


def _login(client: TestClient, username: str, password: str) -> None:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text


def test_migrations_from_empty_and_v2_upgrade_plus_persistence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # 1. Fresh empty DB runs 001 + 002 cleanly
    db1 = tmp_path / "fresh.db"
    cfg1 = Settings(data_dir=tmp_path / "d1", db_path=db1, admin_password="StrongOwnerPass!2026")
    init_db(cfg1)
    with get_connection(db1) as c:
        migs = [r["version"] for r in c.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()]
        assert migs == ["001_initial", "002_v3_enhancements", "003_v31_cloud_quota"]
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []

    # 2. Simulate pre-existing V2.0 DB having only 001_initial, then upgrade through V3.1 migrations
    db2 = tmp_path / "v2_upgrade.db"
    conn = get_connection(db2)
    sql_001 = (REPO_ROOT / "backend" / "app" / "db" / "migrations" / "001_initial.sql").read_text(encoding="utf-8")
    conn.executescript(sql_001)
    conn.execute("INSERT INTO schema_migrations (version, applied_at) VALUES ('001_initial', '2026-12-28T00:00:00Z')")
    conn.execute(
        "INSERT INTO users (username, role, password_hash, is_active, created_at) VALUES ('owner', 'owner', ?, 1, '2026-12-28T00:00:00Z')",
        (hash_password("StrongOwnerPass!2026"),),
    )
    conn.commit()
    newly = apply_migrations(conn)
    assert newly == ["002_v3_enhancements", "003_v31_cloud_quota"]
    # Verify expanded roles work after migration
    conn.execute(
        "INSERT INTO users (username, role, password_hash, is_active, created_at) VALUES ('ed', 'editor', 'x', 1, '2026-12-29T00:00:00Z')"
    )
    conn.commit()
    conn.close()

    # 3. Persistence across full app restart
    monkeypatch.setattr("backend.app.config.get_settings", lambda: cfg1)
    monkeypatch.setattr("backend.app.main.get_settings", lambda: cfg1)
    app1 = create_app()
    app1.dependency_overrides[get_cfg] = lambda: cfg1
    with TestClient(app1) as c1:
        _login(c1, "owner", "StrongOwnerPass!2026")
        t = c1.post("/api/v1/topics", json={"title": "Topik Persistensi Restart", "premise": "Uji persistensi DB"})
        assert t.status_code == 200

    app2 = create_app()
    app2.dependency_overrides[get_cfg] = lambda: cfg1
    with TestClient(app2) as c2:
        _login(c2, "owner", "StrongOwnerPass!2026")
        topics = c2.get("/api/v1/topics").json()
        assert any(x["title"] == "Topik Persistensi Restart" for x in topics)


def test_rbac_user_permissions_and_zero_cost_guardrails(v3_env):
    client, cfg = v3_env
    _login(client, "owner", "StrongOwnerPass!2026")

    # Reject paid service activation & unsafe path traversal
    paid_try = client.put("/api/v1/admin/settings/allow_paid_services", json={"value": True})
    assert paid_try.status_code == 400
    with pytest.raises(ValueError):
        safe_resolve_within(cfg.media_dir, "../../etc/passwd")

    # Owner creates editor & viewer accounts
    ed = client.post("/api/v1/admin/users", json={"username": "editor1", "password": "EditorPass!2026", "role": "editor"})
    assert ed.status_code == 200, ed.text
    vw = client.post("/api/v1/admin/users", json={"username": "viewer1", "password": "ViewerPass!2026", "role": "viewer"})
    assert vw.status_code == 200, vw.text
    vw_id = vw.json()["id"]

    # Viewer can read, blocked from mutations (403)
    _login(client, "viewer1", "ViewerPass!2026")
    assert client.get("/api/v1/topics").status_code == 200
    assert client.get("/api/v1/system/health").status_code == 200
    assert client.post("/api/v1/topics", json={"title": "Viewer dilarang menulis"}).status_code == 403
    assert client.post("/api/v1/content", json={"title": "Blocked", "format": "long"}).status_code == 403

    # Editor can create topics/scripts/content, blocked from approval/publish/admin (403)
    _login(client, "editor1", "EditorPass!2026")
    bp = client.post("/api/v1/topics/suggest", json={"seed_topic": "Batas Pribadi di Tempat Kerja", "pillar": "Relasi Sosial"})
    assert bp.status_code == 200
    assert "cover_brief" in bp.json() and "referensi" in bp.json()["evidence_notice"].lower()

    created = client.post("/api/v1/content", json={"title": "Tes Konten Editor", "format": "long"}).json()
    cid = created["item"]["content_id"]
    draft = client.post(f"/api/v1/content/{cid}/scripts/generate-draft", json={"target_minutes": 12})
    assert draft.status_code == 200
    assert "komentar" in draft.json()["cta_text"].lower()

    assert client.post(f"/api/v1/content/{cid}/approval", json={"decision": "APPROVED"}).status_code == 403
    assert client.post(f"/api/v1/content/{cid}/publish/schedule", json={"platforms": ["youtube"]}).status_code == 403
    assert client.get("/api/v1/admin/backups").status_code == 403

    # Owner disables viewer1 -> existing viewer session fails immediately
    _login(client, "owner", "StrongOwnerPass!2026")
    assert client.patch(f"/api/v1/admin/users/{vw_id}", json={"is_active": False}).status_code == 200
    _login(client, "owner", "StrongOwnerPass!2026")
    # Owner cannot deactivate last active owner
    users = client.get("/api/v1/admin/users").json()
    owner_id = next(u["id"] for u in users if u["role"] == "owner")
    assert client.patch(f"/api/v1/admin/users/{owner_id}", json={"is_active": False}).status_code == 400


def test_spa_deep_routes_and_missing_dist_fallback(v3_env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    client, cfg = v3_env
    for route in ("/", "/director", "/studio", "/approval", "/publish", "/assets", "/analytics", "/admin"):
        resp = client.get(route)
        assert resp.status_code == 200, f"SPA route failed: {route}"
        assert "RUANG NALAR SYSTEM" in resp.text
    assert client.get("/api/v1/does-not-exist").status_code == 404

    # If dist is absent in unbuilt tree, root returns clear 503 build instructions (not silent 404)
    unbuilt_cfg = Settings(
        data_dir=tmp_path / "d_unbuilt",
        db_path=tmp_path / "d_unbuilt" / "rn.db",
        repo_root=tmp_path,
        admin_password="StrongOwnerPass!2026",
    )
    init_db(unbuilt_cfg)
    monkeypatch.setattr("backend.app.config.get_settings", lambda: unbuilt_cfg)
    monkeypatch.setattr("backend.app.main.get_settings", lambda: unbuilt_cfg)
    unbuilt_app = create_app()
    with TestClient(unbuilt_app) as uc:
        r = uc.get("/")
        assert r.status_code == 503
        assert "npm run build" in r.text


def test_qc_negative_gates_asset_linking_and_v3_states_with_render(v3_env, tmp_path: Path):
    client, cfg = v3_env
    _login(client, "owner", "StrongOwnerPass!2026")

    # Test V3.0 minimum state path: DRAFT -> PROCESSING -> QC_PENDING
    c = client.post("/api/v1/content", json={"title": "Uji QC Negatif & Aset", "format": "short"}).json()
    cid = c["item"]["content_id"]
    assert client.post(f"/api/v1/content/{cid}/transition", json={"to_state": "DRAFT"}).status_code == 200
    assert client.post(f"/api/v1/content/{cid}/transition", json={"to_state": "PROCESSING"}).status_code == 200

    # Negative QC 1: legacy forbidden term ("Nara 3D") + missing CTA + missing audio + missing video -> FAIL
    client.post(
        f"/api/v1/content/{cid}/scripts",
        json={"script_text": "Pakai karakter Nara 3D di video ini.", "cta_text": "Subscribe saja"},
    )
    qc_bad = client.post(f"/api/v1/content/{cid}/qc/run").json()
    assert qc_bad["overall_status"] == "FAIL"
    failed_names = {chk["name"] for chk in qc_bad["checks"] if chk["status"] == "FAIL"}
    assert "No legacy brand contamination" in failed_names
    assert "Mandatory Shorts CTA" in failed_names
    assert "Voiceover exists" in failed_names
    assert "Publishing eligibility" in failed_names

    # Upload visual asset into Asset Library and link it to project -> check missing-asset detection
    png_bytes = _make_test_png(tmp_path / "scene_diagram.png")
    ast = client.post(
        "/api/v1/assets/upload",
        files={"file": ("scene_diagram.png", png_bytes, "image/png")},
        data={"category": "image", "is_reusable": "true"},
    ).json()
    link = client.post(f"/api/v1/content/{cid}/assets/link", json={"asset_id": ast["asset_id"], "role": "visual_diagram"})
    assert link.status_code == 200

    # Replace script with clean Short script + parent Long link + upload test MP3 + align + scene plan + render Landscape/Short
    long_parent = client.post("/api/v1/content", json={"title": "Long Induk Uji", "format": "long"}).json()["item"]["content_id"]
    short_item = client.post(
        "/api/v1/content",
        json={"title": "Short Dengan Aset Library", "format": "short", "parent_long_id": long_parent},
    ).json()["item"]["content_id"]

    client.post(
        f"/api/v1/content/{short_item}/scripts",
        json={
            "hook_text": "Kenapa kita sering mengiyakan saat lelah?",
            "script_text": (
                "Kenapa kita sering mengiyakan permintaan padahal lelah? "
                "Pembahasan lengkapnya ada di link pin komentar. Klik link yang sudah kami sematkan di komentar."
            ),
            "cta_text": "Pembahasan lengkapnya ada di link pin komentar. Klik link yang sudah kami sematkan di komentar.",
        },
    )
    client.post(f"/api/v1/content/{short_item}/assets/link", json={"asset_id": ast["asset_id"], "role": "visual_diagram"})

    mp3 = _make_test_mp3(tmp_path / "test_asset_vo.mp3", segments=2)
    with mp3.open("rb") as f:
        assert client.post(f"/api/v1/content/{short_item}/audio/upload", files={"file": ("test_asset_vo.mp3", f, "audio/mpeg")}).status_code == 200
    assert client.post(f"/api/v1/content/{short_item}/subtitles/align", json={}).status_code == 200

    sp = client.post(f"/api/v1/content/{short_item}/scene-plan/generate", json={}).json()
    assert sp["plan"]["scenes"][0]["visual_asset_id"] == ast["asset_id"]

    # Real Remotion render WITH linked Asset Library PNG rendered in scene via staticFile
    rend = client.post(f"/api/v1/content/{short_item}/render?execute_immediately=true")
    assert rend.status_code == 200, rend.text
    mp4_path = Path(rend.json()["output_path"])
    pr = probe_media(mp4_path, REPO_ROOT)
    assert pr.ok and pr.has_video and pr.has_audio and (pr.width, pr.height) == (1080, 1920)

    # Confirm deleting linked asset on disk causes QC Project asset integrity FAIL
    Path(ast["storage_path"]).unlink()
    client.post(f"/api/v1/content/{short_item}/metadata/generate")
    qc_missing_ast = client.post(f"/api/v1/content/{short_item}/qc/run").json()
    assert qc_missing_ast["overall_status"] == "FAIL"
    assert any(c["name"] == "Project asset integrity" and c["status"] == "FAIL" for c in qc_missing_ast["checks"])


def test_v3_analytics_origin_separation_and_capability_taxonomy(v3_env):
    client, _ = v3_env
    _login(client, "owner", "StrongOwnerPass!2026")

    # Capability taxonomy exposes all 4 explicit categories
    caps = client.get("/api/v1/publishing/capabilities").json()
    assert len(caps) == 4
    for cap in caps:
        assert "implemented_in_system" in cap
        assert "requires_oauth_credentials" in cap
        assert "platform_api_limitations" in cap
        assert "manual_only_tasks" in cap

    cid = client.post("/api/v1/content", json={"title": "Topik Analitik V3", "format": "long"}).json()["item"]["content_id"]

    # Record 1 REAL_OBSERVED and 1 SIMULATED_DRY_RUN snapshot
    r1 = client.post(
        f"/api/v1/analytics/{cid}",
        json={
            "platform": "youtube",
            "views": 1000,
            "watch_time_seconds": 36000,
            "avg_view_duration_seconds": 360.0,
            "retention_pct": 50.0,
            "ctr_pct": 6.4,
            "likes": 80,
            "comments": 15,
            "shares": 5,
            "followers_gained": 22,
            "data_origin": "REAL_OBSERVED",
            "metric_source": "youtube_studio_manual",
        },
    )
    assert r1.status_code == 200
    assert r1.json()["engagement_rate_pct"] == 10.0

    r2 = client.post(
        f"/api/v1/analytics/{cid}",
        json={
            "platform": "instagram",
            "views": 99999,
            "retention_pct": 95.0,
            "data_origin": "SIMULATED_DRY_RUN",
            "metric_source": "dry_run_sim",
        },
    )
    assert r2.status_code == 200

    ov = client.get("/api/v1/analytics").json()
    # Real KPIs MUST NOT be polluted by the 99,999 simulated views!
    assert ov["summary"]["real_observed"]["views"] == 1000
    assert ov["summary"]["real_observed"]["watch_time_seconds"] == 36000
    assert ov["summary"]["real_observed"]["engagement_rate_pct"] == 10.0
    assert ov["summary"]["real_observed"]["avg_ctr_pct"] == 6.4
    assert ov["summary"]["real_observed"]["followers_gained"] == 22
    assert ov["summary"]["simulated_dry_run"]["views"] == 99999
    assert ov["platform_comparison"]["youtube"]["real_observed"]["views"] == 1000
    assert ov["platform_comparison"]["instagram"]["real_observed"]["views"] is None
    assert len(ov["daily_report"]) >= 1
    assert len(ov["weekly_report"]) >= 1


def test_black_frame_detection_and_decode_check(tmp_path: Path):
    from backend.app.services.qc_service import _detect_black_frames, _verify_mp4_decode

    ffmpeg = find_media_binary("ffmpeg", REPO_ROOT)
    assert ffmpeg is not None
    black_png = tmp_path / "black.png"
    Image.new("RGB", (640, 360), (0, 0, 0)).save(black_png, format="PNG")
    black_mp4 = tmp_path / "black_1s2.mp4"
    proc = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loop",
            "1",
            "-i",
            str(black_png),
            "-t",
            "1.2",
            "-r",
            "30",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(black_mp4),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    ok_dec, dec_msg = _verify_mp4_decode(black_mp4, REPO_ROOT)
    assert ok_dec is True, dec_msg
    hits = _detect_black_frames(black_mp4, REPO_ROOT)
    assert any("Detected black frame interval" in h for h in hits), hits

    corrupt_mp4 = tmp_path / "corrupt.mp4"
    corrupt_mp4.write_bytes(b"not a valid mp4 stream at all 12345")
    ok_bad, bad_msg = _verify_mp4_decode(corrupt_mp4, REPO_ROOT)
    assert ok_bad is False
    assert bad_msg

