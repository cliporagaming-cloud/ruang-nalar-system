from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from ..config import Settings
from ..db.database import utc_now_iso
from .audit_service import record_audit
from .notification_service import queue_notification

JAKARTA_TZ = ZoneInfo("Asia/Jakarta")


def _month_key() -> str:
    return "month:" + datetime.now(JAKARTA_TZ).strftime("%Y-%m")


def _day_key() -> str:
    return "day:" + datetime.now(JAKARTA_TZ).strftime("%Y-%m-%d")


def _ensure_period(conn: sqlite3.Connection, period_key: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM quota_usage_periods WHERE period_key = ?", (period_key,)).fetchone()
    if row:
        return row
    now = utc_now_iso()
    conn.execute(
        "INSERT INTO quota_usage_periods (period_key, updated_at) VALUES (?, ?)",
        (period_key, now),
    )
    return conn.execute("SELECT * FROM quota_usage_periods WHERE period_key = ?", (period_key,)).fetchone()


def get_effective_limits(conn: sqlite3.Connection, settings: Settings) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    row = conn.execute("SELECT value_json FROM system_settings WHERE key = 'quota_limits_v31'").fetchone()
    if row:
        try:
            overrides = json.loads(row["value_json"] or "{}")
        except Exception:
            overrides = {}
    return {
        "max_concurrent_renders": int(overrides.get("max_concurrent_renders", settings.max_concurrent_renders)),
        "max_upload_mb": int(overrides.get("max_upload_mb", settings.max_upload_mb)),
        "monthly_render_minutes_limit": int(
            overrides.get("monthly_render_minutes_limit", settings.monthly_render_minutes_limit)
        ),
        "storage_quota_mb": int(overrides.get("storage_quota_mb", settings.storage_quota_mb)),
        "daily_publish_limit": int(overrides.get("daily_publish_limit", settings.daily_publish_limit)),
        "render_max_attempts": int(overrides.get("render_max_attempts", settings.render_max_attempts)),
        "quota_warn_pct": int(overrides.get("quota_warn_pct", settings.quota_warn_pct)),
        "auto_pause_on_quota": bool(overrides.get("auto_pause_on_quota", settings.auto_pause_on_quota)),
        "allow_paid_services": False,  # Hard locked Rp0
        "auto_upgrade_disabled": True,
    }


def update_quota_limits(
    conn: sqlite3.Connection,
    settings: Settings,
    updates: dict[str, Any],
    actor: str = "owner",
) -> dict[str, Any]:
    if updates.get("allow_paid_services") is True:
        raise ValueError("Paid billing or auto-upgrade cannot be enabled under Rp0 policy.")
    cur = get_effective_limits(conn, settings)
    allowed_int_keys = (
        "max_concurrent_renders",
        "max_upload_mb",
        "monthly_render_minutes_limit",
        "storage_quota_mb",
        "daily_publish_limit",
        "render_max_attempts",
        "quota_warn_pct",
    )
    for k in allowed_int_keys:
        if k in updates and updates[k] is not None:
            val = int(updates[k])
            if val < 1:
                raise ValueError(f"{k} must be >= 1")
            cur[k] = val
    if "auto_pause_on_quota" in updates and updates["auto_pause_on_quota"] is not None:
        cur["auto_pause_on_quota"] = bool(updates["auto_pause_on_quota"])

    now = utc_now_iso()
    conn.execute(
        "INSERT INTO system_settings (key, value_json, updated_at) VALUES ('quota_limits_v31', ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
        (json.dumps(cur), now),
    )
    record_audit(conn, actor, "QUOTA_LIMITS_UPDATED", "quota", "limits", cur)
    return cur


def get_quota_status(conn: sqlite3.Connection, settings: Settings) -> dict[str, Any]:
    limits = get_effective_limits(conn, settings)
    m_key = _month_key()
    d_key = _day_key()
    m_row = _ensure_period(conn, m_key)
    d_row = _ensure_period(conn, d_key)

    active_renders = conn.execute("SELECT COUNT(*) AS cnt FROM render_jobs WHERE status = 'RUNNING'").fetchone()["cnt"]
    queued_renders = conn.execute("SELECT COUNT(*) AS cnt FROM render_jobs WHERE status = 'QUEUED'").fetchone()["cnt"]
    paused_renders = conn.execute("SELECT COUNT(*) AS cnt FROM render_jobs WHERE status = 'PAUSED_QUOTA'").fetchone()["cnt"]
    storage_bytes = conn.execute(
        "SELECT COALESCE(SUM(size_bytes), 0) AS total FROM assets WHERE is_missing = 0"
    ).fetchone()["total"]
    storage_mb = round(storage_bytes / (1024 * 1024), 2)

    render_mins = round(float(m_row["render_minutes_used"] or 0.0), 2)
    render_limit = max(1, limits["monthly_render_minutes_limit"])
    render_pct = round(min(100.0, (render_mins / render_limit) * 100.0), 1)

    storage_limit = max(1, limits["storage_quota_mb"])
    storage_pct = round(min(100.0, (storage_mb / storage_limit) * 100.0), 1)

    pub_today = int(d_row["publish_jobs_count"] or 0)
    pub_limit = max(1, limits["daily_publish_limit"])
    pub_pct = round(min(100.0, (pub_today / pub_limit) * 100.0), 1)

    warnings: list[str] = []
    warn_thresh = limits["quota_warn_pct"]
    if render_pct >= 100.0:
        warnings.append(f"Kuota menit render bulanan habis ({render_mins}/{render_limit} menit).")
    elif render_pct >= warn_thresh:
        warnings.append(f"Pemakaian render mendekati batas gratis ({render_pct}% dari {render_limit} menit).")

    if storage_pct >= 100.0:
        warnings.append(f"Kuota penyimpanan penuh ({storage_mb}/{storage_limit} MB).")
    elif storage_pct >= warn_thresh:
        warnings.append(f"Penyimpanan mencapai {storage_pct}% dari batas gratis ({storage_limit} MB).")

    if pub_pct >= 100.0:
        warnings.append(f"Batas publikasi harian tercapai ({pub_today}/{pub_limit} job).")
    elif pub_pct >= warn_thresh:
        warnings.append(f"Kuota publish harian di {pub_pct}% ({pub_today}/{pub_limit} job).")

    return {
        "period_month": m_key,
        "period_day": d_key,
        "quota_paused": bool(m_row["quota_paused"]),
        "pause_reason": m_row["pause_reason"] or "",
        "limits": limits,
        "usage": {
            "active_concurrent_renders": active_renders,
            "queued_renders": queued_renders,
            "paused_quota_renders": paused_renders,
            "monthly_render_minutes_used": render_mins,
            "monthly_render_pct": render_pct,
            "monthly_render_jobs": int(m_row["render_jobs_count"] or 0),
            "storage_used_mb": storage_mb,
            "storage_used_pct": storage_pct,
            "daily_publish_jobs": pub_today,
            "daily_publish_pct": pub_pct,
        },
        "warnings": warnings,
        "billing_status": "DISABLED_RP0_ONLY",
    }


def pause_for_quota(conn: sqlite3.Connection, reason: str, actor: str = "system") -> dict[str, Any]:
    m_key = _month_key()
    _ensure_period(conn, m_key)
    now = utc_now_iso()
    conn.execute(
        "UPDATE quota_usage_periods SET quota_paused = 1, pause_reason = ?, updated_at = ? WHERE period_key = ?",
        (reason, now, m_key),
    )
    conn.execute(
        "UPDATE render_jobs SET status = 'PAUSED_QUOTA', error_message = ? WHERE status = 'QUEUED'",
        (f"Auto-paused due to quota: {reason}",),
    )
    record_audit(conn, actor, "QUOTA_AUTO_PAUSED", "quota", m_key, {"reason": reason})
    queue_notification(
        conn,
        "quota_exhausted",
        "Kuota Gratis Tercapai — Sistem Dijeda Otomatis (Rp0)",
        f"{reason} Tidak ada upgrade berbayar yang diaktifkan.",
        severity="WARNING",
        dispatch_now=False,
    )
    return {"quota_paused": True, "pause_reason": reason}


def resume_from_quota(conn: sqlite3.Connection, actor: str = "owner") -> dict[str, Any]:
    m_key = _month_key()
    _ensure_period(conn, m_key)
    now = utc_now_iso()
    conn.execute(
        "UPDATE quota_usage_periods SET quota_paused = 0, pause_reason = '', updated_at = ? WHERE period_key = ?",
        (now, m_key),
    )
    resumed = conn.execute(
        "UPDATE render_jobs SET status = 'QUEUED', error_message = '' WHERE status = 'PAUSED_QUOTA'"
    ).rowcount
    record_audit(conn, actor, "QUOTA_RESUMED", "quota", m_key, {"resumed_render_jobs": resumed})
    return {"quota_paused": False, "resumed_render_jobs": resumed}


def check_upload_allowed(conn: sqlite3.Connection, settings: Settings, incoming_bytes: int) -> None:
    limits = get_effective_limits(conn, settings)
    max_file_bytes = limits["max_upload_mb"] * 1024 * 1024
    if incoming_bytes > max_file_bytes:
        raise ValueError(
            f"Ukuran file {incoming_bytes / (1024 * 1024):.1f} MB melebihi batas upload {limits['max_upload_mb']} MB."
        )
    st = get_quota_status(conn, settings)
    if st["quota_paused"]:
        raise PermissionError(f"Upload ditahan: kuota sistem sedang paused ({st['pause_reason']}).")
    projected_mb = st["usage"]["storage_used_mb"] + (incoming_bytes / (1024 * 1024))
    if projected_mb > limits["storage_quota_mb"]:
        reason = f"Kapasitas storage gratis penuh ({projected_mb:.1f} MB > {limits['storage_quota_mb']} MB)."
        if limits["auto_pause_on_quota"]:
            pause_for_quota(conn, reason, actor="quota_guard")
        raise PermissionError(reason)
    if projected_mb >= limits["storage_quota_mb"] * (limits["quota_warn_pct"] / 100.0):
        queue_notification(
            conn,
            "quota_warning",
            "Peringatan Kuota Penyimpanan",
            f"Penyimpanan terpakai {projected_mb:.1f}/{limits['storage_quota_mb']} MB.",
            severity="WARNING",
            dispatch_now=False,
        )


def check_render_enqueue_allowed(conn: sqlite3.Connection, settings: Settings) -> None:
    st = get_quota_status(conn, settings)
    limits = st["limits"]
    if st["quota_paused"]:
        raise PermissionError(f"Antrean render sedang dijeda otomatis: {st['pause_reason']}")
    if st["usage"]["monthly_render_minutes_used"] >= limits["monthly_render_minutes_limit"]:
        reason = (
            f"Batas menit render bulanan tercapai ({st['usage']['monthly_render_minutes_used']}/"
            f"{limits['monthly_render_minutes_limit']} menit). Tetap Rp0 — tidak ada billing."
        )
        if limits["auto_pause_on_quota"]:
            pause_for_quota(conn, reason, actor="quota_guard")
        raise PermissionError(reason)


def check_concurrency_slot_available(conn: sqlite3.Connection, settings: Settings) -> tuple[bool, int, int]:
    limits = get_effective_limits(conn, settings)
    running = conn.execute("SELECT COUNT(*) AS cnt FROM render_jobs WHERE status = 'RUNNING'").fetchone()["cnt"]
    cap = limits["max_concurrent_renders"]
    return running < cap, running, cap


def record_render_consumption(
    conn: sqlite3.Connection,
    settings: Settings,
    elapsed_seconds: float,
    actor: str = "worker",
) -> dict[str, Any]:
    m_key = _month_key()
    _ensure_period(conn, m_key)
    mins = max(0.0, elapsed_seconds / 60.0)
    now = utc_now_iso()
    conn.execute(
        "UPDATE quota_usage_periods SET render_minutes_used = render_minutes_used + ?, "
        "render_jobs_count = render_jobs_count + 1, updated_at = ? WHERE period_key = ?",
        (mins, now, m_key),
    )
    st = get_quota_status(conn, settings)
    limits = st["limits"]
    used = st["usage"]["monthly_render_minutes_used"]
    limit = limits["monthly_render_minutes_limit"]
    if used >= limit and limits["auto_pause_on_quota"]:
        pause_for_quota(conn, f"Menit render bulanan mencapai batas {used:.1f}/{limit} menit.", actor=actor)
    elif used >= limit * (limits["quota_warn_pct"] / 100.0):
        queue_notification(
            conn,
            "quota_warning",
            "Peringatan Kuota Render Bulanan",
            f"Terpakai {used:.1f} dari {limit} menit render gratis.",
            severity="WARNING",
            dispatch_now=False,
        )
    return get_quota_status(conn, settings)


def check_and_increment_daily_publish(conn: sqlite3.Connection, settings: Settings, job_count: int) -> None:
    st = get_quota_status(conn, settings)
    limits = st["limits"]
    if st["quota_paused"]:
        raise PermissionError(f"Penjadwalan/publikasi dijeda karena kuota: {st['pause_reason']}")
    projected = st["usage"]["daily_publish_jobs"] + job_count
    if projected > limits["daily_publish_limit"]:
        raise PermissionError(
            f"Batas publikasi harian tercapai ({st['usage']['daily_publish_jobs']} + {job_count} > {limits['daily_publish_limit']})."
        )
    d_key = _day_key()
    _ensure_period(conn, d_key)
    conn.execute(
        "UPDATE quota_usage_periods SET publish_jobs_count = publish_jobs_count + ?, updated_at = ? WHERE period_key = ?",
        (job_count, utc_now_iso(), d_key),
    )
