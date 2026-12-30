from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from ..config import Settings, get_settings
from ..db.database import utc_now_iso
from .approval_service import ApprovalBlockedError, verify_approval_lock
from .audit_service import record_audit
from .content_service import transition_content_state
from .quota_service import check_and_increment_daily_publish

JAKARTA_TZ = ZoneInfo("Asia/Jakarta")


def list_schedule_slots(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM schedule_slots ORDER BY slot_order").fetchall()
    return [dict(r) for r in rows]


def update_schedule_slot(
    conn: sqlite3.Connection,
    slot_id: int,
    time_wib: str | None = None,
    enabled: bool | None = None,
    slot_label: str | None = None,
    actor: str = "owner",
) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM schedule_slots WHERE id = ?", (slot_id,)).fetchone()
    if not row:
        raise KeyError(f"Schedule slot {slot_id} not found")
    new_time = time_wib if time_wib is not None else row["time_wib"]
    # Validate HH:MM
    datetime.strptime(new_time, "%H:%M")
    new_enabled = row["enabled"] if enabled is None else (1 if enabled else 0)
    new_label = slot_label if slot_label is not None else row["slot_label"]
    now = utc_now_iso()
    conn.execute(
        "UPDATE schedule_slots SET slot_label = ?, time_wib = ?, enabled = ?, updated_at = ? WHERE id = ?",
        (new_label, new_time, new_enabled, now, slot_id),
    )
    record_audit(
        conn,
        actor,
        "SCHEDULE_SLOT_UPDATED",
        "schedule_slot",
        str(slot_id),
        {"slot_label": new_label, "time_wib": new_time, "enabled": bool(new_enabled)},
    )
    return dict(conn.execute("SELECT * FROM schedule_slots WHERE id = ?", (slot_id,)).fetchone())


def next_jakarta_slot_iso(conn: sqlite3.Connection, fmt: str, target_date: str | None = None, time_wib: str | None = None) -> str:
    now_jkt = datetime.now(JAKARTA_TZ)
    if target_date and time_wib:
        dt = datetime.strptime(f"{target_date} {time_wib}", "%Y-%m-%d %H:%M").replace(tzinfo=JAKARTA_TZ)
        return dt.isoformat()

    slots = conn.execute(
        "SELECT * FROM schedule_slots WHERE format = ? AND enabled = 1 ORDER BY slot_order",
        (fmt,),
    ).fetchall()
    if not slots:
        return (now_jkt + timedelta(minutes=15)).replace(second=0, microsecond=0).isoformat()

    # Find first slot today still ahead, else tomorrow's first slot
    for sl in slots:
        hh, mm = map(int, sl["time_wib"].split(":"))
        cand = now_jkt.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if cand > now_jkt:
            return cand.isoformat()

    hh, mm = map(int, slots[0]["time_wib"].split(":"))
    tomorrow = (now_jkt + timedelta(days=1)).replace(hour=hh, minute=mm, second=0, microsecond=0)
    return tomorrow.isoformat()


def schedule_publish_jobs(
    conn: sqlite3.Connection,
    content_id: str,
    platforms: list[str],
    scheduled_at_jakarta: str | None = None,
    dry_run: bool = True,
    actor: str = "owner",
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    # STRICT BACKEND ENFORCEMENT: never schedule without valid QC + Human Approval Lock
    ok, reason, approved_hash = verify_approval_lock(conn, content_id)
    if not ok:
        raise ApprovalBlockedError(reason)

    item = conn.execute("SELECT * FROM content_items WHERE content_id = ?", (content_id,)).fetchone()
    assert item is not None

    # Dependency notice for Shorts linked to an unpublished parent Long (for live publishing)
    if not dry_run and item["format"] == "short" and item["parent_long_id"]:
        parent = conn.execute(
            "SELECT state, published_url FROM content_items WHERE content_id = ?",
            (item["parent_long_id"],),
        ).fetchone()
        if parent and parent["state"] != "PUBLISHED":
            raise ApprovalBlockedError(
                f"Dependency blocked: parent Long {item['parent_long_id']} is not PUBLISHED yet (current: {parent['state']})."
            )

    if scheduled_at_jakarta:
        parsed = datetime.fromisoformat(scheduled_at_jakarta)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=JAKARTA_TZ)
        sched_iso = parsed.astimezone(JAKARTA_TZ).isoformat()
    else:
        sched_iso = next_jakarta_slot_iso(conn, item["format"])

    now = utc_now_iso()
    normalized_plats: list[str] = []
    for plat in platforms:
        p = plat.lower().strip()
        if p not in {"youtube", "instagram", "facebook", "tiktok"}:
            raise ValueError(f"Unsupported platform: {plat}")
        normalized_plats.append(p)

    # Only count net-new non-idempotent jobs against daily publish limit
    net_new = 0
    for p in normalized_plats:
        idem = f"{content_id}:{p}:{approved_hash[:16]}:{'dry' if dry_run else 'live'}"
        if not conn.execute("SELECT id FROM publish_jobs WHERE idempotency_key = ?", (idem,)).fetchone():
            net_new += 1
    if net_new > 0:
        check_and_increment_daily_publish(conn, settings or get_settings(), net_new)

    created_jobs: list[dict[str, Any]] = []
    for p in normalized_plats:
        # Duplicate upload protection via idempotency key per (content_id, platform, approved_version_hash, dry_run)
        idem = f"{content_id}:{p}:{approved_hash[:16]}:{'dry' if dry_run else 'live'}"
        existing = conn.execute(
            "SELECT * FROM publish_jobs WHERE idempotency_key = ?", (idem,)
        ).fetchone()
        if existing:
            created_jobs.append(dict(existing))
            continue

        cur = conn.execute(
            "INSERT INTO publish_jobs "
            "(content_id, platform, idempotency_key, approved_version_hash, dry_run, scheduled_at_jakarta, status, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'QUEUED', ?, ?)",
            (content_id, p, idem, approved_hash, 1 if dry_run else 0, sched_iso, now, now),
        )
        jid = int(cur.lastrowid)
        created_jobs.append(dict(conn.execute("SELECT * FROM publish_jobs WHERE id = ?", (jid,)).fetchone()))

    if item["state"] == "APPROVED":
        transition_content_state(conn, content_id, "SCHEDULED", actor, f"Scheduled for {sched_iso}")
    conn.execute(
        "UPDATE content_items SET scheduled_for = ?, updated_at = ? WHERE content_id = ?",
        (sched_iso, now, content_id),
    )
    record_audit(
        conn,
        actor,
        "PUBLISH_SCHEDULED",
        "content_item",
        content_id,
        {"platforms": platforms, "scheduled_at_jakarta": sched_iso, "dry_run": dry_run},
    )
    return created_jobs


def pause_or_resume_job(conn: sqlite3.Connection, job_id: int, pause: bool, actor: str = "owner") -> dict[str, Any]:
    job = conn.execute("SELECT * FROM publish_jobs WHERE id = ?", (job_id,)).fetchone()
    if not job:
        raise KeyError(f"Publish job {job_id} not found")
    if pause and job["status"] == "QUEUED":
        new_st = "PAUSED"
    elif not pause and job["status"] == "PAUSED":
        new_st = "QUEUED"
    else:
        raise ValueError(f"Cannot {'pause' if pause else 'resume'} job in status {job['status']}")
    conn.execute(
        "UPDATE publish_jobs SET status = ?, updated_at = ? WHERE id = ?",
        (new_st, utc_now_iso(), job_id),
    )
    record_audit(conn, actor, f"PUBLISH_JOB_{new_st}", "publish_job", str(job_id), {})
    return dict(conn.execute("SELECT * FROM publish_jobs WHERE id = ?", (job_id,)).fetchone())


def retry_failed_job(conn: sqlite3.Connection, job_id: int, actor: str = "owner") -> dict[str, Any]:
    job = conn.execute("SELECT * FROM publish_jobs WHERE id = ?", (job_id,)).fetchone()
    if not job:
        raise KeyError(f"Publish job {job_id} not found")
    if job["status"] not in {"FAILED", "BLOCKED"}:
        raise ValueError(f"Only FAILED or BLOCKED jobs can be retried (current: {job['status']})")
    ok, reason, _ = verify_approval_lock(conn, job["content_id"])
    if not ok:
        raise ApprovalBlockedError(reason)
    conn.execute(
        "UPDATE publish_jobs SET status = 'QUEUED', error_message = '', updated_at = ? WHERE id = ?",
        (utc_now_iso(), job_id),
    )
    record_audit(conn, actor, "PUBLISH_JOB_RETRIED", "publish_job", str(job_id), {})
    return dict(conn.execute("SELECT * FROM publish_jobs WHERE id = ?", (job_id,)).fetchone())


def list_publish_queue(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT pj.*, ci.title, ci.format, ci.state AS content_state "
        "FROM publish_jobs pj JOIN content_items ci ON pj.content_id = ci.content_id "
        "ORDER BY pj.scheduled_at_jakarta ASC, pj.id DESC"
    ).fetchall()
    return [dict(r) for r in rows]
