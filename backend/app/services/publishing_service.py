from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from ..config import Settings
from ..db.database import utc_now_iso
from .approval_service import verify_approval_lock
from .audit_service import record_audit, record_error
from .content_service import get_content_detail, transition_content_state
from .notification_service import queue_notification

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from publishing.adapters import ADAPTER_REGISTRY, get_adapter
from publishing.adapters.base import PublishRequest


def get_platform_capabilities() -> list[dict[str, Any]]:
    return [adapter.capability_summary() for adapter in ADAPTER_REGISTRY.values()]


def execute_publish_job(
    conn: sqlite3.Connection,
    settings: Settings,
    job_id: int,
    actor: str = "worker",
) -> dict[str, Any]:
    job = conn.execute("SELECT * FROM publish_jobs WHERE id = ?", (job_id,)).fetchone()
    if not job:
        raise KeyError(f"Publish job {job_id} not found")

    if job["status"] in {"DRY_RUN_OK", "PUBLISHED"}:
        # Idempotent duplicate prevention: never double-publish a completed job
        return dict(job)

    content_id = job["content_id"]
    platform = job["platform"]
    dry_run = bool(job["dry_run"]) or settings.publishing_dry_run

    # Enforce approval lock in backend before touching adapter
    ok, reason, approved_hash = verify_approval_lock(conn, content_id)
    if not ok or approved_hash != job["approved_version_hash"]:
        msg = reason if not ok else "Approved version hash mismatch; content edited after scheduling"
        conn.execute(
            "UPDATE publish_jobs SET status = 'BLOCKED', error_message = ?, updated_at = ? WHERE id = ?",
            (msg, utc_now_iso(), job_id),
        )
        record_audit(conn, actor, "PUBLISH_BLOCKED_BY_LOCK", "publish_job", str(job_id), {"reason": msg})
        return dict(conn.execute("SELECT * FROM publish_jobs WHERE id = ?", (job_id,)).fetchone())

    # If live publish requested, check global live flag + enabled integration
    if not dry_run:
        if not settings.enable_live_publishing:
            msg = "Live publishing blocked: RN_ENABLE_LIVE_PUBLISHING is false."
            conn.execute(
                "UPDATE publish_jobs SET status = 'BLOCKED', error_message = ?, updated_at = ? WHERE id = ?",
                (msg, utc_now_iso(), job_id),
            )
            return dict(conn.execute("SELECT * FROM publish_jobs WHERE id = ?", (job_id,)).fetchone())
        integ = conn.execute(
            "SELECT enabled, status FROM integration_configs WHERE provider = ?", (platform,)
        ).fetchone()
        if not integ or not integ["enabled"]:
            msg = f"Live publishing blocked: integration '{platform}' is disabled."
            conn.execute(
                "UPDATE publish_jobs SET status = 'BLOCKED', error_message = ?, updated_at = ? WHERE id = ?",
                (msg, utc_now_iso(), job_id),
            )
            return dict(conn.execute("SELECT * FROM publish_jobs WHERE id = ?", (job_id,)).fetchone())

    detail = get_content_detail(conn, content_id)
    item = detail["item"]
    render = detail["latest_render"]
    if not render or not render["output_path"]:
        raise ValueError(f"No rendered video path available for {content_id}")

    meta = next((m for m in detail["platform_metadata"] if m["platform"] == platform), None)
    if not meta:
        raise ValueError(f"Missing {platform} metadata for {content_id}")

    cover_path: Path | None = None
    if meta.get("cover_asset_id"):
        cov = conn.execute("SELECT storage_path FROM assets WHERE asset_id = ?", (meta["cover_asset_id"],)).fetchone()
        if cov and Path(cov["storage_path"]).exists():
            cover_path = Path(cov["storage_path"])

    now = utc_now_iso()
    conn.execute(
        "UPDATE publish_jobs SET status = 'RUNNING', attempts = attempts + 1, updated_at = ? WHERE id = ?",
        (now, job_id),
    )
    if not dry_run and item["state"] in {"APPROVED", "SCHEDULED", "PUBLISH_FAILED"}:
        transition_content_state(conn, content_id, "PUBLISHING", actor, f"Publishing job #{job_id} to {platform}")

    adapter = get_adapter(platform)
    req = PublishRequest(
        content_id=content_id,
        format=item["format"],
        video_path=Path(render["output_path"]),
        cover_path=cover_path,
        title=meta["title"],
        description_or_caption=meta["description_or_caption"],
        tags=meta["tags"],
        hashtags=meta["hashtags"],
        pinned_comment_draft=meta["pinned_comment_draft"],
        parent_long_url=item.get("parent_long_url"),
        story_poll=meta["story_poll"],
        scheduled_at_jakarta=job["scheduled_at_jakarta"],
        idempotency_key=job["idempotency_key"],
        approved_version_hash=approved_hash,
        dry_run=dry_run,
    )

    result = adapter.publish(req)
    fin = utc_now_iso()

    if result.ok:
        conn.execute(
            "UPDATE publish_jobs SET status = ?, platform_post_id = ?, platform_post_url = ?, "
            "api_response_json = ?, error_message = '', updated_at = ? WHERE id = ?",
            (
                result.status,
                result.platform_post_id,
                result.platform_post_url,
                json.dumps(result.api_response, ensure_ascii=False),
                fin,
                job_id,
            ),
        )
        # Create manual fallback tasks (pinning comment, related video, IG story poll, TikTok privacy)
        for task in result.manual_tasks:
            conn.execute(
                "INSERT INTO manual_tasks (content_id, publish_job_id, platform, task_type, instructions, copy_text, target_url, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', ?)",
                (
                    content_id,
                    job_id,
                    task.platform,
                    task.task_type,
                    task.instructions,
                    task.copy_text,
                    task.target_url,
                    fin,
                ),
            )
        if not dry_run:
            transition_content_state(conn, content_id, "PUBLISHED", actor, f"Published to {platform}")
            if result.platform_post_url:
                conn.execute(
                    "UPDATE content_items SET published_url = ?, updated_at = ? WHERE content_id = ?",
                    (result.platform_post_url, fin, content_id),
                )
        record_audit(
            conn,
            actor,
            "PUBLISH_DRY_RUN_OK" if dry_run else "PUBLISH_SUCCEEDED",
            "publish_job",
            str(job_id),
            {"platform": platform, "post_id": result.platform_post_id, "dry_run": dry_run},
        )
        queue_notification(
            conn,
            "publish_succeeded",
            f"{'[DRY-RUN] ' if dry_run else ''}Publish sukses: {content_id} ({platform})",
            f"Status: {result.status}. Manual tasks created: {len(result.manual_tasks)}.",
            severity="INFO",
            dispatch_now=False,
        )
    else:
        conn.execute(
            "UPDATE publish_jobs SET status = ?, error_message = ?, api_response_json = ?, updated_at = ? WHERE id = ?",
            (
                result.status,
                result.error,
                json.dumps(result.api_response, ensure_ascii=False),
                fin,
                job_id,
            ),
        )
        if not dry_run and item["state"] == "PUBLISHING":
            transition_content_state(conn, content_id, "PUBLISH_FAILED", actor, result.error)
        record_error(conn, f"publishing.{platform}", result.error, context={"job_id": job_id, "content_id": content_id})
        queue_notification(
            conn,
            "publish_failed",
            f"Publish gagal: {content_id} ({platform})",
            result.error,
            severity="ERROR",
            dispatch_now=False,
        )

    return dict(conn.execute("SELECT * FROM publish_jobs WHERE id = ?", (job_id,)).fetchone())


def complete_manual_task(conn: sqlite3.Connection, task_id: int, actor: str = "owner") -> dict[str, Any]:
    row = conn.execute("SELECT * FROM manual_tasks WHERE id = ?", (task_id,)).fetchone()
    if not row:
        raise KeyError(f"Manual task {task_id} not found")
    now = utc_now_iso()
    conn.execute(
        "UPDATE manual_tasks SET status = 'DONE', completed_by = ?, completed_at = ? WHERE id = ?",
        (actor, now, task_id),
    )
    record_audit(conn, actor, "MANUAL_TASK_COMPLETED", "manual_task", str(task_id), {"type": row["task_type"]})
    return dict(conn.execute("SELECT * FROM manual_tasks WHERE id = ?", (task_id,)).fetchone())
