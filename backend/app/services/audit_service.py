from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..db.database import utc_now_iso
from ..logging_utils import redact_data


def record_audit(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: str,
    details: dict[str, Any] | None = None,
) -> int:
    safe_details = redact_data(details or {})
    cur = conn.execute(
        "INSERT INTO audit_logs (actor, action, entity_type, entity_id, details_json, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (actor, action, entity_type, entity_id, json.dumps(safe_details, ensure_ascii=False), utc_now_iso()),
    )
    return int(cur.lastrowid)


def record_error(
    conn: sqlite3.Connection,
    component: str,
    message: str,
    severity: str = "ERROR",
    context: dict[str, Any] | None = None,
) -> int:
    safe_ctx = redact_data(context or {})
    cur = conn.execute(
        "INSERT INTO error_logs (component, severity, message, context_json, resolved, created_at) "
        "VALUES (?, ?, ?, ?, 0, ?)",
        (component, severity, str(redact_data(message)), json.dumps(safe_ctx, ensure_ascii=False), utc_now_iso()),
    )
    return int(cur.lastrowid)
