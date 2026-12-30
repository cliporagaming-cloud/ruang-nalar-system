from __future__ import annotations

import io
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "orchestrator"))

from backend.app.cloud_worker import execute_cloud_render_cycle
from backend.app.config import Settings
from backend.app.db.database import apply_migrations, init_db
from backend.app.deps import get_cfg
from backend.app.main import create_app
from backend.app.providers.compute import GitHubActionsDispatcher
from backend.app.providers.storage import S3CompatibleStorageProvider
from qc_checks import find_media_binary, probe_media


def _make_tone_mp3(path: Path, freq: int = 330, duration_s: float = 4.2) -> Path:
    ffmpeg = find_media_binary("ffmpeg", REPO_ROOT)
    assert ffmpeg
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-t",
        "1.8",
        "-i",
        f"sine=frequency={freq}:sample_rate=44100",
        "-f",
        "lavfi",
        "-t",
        "0.5",
        "-i",
        "anullsrc=r=44100:cl=mono",
        "-f",
        "lavfi",
        "-t",
        f"{max(1.2, duration_s - 2.3):.1f}",
        "-i",
        f"sine=frequency={freq + 80}:sample_rate=44100",
        "-filter_complex",
        "[0:a][1:a][2:a]concat=n=3:v=0:a=1[out]",
        "-map",
        "[out]",
        "-b:a",
        "128k",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0 and path.exists(), proc.stderr
    return path


def _login(client: TestClient, username: str, password: str):
    return client.post("/api/v1/auth/login", json={"username": username, "password": password})


@pytest.fixture()
def v31_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    cfg = Settings(
        data_dir=data_dir,
        db_path=data_dir / "ruang_nalar.db",
        remotion_dir=REPO_ROOT / "engine" / "remotion",
        admin_username="owner",
        admin_password="StrongOwnerPass!2026",
        session_secret="test-session-secret-v31-mobile-cloud-999",
        worker_shared_secret="test-worker-secret-v31-abc",
        zero_cost_policy=True,
        allow_paid_services=False,
        publishing_dry_run=True,
        enable_live_publishing=False,
        max_concurrent_renders=1,
        max_upload_mb=5,
        monthly_render_minutes_limit=100,
        storage_quota_mb=200,
        daily_publish_limit=10,
        render_max_attempts=2,
        login_rate_limit_per_min=5,
    )
    init_db(cfg)
    monkeypatch.setattr("backend.app.config.get_settings", lambda: cfg)
    monkeypatch.setattr("backend.app.main.get_settings", lambda: cfg)
    app = create_app()
    app.dependency_overrides[get_cfg] = lambda: cfg
    with TestClient(app) as client:
        yield client, cfg


def test_v31_migration_cloud_catalog_and_pwa_serving(v31_env, tmp_path: Path):
    client, _ = v31_env
    # Clean 001->002->003 migration verified on fresh DB
    db_fresh = tmp_path / "fresh_v31.db"
    c = sqlite3.connect(str(db_fresh))
    c.row_factory = sqlite3.Row
    applied = apply_migrations(c)
    assert applied == ["001_initial", "002_v3_enhancements", "003_v31_cloud_quota"]
    c.close()

    # PWA manifest, service worker, SVG icons, and /renders deep route serve 200 cleanly
    assert client.get("/").status_code == 200
    assert client.get("/renders").status_code == 200
    man = client.get("/manifest.webmanifest")
    assert man.status_code == 200
    assert "RUANG NALAR" in man.text
    sw = client.get("/sw.js")
    assert sw.status_code == 200
    ico = client.get("/icons/icon-192.svg")
    assert ico.status_code == 200
    idx = client.get("/")
    assert 'name="viewport"' in idx.text

    # Login and inspect cloud catalog
    assert _login(client, "owner", "StrongOwnerPass!2026").status_code == 200
    cloud = client.get("/api/v1/cloud/providers").json()
    by_id = {x["id"]: x for x in cloud["catalog"]}
    assert by_id["github_actions_runner"]["rp0_without_card"] is True
    assert by_id["neon_postgres_free"]["rp0_without_card"] is True
    assert by_id["backblaze_b2_free"]["rp0_without_card"] is True
    # Honest documentation check: Oracle requires credit card verification
    assert by_id["oracle_cloud_always_free"]["requires_credit_card"] is True
    assert by_id["oracle_cloud_always_free"]["rp0_without_card"] is False


def test_security_login_rate_limit_and_upload_size_quota(v31_env):
    client, _ = v31_env
    # Exceed login_rate_limit_per_min=5 -> 6th attempt gets 429 Too Many Requests
    for _ in range(5):
        r = _login(client, "attacker", "wrong-password-123")
        assert r.status_code == 401
    blocked = _login(client, "attacker", "wrong-password-123")
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers

    # Legitimate owner logs in cleanly (separate username bucket)
    assert _login(client, "owner", "StrongOwnerPass!2026").status_code == 200

    # Upload larger than max_upload_mb=5 -> rejected with 413 Payload Too Large
    oversized = b"\x00" * (6 * 1024 * 1024)
    up = client.post(
        "/api/v1/assets/upload",
        files={"file": ("too_big.png", oversized, "image/png")},
        data={"category": "image", "is_reusable": "true"},
    )
    assert up.status_code == 413


def test_render_cancel_retry_limit_and_quota_exhaustion_auto_pause(v31_env):
    client, _ = v31_env
    assert _login(client, "owner", "StrongOwnerPass!2026").status_code == 200

    c = client.post("/api/v1/content", json={"title": "Uji Cancel Retry & Kuota", "format": "short"}).json()
    cid = c["item"]["content_id"]
    client.post(f"/api/v1/content/{cid}/scene-plan/generate", json={})

    # Enqueue and cancel job
    j1 = client.post(f"/api/v1/content/{cid}/render?execute_immediately=false&worker_mode=cloud_worker").json()
    assert j1["status"] == "QUEUED"
    c1 = client.post(f"/api/v1/renders/{j1['id']}/cancel").json()
    assert c1["status"] == "CANCELLED"

    # Simulate failed attempts on job 1: retry works once (0 -> queued), simulate worker fail x2 -> bounded at max_attempts=2
    r1 = client.post(f"/api/v1/renders/{j1['id']}/retry").json()
    assert r1["status"] == "QUEUED"
    client.post("/api/v1/worker/claim-render", json={"worker_id": "cw-test", "provider": "cloud_worker", "job_id": j1["id"]})
    client.post(f"/api/v1/worker/render/{j1['id']}/fail", json={"worker_id": "cw-test", "error_message": "Simulated fail #1"})
    r2 = client.post(f"/api/v1/renders/{j1['id']}/retry").json()
    assert r2["status"] == "QUEUED"
    client.post("/api/v1/worker/claim-render", json={"worker_id": "cw-test", "provider": "cloud_worker", "job_id": j1["id"]})
    client.post(f"/api/v1/worker/render/{j1['id']}/fail", json={"worker_id": "cw-test", "error_message": "Simulated fail #2"})
    # Third retry blocked by max_attempts=2
    r3 = client.post(f"/api/v1/renders/{j1['id']}/retry")
    assert r3.status_code == 400

    # Queue new render j2 then simulate quota exhaustion (100+ minutes used) -> auto-paused WITHOUT billing
    j2 = client.post(f"/api/v1/content/{cid}/render?execute_immediately=false").json()
    assert j2["status"] == "QUEUED"

    # Attempt enabling paid services must fail cleanly
    assert client.put("/api/v1/quota/limits", json={"allow_paid_services": True}).status_code == 400

    sim = client.post("/api/v1/quota/simulate", json={"add_render_minutes": 105.0}).json()
    assert sim["quota_paused"] is True
    assert sim["billing_status"] == "DISABLED_RP0_ONLY"

    # Verify j2 auto-transitioned to PAUSED_QUOTA & new render/upload blocked with 429
    j2_after = client.get(f"/api/v1/renders/{j2['id']}").json()
    assert j2_after["status"] == "PAUSED_QUOTA"
    blocked_render = client.post(f"/api/v1/content/{cid}/render?execute_immediately=false")
    assert blocked_render.status_code == 429

    # Raise free limit or resume -> job j2 resumes back to QUEUED
    assert client.put("/api/v1/quota/limits", json={"monthly_render_minutes_limit": 300}).status_code == 200
    res = client.post("/api/v1/quota/resume").json()
    assert res["quota_paused"] is False
    j2_resumed = client.get(f"/api/v1/renders/{j2['id']}").json()
    assert j2_resumed["status"] == "QUEUED"


def test_remote_cloud_worker_protocol_audio_mixing_and_download_real_render(v31_env, tmp_path: Path):
    client, cfg = v31_env
    assert _login(client, "owner", "StrongOwnerPass!2026").status_code == 200

    # Upload background ambient music track to Asset Library
    bg_mp3 = _make_tone_mp3(tmp_path / "ambient_music.mp3", freq=220, duration_s=4.5)
    with bg_mp3.open("rb") as f:
        bg_res = client.post(
            "/api/v1/assets/upload",
            files={"file": ("ambient_music.mp3", f, "audio/mpeg")},
            data={"category": "audio", "is_reusable": "true"},
        )
    assert bg_res.status_code == 200
    bg_asset_id = bg_res.json()["asset_id"]

    # Create Short project, script, voiceover, subtitles, scene plan, and apply Audio Mix!
    long_parent = client.post("/api/v1/content", json={"title": "Parent Long Cloud V3.1", "format": "long"}).json()["item"]["content_id"]
    short_cid = client.post(
        "/api/v1/content",
        json={"title": "Short Audio Mix Cloud Render", "format": "short", "parent_long_id": long_parent},
    ).json()["item"]["content_id"]

    client.post(
        f"/api/v1/content/{short_cid}/scripts",
        json={
            "hook_text": "Kenapa jeda 5 detik mengubah keputusan?",
            "script_text": (
                "Jeda singkat memberi korteks prefrontal ruang untuk menimbang ulang. "
                "Pembahasan lengkapnya ada di link pin komentar. Klik link yang sudah kami sematkan di komentar."
            ),
            "cta_text": "Pembahasan lengkapnya ada di link pin komentar. Klik link yang sudah kami sematkan di komentar.",
        },
    )
    vo_mp3 = _make_tone_mp3(tmp_path / "vo_short.mp3", freq=440, duration_s=4.0)
    with vo_mp3.open("rb") as f:
        assert client.post(f"/api/v1/content/{short_cid}/audio/upload", files={"file": ("vo_short.mp3", f, "audio/mpeg")}).status_code == 200

    assert client.post(f"/api/v1/content/{short_cid}/subtitles/align", json={}).status_code == 200
    assert client.post(f"/api/v1/content/{short_cid}/scene-plan/generate", json={}).status_code == 200

    mix = client.put(
        f"/api/v1/content/{short_cid}/audio/mix",
        json={"voice_gain": 1.0, "bg_music_gain": 0.12, "bg_music_asset_id": bg_asset_id},
    )
    assert mix.status_code == 200, mix.text
    assert mix.json()["plan"]["bg_music_asset_id"] == bg_asset_id
    assert mix.json()["plan"]["bgMusicGain"] == 0.12

    # Queue render targeted to remote cloud worker (NOT executed synchronously by web endpoint)
    queued = client.post(f"/api/v1/content/{short_cid}/render?execute_immediately=false&worker_mode=cloud_worker")
    assert queued.status_code == 200
    job_id = queued.json()["id"]
    assert queued.json()["status"] == "QUEUED"

    # Execute actual remote HTTP cloud worker cycle authenticated strictly via X-RN-Worker-Secret against ASGI app!
    with TestClient(client.app) as worker_http:
        res = execute_cloud_render_cycle(
            api_base="http://testserver",
            remotion_dir=cfg.remotion_dir,
            worker_id="gh-runner-test-01",
            provider="github_actions",
            worker_secret="test-worker-secret-v31-abc",
            target_job_id=job_id,
            client=worker_http,
        )
    assert res["claimed"] is True and res["ok"] is True, res

    # Verify completed job + probe MP4 + Android attachment Download endpoint + Worker Roster
    final_job = client.get(f"/api/v1/renders/{job_id}").json()
    assert final_job["status"] == "SUCCEEDED"
    assert final_job["worker_id"] == "gh-runner-test-01"
    out_mp4 = Path(final_job["output_path"])
    pr = probe_media(out_mp4, REPO_ROOT)
    assert pr.ok and pr.has_video and pr.has_audio and (pr.width, pr.height) == (1080, 1920)

    dl = client.get(f"/api/v1/assets/{final_job['output_asset_id']}/file?download=true")
    assert dl.status_code == 200
    assert "attachment" in dl.headers.get("content-disposition", "")
    assert len(dl.content) > 10_000

    workers = client.get("/api/v1/worker/list").json()
    assert any(w["worker_id"] == "gh-runner-test-01" and w["status"] == "ONLINE" for w in workers)


def test_s3_compatible_storage_and_github_dispatch_with_mocks(tmp_path: Path):
    stored_objects: dict[str, bytes] = {}
    dispatch_calls: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if "api.github.com" in str(request.url):
            dispatch_calls.append({"url": str(request.url), "auth": request.headers.get("authorization", "")})
            return httpx.Response(204)
        if request.method == "PUT":
            assert "AWS4-HMAC-SHA256" in request.headers.get("authorization", "")
            stored_objects[request.url.path] = request.content
            return httpx.Response(200)
        if request.method == "GET":
            blob = stored_objects.get(request.url.path)
            if blob is None:
                return httpx.Response(404)
            return httpx.Response(200, content=blob)
        return httpx.Response(405)

    cfg = Settings(
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data" / "ruang_nalar.db",
        storage_provider="s3_compatible",
        s3_endpoint_url="https://s3.us-west-004.backblazeb2.com",
        s3_region="us-west-004",
        s3_bucket="ruang-nalar-free-test",
        s3_access_key_id="b2-key-id",
        s3_secret_access_key="b2-secret-key",
        github_actions_repo="ruangnalar/ruang-nalar-system",
        github_actions_workflow="cloud-render-worker.yml",
        github_actions_token="mock_actions_token_for_unit_test",
    )
    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    s3 = S3CompatibleStorageProvider(cfg, client=mock_client)
    meta = s3.put_bytes("audio", "sample.mp3", b"ID3TEST", content_type="audio/mpeg")
    assert meta["storage_backend"] == "s3_compatible"
    assert "/ruang-nalar-free-test/ruang-nalar/audio/sample.mp3" in stored_objects
    # Delete local cache to prove S3 GET fallback works
    Path(meta["storage_path"]).unlink()
    assert s3.get_bytes(meta["storage_path"], meta["storage_key"]) == b"ID3TEST"

    disp = GitHubActionsDispatcher(cfg, client=mock_client).dispatch_render(42, "https://rn.example.com")
    assert disp["dispatched"] is True
    assert len(dispatch_calls) == 1
