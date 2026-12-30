from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from ..config import Settings, get_settings
from ..security import hash_password

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_connection(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


@contextmanager
def db_session(settings: Settings | None = None) -> Iterator[sqlite3.Connection]:
    cfg = settings or get_settings()
    conn = get_connection(cfg.db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def apply_migrations(conn: sqlite3.Connection) -> list[str]:
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    applied_rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
    applied = {r["version"] for r in applied_rows}
    newly_applied: list[str] = []

    conn.execute("PRAGMA foreign_keys = OFF;")
    try:
        for mig_path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            version = mig_path.stem
            if version in applied:
                continue
            raw_sql = mig_path.read_text(encoding="utf-8")
            # Strip leading PRAGMA lines and wrap DDL in one transaction so SQLite does a single fsync
            body_lines = [ln for ln in raw_sql.splitlines() if not ln.strip().upper().startswith("PRAGMA ")]
            tx_sql = "BEGIN;\n" + "\n".join(body_lines) + "\nCOMMIT;"
            conn.executescript(tx_sql)
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (version, utc_now_iso()),
            )
            newly_applied.append(version)
    finally:
        conn.execute("PRAGMA foreign_keys = ON;")

    fk_errors = conn.execute("PRAGMA foreign_key_check;").fetchall()
    if fk_errors:
        raise sqlite3.IntegrityError(f"Foreign key check failed after migrations: {len(fk_errors)} violation(s)")
    conn.commit()
    return newly_applied


def get_database_backend_info(settings: Settings) -> dict[str, Any]:
    url = (settings.database_url or "").strip()
    if url.startswith(("postgres://", "postgresql://")):
        has_psycopg = False
        try:
            import psycopg  # type: ignore  # noqa: F401
            has_psycopg = True
        except Exception:
            has_psycopg = False
        return {
            "configured_dialect": "postgresql",
            "active_driver": "sqlite3_local_fallback" if not has_psycopg else "postgresql_ready",
            "psycopg_installed": has_psycopg,
            "recommended_free_cloud": "Neon Free Postgres (1 GB, no card) / Supabase Free (500 MB, no card)",
        }
    return {
        "configured_dialect": "sqlite",
        "active_driver": "sqlite3",
        "db_path": str(settings.db_path),
        "recommended_free_cloud": "SQLite WAL local or Neon Free Postgres when separated API/Worker",
    }


def seed_defaults(conn: sqlite3.Connection, settings: Settings) -> None:
    now = utc_now_iso()

    # 1. Default owner account if no users exist
    user_count = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
    if user_count == 0:
        conn.execute(
            "INSERT INTO users (username, role, password_hash, is_active, created_at) VALUES (?, 'owner', ?, 1, ?)",
            (settings.admin_username, hash_password(settings.admin_password), now),
        )

    # 2. Default system settings
    default_settings = {
        "system_version": settings.version,
        "brand_name": "RUANG NALAR",
        "channel_identity": "ruangnalar.id",
        "timezone": settings.timezone,
        "zero_cost_policy": settings.zero_cost_policy,
        "allow_paid_services": settings.allow_paid_services,
        "approval_mode": settings.approval_mode,
        "publishing_dry_run": settings.publishing_dry_run,
        "enable_live_publishing": settings.enable_live_publishing,
        "compute_provider": settings.compute_provider,
        "storage_provider": settings.storage_provider,
        "daily_targets": {"long": 2, "shorts": 5, "days_per_week": 7},
        "mandatory_shorts_cta": (
            "Pembahasan lengkapnya ada di link pin komentar. "
            "Klik link yang sudah kami sematkan di komentar."
        ),
        "visual_palette": {
            "navy": "#10182B",
            "teal": "#174C50",
            "ivory": "#F3EBDD",
            "amber": "#F2B65D",
        },
        "backup_retention_count": 10,
    }
    for k, v in default_settings.items():
        if k == "system_version":
            conn.execute(
                "INSERT INTO system_settings (key, value_json, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
                (k, json.dumps(v, ensure_ascii=False), now),
            )
        else:
            conn.execute(
                "INSERT OR IGNORE INTO system_settings (key, value_json, updated_at) VALUES (?, ?, ?)",
                (k, json.dumps(v, ensure_ascii=False), now),
            )

    # 3. Default schedule slots (Asia/Jakarta)
    default_slots = [
        ("Short 1", "06:00", "short", 1),
        ("Long 1", "07:00", "long", 2),
        ("Short 2", "10:00", "short", 3),
        ("Short 3", "13:00", "short", 4),
        ("Long 2", "16:00", "long", 5),
        ("Short 4", "17:00", "short", 6),
        ("Short 5", "21:00", "short", 7),
    ]
    for label, time_wib, fmt, order in default_slots:
        conn.execute(
            "INSERT OR IGNORE INTO schedule_slots (slot_label, time_wib, format, slot_order, enabled, updated_at) "
            "VALUES (?, ?, ?, ?, 1, ?)",
            (label, time_wib, fmt, order, now),
        )

    # 4. Default integration configurations (ALL external connectors disabled & NOT_CONFIGURED by default)
    integrations = [
        ("youtube", "YouTube Data API v3", "publishing"),
        ("instagram", "Instagram Graph API (Reels)", "publishing"),
        ("facebook", "Facebook Pages Video & Reels API", "publishing"),
        ("tiktok", "TikTok Content Posting API", "publishing"),
        ("google_workspace", "Google Workspace (Drive & Sheets)", "workspace"),
        ("google_ai_studio_manual", "Google AI Studio (Manual MP3 Import)", "voiceover"),
        ("notifications", "Private Notification Channel (Telegram/Webhook)", "notifications"),
        ("cloud_storage_s3", "S3-Compatible Object Storage (Backblaze B2 Free 10GB)", "cloud_storage"),
        ("cloud_worker_github", "GitHub Actions Cloud Render Worker", "cloud_compute"),
    ]
    for provider, display_name, category in integrations:
        status = "CONNECTED" if provider == "google_ai_studio_manual" else "NOT_CONFIGURED"
        enabled = 1 if provider == "google_ai_studio_manual" else 0
        notes = (
            {"mode": "manual_mp3_import", "api_connected": False}
            if provider == "google_ai_studio_manual"
            else {}
        )
        conn.execute(
            "INSERT OR IGNORE INTO integration_configs "
            "(provider, display_name, category, enabled, status, config_json, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (provider, display_name, category, enabled, status, json.dumps(notes), now),
        )
    conn.commit()


def init_db(settings: Settings | None = None) -> Settings:
    cfg = settings or get_settings()
    cfg.ensure_dirs()
    conn = get_connection(cfg.db_path)
    try:
        apply_migrations(conn)
        seed_defaults(conn, cfg)
    finally:
        conn.close()
    return cfg
