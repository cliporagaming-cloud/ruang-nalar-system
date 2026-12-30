from __future__ import annotations

import logging
import os
import signal
import socket
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from .config import Settings, get_settings
from .db.database import db_session, init_db, utc_now_iso
from .logging_utils import configure_logging
from .services.audit_service import record_audit, record_error
from .services.publishing_service import execute_publish_job
from .services.quota_service import check_concurrency_slot_available, get_quota_status
from .services.render_service import execute_render_job, register_cloud_worker

JAKARTA_TZ = ZoneInfo("Asia/Jakarta")


def recover_interrupted_jobs(settings: Settings, logger: logging.Logger) -> dict[str, int]:
    """Recover jobs left in RUNNING state if worker restarted mid-flight."""
    recovered_renders = 0
    recovered_publishes = 0
    with db_session(settings) as conn:
        stuck_r = conn.execute("SELECT id, content_id FROM render_jobs WHERE status = 'RUNNING'").fetchall()
        for r in stuck_r:
            conn.execute(
                "UPDATE render_jobs SET status = 'QUEUED', progress_pct = 0, pid = NULL, error_message = 'Re-queued after worker restart' WHERE id = ?",
                (r["id"],),
            )
            recovered_renders += 1

        stuck_p = conn.execute("SELECT id, content_id FROM publish_jobs WHERE status = 'RUNNING'").fetchall()
        for p in stuck_p:
            conn.execute(
                "UPDATE publish_jobs SET status = 'FAILED', error_message = 'Interrupted during execution; inspect platform before retrying', updated_at = ? WHERE id = ?",
                (utc_now_iso(), p["id"]),
            )
            recovered_publishes += 1

        if recovered_renders or recovered_publishes:
            record_audit(
                conn,
                "worker",
                "WORKER_RECOVERY",
                "system",
                "worker",
                {"renders_requeued": recovered_renders, "publishes_flagged": recovered_publishes},
            )
            logger.info("Recovered interrupted jobs: renders=%s publishes=%s", recovered_renders, recovered_publishes)
    return {"renders_requeued": recovered_renders, "publishes_flagged": recovered_publishes}


def run_worker_once(settings: Settings, logger: logging.Logger) -> dict[str, int]:
    renders_done = 0
    publishes_done = 0
    worker_id = f"local-{socket.gethostname()}-{os.getpid()}"

    with db_session(settings) as conn:
        register_cloud_worker(
            conn,
            worker_id,
            f"Local Daemon ({socket.gethostname()})",
            provider="local",
            status="ONLINE",
            max_concurrent=settings.max_concurrent_renders,
        )
        quota_st = get_quota_status(conn, settings)
        slot_ok, _, _ = check_concurrency_slot_available(conn, settings)
        if not quota_st["quota_paused"] and slot_ok:
            queued_render = conn.execute(
                "SELECT id FROM render_jobs WHERE status = 'QUEUED' AND cancel_requested = 0 "
                "AND worker_mode IN ('local', 'auto') ORDER BY id ASC LIMIT 1"
            ).fetchone()
            if queued_render:
                try:
                    execute_render_job(conn, settings, int(queued_render["id"]), actor="worker")
                    renders_done += 1
                except Exception as exc:
                    logger.error("Worker render failed: %s", exc)
                    record_error(conn, "worker.render", str(exc))

    now_jkt_iso = datetime.now(JAKARTA_TZ).isoformat()
    with db_session(settings) as conn:
        due_publishes = conn.execute(
            "SELECT id, scheduled_at_jakarta FROM publish_jobs WHERE status = 'QUEUED' ORDER BY id ASC"
        ).fetchall()
        for row in due_publishes:
            sched = row["scheduled_at_jakarta"]
            try:
                due = datetime.fromisoformat(sched) <= datetime.now(JAKARTA_TZ)
            except Exception:
                due = sched <= now_jkt_iso
            if due:
                try:
                    execute_publish_job(conn, settings, int(row["id"]), actor="worker")
                    publishes_done += 1
                except Exception as exc:
                    logger.error("Worker publish failed: %s", exc)
                    record_error(conn, "worker.publish", str(exc))

    return {"renders_done": renders_done, "publishes_done": publishes_done}


def main() -> None:
    settings = init_db(get_settings())
    logger = configure_logging(settings.logs_dir)
    recover_interrupted_jobs(settings, logger)

    running = True

    def _stop(_sig: int, _frame: object) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    logger.info("RUANG NALAR V3.1 background worker started (quota/concurrency enabled)")

    while running:
        try:
            run_worker_once(settings, logger)
        except Exception as exc:
            logger.error("Worker loop error: %s", exc)
        time.sleep(3.0)


if __name__ == "__main__":
    main()
