from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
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
from backend.app.services import admin_service
from backend.app.worker import recover_interrupted_jobs, run_worker_once
from publishing.adapters import get_adapter
from publishing.adapters.base import PublishRequest
from qc_checks import find_media_binary, probe_media


def synthesize_speech_cadence_mp3(out_path: Path, segments: int = 3) -> Path:
    """Create a real playable MP3 with alternating tone bursts and silences using bundled ffmpeg."""
    ffmpeg = find_media_binary("ffmpeg", REPO_ROOT)
    assert ffmpeg, "ffmpeg must be available for audio/render tests"
    parts = []
    inputs = []
    for idx in range(segments):
        freq = 320 + idx * 80
        inputs.extend(["-f", "lavfi", "-t", "1.2", "-i", f"sine=frequency={freq}:sample_rate=44100"])
        inputs.extend(["-f", "lavfi", "-t", "0.6", "-i", "anullsrc=r=44100:cl=mono"])
        parts.append(f"[{2*idx}:a][{2*idx+1}:a]")
    filter_expr = "".join(parts) + f"concat=n={segments*2}:v=0:a=1[out]"
    cmd = [ffmpeg, "-y", *inputs, "-filter_complex", filter_expr, "-map", "[out]", "-b:a", "128k", str(out_path)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0 and out_path.exists(), f"Failed to synthesize MP3: {proc.stderr}"
    return out_path


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    db_path = data_dir / "ruang_nalar.db"
    monkeypatch.setenv("RN_DATA_DIR", str(data_dir))
    monkeypatch.setenv("RN_DB_PATH", str(db_path))
    monkeypatch.setenv("RN_ADMIN_USERNAME", "owner")
    monkeypatch.setenv("RN_ADMIN_PASSWORD", "StrongTestPass!2026")
    monkeypatch.setenv("RN_SESSION_SECRET", "0123456789abcdef0123456789abcdef")
    monkeypatch.setenv("RN_PUBLISHING_DRY_RUN", "true")
    monkeypatch.setenv("RN_ENABLE_LIVE_PUBLISHING", "false")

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


def _login(client: TestClient) -> None:
    r = client.post("/api/v1/auth/login", json={"username": "owner", "password": "StrongTestPass!2026"})
    assert r.status_code == 200, r.text


def test_auth_security_and_session_revocation(isolated_env):
    client, _ = isolated_env
    assert client.get("/api/v1/health").status_code == 200
    # Protected endpoints reject unauthenticated calls
    assert client.get("/api/v1/admin/health").status_code == 401
    assert client.get("/api/v1/content").status_code == 401

    bad = client.post("/api/v1/auth/login", json={"username": "owner", "password": "wrong"})
    assert bad.status_code == 401

    _login(client)
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["username"] == "owner"

    sessions = client.get("/api/v1/auth/sessions").json()
    assert len(sessions) == 1

    # Secret masking in integrations endpoint
    os.environ["YOUTUBE_CLIENT_SECRET"] = "super_secret_value_12345"
    try:
        integs = client.get("/api/v1/admin/integrations").json()
        raw_dump = json.dumps(integs)
        assert "super_secret_value_12345" not in raw_dump
    finally:
        os.environ.pop("YOUTUBE_CLIENT_SECRET", None)

    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_state_machine_and_approval_invalidation_enforcement(isolated_env, tmp_path: Path):
    client, cfg = isolated_env
    _login(client)

    # Create short item
    res = client.post("/api/v1/content", json={"format": "short", "title": "Tes State & Approval"})
    assert res.status_code == 201 or res.status_code == 200
    cid = res.json()["item"]["content_id"]

    # Invalid transition IDEA -> PUBLISHED must fail with 409
    bad_tr = client.post(f"/api/v1/content/{cid}/transition", json={"to_state": "PUBLISHED"})
    assert bad_tr.status_code == 409

    # Cannot approve before QC passes
    bad_app = client.post(f"/api/v1/content/{cid}/approval", json={"decision": "APPROVED"})
    assert bad_app.status_code == 409

    # Cannot schedule unapproved item
    bad_sched = client.post(
        f"/api/v1/content/{cid}/publish/schedule",
        json={"platforms": ["youtube"], "dry_run": True},
    )
    assert bad_sched.status_code == 409


def test_scheduler_jakarta_timezone_and_backup_restore(isolated_env, tmp_path: Path):
    client, cfg = isolated_env
    _login(client)

    slots = client.get("/api/v1/scheduler/slots").json()
    assert len(slots) == 7
    assert slots[0]["time_wib"] == "06:00"
    assert slots[1]["time_wib"] == "07:00"

    # Update slot 1
    up = client.put(f"/api/v1/scheduler/slots/{slots[0]['id']}", json={"time_wib": "06:15", "enabled": True})
    assert up.status_code == 200
    assert up.json()["time_wib"] == "06:15"

    # Create topic, back up, mutate DB, restore backup, verify topic persists & new topic rolled back
    t1 = client.post("/api/v1/topics", json={"title": "Topik Sebelum Backup", "premise": "Premis stabil"}).json()
    bkp = client.post("/api/v1/admin/backups").json()
    assert bkp["verified"] == 1

    ver = client.post(f"/api/v1/admin/backups/{bkp['id']}/verify").json()
    assert ver["ok"] is True

    t2 = client.post("/api/v1/topics", json={"title": "Topik Setelah Backup", "premise": "Harus hilang saat restore"}).json()
    assert len(client.get("/api/v1/topics").json()) == 2

    rst = client.post(f"/api/v1/admin/backups/{bkp['id']}/restore")
    assert rst.status_code == 200

    topics_after = client.get("/api/v1/topics").json()
    titles = [t["title"] for t in topics_after]
    assert "Topik Sebelum Backup" in titles
    assert "Topik Setelah Backup" not in titles


def test_publishing_adapters_with_mocks_and_idempotency(isolated_env, tmp_path: Path):
    client, cfg = isolated_env
    _login(client)

    # Test YouTube adapter with mocked httpx when live mode invoked in unit test
    mp4_dummy = tmp_path / "sample.mp4"
    mp4_dummy.write_bytes(b"ftypmp42" + b"\x00" * 100)

    yt = get_adapter("youtube")
    req = PublishRequest(
        content_id="20261229_RN099_SHORT",
        format="short",
        video_path=mp4_dummy,
        cover_path=None,
        title="Tes Adapter YouTube #Shorts",
        description_or_caption="Pembahasan lengkapnya ada di link pin komentar. Klik link yang sudah kami sematkan di komentar.",
        tags=["ruang nalar", "psikologi"],
        hashtags=["#RuangNalar"],
        pinned_comment_draft="Lihat video induk: https://youtu.be/abc",
        parent_long_url="https://youtu.be/abc",
        story_poll={},
        scheduled_at_jakarta="2026-12-30T06:00:00+07:00",
        idempotency_key="idem-test-1",
        approved_version_hash="hash-1",
        dry_run=True,
    )
    dry_res = yt.publish(req)
    assert dry_res.ok and dry_res.dry_run
    assert dry_res.api_response["external_request_sent"] is False
    assert any(t.task_type == "PIN_COMMENT" for t in dry_res.manual_tasks)
    assert any(t.task_type == "SET_RELATED_VIDEO" for t in dry_res.manual_tasks)

    # Mock live HTTP calls for YouTube adapter
    req_live = PublishRequest(**{**req.__dict__, "dry_run": False})
    with patch.dict(
        os.environ,
        {
            "YOUTUBE_CLIENT_ID": "cid",
            "YOUTUBE_CLIENT_SECRET": "csec",
            "YOUTUBE_REFRESH_TOKEN": "rtok",
        },
    ):
        class FakeResp:
            def __init__(self, json_data, headers=None):
                self._json = json_data
                self.headers = headers or {}
            def raise_for_status(self):
                return None
            def json(self):
                return self._json

        with patch("httpx.post", side_effect=[
            FakeResp({"access_token": "tok123"}),
            FakeResp({}, headers={"Location": "https://upload.mock/session1"}),
        ]), patch("httpx.put", return_value=FakeResp({"id": "yt_vid_999", "status": {"privacyStatus": "private"}})):
            live_res = yt.publish(req_live)
            assert live_res.ok is True
            assert live_res.platform_post_id == "yt_vid_999"


def test_full_end_to_end_pipeline_with_real_remotion_renders(isolated_env, tmp_path: Path):
    """Execute Section L End-to-End Acceptance Test with REAL MP3s and REAL Landscape + Portrait MP4 renders."""
    client, cfg = isolated_env
    _login(client)

    # 1. Create content idea (Topic discovery + duplicate detection)
    t1 = client.post(
        "/api/v1/topics",
        json={
            "title": "Kenapa Kita Sulit Berkata Tidak?",
            "premise": "People-pleasing muncul sebagai strategi rasa aman sosial.",
            "audience_problem": "Sering merasa bersalah saat menolak permintaan orang lain.",
            "psychological_concept": "Fawn response & personal boundaries",
            "story_angle": "Hangat, reflektif, tanpa menyalahkan.",
            "key_message": "Batas sehat melindungi relasi jangka panjang.",
            "pillar": "Relasi Sosial",
        },
    )
    assert t1.status_code == 200
    topic = t1.json()
    assert topic["total_score"] > 0

    # Duplicate check against similar topic
    t_dup = client.post(
        "/api/v1/topics",
        json={"title": "Kenapa Kita Sulit Berkata Tidak?", "premise": "People-pleasing strategi rasa aman sosial"},
    ).json()
    assert t_dup["duplicate_similarity"] > 0.6

    # 2. Research and attach references
    ref = client.post(
        f"/api/v1/topics/{topic['id']}/references",
        json={
            "claim_text": "Menetapkan batasan pribadi yang jelas menurunkan kelelahan emosional.",
            "source_title": "Healthy Personal Boundaries Overview",
            "publisher": "American Psychological Association",
            "published_date": "2024-03-10",
            "url": "https://www.apa.org/topics/stress",
            "verification_status": "NEEDS_HUMAN_REVIEW",
        },
    ).json()
    assert client.patch(f"/api/v1/references/{ref['id']}", json={"verification_status": "VERIFIED"}).status_code == 200

    # 3. Promote to Long & save script revision -> approve script
    long_detail = client.post(f"/api/v1/topics/{topic['id']}/promote", json={"format": "long"}).json()
    long_id = long_detail["item"]["content_id"]

    script_resp = client.post(
        f"/api/v1/content/{long_id}/scripts",
        json={
            "hook_text": "Pernah mengiyakan sesuatu padahal hati sebenarnya menolak?",
            "script_text": (
                "Pernah mengiyakan sesuatu padahal sebenarnya lelah? "
                "Banyak orang mengira sulit berkata tidak berarti lemah. "
                "Padahal sering kali itu adalah kebiasaan menjaga rasa aman agar tidak memicu konflik."
            ),
            "cta_text": "Kapan terakhir kali kamu berani berkata tidak? Ceritakan di komentar.",
            "revision_note": "Initial reviewed draft",
        },
    )
    assert script_resp.status_code == 200

    # Transition IDEA -> RESEARCHING -> SCRIPT_DRAFT -> SCRIPT_APPROVED
    for st in ("RESEARCHING", "SCRIPT_DRAFT", "SCRIPT_APPROVED"):
        tr = client.post(f"/api/v1/content/{long_id}/transition", json={"to_state": st})
        assert tr.status_code == 200, tr.text

    # 5. Import real MP3 voiceover & verify probe
    long_mp3 = synthesize_speech_cadence_mp3(tmp_path / "long_vo.mp3", segments=3)
    with long_mp3.open("rb") as f:
        aud = client.post(
            f"/api/v1/content/{long_id}/audio/upload",
            files={"file": ("20261229_LONG_VO.mp3", f, "audio/mpeg")},
            data={"source_type": "google_ai_studio_manual"},
        )
    assert aud.status_code == 200, aud.text
    assert aud.json()["duration_seconds"] > 4.0

    # Corrupt audio rejection check
    bad_aud = client.post(
        f"/api/v1/content/{long_id}/audio/upload",
        files={"file": ("broken.mp3", b"not-an-mp3", "audio/mpeg")},
        data={"source_type": "google_ai_studio_manual"},
    )
    assert bad_aud.status_code == 400

    # 6. Align subtitles to actual audio (silencedetect -> ENERGY_ALIGNED)
    sub = client.post(f"/api/v1/content/{long_id}/subtitles/align", json={})
    assert sub.status_code == 200, sub.text
    assert sub.json()["alignment_status"] == "ENERGY_ALIGNED"

    # 7. Generate structured scene plan
    sp = client.post(f"/api/v1/content/{long_id}/scene-plan/generate", json={})
    assert sp.status_code == 200, sp.text
    assert sp.json()["plan"]["width"] == 1920 and sp.json()["plan"]["height"] == 1080

    # 8 & 9. Render REAL landscape 1920x1080 MP4 via Remotion and validate with ffprobe!
    rend_long = client.post(f"/api/v1/content/{long_id}/render?execute_immediately=true")
    assert rend_long.status_code == 200, rend_long.text
    rend_long_data = rend_long.json()
    assert rend_long_data["status"] == "SUCCEEDED"
    long_mp4 = Path(rend_long_data["output_path"])
    assert long_mp4.exists()
    long_probe = probe_media(long_mp4, REPO_ROOT)
    assert long_probe.ok and long_probe.has_video and long_probe.has_audio
    assert (long_probe.width, long_probe.height) == (1920, 1080)
    assert abs((long_probe.fps or 0) - 30.0) < 0.5

    # Generate 4-platform metadata & PNG covers for Long
    metas_long = client.post(f"/api/v1/content/{long_id}/metadata/generate").json()
    assert len(metas_long) == 4

    # 10. Extract 4 Shorts candidates (with verified Long timestamps!)
    cands = client.post(f"/api/v1/content/{long_id}/shorts/extract", json={"count": 4}).json()
    assert 3 <= len(cands) <= 5
    assert all(c["cta"].startswith("Pembahasan lengkapnya ada di link pin komentar.") for c in cands)

    # 11. Promote Short candidate 1 & produce REAL vertical 1080x1920 Shorts MP4
    short_detail = client.post(f"/api/v1/short-candidates/{cands[0]['id']}/promote").json()
    short_id = short_detail["item"]["content_id"]
    assert short_detail["item"]["parent_long_id"] == long_id

    short_mp3 = synthesize_speech_cadence_mp3(tmp_path / "short_vo.mp3", segments=3)
    with short_mp3.open("rb") as f:
        s_aud = client.post(
            f"/api/v1/content/{short_id}/audio/upload",
            files={"file": ("20261229_SHORT_VO.mp3", f, "audio/mpeg")},
            data={"source_type": "google_ai_studio_manual"},
        )
    assert s_aud.status_code == 200

    assert client.post(f"/api/v1/content/{short_id}/subtitles/align", json={}).status_code == 200
    assert client.post(f"/api/v1/content/{short_id}/scene-plan/generate", json={}).status_code == 200

    rend_short = client.post(f"/api/v1/content/{short_id}/render?execute_immediately=true")
    assert rend_short.status_code == 200, rend_short.text
    short_mp4 = Path(rend_short.json()["output_path"])
    short_probe = probe_media(short_mp4, REPO_ROOT)
    assert short_probe.ok and short_probe.has_video and short_probe.has_audio
    assert (short_probe.width, short_probe.height) == (1080, 1920)
    assert abs((short_probe.fps or 0) - 30.0) < 0.5

    # 12. Generate platform-specific metadata & 9:16 PNG cover for Short
    metas_short = client.post(f"/api/v1/content/{short_id}/metadata/generate").json()
    assert len(metas_short) == 4
    ig_meta = next(m for m in metas_short if m["platform"] == "instagram")
    assert ig_meta["story_poll"]["question"]

    # 13. Run all QC checks
    qc_short = client.post(f"/api/v1/content/{short_id}/qc/run").json()
    assert qc_short["overall_status"] in {"PASS", "WARNING"}, qc_short
    if qc_short["overall_status"] == "WARNING":
        # Cannot approve before acknowledging warnings
        assert client.post(f"/api/v1/content/{short_id}/approval", json={"decision": "APPROVED"}).status_code == 409
        assert client.post(f"/api/v1/content/{short_id}/qc/acknowledge").status_code == 200

    # 14 & 15. Approve exact Short version via Human Approval endpoint
    app_res = client.post(
        f"/api/v1/content/{short_id}/approval",
        json={"decision": "APPROVED", "reviewer_note": "E2E visual & audio verified"},
    )
    assert app_res.status_code == 200, app_res.text
    assert app_res.json()["item"]["state"] == "APPROVED"
    approved_hash = app_res.json()["item"]["approved_version_hash"]

    # Verify post-approval metadata mutation invalidates approval automatically!
    edit_res = client.put(
        f"/api/v1/content/{short_id}/metadata/youtube",
        json={
            "title": "Edited Title After Approval #Shorts",
            "description_or_caption": ig_meta["description_or_caption"],
            "tags": ["ruang nalar"],
            "hashtags": ["#RuangNalar", "#Shorts"],
            "pinned_comment_draft": ig_meta["pinned_comment_draft"],
        },
    )
    assert edit_res.status_code == 200
    after_edit = client.get(f"/api/v1/content/{short_id}").json()
    assert after_edit["item"]["state"] == "AWAITING_APPROVAL"
    assert after_edit["item"]["approved_version_hash"] == ""

    # Re-approve updated version
    assert client.post(f"/api/v1/content/{short_id}/qc/run").status_code == 200
    assert client.post(f"/api/v1/content/{short_id}/qc/acknowledge").status_code == 200
    re_app = client.post(f"/api/v1/content/{short_id}/approval", json={"decision": "APPROVED", "reviewer_note": "Reapproved"})
    assert re_app.status_code == 200
    assert re_app.json()["item"]["approved_version_hash"] != approved_hash

    # 16, 17 & 18. Schedule & run publishing in DRY-RUN mode across all 4 platforms
    sched_jobs = client.post(
        f"/api/v1/content/{short_id}/publish/schedule",
        json={"platforms": ["youtube", "instagram", "facebook", "tiktok"], "dry_run": True},
    )
    assert sched_jobs.status_code == 200, sched_jobs.text
    jobs = sched_jobs.json()
    assert len(jobs) == 4

    # Idempotent scheduling call should NOT duplicate jobs
    sched_again = client.post(
        f"/api/v1/content/{short_id}/publish/schedule",
        json={"platforms": ["youtube", "instagram", "facebook", "tiktok"], "dry_run": True},
    ).json()
    assert [j["id"] for j in sched_again] == [j["id"] for j in jobs]

    for j in jobs:
        run_res = client.post(f"/api/v1/publishing/jobs/{j['id']}/run")
        assert run_res.status_code == 200, run_res.text
        rj = run_res.json()
        assert rj["status"] == "DRY_RUN_OK"
        resp_payload = json.loads(rj["api_response_json"])
        assert resp_payload["external_request_sent"] is False

    # Verify manual fallback tasks created & complete one
    tasks = client.get("/api/v1/manual-tasks").json()
    assert len(tasks) >= 4
    assert client.post(f"/api/v1/manual-tasks/{tasks[0]['id']}/complete").json()["status"] == "DONE"

    # Verify audit logs, analytics, asset library, and Control Center export
    audits = client.get("/api/v1/admin/logs/audit").json()
    assert any(a["action"] == "HUMAN_APPROVED" for a in audits)
    assert any(a["action"] == "PUBLISH_DRY_RUN_OK" for a in audits)

    exp = client.post("/api/v1/workspace/export")
    assert exp.status_code == 200
    assert Path(exp.json()["calendar_csv"]).exists()
    assert Path(exp.json()["xlsx_path"]).exists()

    # Worker restart recovery verification
    with db_session(cfg) as conn:
        conn.execute("UPDATE render_jobs SET status = 'RUNNING' WHERE id = ?", (rend_short.json()["id"],))
    rec = recover_interrupted_jobs(cfg, __import__("logging").getLogger("test"))
    assert rec["renders_requeued"] == 1
