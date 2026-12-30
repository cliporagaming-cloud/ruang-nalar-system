from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from ..config import Settings
from ..db.database import utc_now_iso
from ..logging_utils import mask_secret, redact_data
from ..security import hash_password, sha256_file
from .audit_service import record_audit

INTEGRATION_ENV_FIELDS: dict[str, list[dict[str, Any]]] = {
    "youtube": [
        {"env": "YOUTUBE_CLIENT_ID", "label": "OAuth Client ID", "secret": False},
        {"env": "YOUTUBE_CLIENT_SECRET", "label": "OAuth Client Secret", "secret": True},
        {"env": "YOUTUBE_REFRESH_TOKEN", "label": "OAuth Refresh Token", "secret": True},
        {"env": "YOUTUBE_CHANNEL_ID", "label": "Channel ID", "secret": False},
    ],
    "instagram": [
        {"env": "INSTAGRAM_APP_ID", "label": "Meta App ID", "secret": False},
        {"env": "INSTAGRAM_APP_SECRET", "label": "Meta App Secret", "secret": True},
        {"env": "INSTAGRAM_ACCESS_TOKEN", "label": "IG User Access Token", "secret": True},
        {"env": "INSTAGRAM_IG_USER_ID", "label": "IG User ID", "secret": False},
        {"env": "INSTAGRAM_PUBLIC_MEDIA_BASE_URL", "label": "Public HTTPS Media Base URL", "secret": False},
    ],
    "facebook": [
        {"env": "FACEBOOK_APP_ID", "label": "Meta App ID", "secret": False},
        {"env": "FACEBOOK_APP_SECRET", "label": "Meta App Secret", "secret": True},
        {"env": "FACEBOOK_PAGE_ACCESS_TOKEN", "label": "Page Access Token", "secret": True},
        {"env": "FACEBOOK_PAGE_ID", "label": "Facebook Page ID", "secret": False},
    ],
    "tiktok": [
        {"env": "TIKTOK_CLIENT_KEY", "label": "TikTok Client Key", "secret": False},
        {"env": "TIKTOK_CLIENT_SECRET", "label": "TikTok Client Secret", "secret": True},
        {"env": "TIKTOK_ACCESS_TOKEN", "label": "TikTok Access Token", "secret": True},
        {"env": "TIKTOK_REFRESH_TOKEN", "label": "TikTok Refresh Token", "secret": True},
    ],
    "google_workspace": [
        {"env": "GOOGLE_WORKSPACE_CLIENT_ID", "label": "Google OAuth Client ID", "secret": False},
        {"env": "GOOGLE_WORKSPACE_CLIENT_SECRET", "label": "Google OAuth Client Secret", "secret": True},
        {"env": "GOOGLE_WORKSPACE_REFRESH_TOKEN", "label": "OAuth Refresh Token", "secret": True},
        {"env": "GOOGLE_DRIVE_ROOT_FOLDER_ID", "label": "Drive Root Folder ID", "secret": False},
        {"env": "GOOGLE_SHEETS_CONTROL_CENTER_ID", "label": "Control Center Sheet ID", "secret": False},
    ],
    "google_ai_studio_manual": [],
    "notifications": [
        {"env": "NOTIFICATION_PROVIDER", "label": "Provider (none / telegram / webhook)", "secret": False},
        {"env": "TELEGRAM_BOT_TOKEN", "label": "Telegram Bot Token", "secret": True},
        {"env": "TELEGRAM_CHAT_ID", "label": "Private Telegram Chat ID", "secret": False},
        {"env": "NOTIFICATION_WEBHOOK_URL", "label": "Private Webhook URL", "secret": True},
    ],
    "cloud_storage_s3": [
        {"env": "RN_STORAGE_PROVIDER", "label": "Storage Provider (local / s3_compatible)", "secret": False},
        {"env": "RN_S3_ENDPOINT_URL", "label": "S3 Endpoint URL (e.g. Backblaze B2)", "secret": False},
        {"env": "RN_S3_BUCKET", "label": "S3 Bucket Name", "secret": False},
        {"env": "RN_S3_ACCESS_KEY_ID", "label": "S3 Access Key ID", "secret": False},
        {"env": "RN_S3_SECRET_ACCESS_KEY", "label": "S3 Secret Access Key", "secret": True},
    ],
    "cloud_worker_github": [
        {"env": "RN_COMPUTE_PROVIDER", "label": "Compute Mode (local / cloud_worker / github_actions)", "secret": False},
        {"env": "RN_GITHUB_ACTIONS_REPO", "label": "GitHub Repo (owner/repo)", "secret": False},
        {"env": "RN_GITHUB_ACTIONS_TOKEN", "label": "GitHub Fine-Grained Token (actions:write)", "secret": True},
        {"env": "RN_WORKER_SECRET", "label": "Shared Worker Secret", "secret": True},
    ],
}


def get_system_health(conn: sqlite3.Connection, settings: Settings) -> dict[str, Any]:
    import sys

    sys.path.insert(0, str(settings.repo_root / "orchestrator"))
    from qc_checks import find_media_binary
    from ..db.database import get_database_backend_info
    from ..providers.storage import get_storage_provider
    from .quota_service import get_quota_status

    ffmpeg_path = find_media_binary("ffmpeg", settings.repo_root)
    ffprobe_path = find_media_binary("ffprobe", settings.repo_root)
    remotion_ready = (settings.remotion_dir / "node_modules" / ".bin" / "remotion").exists()
    chrome_path = shutil.which("google-chrome") or shutil.which("chromium") or os.getenv("RN_CHROME_EXECUTABLE")

    queued_renders = conn.execute(
        "SELECT COUNT(*) AS cnt FROM render_jobs WHERE status IN ('QUEUED', 'RUNNING')"
    ).fetchone()["cnt"]
    pending_approvals = conn.execute(
        "SELECT COUNT(*) AS cnt FROM content_items WHERE state IN ('AWAITING_APPROVAL', 'PENDING_APPROVAL')"
    ).fetchone()["cnt"]
    unresolved_errors = conn.execute(
        "SELECT COUNT(*) AS cnt FROM error_logs WHERE resolved = 0"
    ).fetchone()["cnt"]
    queued_publishes = conn.execute(
        "SELECT COUNT(*) AS cnt FROM publish_jobs WHERE status IN ('QUEUED', 'RUNNING')"
    ).fetchone()["cnt"]
    workers_online = conn.execute(
        "SELECT COUNT(*) AS cnt FROM cloud_workers WHERE status IN ('ONLINE', 'BUSY')"
    ).fetchone()["cnt"]
    migrations = [
        r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()
    ]
    active_users = conn.execute("SELECT COUNT(*) AS cnt FROM users WHERE is_active = 1").fetchone()["cnt"]
    usage = shutil.disk_usage(settings.data_dir)
    storage_info = get_storage_provider(settings).health()
    quota = get_quota_status(conn, settings)

    return {
        "status": "OK",
        "app_name": settings.app_name,
        "version": settings.version,
        "timezone": settings.timezone,
        "zero_cost_policy": settings.zero_cost_policy,
        "allow_paid_services": settings.allow_paid_services,
        "approval_mode": settings.approval_mode,
        "publishing_dry_run": settings.publishing_dry_run,
        "enable_live_publishing": settings.enable_live_publishing,
        "compute_provider": settings.compute_provider,
        "storage_provider": storage_info,
        "database": get_database_backend_info(settings),
        "db_connected": True,
        "migrations_applied": migrations,
        "active_users": active_users,
        "workers_online": workers_online,
        "quota": quota,
        "storage": {
            "data_dir": str(settings.data_dir),
            "free_mb": round(usage.free / (1024 * 1024), 1),
        },
        "tools": {
            "ffmpeg": {"available": bool(ffmpeg_path), "path": ffmpeg_path or ""},
            "ffprobe": {"available": bool(ffprobe_path), "path": ffprobe_path or ""},
            "remotion": {"available": remotion_ready, "dir": str(settings.remotion_dir)},
            "browser": {"available": bool(chrome_path), "path": chrome_path or ""},
        },
        "queues": {
            "render_active": queued_renders,
            "awaiting_approval": pending_approvals,
            "publish_queued": queued_publishes,
            "unresolved_errors": unresolved_errors,
        },
    }


def list_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = conn.execute("SELECT key, value_json, updated_at FROM system_settings ORDER BY key").fetchall()
    return {
        r["key"]: {"value": json.loads(r["value_json"]), "updated_at": r["updated_at"]}
        for r in rows
    }


def update_setting(conn: sqlite3.Connection, key: str, value: Any, actor: str) -> dict[str, Any]:
    # Guardrails: zero_cost_policy cannot be silently turned into paid billing
    if key == "allow_paid_services" and value is True:
        raise ValueError("Paid services cannot be enabled without explicit user cost authorization outside Rp0 policy.")
    now = utc_now_iso()
    conn.execute(
        "INSERT INTO system_settings (key, value_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
        (key, json.dumps(value, ensure_ascii=False), now),
    )
    record_audit(conn, actor, "SETTING_UPDATED", "system_setting", key, {"value": value})
    return {"key": key, "value": value, "updated_at": now}


def list_integrations(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM integration_configs ORDER BY category, provider").fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        prov = r["provider"]
        cfg = json.loads(r["config_json"] or "{}")
        env_spec = INTEGRATION_ENV_FIELDS.get(prov, [])
        fields = []
        any_configured = False
        for item in env_spec:
            env_name = item["env"]
            raw_val = os.getenv(env_name, "") or str(cfg.get(env_name, ""))
            configured = bool(raw_val.strip())
            if configured:
                any_configured = True
            fields.append(
                {
                    "env": env_name,
                    "label": item["label"],
                    "is_secret": item["secret"],
                    "configured": configured,
                    "masked_value": mask_secret(raw_val) if item["secret"] else raw_val,
                }
            )
        out.append(
            {
                "provider": prov,
                "display_name": r["display_name"],
                "category": r["category"],
                "enabled": bool(r["enabled"]),
                "status": r["status"],
                "any_field_configured": any_configured,
                "fields": fields,
                "config": redact_data(cfg),
                "last_tested_at": r["last_tested_at"],
                "last_test_result": r["last_test_result"],
                "updated_at": r["updated_at"],
            }
        )
    return out


def update_integration_config(
    conn: sqlite3.Connection,
    provider: str,
    enabled: bool | None,
    config_updates: dict[str, Any] | None,
    actor: str,
) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM integration_configs WHERE provider = ?", (provider,)).fetchone()
    if not row:
        raise ValueError(f"Unknown integration provider: {provider}")

    cfg = json.loads(row["config_json"] or "{}")
    if config_updates:
        for k, v in config_updates.items():
            # Never store plaintext tokens directly in config_json if they are secrets;
            # store only non-secret config or presence flags, and advise .env for real secrets.
            if any(x in k.lower() for x in ("secret", "token", "password")):
                if str(v).strip():
                    os.environ[k] = str(v).strip()
                    cfg[f"{k}_configured"] = True
            else:
                cfg[k] = v

    new_enabled = row["enabled"] if enabled is None else (1 if enabled else 0)
    new_status = row["status"]
    if not new_enabled and provider != "google_ai_studio_manual":
        new_status = "DISABLED"
    elif new_enabled:
        spec = INTEGRATION_ENV_FIELDS.get(provider, [])
        has_any = any(
            bool((os.getenv(item["env"], "") or str(cfg.get(item["env"], ""))).strip())
            for item in spec
        )
        if provider == "google_ai_studio_manual":
            new_status = "CONNECTED"
        elif has_any:
            new_status = "CONFIGURED_NOT_TESTED"
        else:
            new_status = "NOT_CONFIGURED"

    now = utc_now_iso()
    conn.execute(
        "UPDATE integration_configs SET enabled = ?, status = ?, config_json = ?, updated_at = ? WHERE provider = ?",
        (new_enabled, new_status, json.dumps(cfg, ensure_ascii=False), now, provider),
    )
    record_audit(
        conn,
        actor,
        "INTEGRATION_UPDATED",
        "integration",
        provider,
        {"enabled": bool(new_enabled), "status": new_status, "config": cfg},
    )
    return next(i for i in list_integrations(conn) if i["provider"] == provider)


def test_integration_connection(conn: sqlite3.Connection, provider: str, actor: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM integration_configs WHERE provider = ?", (provider,)).fetchone()
    if not row:
        raise ValueError(f"Unknown integration provider: {provider}")
    now = utc_now_iso()
    if provider == "google_ai_studio_manual":
        status = "CONNECTED"
        msg = "Manual MP3/WAV import workflow active (zero-cost; no API key required)."
    elif not row["enabled"]:
        status = "DISABLED"
        msg = "Integration is disabled. Enable it after configuring credentials in .env."
    else:
        spec = INTEGRATION_ENV_FIELDS.get(provider, [])
        cfg = json.loads(row["config_json"] or "{}")
        missing = [
            item["env"]
            for item in spec
            if not (os.getenv(item["env"], "") or str(cfg.get(item["env"], ""))).strip()
        ]
        if missing:
            status = "NOT_CONFIGURED"
            msg = f"Missing required configuration values: {', '.join(missing)}"
        else:
            # Credentials present in env — do not claim live OAuth success without live probe!
            status = "CONFIGURED_NOT_TESTED"
            msg = (
                "Credentials are present in environment. Execute live authorized OAuth handshake "
                "or sandbox probe before enabling live writes."
            )
    conn.execute(
        "UPDATE integration_configs SET status = ?, last_tested_at = ?, last_test_result = ?, updated_at = ? "
        "WHERE provider = ?",
        (status, now, msg, now, provider),
    )
    record_audit(conn, actor, "INTEGRATION_TESTED", "integration", provider, {"status": status, "result": msg})
    return next(i for i in list_integrations(conn) if i["provider"] == provider)


def create_backup(conn: sqlite3.Connection, settings: Settings, actor: str, notes: str = "") -> dict[str, Any]:
    settings.ensure_dirs()
    ts = utc_now_iso().replace(":", "-").replace(".", "-")
    filename = f"ruang_nalar_backup_{ts}.zip"
    backup_path = settings.backups_dir / filename

    conn.commit()
    with tempfile.TemporaryDirectory() as tmp:
        tmp_db = Path(tmp) / "ruang_nalar.db"
        src_conn = sqlite3.connect(str(settings.db_path), timeout=30.0)
        dst_conn = sqlite3.connect(str(tmp_db))
        try:
            dst_conn.execute("PRAGMA journal_mode = OFF;")
            dst_conn.execute("PRAGMA synchronous = OFF;")
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        # Sanitized settings snapshot (no secrets)
        settings_dump = {
            "settings": list_settings(conn),
            "integrations": [
                {
                    "provider": i["provider"],
                    "enabled": i["enabled"],
                    "status": i["status"],
                    "config": redact_data(i["config"]),
                }
                for i in list_integrations(conn)
            ],
            "media_inventory": [
                dict(r)
                for r in conn.execute(
                    "SELECT asset_id, category, filename, storage_path, size_bytes, sha256, is_missing, created_at FROM assets"
                ).fetchall()
            ],
        }
        cfg_file = Path(tmp) / "config_redacted.json"
        cfg_file.write_text(json.dumps(settings_dump, indent=2, ensure_ascii=False), encoding="utf-8")

        with zipfile.ZipFile(backup_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(tmp_db, arcname="ruang_nalar.db")
            zf.write(cfg_file, arcname="config_redacted.json")

    digest = sha256_file(backup_path)
    size = backup_path.stat().st_size

    # Verify backup zip immediately
    verified = False
    with zipfile.ZipFile(backup_path, "r") as zf:
        if zf.testzip() is None and "ruang_nalar.db" in zf.namelist() and "config_redacted.json" in zf.namelist():
            verified = True

    now = utc_now_iso()
    cur = conn.execute(
        "INSERT INTO backups (filename, file_path, size_bytes, sha256, verified, notes, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (filename, str(backup_path), size, digest, 1 if verified else 0, notes, now),
    )
    backup_id = int(cur.lastrowid)

    # Enforce retention
    retention = 10
    row = conn.execute("SELECT value_json FROM system_settings WHERE key = 'backup_retention_count'").fetchone()
    if row:
        try:
            retention = max(1, int(json.loads(row["value_json"])))
        except Exception:
            retention = 10
    old_rows = conn.execute(
        "SELECT id, file_path FROM backups ORDER BY id DESC LIMIT -1 OFFSET ?",
        (retention,),
    ).fetchall()
    for old in old_rows:
        p = Path(old["file_path"])
        if p.exists():
            p.unlink()
        conn.execute("DELETE FROM backups WHERE id = ?", (old["id"],))

    record_audit(conn, actor, "BACKUP_CREATED", "backup", str(backup_id), {"filename": filename, "verified": verified})
    return dict(conn.execute("SELECT * FROM backups WHERE id = ?", (backup_id,)).fetchone())


def verify_backup_archive(backup_path: Path, expected_sha256: str | None = None) -> dict[str, Any]:
    if not backup_path.exists():
        return {"ok": False, "error": "Backup file missing"}
    actual_sha = sha256_file(backup_path)
    if expected_sha256 and actual_sha != expected_sha256:
        return {"ok": False, "error": "Backup SHA-256 checksum mismatch"}
    with zipfile.ZipFile(backup_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            return {"ok": False, "error": f"Corrupt entry in archive: {bad}"}
        names = set(zf.namelist())
        if "ruang_nalar.db" not in names or "config_redacted.json" not in names:
            return {"ok": False, "error": "Backup archive missing required database or config dump"}
    return {"ok": True, "sha256": actual_sha}


def restore_backup_archive(
    backup_path: Path,
    target_db_path: Path,
    active_conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    check = verify_backup_archive(backup_path)
    if not check["ok"]:
        raise ValueError(check["error"])
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(backup_path, "r") as zf:
            zf.extract("ruang_nalar.db", path=tmp)
        restored = Path(tmp) / "ruang_nalar.db"
        c = sqlite3.connect(str(restored))
        try:
            res = c.execute("PRAGMA integrity_check").fetchone()[0]
            if res != "ok":
                raise ValueError(f"SQLite integrity check failed: {res}")
            if active_conn is not None:
                active_conn.commit()
                c.backup(active_conn)
                active_conn.commit()
            else:
                target_db_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(restored, target_db_path)
                for suffix in ("-wal", "-shm"):
                    p = target_db_path.with_name(target_db_path.name + suffix)
                    p.unlink(missing_ok=True)
        finally:
            c.close()
    return {"ok": True, "restored_db": str(target_db_path)}


ALLOWED_ROLES = {"owner", "admin", "editor", "viewer"}


def list_users(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, username, role, is_active, created_at FROM users ORDER BY id ASC"
    ).fetchall()
    return [dict(r) for r in rows]


def create_user(
    conn: sqlite3.Connection,
    username: str,
    password: str,
    role: str,
    actor: str,
    actor_role: str,
) -> dict[str, Any]:
    uname = username.strip()
    if len(uname) < 3:
        raise ValueError("Username minimal 3 karakter.")
    if len(password) < 8:
        raise ValueError("Password minimal 8 karakter.")
    r = role.strip().lower()
    if r not in ALLOWED_ROLES:
        raise ValueError(f"Role tidak valid: {r}. Harus salah satu dari {sorted(ALLOWED_ROLES)}.")
    if r == "owner" and actor_role != "owner":
        raise PermissionError("Hanya owner yang dapat membuat akun ber-role owner.")
    exists = conn.execute("SELECT id FROM users WHERE username = ?", (uname,)).fetchone()
    if exists:
        raise ValueError(f"Username '{uname}' sudah terdaftar.")

    now = utc_now_iso()
    cur = conn.execute(
        "INSERT INTO users (username, role, password_hash, is_active, created_at) VALUES (?, ?, ?, 1, ?)",
        (uname, r, hash_password(password), now),
    )
    uid = int(cur.lastrowid)
    record_audit(conn, actor, "USER_CREATED", "user", str(uid), {"username": uname, "role": r})
    return dict(
        conn.execute("SELECT id, username, role, is_active, created_at FROM users WHERE id = ?", (uid,)).fetchone()
    )


def update_user_account(
    conn: sqlite3.Connection,
    user_id: int,
    role: str | None,
    is_active: bool | None,
    actor: str,
    actor_role: str,
) -> dict[str, Any]:
    target = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not target:
        raise KeyError(f"User #{user_id} tidak ditemukan.")
    new_role = target["role"]
    if role is not None:
        r = role.strip().lower()
        if r not in ALLOWED_ROLES:
            raise ValueError(f"Role tidak valid: {r}")
        if (r == "owner" or target["role"] == "owner") and actor_role != "owner":
            raise PermissionError("Hanya owner yang dapat mengubah role owner.")
        new_role = r

    new_active = target["is_active"] if is_active is None else (1 if is_active else 0)
    if target["role"] == "owner" and (not new_active or new_role != "owner"):
        other_owners = conn.execute(
            "SELECT COUNT(*) AS cnt FROM users WHERE role = 'owner' AND is_active = 1 AND id != ?",
            (user_id,),
        ).fetchone()["cnt"]
        if other_owners == 0:
            raise ValueError("Tidak dapat menonaktifkan atau menurunkan owner aktif terakhir.")

    conn.execute(
        "UPDATE users SET role = ?, is_active = ? WHERE id = ?",
        (new_role, new_active, user_id),
    )
    if not new_active:
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    record_audit(
        conn,
        actor,
        "USER_UPDATED",
        "user",
        str(user_id),
        {"role": new_role, "is_active": bool(new_active)},
    )
    return dict(
        conn.execute("SELECT id, username, role, is_active, created_at FROM users WHERE id = ?", (user_id,)).fetchone()
    )
