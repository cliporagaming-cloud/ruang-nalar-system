from __future__ import annotations

import json
import mimetypes
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from ..config import Settings
from ..db.database import utc_now_iso
from ..providers.storage import get_storage_provider
from ..security import sha256_file
from .audit_service import record_audit
from .quota_service import check_upload_allowed

ALLOWED_CATEGORIES = {"audio", "image", "video", "font", "scene_plan", "cover", "subtitle"}


def register_file_asset(
    conn: sqlite3.Connection,
    settings: Settings,
    filename: str,
    raw_bytes: bytes,
    category: str,
    content_id: str | None = None,
    role: str | None = None,
    is_reusable: bool = False,
    metadata: dict[str, Any] | None = None,
    actor: str = "owner",
    enforce_quota: bool = True,
) -> dict[str, Any]:
    if category not in ALLOWED_CATEGORIES:
        raise ValueError(f"Unsupported asset category: {category}")
    if enforce_quota:
        check_upload_allowed(conn, settings, len(raw_bytes))

    settings.ensure_dirs()
    safe_name = Path(filename).name.replace(" ", "_")
    asset_id = f"AST-{uuid.uuid4().hex[:10].upper()}"
    storage = get_storage_provider(settings)
    mime, _ = mimetypes.guess_type(safe_name)
    mime_type = mime or "application/octet-stream"
    stored = storage.put_bytes(category, f"{asset_id}_{safe_name}", raw_bytes, content_type=mime_type)
    target = Path(stored["storage_path"])

    digest = sha256_file(target)
    dup = conn.execute(
        "SELECT asset_id, storage_path FROM assets WHERE sha256 = ? AND is_missing = 0 LIMIT 1",
        (digest,),
    ).fetchone()
    duplicate_of = dup["asset_id"] if dup else None

    now = utc_now_iso()
    meta_payload = dict(metadata or {})
    if duplicate_of:
        meta_payload["duplicate_of"] = duplicate_of

    conn.execute(
        "INSERT INTO assets (asset_id, category, filename, storage_path, storage_backend, storage_key, mime_type, size_bytes, sha256, metadata_json, is_reusable, is_missing, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
        (
            asset_id,
            category,
            safe_name,
            stored["storage_path"],
            stored["storage_backend"],
            stored["storage_key"],
            mime_type,
            len(raw_bytes),
            digest,
            json.dumps(meta_payload, ensure_ascii=False),
            1 if is_reusable else 0,
            now,
        ),
    )

    if content_id:
        conn.execute(
            "INSERT OR IGNORE INTO project_assets (content_id, asset_id, role, created_at) VALUES (?, ?, ?, ?)",
            (content_id, asset_id, role or category, now),
        )

    record_audit(
        conn,
        actor,
        "ASSET_REGISTERED",
        "asset",
        asset_id,
        {"category": category, "filename": safe_name, "duplicate_of": duplicate_of, "backend": stored["storage_backend"]},
    )
    return get_asset(conn, asset_id)


def register_existing_path_asset(
    conn: sqlite3.Connection,
    file_path: Path,
    category: str,
    content_id: str | None = None,
    role: str | None = None,
    is_reusable: bool = False,
    metadata: dict[str, Any] | None = None,
    actor: str = "system",
) -> dict[str, Any]:
    if category not in ALLOWED_CATEGORIES:
        raise ValueError(f"Unsupported asset category: {category}")
    if not file_path.exists():
        raise FileNotFoundError(f"Asset file missing: {file_path}")

    asset_id = f"AST-{uuid.uuid4().hex[:10].upper()}"
    digest = sha256_file(file_path)
    mime, _ = mimetypes.guess_type(file_path.name)
    now = utc_now_iso()
    conn.execute(
        "INSERT INTO assets (asset_id, category, filename, storage_path, mime_type, size_bytes, sha256, metadata_json, is_reusable, is_missing, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
        (
            asset_id,
            category,
            file_path.name,
            str(file_path.resolve()),
            mime or "application/octet-stream",
            file_path.stat().st_size,
            digest,
            json.dumps(metadata or {}, ensure_ascii=False),
            1 if is_reusable else 0,
            now,
        ),
    )
    if content_id:
        conn.execute(
            "INSERT OR IGNORE INTO project_assets (content_id, asset_id, role, created_at) VALUES (?, ?, ?, ?)",
            (content_id, asset_id, role or category, now),
        )
    record_audit(conn, actor, "ASSET_LINKED", "asset", asset_id, {"path": str(file_path), "category": category})
    return get_asset(conn, asset_id)


def get_asset(conn: sqlite3.Connection, asset_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM assets WHERE asset_id = ?", (asset_id,)).fetchone()
    if not row:
        raise KeyError(f"Asset {asset_id} not found")
    item = dict(row)
    item["metadata"] = json.loads(item.pop("metadata_json") or "{}")
    return item


def list_assets(
    conn: sqlite3.Connection,
    category: str | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    sql = "SELECT * FROM assets WHERE 1=1"
    params: list[Any] = []
    if category:
        sql += " AND category = ?"
        params.append(category)
    if query:
        sql += " AND (filename LIKE ? OR asset_id LIKE ?)"
        params.extend([f"%{query}%", f"%{query}%"])
    sql += " ORDER BY created_at DESC"
    rows = conn.execute(sql, params).fetchall()
    items = []
    total_bytes = 0
    missing_count = 0
    sha_counts: dict[str, int] = {}
    for r in rows:
        d = dict(r)
        exists = Path(d["storage_path"]).exists()
        if not exists and not d["is_missing"]:
            conn.execute("UPDATE assets SET is_missing = 1 WHERE asset_id = ?", (d["asset_id"],))
            d["is_missing"] = 1
        elif exists and d["is_missing"]:
            conn.execute("UPDATE assets SET is_missing = 0 WHERE asset_id = ?", (d["asset_id"],))
            d["is_missing"] = 0
        if d["is_missing"]:
            missing_count += 1
        total_bytes += int(d["size_bytes"] or 0)
        sha_counts[d["sha256"]] = sha_counts.get(d["sha256"], 0) + 1
        d["metadata"] = json.loads(d.pop("metadata_json") or "{}")
        items.append(d)

    duplicates = sum(1 for c in sha_counts.values() if c > 1)
    return {
        "items": items,
        "summary": {
            "total_assets": len(items),
            "total_size_bytes": total_bytes,
            "missing_files": missing_count,
            "duplicate_hashes": duplicates,
        },
    }


def scan_missing_and_duplicates(conn: sqlite3.Connection) -> dict[str, Any]:
    return list_assets(conn)["summary"]


def list_project_assets(conn: sqlite3.Connection, content_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT pa.id AS link_id, pa.content_id, pa.role, pa.created_at AS linked_at, "
        "a.asset_id, a.category, a.filename, a.storage_path, a.mime_type, a.size_bytes, a.sha256, a.is_reusable, a.is_missing "
        "FROM project_assets pa JOIN assets a ON pa.asset_id = a.asset_id "
        "WHERE pa.content_id = ? ORDER BY pa.id DESC",
        (content_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def link_asset_to_content(
    conn: sqlite3.Connection,
    content_id: str,
    asset_id: str,
    role: str = "visual_reference",
    actor: str = "owner",
) -> dict[str, Any]:
    item = conn.execute("SELECT content_id FROM content_items WHERE content_id = ?", (content_id,)).fetchone()
    if not item:
        raise KeyError(f"Content item {content_id} not found")
    asset = get_asset(conn, asset_id)
    now = utc_now_iso()
    conn.execute(
        "INSERT OR IGNORE INTO project_assets (content_id, asset_id, role, created_at) VALUES (?, ?, ?, ?)",
        (content_id, asset_id, role.strip() or asset["category"], now),
    )
    from .content_service import invalidate_approval_if_needed, recompute_version_hash

    invalidate_approval_if_needed(conn, content_id, actor, f"Project asset {asset_id} linked/changed after approval")
    recompute_version_hash(conn, content_id)
    record_audit(conn, actor, "PROJECT_ASSET_LINKED", "content_item", content_id, {"asset_id": asset_id, "role": role})
    return {"content_id": content_id, "asset": asset, "role": role, "project_assets": list_project_assets(conn, content_id)}
