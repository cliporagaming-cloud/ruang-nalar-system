from __future__ import annotations

import json
import os
import sqlite3
from typing import Any

import httpx

from ..db.database import utc_now_iso
from ..logging_utils import redact_data
from .audit_service import record_audit, record_error

EVENT_TYPES = {
    "approval_required",
    "render_completed",
    "qc_failed",
    "publish_succeeded",
    "publish_failed",
    "token_expired",
    "quota_warning",
    "quota_exhausted",
    "system_error",
}


def queue_notification(
    conn: sqlite3.Connection,
    event_type: str,
    title: str,
    message: str,
    severity: str = "INFO",
    dispatch_now: bool = True,
) -> dict[str, Any]:
    if event_type not in EVENT_TYPES:
        event_type = "system_error"

    safe_msg = str(redact_data(message))
    provider = os.getenv("NOTIFICATION_PROVIDER", "none").strip().lower() or "none"

    cfg_row = conn.execute(
        "SELECT enabled, config_json FROM integration_configs WHERE provider = 'notifications'"
    ).fetchone()
    enabled = bool(cfg_row["enabled"]) if cfg_row else False
    if cfg_row:
        cfg = json.loads(cfg_row["config_json"] or "{}")
        provider = str(cfg.get("NOTIFICATION_PROVIDER", provider)).strip().lower() or provider

    now = utc_now_iso()
    status = "PENDING" if (enabled and provider != "none") else "SKIPPED_DISABLED"
    cur = conn.execute(
        "INSERT INTO notifications (event_type, severity, title, message, provider, delivery_status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (event_type, severity, title, safe_msg, provider, status, now),
    )
    notif_id = int(cur.lastrowid)

    if dispatch_now and status == "PENDING":
        dispatch_notification(conn, notif_id)

    return dict(conn.execute("SELECT * FROM notifications WHERE id = ?", (notif_id,)).fetchone())


def dispatch_notification(conn: sqlite3.Connection, notif_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM notifications WHERE id = ?", (notif_id,)).fetchone()
    if not row:
        raise ValueError(f"Notification {notif_id} not found")
    provider = (row["provider"] or "none").lower()
    now = utc_now_iso()

    if provider == "none":
        conn.execute(
            "UPDATE notifications SET delivery_status = 'SKIPPED_DISABLED' WHERE id = ?",
            (notif_id,),
        )
        return dict(conn.execute("SELECT * FROM notifications WHERE id = ?", (notif_id,)).fetchone())

    try:
        if provider == "telegram":
            token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
            chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
            if not token or not chat_id:
                raise ValueError("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID")
            url = f"https://api.telegram.org/bot{token}/sendMessage"
            resp = httpx.post(
                url,
                json={"chat_id": chat_id, "text": f"[{row['severity']}] {row['title']}\n\n{row['message']}"},
                timeout=10.0,
            )
            resp.raise_for_status()
        elif provider == "webhook":
            hook_url = os.getenv("NOTIFICATION_WEBHOOK_URL", "").strip()
            if not hook_url:
                raise ValueError("Missing NOTIFICATION_WEBHOOK_URL")
            resp = httpx.post(
                hook_url,
                json={
                    "event_type": row["event_type"],
                    "severity": row["severity"],
                    "title": row["title"],
                    "message": row["message"],
                    "created_at": row["created_at"],
                },
                timeout=10.0,
            )
            resp.raise_for_status()
        else:
            raise ValueError(f"Unsupported notification provider: {provider}")

        conn.execute(
            "UPDATE notifications SET delivery_status = 'SENT', sent_at = ?, error_message = '' WHERE id = ?",
            (now, notif_id),
        )
        record_audit(conn, "system", "NOTIFICATION_SENT", "notification", str(notif_id), {"provider": provider})
    except Exception as exc:
        err_safe = str(redact_data(str(exc)))
        conn.execute(
            "UPDATE notifications SET delivery_status = 'FAILED', error_message = ? WHERE id = ?",
            (err_safe, notif_id),
        )
        record_error(conn, "notifications", f"Failed to dispatch notification {notif_id}: {err_safe}")

    return dict(conn.execute("SELECT * FROM notifications WHERE id = ?", (notif_id,)).fetchone())


def list_notifications(conn: sqlite3.Connection, limit: int = 50) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM notifications ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]
