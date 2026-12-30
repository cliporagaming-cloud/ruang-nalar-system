from __future__ import annotations

import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from ..config import Settings
from ..db.database import utc_now_iso
from ..providers.compute import GitHubActionsDispatcher
from ..providers.storage import get_storage_provider
from .asset_service import register_existing_path_asset, register_file_asset
from .audit_service import record_audit, record_error
from .content_service import (
    get_content_detail,
    invalidate_approval_if_needed,
    recompute_version_hash,
    transition_content_state,
)
from .notification_service import queue_notification
from .quota_service import (
    check_concurrency_slot_available,
    check_render_enqueue_allowed,
    get_effective_limits,
    record_render_consumption,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "orchestrator"))
from qc_checks import find_media_binary, probe_media


def _stage_bg_music(
    conn: sqlite3.Connection,
    detail: dict[str, Any],
    plan: dict[str, Any],
    staging_dir: Path,
    staged_files: list[Path],
    content_id: str,
) -> dict[str, Any]:
    bg_asset_id = plan.get("bg_music_asset_id")
    if not bg_asset_id:
        for pa in detail.get("project_assets", []):
            if pa.get("role") == "bg_music" and not pa.get("is_missing"):
                bg_asset_id = pa["asset_id"]
                break
    if bg_asset_id:
        row_bg = conn.execute(
            "SELECT asset_id, filename, storage_path, is_missing FROM assets WHERE asset_id = ?",
            (bg_asset_id,),
        ).fetchone()
        if row_bg and not row_bg["is_missing"] and Path(row_bg["storage_path"]).exists():
            src_bg = Path(row_bg["storage_path"])
            staged_bg_name = f"{content_id}_{bg_asset_id}_{src_bg.name}"
            staged_bg_dst = staging_dir / staged_bg_name
            shutil.copy2(src_bg, staged_bg_dst)
            staged_files.append(staged_bg_dst)
            plan["bg_music_asset_id"] = bg_asset_id
            plan["bgMusicFile"] = f"render_staging/{staged_bg_name}"
            plan.setdefault("voiceGain", 1.0)
            plan.setdefault("bgMusicGain", 0.14)
    return plan


def enqueue_render_job(
    conn: sqlite3.Connection,
    content_id: str,
    actor: str = "owner",
    settings: Settings | None = None,
    worker_mode: str | None = None,
    trigger_cloud: bool = False,
    backend_public_url: str = "",
) -> dict[str, Any]:
    detail = get_content_detail(conn, content_id)
    item = detail["item"]
    if not detail["latest_scene_plan"]:
        raise ValueError(f"Cannot queue render: no scene_plan exists for {content_id}")

    if settings is not None:
        check_render_enqueue_allowed(conn, settings)
        limits = get_effective_limits(conn, settings)
        max_attempts = limits["render_max_attempts"]
        mode = (worker_mode or settings.compute_provider or "local").strip().lower()
    else:
        max_attempts = 2
        mode = (worker_mode or "local").strip().lower()

    if mode not in {"local", "cloud_worker", "github_actions", "auto"}:
        mode = "local"

    composition = "RNLong" if item["format"] == "long" else "RNShort"
    now = utc_now_iso()
    cur = conn.execute(
        "INSERT INTO render_jobs (content_id, composition, status, progress_pct, worker_mode, max_attempts, created_at) "
        "VALUES (?, ?, 'QUEUED', 0, ?, ?, ?)",
        (content_id, composition, mode, max_attempts, now),
    )
    job_id = int(cur.lastrowid)

    cur_st = item["state"]
    if cur_st == "IDEA":
        transition_content_state(conn, content_id, "RESEARCHING", actor, "Auto-advance on render")
        cur_st = "RESEARCHING"
    if cur_st in {"RESEARCHING", "RESEARCH_REVIEW"}:
        transition_content_state(conn, content_id, "SCRIPT_DRAFT", actor, "Auto-advance on render")
        cur_st = "SCRIPT_DRAFT"
    if cur_st == "SCRIPT_DRAFT":
        transition_content_state(conn, content_id, "SCRIPT_APPROVED", actor, "Auto-advance on render")
        cur_st = "SCRIPT_APPROVED"
    if cur_st == "SCRIPT_APPROVED":
        transition_content_state(conn, content_id, "PRODUCTION_READY", actor, "Queued for render")
        cur_st = "PRODUCTION_READY"
    if cur_st in {"PRODUCTION_READY", "QC_FAILED", "DRAFT", "PROCESSING"}:
        transition_content_state(conn, content_id, "RENDERING", actor, f"Render job #{job_id} queued")

    dispatch_info: dict[str, Any] | None = None
    if trigger_cloud and settings is not None and mode == "github_actions":
        dispatch_info = GitHubActionsDispatcher(settings).dispatch_render(job_id, backend_public_url)

    record_audit(
        conn,
        actor,
        "RENDER_QUEUED",
        "render_job",
        str(job_id),
        {"content_id": content_id, "composition": composition, "worker_mode": mode, "cloud_dispatch": dispatch_info},
    )
    job_dict = dict(conn.execute("SELECT * FROM render_jobs WHERE id = ?", (job_id,)).fetchone())
    if dispatch_info is not None:
        job_dict["cloud_dispatch"] = dispatch_info
    return job_dict


def _finalize_succeeded_render(
    conn: sqlite3.Connection,
    settings: Settings,
    job_id: int,
    content_id: str,
    composition: str,
    out_mp4: Path,
    asset: dict[str, Any],
    probe: Any,
    elapsed_seconds: float,
    actor: str,
) -> dict[str, Any]:
    fin = utc_now_iso()
    conn.execute(
        "UPDATE render_jobs SET status = 'SUCCEEDED', progress_pct = 100, pid = NULL, output_asset_id = ?, "
        "output_path = ?, probe_json = ?, duration_rendered_seconds = ?, finished_at = ?, heartbeat_at = ? WHERE id = ?",
        (asset["asset_id"], str(out_mp4), json.dumps(probe.__dict__), round(elapsed_seconds, 2), fin, fin, job_id),
    )
    conn.execute(
        "UPDATE content_items SET actual_video_duration_seconds = ?, updated_at = ? WHERE content_id = ?",
        (probe.duration_seconds, fin, content_id),
    )
    item = conn.execute("SELECT state FROM content_items WHERE content_id = ?", (content_id,)).fetchone()
    if item and item["state"] in {"RENDERING", "PRODUCTION_READY", "PROCESSING"}:
        transition_content_state(conn, content_id, "QC_PENDING", actor, f"Render job #{job_id} completed")

    invalidate_approval_if_needed(conn, content_id, actor, "New render completed after approval")
    recompute_version_hash(conn, content_id)
    record_render_consumption(conn, settings, elapsed_seconds, actor=actor)
    record_audit(
        conn,
        actor,
        "RENDER_SUCCEEDED",
        "render_job",
        str(job_id),
        {"output": str(out_mp4), "duration": probe.duration_seconds, "elapsed_seconds": round(elapsed_seconds, 2)},
    )
    queue_notification(
        conn,
        "render_completed",
        f"Render selesai: {content_id}",
        f"Video {composition} selesai dirender ({probe.width}x{probe.height}, {probe.duration_seconds:.1f}s).",
        severity="INFO",
        dispatch_now=False,
    )
    return dict(conn.execute("SELECT * FROM render_jobs WHERE id = ?", (job_id,)).fetchone())


def execute_render_job(conn: sqlite3.Connection, settings: Settings, job_id: int, actor: str = "worker") -> dict[str, Any]:
    job = conn.execute("SELECT * FROM render_jobs WHERE id = ?", (job_id,)).fetchone()
    if not job:
        raise KeyError(f"Render job {job_id} not found")
    if job["status"] == "CANCELLED" or job["cancel_requested"]:
        raise RuntimeError(f"Render job #{job_id} was cancelled before starting.")

    check_render_enqueue_allowed(conn, settings)
    slot_ok, running_cnt, cap = check_concurrency_slot_available(conn, settings)
    if not slot_ok:
        raise RuntimeError(f"Concurrency limit reached ({running_cnt}/{cap} active renders). Wait for slot.")

    content_id = job["content_id"]
    composition = job["composition"]
    detail = get_content_detail(conn, content_id)
    sp = detail["latest_scene_plan"]
    if not sp:
        raise ValueError(f"Missing scene plan for {content_id}")

    remotion_dir = settings.remotion_dir
    remotion_bin = remotion_dir / "node_modules" / ".bin" / "remotion"
    if not remotion_bin.exists():
        msg = "Remotion dependencies not installed in engine/remotion/node_modules"
        conn.execute(
            "UPDATE render_jobs SET status = 'FAILED', attempts = attempts + 1, error_message = ?, finished_at = ? WHERE id = ?",
            (msg, utc_now_iso(), job_id),
        )
        record_error(conn, "render", msg, context={"job_id": job_id, "content_id": content_id})
        raise RuntimeError(msg)

    settings.ensure_dirs()
    now = utc_now_iso()
    conn.execute(
        "UPDATE render_jobs SET status = 'RUNNING', progress_pct = 5, attempts = attempts + 1, "
        "worker_id = COALESCE(NULLIF(worker_id, ''), 'local-worker'), started_at = ?, heartbeat_at = ?, error_message = '' WHERE id = ?",
        (now, now, job_id),
    )
    conn.commit()

    plan = dict(sp["plan"])
    if detail["latest_subtitle"]:
        plan["subtitles"] = json.loads(detail["latest_subtitle"]["segments_json"] or "[]")

    staged_files: list[Path] = []
    staging_dir = remotion_dir / "public" / "render_staging"
    staging_dir.mkdir(parents=True, exist_ok=True)

    if detail["latest_audio"] and Path(detail["latest_audio"]["storage_path"]).exists():
        audio_src_path = Path(detail["latest_audio"]["storage_path"])
        staged_name = f"{content_id}_{audio_src_path.name}"
        staged_dst = staging_dir / staged_name
        shutil.copy2(audio_src_path, staged_dst)
        staged_files.append(staged_dst)
        plan["audioFile"] = f"render_staging/{staged_name}"
        plan.setdefault("voiceGain", 1.0)

    _stage_bg_music(conn, detail, plan, staging_dir, staged_files, content_id)

    project_assets_map = {a["asset_id"]: a for a in detail.get("project_assets", [])}
    for sc in plan.get("scenes", []):
        aid = sc.get("visual_asset_id")
        if aid:
            row_ast = project_assets_map.get(aid) or conn.execute(
                "SELECT asset_id, filename, storage_path, is_missing FROM assets WHERE asset_id = ?", (aid,)
            ).fetchone()
            if row_ast and Path(row_ast["storage_path"]).exists():
                src_vis = Path(row_ast["storage_path"])
                staged_vis_name = f"{content_id}_{aid}_{src_vis.name}"
                staged_vis_dst = staging_dir / staged_vis_name
                shutil.copy2(src_vis, staged_vis_dst)
                staged_files.append(staged_vis_dst)
                sc["visual_asset_file"] = f"render_staging/{staged_vis_name}"

    props_file = settings.renders_dir / f"{content_id}_job_{job_id}_props.json"
    out_mp4 = settings.renders_dir / f"{content_id}_{composition.lower()}_job{job_id}.mp4"
    props_file.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")

    cmd = [
        str(remotion_bin),
        "render",
        "src/index.ts",
        composition,
        str(out_mp4),
        f"--props={props_file}",
        "--codec=h264",
        "--audio-codec=aac",
        f"--concurrency={max(1, settings.render_concurrency)}",
        "--log=info",
    ]
    chrome_exe = os.getenv("RN_CHROME_EXECUTABLE") or shutil.which("google-chrome") or shutil.which("chromium")
    if chrome_exe:
        cmd.append(f"--browser-executable={chrome_exe}")

    t_start = time.monotonic()
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(remotion_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        conn.execute("UPDATE render_jobs SET pid = ? WHERE id = ?", (proc.pid, job_id))
        conn.commit()

        tail_lines: list[str] = []
        assert proc.stdout is not None
        for line in proc.stdout:
            tail_lines.append(line.rstrip())
            if len(tail_lines) > 40:
                tail_lines.pop(0)
            chk = conn.execute("SELECT cancel_requested FROM render_jobs WHERE id = ?", (job_id,)).fetchone()
            if chk and chk["cancel_requested"]:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                conn.execute(
                    "UPDATE render_jobs SET status = 'CANCELLED', pid = NULL, error_message = 'Cancelled by user', finished_at = ? WHERE id = ?",
                    (utc_now_iso(), job_id),
                )
                record_audit(conn, actor, "RENDER_CANCELLED", "render_job", str(job_id), {"content_id": content_id})
                return dict(conn.execute("SELECT * FROM render_jobs WHERE id = ?", (job_id,)).fetchone())

            m = re.search(r"(\d{1,3})%", line)
            if m:
                pct = min(95, max(5, int(m.group(1))))
                conn.execute(
                    "UPDATE render_jobs SET progress_pct = ?, heartbeat_at = ? WHERE id = ?",
                    (pct, utc_now_iso(), job_id),
                )
                conn.commit()
        ret = proc.wait(timeout=max(120, settings.render_timeout_seconds))
        elapsed = time.monotonic() - t_start
        if ret != 0 or not out_mp4.exists():
            raise RuntimeError(f"Remotion render exited {ret}: " + " | ".join(tail_lines[-8:]))

        probe = probe_media(out_mp4, settings.repo_root)
        if not probe.ok or not probe.has_video:
            raise RuntimeError(f"Rendered MP4 invalid: {probe.error}")

        storage = get_storage_provider(settings)
        if storage.name == "s3_compatible" and settings.s3_endpoint_url.strip():
            asset = register_file_asset(
                conn,
                settings,
                filename=out_mp4.name,
                raw_bytes=out_mp4.read_bytes(),
                category="video",
                content_id=content_id,
                role="final_video",
                metadata=probe.__dict__,
                actor=actor,
                enforce_quota=False,
            )
        else:
            asset = register_existing_path_asset(
                conn,
                out_mp4,
                category="video",
                content_id=content_id,
                role="final_video",
                metadata=probe.__dict__,
                actor=actor,
            )

        return _finalize_succeeded_render(conn, settings, job_id, content_id, composition, out_mp4, asset, probe, elapsed, actor)

    except Exception as exc:
        err_msg = str(exc)
        elapsed = time.monotonic() - t_start
        conn.execute(
            "UPDATE render_jobs SET status = 'FAILED', pid = NULL, error_message = ?, duration_rendered_seconds = ?, finished_at = ? WHERE id = ?",
            (err_msg, round(elapsed, 2), utc_now_iso(), job_id),
        )
        item = conn.execute("SELECT state FROM content_items WHERE content_id = ?", (content_id,)).fetchone()
        if item and item["state"] == "RENDERING":
            transition_content_state(conn, content_id, "QC_FAILED", actor, f"Render job #{job_id} failed")
        record_error(conn, "render", err_msg, context={"job_id": job_id, "content_id": content_id})
        queue_notification(
            conn,
            "system_error",
            f"Render gagal: {content_id}",
            err_msg,
            severity="ERROR",
            dispatch_now=False,
        )
        raise
    finally:
        for staged_file in staged_files:
            staged_file.unlink(missing_ok=True)


def cancel_render_job(conn: sqlite3.Connection, job_id: int, actor: str = "owner") -> dict[str, Any]:
    job = conn.execute("SELECT * FROM render_jobs WHERE id = ?", (job_id,)).fetchone()
    if not job:
        raise KeyError(f"Render job {job_id} not found")
    if job["status"] in {"SUCCEEDED", "CANCELLED"}:
        return dict(job)
    now = utc_now_iso()
    if job["status"] in {"QUEUED", "PAUSED_QUOTA", "FAILED"}:
        conn.execute(
            "UPDATE render_jobs SET status = 'CANCELLED', cancel_requested = 1, pid = NULL, error_message = 'Cancelled by user', finished_at = ? WHERE id = ?",
            (now, job_id),
        )
    else:
        # Running local or remote worker job: mark cancel_requested and try stopping local pid cleanly
        conn.execute(
            "UPDATE render_jobs SET cancel_requested = 1, error_message = 'Cancellation requested', heartbeat_at = ? WHERE id = ?",
            (now, job_id),
        )
        if job["pid"]:
            try:
                os.kill(int(job["pid"]), signal.SIGTERM)
            except OSError:
                pass
            conn.execute(
                "UPDATE render_jobs SET status = 'CANCELLED', pid = NULL, finished_at = ? WHERE id = ?",
                (now, job_id),
            )
    record_audit(conn, actor, "RENDER_CANCELLED", "render_job", str(job_id), {"previous_status": job["status"]})
    return dict(conn.execute("SELECT * FROM render_jobs WHERE id = ?", (job_id,)).fetchone())


def retry_render_job(conn: sqlite3.Connection, settings: Settings, job_id: int, actor: str = "owner") -> dict[str, Any]:
    job = conn.execute("SELECT * FROM render_jobs WHERE id = ?", (job_id,)).fetchone()
    if not job:
        raise KeyError(f"Render job {job_id} not found")
    if job["status"] not in {"FAILED", "CANCELLED", "PAUSED_QUOTA"}:
        raise ValueError(f"Only FAILED, CANCELLED, or PAUSED_QUOTA render jobs can be retried (current: {job['status']}).")
    if int(job["attempts"]) >= int(job["max_attempts"]):
        raise ValueError(
            f"Batas retry render tercapai ({job['attempts']}/{job['max_attempts']}). Buat render job baru atau naikkan RN_RENDER_MAX_ATTEMPTS."
        )
    check_render_enqueue_allowed(conn, settings)
    now = utc_now_iso()
    conn.execute(
        "UPDATE render_jobs SET status = 'QUEUED', progress_pct = 0, cancel_requested = 0, pid = NULL, "
        "error_message = '', finished_at = NULL, heartbeat_at = ? WHERE id = ?",
        (now, job_id),
    )
    item = conn.execute("SELECT state FROM content_items WHERE content_id = ?", (job["content_id"],)).fetchone()
    if item and item["state"] == "QC_FAILED":
        transition_content_state(conn, job["content_id"], "RENDERING", actor, f"Retrying render job #{job_id}")
    record_audit(conn, actor, "RENDER_RETRIED", "render_job", str(job_id), {"attempts": job["attempts"]})
    return dict(conn.execute("SELECT * FROM render_jobs WHERE id = ?", (job_id,)).fetchone())


# ==============================================================================
# Remote Cloud Worker Protocol (Poll / Claim / Progress / Complete)
# ==============================================================================

def register_cloud_worker(
    conn: sqlite3.Connection,
    worker_id: str,
    display_name: str,
    provider: str = "cloud_worker",
    status: str = "ONLINE",
    max_concurrent: int = 1,
    capabilities: dict[str, Any] | None = None,
) -> dict[str, Any]:
    now = utc_now_iso()
    conn.execute(
        "INSERT INTO cloud_workers (worker_id, display_name, provider, status, max_concurrent, capabilities_json, last_heartbeat_at, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(worker_id) DO UPDATE SET display_name = excluded.display_name, provider = excluded.provider, "
        "status = excluded.status, max_concurrent = excluded.max_concurrent, capabilities_json = excluded.capabilities_json, last_heartbeat_at = excluded.last_heartbeat_at",
        (
            worker_id.strip(),
            display_name.strip() or worker_id.strip(),
            provider.strip(),
            status if status in {"ONLINE", "BUSY", "OFFLINE", "PAUSED"} else "ONLINE",
            max(1, int(max_concurrent)),
            json.dumps(capabilities or {}, ensure_ascii=False),
            now,
            now,
        ),
    )
    row = dict(conn.execute("SELECT * FROM cloud_workers WHERE worker_id = ?", (worker_id.strip(),)).fetchone())
    row["capabilities"] = json.loads(row.pop("capabilities_json") or "{}")
    return row


def list_cloud_workers(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM cloud_workers ORDER BY last_heartbeat_at DESC").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["capabilities"] = json.loads(d.pop("capabilities_json") or "{}")
        out.append(d)
    return out


def claim_render_job(
    conn: sqlite3.Connection,
    settings: Settings,
    worker_id: str,
    worker_mode: str = "cloud_worker",
    target_job_id: int | None = None,
) -> dict[str, Any] | None:
    check_render_enqueue_allowed(conn, settings)
    slot_ok, running_cnt, cap = check_concurrency_slot_available(conn, settings)
    if not slot_ok:
        return None

    register_cloud_worker(conn, worker_id, worker_id, provider=worker_mode, status="BUSY")

    if target_job_id is not None:
        job = conn.execute(
            "SELECT * FROM render_jobs WHERE id = ? AND status = 'QUEUED' AND cancel_requested = 0",
            (target_job_id,),
        ).fetchone()
    else:
        job = conn.execute(
            "SELECT * FROM render_jobs WHERE status = 'QUEUED' AND cancel_requested = 0 ORDER BY id ASC LIMIT 1"
        ).fetchone()
    if not job:
        register_cloud_worker(conn, worker_id, worker_id, provider=worker_mode, status="ONLINE")
        return None

    job_id = int(job["id"])
    now = utc_now_iso()
    updated = conn.execute(
        "UPDATE render_jobs SET status = 'RUNNING', progress_pct = 5, attempts = attempts + 1, "
        "worker_id = ?, worker_mode = ?, started_at = ?, heartbeat_at = ? "
        "WHERE id = ? AND status = 'QUEUED'",
        (worker_id, worker_mode, now, now, job_id),
    ).rowcount
    if not updated:
        return None

    content_id = job["content_id"]
    detail = get_content_detail(conn, content_id)
    sp = detail["latest_scene_plan"]
    if not sp:
        raise ValueError(f"Missing scene plan for claimed job #{job_id}")
    plan = dict(sp["plan"])
    if detail["latest_subtitle"]:
        plan["subtitles"] = json.loads(detail["latest_subtitle"]["segments_json"] or "[]")

    assets_to_fetch: list[dict[str, Any]] = []
    if detail["latest_audio"]:
        assets_to_fetch.append(
            {
                "role": "voiceover",
                "asset_id": detail["latest_audio"]["asset_id"],
                "filename": detail["latest_audio"]["filename"],
                "download_path": f"/api/v1/assets/{detail['latest_audio']['asset_id']}/file",
            }
        )
    bg_asset_id = plan.get("bg_music_asset_id")
    if not bg_asset_id:
        for pa in detail.get("project_assets", []):
            if pa.get("role") == "bg_music" and not pa.get("is_missing"):
                bg_asset_id = pa["asset_id"]
                break
    if bg_asset_id:
        row_bg = conn.execute("SELECT asset_id, filename FROM assets WHERE asset_id = ?", (bg_asset_id,)).fetchone()
        if row_bg:
            assets_to_fetch.append(
                {
                    "role": "bg_music",
                    "asset_id": row_bg["asset_id"],
                    "filename": row_bg["filename"],
                    "download_path": f"/api/v1/assets/{row_bg['asset_id']}/file",
                }
            )
            plan["bg_music_asset_id"] = bg_asset_id
            plan.setdefault("voiceGain", 1.0)
            plan.setdefault("bgMusicGain", 0.14)

    for idx, sc in enumerate(plan.get("scenes", [])):
        aid = sc.get("visual_asset_id")
        if aid:
            row_vis = conn.execute("SELECT asset_id, filename FROM assets WHERE asset_id = ?", (aid,)).fetchone()
            if row_vis:
                assets_to_fetch.append(
                    {
                        "role": f"scene_visual:{idx}",
                        "asset_id": row_vis["asset_id"],
                        "filename": row_vis["filename"],
                        "download_path": f"/api/v1/assets/{row_vis['asset_id']}/file",
                    }
                )

    record_audit(conn, worker_id, "RENDER_CLAIMED", "render_job", str(job_id), {"worker_mode": worker_mode})
    return {
        "job": dict(conn.execute("SELECT * FROM render_jobs WHERE id = ?", (job_id,)).fetchone()),
        "plan": plan,
        "assets": assets_to_fetch,
    }


def update_remote_render_progress(conn: sqlite3.Connection, job_id: int, worker_id: str, progress_pct: int) -> dict[str, Any]:
    job = conn.execute("SELECT * FROM render_jobs WHERE id = ?", (job_id,)).fetchone()
    if not job:
        raise KeyError(f"Render job {job_id} not found")
    now = utc_now_iso()
    pct = max(0, min(99, int(progress_pct)))
    conn.execute(
        "UPDATE render_jobs SET progress_pct = ?, heartbeat_at = ? WHERE id = ?",
        (pct, now, job_id),
    )
    conn.execute("UPDATE cloud_workers SET last_heartbeat_at = ? WHERE worker_id = ?", (now, worker_id))
    updated = dict(conn.execute("SELECT id, status, progress_pct, cancel_requested FROM render_jobs WHERE id = ?", (job_id,)).fetchone())
    return updated


def complete_remote_render(
    conn: sqlite3.Connection,
    settings: Settings,
    job_id: int,
    worker_id: str,
    mp4_bytes: bytes,
    filename: str,
    elapsed_seconds: float,
) -> dict[str, Any]:
    job = conn.execute("SELECT * FROM render_jobs WHERE id = ?", (job_id,)).fetchone()
    if not job:
        raise KeyError(f"Render job {job_id} not found")
    if job["cancel_requested"] or job["status"] == "CANCELLED":
        register_cloud_worker(conn, worker_id, worker_id, provider=job["worker_mode"], status="ONLINE")
        raise RuntimeError(f"Render job #{job_id} was cancelled; uploaded output discarded.")

    content_id = job["content_id"]
    composition = job["composition"]
    settings.ensure_dirs()
    out_mp4 = settings.renders_dir / f"{content_id}_{composition.lower()}_job{job_id}.mp4"
    out_mp4.write_bytes(mp4_bytes)

    probe = probe_media(out_mp4, settings.repo_root)
    if not probe.ok or not probe.has_video:
        out_mp4.unlink(missing_ok=True)
        raise ValueError(f"Uploaded cloud render MP4 invalid: {probe.error}")

    # Verify full FFmpeg stream decode integrity before accepting uploaded artifact
    ffmpeg = find_media_binary("ffmpeg", settings.repo_root)
    if ffmpeg:
        dec = subprocess.run([ffmpeg, "-v", "error", "-i", str(out_mp4), "-f", "null", "-"], capture_output=True, text=True, timeout=120, check=False)
        if dec.returncode != 0 or (dec.stderr or "").strip():
            out_mp4.unlink(missing_ok=True)
            raise ValueError(f"Uploaded cloud render failed stream decode check: {(dec.stderr or '').strip()[:200]}")

    asset = register_file_asset(
        conn,
        settings,
        filename=out_mp4.name,
        raw_bytes=mp4_bytes,
        category="video",
        content_id=content_id,
        role="final_video",
        metadata={**probe.__dict__, "rendered_by_worker": worker_id},
        actor=worker_id,
        enforce_quota=False,
    )
    register_cloud_worker(conn, worker_id, worker_id, provider=job["worker_mode"], status="ONLINE")
    return _finalize_succeeded_render(conn, settings, job_id, content_id, composition, out_mp4, asset, probe, elapsed_seconds, worker_id)


def fail_remote_render(conn: sqlite3.Connection, job_id: int, worker_id: str, error_message: str) -> dict[str, Any]:
    job = conn.execute("SELECT * FROM render_jobs WHERE id = ?", (job_id,)).fetchone()
    if not job:
        raise KeyError(f"Render job {job_id} not found")
    now = utc_now_iso()
    conn.execute(
        "UPDATE render_jobs SET status = 'FAILED', pid = NULL, error_message = ?, finished_at = ?, heartbeat_at = ? WHERE id = ?",
        (error_message[:1000], now, now, job_id),
    )
    item = conn.execute("SELECT state FROM content_items WHERE content_id = ?", (job["content_id"],)).fetchone()
    if item and item["state"] == "RENDERING":
        transition_content_state(conn, job["content_id"], "QC_FAILED", worker_id, f"Cloud worker render #{job_id} failed")
    register_cloud_worker(conn, worker_id, worker_id, provider=job["worker_mode"], status="ONLINE")
    record_error(conn, "cloud_worker.render", error_message, context={"job_id": job_id, "worker_id": worker_id})
    return dict(conn.execute("SELECT * FROM render_jobs WHERE id = ?", (job_id,)).fetchone())
