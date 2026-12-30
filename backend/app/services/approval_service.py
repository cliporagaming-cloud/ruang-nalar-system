from __future__ import annotations

import sqlite3
from typing import Any

from ..db.database import utc_now_iso
from ..state_machine import validate_transition
from .audit_service import record_audit
from .content_service import get_content_detail, recompute_version_hash
from .notification_service import queue_notification


class ApprovalBlockedError(ValueError):
    pass


def record_human_decision(
    conn: sqlite3.Connection,
    content_id: str,
    decision: str,
    reviewer: str,
    reviewer_note: str = "",
) -> dict[str, Any]:
    if decision not in {"APPROVED", "REJECTED", "REVISION_REQUESTED"}:
        raise ValueError(f"Invalid approval decision: {decision}")

    detail = get_content_detail(conn, content_id)
    item = detail["item"]
    latest_qc = detail["latest_qc"]
    now = utc_now_iso()

    if decision == "APPROVED":
        if not latest_qc or item["qc_status"] == "FAIL" or latest_qc["overall_status"] == "FAIL":
            raise ApprovalBlockedError("Cannot approve content: QC has not passed or failed.")
        if item["qc_status"] == "WARNING" and not item["qc_warnings_acknowledged"]:
            raise ApprovalBlockedError("Cannot approve content: QC warnings must be explicitly acknowledged.")
        if item["state"] not in {"QC_PASSED", "AWAITING_APPROVAL", "PENDING_APPROVAL"}:
            raise ApprovalBlockedError(
                f"Content must be in QC_PASSED, AWAITING_APPROVAL, or PENDING_APPROVAL state before approval (current: {item['state']})."
            )

        version_hash = recompute_version_hash(conn, content_id)
        review_state = item["state"]
        if review_state == "QC_PASSED":
            validate_transition("QC_PASSED", "AWAITING_APPROVAL")
            conn.execute(
                "INSERT INTO content_state_history (content_id, from_state, to_state, actor, reason, created_at) "
                "VALUES (?, 'QC_PASSED', 'AWAITING_APPROVAL', ?, 'Submitted for approval', ?)",
                (content_id, reviewer, now),
            )
            review_state = "AWAITING_APPROVAL"

        conn.execute(
            "INSERT INTO approval_records (content_id, decision, approved_version_hash, reviewer, reviewer_note, invalidated, created_at) "
            "VALUES (?, 'APPROVED', ?, ?, ?, 0, ?)",
            (content_id, version_hash, reviewer, reviewer_note, now),
        )
        conn.execute(
            "UPDATE content_items SET state = 'APPROVED', approved_version_hash = ?, current_version_hash = ?, updated_at = ? "
            "WHERE content_id = ?",
            (version_hash, version_hash, now, content_id),
        )
        conn.execute(
            "INSERT INTO content_state_history (content_id, from_state, to_state, actor, reason, created_at) "
            "VALUES (?, ?, 'APPROVED', ?, ?, ?)",
            (content_id, review_state, reviewer, reviewer_note or "Approved by owner", now),
        )
    else:
        target_state = "SCRIPT_DRAFT" if decision == "REVISION_REQUESTED" else "ARCHIVED"
        from_state = item["state"]
        if from_state == "QC_PASSED":
            from_state = "AWAITING_APPROVAL"
        if from_state in {
            "AWAITING_APPROVAL",
            "PENDING_APPROVAL",
            "APPROVED",
            "SCHEDULED",
            "QC_FAILED",
            "QC_PENDING",
            "PUBLISH_FAILED",
        }:
            validate_transition(from_state, target_state)
        else:
            target_state = from_state
        conn.execute(
            "INSERT INTO approval_records (content_id, decision, approved_version_hash, reviewer, reviewer_note, invalidated, created_at) "
            "VALUES (?, ?, ?, ?, ?, 1, ?)",
            (content_id, decision, item["current_version_hash"], reviewer, reviewer_note, now),
        )
        conn.execute(
            "UPDATE content_items SET state = ?, approved_version_hash = '', updated_at = ? WHERE content_id = ?",
            (target_state, now, content_id),
        )
        conn.execute(
            "INSERT INTO content_state_history (content_id, from_state, to_state, actor, reason, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (content_id, item["state"], target_state, reviewer, reviewer_note, now),
        )

    record_audit(
        conn,
        reviewer,
        f"HUMAN_{decision}",
        "content_item",
        content_id,
        {"note": reviewer_note},
    )
    if decision == "REVISION_REQUESTED":
        queue_notification(
            conn,
            "approval_required",
            f"Revision requested: {content_id}",
            f"Reviewer {reviewer} requested revision: {reviewer_note}",
            severity="WARNING",
            dispatch_now=False,
        )
    return get_content_detail(conn, content_id)


def verify_approval_lock(conn: sqlite3.Connection, content_id: str) -> tuple[bool, str, str]:
    """Backend gate enforced before any scheduling or publishing execution."""
    from pathlib import Path

    item = conn.execute("SELECT * FROM content_items WHERE content_id = ?", (content_id,)).fetchone()
    if not item:
        return False, "Content item not found", ""
    if item["state"] not in {"APPROVED", "SCHEDULED", "PUBLISHING"}:
        return False, f"Approval lock blocked: item state is {item['state']}, expected APPROVED/SCHEDULED", ""
    if item["qc_status"] == "FAIL" or item["qc_status"] == "PENDING":
        return False, f"Approval lock blocked: QC status is {item['qc_status']}", ""
    if item["qc_status"] == "WARNING" and not item["qc_warnings_acknowledged"]:
        return False, "Approval lock blocked: QC warnings unacknowledged", ""

    render = conn.execute(
        "SELECT output_path FROM render_jobs WHERE content_id = ? AND status = 'SUCCEEDED' ORDER BY id DESC LIMIT 1",
        (content_id,),
    ).fetchone()
    if not render or not render["output_path"] or not Path(render["output_path"]).exists():
        return False, "Approval lock blocked: rendered MP4 file missing on disk", ""

    current_hash = recompute_version_hash(conn, content_id)
    approved_hash = item["approved_version_hash"] or ""
    if not approved_hash or current_hash != approved_hash:
        # Auto-invalidate if tampering/edit happened outside normal paths
        conn.execute(
            "UPDATE content_items SET state = 'AWAITING_APPROVAL', approved_version_hash = '', updated_at = ? "
            "WHERE content_id = ?",
            (utc_now_iso(), content_id),
        )
        return False, "Approval lock blocked: media or metadata changed after approval (reapproval required)", ""

    rec = conn.execute(
        "SELECT id FROM approval_records WHERE content_id = ? AND decision = 'APPROVED' "
        "AND approved_version_hash = ? AND invalidated = 0 ORDER BY id DESC LIMIT 1",
        (content_id, approved_hash),
    ).fetchone()
    if not rec:
        return False, "Approval lock blocked: no valid un-invalidated approval record", ""

    return True, "OK", approved_hash
