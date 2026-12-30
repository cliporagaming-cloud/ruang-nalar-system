from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any, Iterator

from fastapi import Cookie, Depends, Header, HTTPException, UploadFile, status

from .config import Settings, get_settings
from .db.database import get_connection, utc_now_iso
from .security import hash_session_token, verify_worker_secret


def get_cfg() -> Settings:
    return get_settings()


def get_db(settings: Settings = Depends(get_cfg)) -> Iterator[sqlite3.Connection]:
    conn = get_connection(settings.db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_current_user(
    rn_session: str | None = Cookie(default=None),
    authorization: str | None = Header(default=None),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    token = rn_session
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    tok_hash = hash_session_token(token, settings.session_secret)
    row = conn.execute(
        "SELECT s.id AS session_id, s.expires_at, u.id AS user_id, u.username, u.role, u.is_active "
        "FROM sessions s JOIN users u ON s.user_id = u.id WHERE s.token_hash = ?",
        (tok_hash,),
    ).fetchone()
    if not row or not row["is_active"]:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or inactive session")

    exp = datetime.fromisoformat(row["expires_at"])
    if exp <= datetime.now(timezone.utc):
        conn.execute("DELETE FROM sessions WHERE id = ?", (row["session_id"],))
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")

    conn.execute("UPDATE sessions SET last_seen_at = ? WHERE id = ?", (utc_now_iso(), row["session_id"]))
    return {
        "user_id": row["user_id"],
        "username": row["username"],
        "role": row["role"],
        "session_id": row["session_id"],
    }


def require_admin(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    if user["role"] not in {"owner", "admin"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role: owner/admin required")
    return user


def require_editor(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    if user["role"] not in {"owner", "admin", "editor"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role: editor or higher required")
    return user


def require_worker_or_editor(
    x_rn_worker_secret: str | None = Header(default=None, alias="X-RN-Worker-Secret"),
    x_worker_secret: str | None = Header(default=None),
    rn_session: str | None = Cookie(default=None),
    authorization: str | None = Header(default=None),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    provided_secret = x_rn_worker_secret or x_worker_secret
    if settings.worker_shared_secret and provided_secret:
        if verify_worker_secret(provided_secret, settings.worker_shared_secret):
            return {"user_id": 0, "username": "cloud_worker", "role": "worker", "session_id": 0}
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid worker secret")
    if settings.worker_shared_secret and authorization and authorization.lower().startswith("worker "):
        token = authorization.split(" ", 1)[1].strip()
        if verify_worker_secret(token, settings.worker_shared_secret):
            return {"user_id": 0, "username": "cloud_worker", "role": "worker", "session_id": 0}
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid worker secret")
    user = get_current_user(rn_session=rn_session, authorization=authorization, conn=conn, settings=settings)
    if user["role"] not in {"owner", "admin", "editor"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role for worker operation")
    return user


def require_worker_or_user(
    x_rn_worker_secret: str | None = Header(default=None, alias="X-RN-Worker-Secret"),
    x_worker_secret: str | None = Header(default=None),
    rn_session: str | None = Cookie(default=None),
    authorization: str | None = Header(default=None),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    provided_secret = x_rn_worker_secret or x_worker_secret
    if settings.worker_shared_secret and provided_secret:
        if verify_worker_secret(provided_secret, settings.worker_shared_secret):
            return {"user_id": 0, "username": "cloud_worker", "role": "worker", "session_id": 0}
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid worker secret")
    if settings.worker_shared_secret and authorization and authorization.lower().startswith("worker "):
        token = authorization.split(" ", 1)[1].strip()
        if verify_worker_secret(token, settings.worker_shared_secret):
            return {"user_id": 0, "username": "cloud_worker", "role": "worker", "session_id": 0}
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid worker secret")
    return get_current_user(rn_session=rn_session, authorization=authorization, conn=conn, settings=settings)


async def read_upload_limited(upload: UploadFile, max_bytes: int) -> bytes:
    """Read upload stream safely in chunks to enforce upload quota before unbounded memory buffering."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(262_144)  # 256 KB
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"Upload file exceeds configured quota limit ({max_bytes // (1024 * 1024)} MB).",
            )
        chunks.append(chunk)
    return b"".join(chunks)
