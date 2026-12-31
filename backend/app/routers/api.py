from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import FileResponse, Response as FastAPIResponse
from pydantic import BaseModel, Field

from ..config import Settings
from ..db.database import get_database_backend_info, utc_now_iso
from ..deps import (
    get_cfg,
    get_current_user,
    get_db,
    read_upload_limited,
    require_admin,
    require_editor,
    require_worker_or_editor,
    require_worker_or_user,
)
from ..providers import get_cloud_provider_catalog, get_storage_provider
from ..security import (
    generate_session_token,
    hash_session_token,
    session_expiry,
    verify_password,
    verify_worker_secret,
)
from ..services import (
    admin_service,
    analytics_service,
    approval_service,
    asset_service,
    audio_service,
    content_service,
    metadata_service,
    notification_service,
    publishing_service,
    qc_service,
    quota_service,
    render_service,
    scheduler_service,
    shorts_service,
    workspace_service,
)
from ..services.audit_service import record_audit
from ..state_machine import InvalidStateTransitionError

router = APIRouter(prefix="/api/v1")


# ==============================================================================
# Pydantic Request Schemas
# ==============================================================================

class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=256)


class UserCreateRequest(BaseModel):
    username: str
    password: str
    role: str = "editor"


class UserUpdateRequest(BaseModel):
    role: str | None = None
    is_active: bool | None = None


class SettingUpdateRequest(BaseModel):
    value: Any


class IntegrationUpdateRequest(BaseModel):
    enabled: bool | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class TopicSuggestRequest(BaseModel):
    seed_topic: str
    pillar: str = "Psikologi Diri"
    audience_context: str = ""


class TopicCreateRequest(BaseModel):
    title: str
    premise: str = ""
    audience_problem: str = ""
    psychological_concept: str = ""
    story_angle: str = ""
    key_message: str = ""
    pillar: str = "Psikologi Diri"
    relevance_score: float = 8.0
    novelty_score: float | None = None
    editorial_notes: str = ""
    outline: list[dict[str, Any]] | None = None
    suggested_shorts: list[dict[str, Any]] | None = None
    cover_brief: dict[str, Any] | None = None


class ReferenceCreateRequest(BaseModel):
    claim_text: str
    source_title: str
    publisher: str
    published_date: str | None = None
    url: str = ""
    verification_status: str = "NEEDS_HUMAN_REVIEW"
    notes: str = ""
    content_id: str | None = None


class ReferenceVerifyRequest(BaseModel):
    verification_status: str
    notes: str | None = None


class PromoteTopicRequest(BaseModel):
    format: str = "long"
    parent_long_id: str | None = None


class ContentCreateRequest(BaseModel):
    format: str = "long"
    title: str
    pillar: str = "Psikologi Diri"
    topic_id: int | None = None
    parent_long_id: str | None = None
    parent_long_url: str | None = None
    target_duration_seconds: float | None = None


class StateTransitionRequest(BaseModel):
    to_state: str
    reason: str = ""


class ScriptSaveRequest(BaseModel):
    script_text: str
    outline: list[dict[str, Any]] = Field(default_factory=list)
    hook_text: str = ""
    cta_text: str = ""
    revision_note: str = ""


class ScriptDraftGenerateRequest(BaseModel):
    target_minutes: int = 12


class ScenePlanSaveRequest(BaseModel):
    plan: dict[str, Any]


class AudioMixUpdateRequest(BaseModel):
    voice_gain: float = Field(1.0, ge=0.0, le=2.0)
    bg_music_gain: float = Field(0.14, ge=0.0, le=1.0)
    bg_music_asset_id: str | None = None


class ProjectAssetLinkRequest(BaseModel):
    asset_id: str
    role: str = "visual_reference"


class ShortsExtractRequest(BaseModel):
    count: int = 4


class SubtitleAlignRequest(BaseModel):
    custom_segments: list[dict[str, Any]] | None = None
    verify_human: bool = False


class MetadataUpdateRequest(BaseModel):
    title: str
    description_or_caption: str
    tags: list[str] = Field(default_factory=list)
    hashtags: list[str] = Field(default_factory=list)
    pinned_comment_draft: str = ""
    story_poll: dict[str, Any] = Field(default_factory=dict)
    cover_asset_id: str | None = None


class ApprovalDecisionRequest(BaseModel):
    decision: str
    reviewer_note: str = ""


class ScheduleSlotUpdateRequest(BaseModel):
    slot_label: str | None = None
    time_wib: str | None = None
    enabled: bool | None = None


class PublishScheduleRequest(BaseModel):
    platforms: list[str] = Field(default_factory=lambda: ["youtube", "instagram", "facebook", "tiktok"])
    scheduled_at_jakarta: str | None = None
    dry_run: bool = True


class AnalyticsRecordRequest(BaseModel):
    platform: str
    platform_post_id: str = ""
    views: int | None = None
    watch_time_seconds: int | None = None
    avg_view_duration_seconds: float | None = None
    retention_pct: float | None = None
    ctr_pct: float | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    followers_gained: int | None = None
    data_origin: str = "REAL_OBSERVED"
    metric_source: str = "manual_entry"


class WorkspaceImportRequest(BaseModel):
    csv_text: str
    conflict_policy: str = "db_wins"


class QuotaLimitsUpdateRequest(BaseModel):
    max_concurrent_renders: int | None = None
    max_upload_mb: int | None = None
    monthly_render_minutes_limit: int | None = None
    storage_quota_mb: int | None = None
    daily_publish_limit: int | None = None
    render_max_attempts: int | None = None
    quota_warn_pct: int | None = None
    auto_pause_on_quota: bool | None = None
    allow_paid_services: bool | None = None


class QuotaPauseRequest(BaseModel):
    reason: str = "Dijeda manual oleh owner"


class QuotaSimulateRequest(BaseModel):
    add_render_minutes: float = 0.0
    force_pause: bool = False
    reason: str = "Simulasi kuota gratis habis"


class WorkerHeartbeatRequest(BaseModel):
    worker_id: str = Field(min_length=2, max_length=120)
    display_name: str = ""
    provider: str = "cloud_worker"
    status: str = "ONLINE"
    max_concurrent: int = 1
    capabilities: dict[str, Any] = Field(default_factory=dict)


class WorkerClaimRequest(BaseModel):
    worker_id: str = Field(min_length=2, max_length=120)
    provider: str = "cloud_worker"
    job_id: int | None = None


class WorkerProgressRequest(BaseModel):
    worker_id: str
    progress_pct: int = Field(ge=0, le=99)


class WorkerFailRequest(BaseModel):
    worker_id: str
    error_message: str


# ==============================================================================
# Public Health & Auth
# ==============================================================================

@router.get("/health")
def public_health(settings: Settings = Depends(get_cfg)) -> dict[str, Any]:
    return {"status": "OK", "app_name": settings.app_name, "version": settings.version}


@router.post("/auth/login")
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    limiter = getattr(request.app.state, "rate_limiter", None)
    if limiter is not None:
        client_host = request.client.host if request.client else "unknown"
        bucket = f"login:{client_host}:{body.username.strip().lower()}"
        allowed, retry_after = limiter.check(bucket, settings.login_rate_limit_per_min)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Terlalu banyak percobaan login. Coba lagi dalam {retry_after} detik.",
                headers={"Retry-After": str(retry_after)},
            )

    user = conn.execute(
        "SELECT id, username, role, password_hash, is_active FROM users WHERE username = ?",
        (body.username.strip(),),
    ).fetchone()
    if not user or not user["is_active"] or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    raw_token = generate_session_token()
    tok_hash = hash_session_token(raw_token, settings.session_secret)
    now = utc_now_iso()
    exp = session_expiry()
    ua = request.headers.get("user-agent", "")[:240]
    conn.execute(
        "INSERT INTO sessions (user_id, token_hash, user_agent, expires_at, last_seen_at, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (user["id"], tok_hash, ua, exp, now, now),
    )
    record_audit(conn, user["username"], "USER_LOGIN", "user", str(user["id"]), {"ua": ua})
    conn.commit()
    response.set_cookie(
        key="rn_session",
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=7 * 24 * 3600,
    )
    return {
        "user": {"id": user["id"], "username": user["username"], "role": user["role"]},
        "token": raw_token,
        "expires_at": exp,
    }


@router.post("/auth/logout")
def logout(
    response: Response,
    user: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    conn.execute("DELETE FROM sessions WHERE id = ?", (user["session_id"],))
    record_audit(conn, user["username"], "USER_LOGOUT", "session", str(user["session_id"]), {})
    conn.commit()
    response.delete_cookie("rn_session")
    return {"ok": True}


@router.get("/auth/me")
def me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return {"user": user}


@router.get("/auth/sessions")
def my_sessions(
    user: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, user_agent, expires_at, last_seen_at, created_at FROM sessions WHERE user_id = ? ORDER BY id DESC",
        (user["user_id"],),
    ).fetchall()
    return [{**dict(r), "is_current": r["id"] == user["session_id"]} for r in rows]


@router.delete("/auth/sessions/{session_id}")
def revoke_session(
    session_id: int,
    user: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    conn.execute("DELETE FROM sessions WHERE id = ? AND user_id = ?", (session_id, user["user_id"]))
    return {"ok": True}


# ==============================================================================
# Module 1 & 16: Admin, System Health, Integrations, Logs, Backup/Restore
# ==============================================================================

@router.get("/system/health")
def system_health_user(
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    return admin_service.get_system_health(conn, settings)


@router.get("/admin/health")
def admin_health(
    _: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    return admin_service.get_system_health(conn, settings)


@router.get("/admin/users")
def list_users_endpoint(
    _: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    return admin_service.list_users(conn)


@router.post("/admin/users")
def create_user_endpoint(
    body: UserCreateRequest,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return admin_service.create_user(conn, body.username, body.password, body.role, user["username"], user["role"])
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.patch("/admin/users/{user_id}")
def update_user_endpoint(
    user_id: int,
    body: UserUpdateRequest,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return admin_service.update_user_account(
            conn, user_id, body.role, body.is_active, user["username"], user["role"]
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/admin/settings")
def get_settings_map(
    _: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    return admin_service.list_settings(conn)


@router.put("/admin/settings/{key}")
def put_setting(
    key: str,
    body: SettingUpdateRequest,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return admin_service.update_setting(conn, key, body.value, user["username"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/admin/integrations")
def get_integrations(
    _: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    return admin_service.list_integrations(conn)


@router.put("/admin/integrations/{provider}")
def update_integration(
    provider: str,
    body: IntegrationUpdateRequest,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return admin_service.update_integration_config(conn, provider, body.enabled, body.config, user["username"])
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/admin/integrations/{provider}/test")
def test_integration(
    provider: str,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return admin_service.test_integration_connection(conn, provider, user["username"])
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/admin/logs/audit")
def list_audit_logs(
    limit: int = 100,
    _: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


@router.get("/admin/logs/errors")
def list_error_logs(
    limit: int = 100,
    _: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM error_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


@router.post("/admin/logs/errors/{error_id}/resolve")
def resolve_error(
    error_id: int,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    conn.execute("UPDATE error_logs SET resolved = 1 WHERE id = ?", (error_id,))
    record_audit(conn, user["username"], "ERROR_RESOLVED", "error_log", str(error_id), {})
    return {"ok": True}


@router.get("/admin/backups")
def list_backups(
    _: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM backups ORDER BY id DESC").fetchall()]


@router.post("/admin/backups")
def create_backup_endpoint(
    notes: str = "",
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    return admin_service.create_backup(conn, settings, user["username"], notes=notes)


@router.post("/admin/backups/{backup_id}/verify")
def verify_backup_endpoint(
    backup_id: int,
    _: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM backups WHERE id = ?", (backup_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Backup not found")
    res = admin_service.verify_backup_archive(Path(row["file_path"]), row["sha256"])
    conn.execute("UPDATE backups SET verified = ? WHERE id = ?", (1 if res["ok"] else 0, backup_id))
    return res


@router.post("/admin/backups/{backup_id}/restore")
def restore_backup_endpoint(
    backup_id: int,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM backups WHERE id = ?", (backup_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Backup not found")
    try:
        res = admin_service.restore_backup_archive(Path(row["file_path"]), settings.db_path, active_conn=conn)
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/admin/backups/{backup_id}/download")
def download_backup_endpoint(
    backup_id: int,
    _: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> FileResponse:
    row = conn.execute("SELECT * FROM backups WHERE id = ?", (backup_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Backup not found")
    path = Path(row["file_path"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="Backup archive missing on disk")
    return FileResponse(path=str(path), media_type="application/zip", filename=row["filename"])


# ==============================================================================
# Module 2: Content Director
# ==============================================================================

@router.get("/topics")
def get_topics(
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    return content_service.list_topics(conn)


@router.post("/topics/suggest")
def suggest_topic(
    body: TopicSuggestRequest,
    _: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return content_service.suggest_topic_blueprint(conn, body.seed_topic, body.pillar, body.audience_context)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/topics")
def post_topic(
    body: TopicCreateRequest,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    return content_service.create_topic(conn, body.model_dump(), user["username"])


@router.get("/topics/{topic_id}")
def get_topic(
    topic_id: int,
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return content_service.get_topic(conn, topic_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/topics/{topic_id}/references")
def add_topic_reference(
    topic_id: int,
    body: ReferenceCreateRequest,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    return content_service.add_research_reference(conn, topic_id, body.content_id, body.model_dump(), user["username"])


@router.patch("/references/{ref_id}")
def verify_reference(
    ref_id: int,
    body: ReferenceVerifyRequest,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    if body.verification_status not in {"VERIFIED", "NEEDS_HUMAN_REVIEW", "UNSUPPORTED"}:
        raise HTTPException(status_code=400, detail="Invalid verification_status")
    conn.execute(
        "UPDATE research_references SET verification_status = ?, notes = COALESCE(?, notes) WHERE id = ?",
        (body.verification_status, body.notes, ref_id),
    )
    row = conn.execute("SELECT * FROM research_references WHERE id = ?", (ref_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Reference not found")
    record_audit(conn, user["username"], "REFERENCE_VERIFIED", "research_reference", str(ref_id), {"status": body.verification_status})
    return dict(row)


@router.post("/topics/{topic_id}/promote")
def promote_topic(
    topic_id: int,
    body: PromoteTopicRequest,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return content_service.create_content_item_from_topic(
            conn, topic_id, fmt=body.format, parent_long_id=body.parent_long_id, actor=user["username"]
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ==============================================================================
# Module 3, 4, 5, 6, 8, 9, 10: Content Items, Long/Shorts, Audio, Render, QC, Approval
# ==============================================================================

@router.get("/content")
def list_content(
    fmt: str | None = None,
    state: str | None = None,
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    return content_service.list_content_items(conn, fmt=fmt, state=state)


@router.post("/content")
def create_content(
    body: ContentCreateRequest,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    return content_service.create_content_item_direct(conn, body.model_dump(), user["username"])


@router.get("/content/{content_id}")
def get_content(
    content_id: str,
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return content_service.get_content_detail(conn, content_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/content/{content_id}/transition")
def transition_state(
    content_id: str,
    body: StateTransitionRequest,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return content_service.transition_content_state(conn, content_id, body.to_state, user["username"], body.reason)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/content/{content_id}/scripts")
def save_script(
    content_id: str,
    body: ScriptSaveRequest,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return content_service.save_script_revision(
            conn,
            content_id,
            body.script_text,
            body.outline,
            body.hook_text,
            body.cta_text,
            body.revision_note,
            user["username"],
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/content/{content_id}/scripts/generate-draft")
def generate_long_script(
    content_id: str,
    body: ScriptDraftGenerateRequest,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return content_service.generate_long_script_draft(
            conn, content_id, target_minutes=body.target_minutes, actor=user["username"]
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/content/{content_id}/scene-plan/generate")
def generate_scene_plan(
    content_id: str,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return content_service.generate_scene_plan_from_script(conn, content_id, user["username"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.put("/content/{content_id}/scene-plan")
def put_scene_plan(
    content_id: str,
    body: ScenePlanSaveRequest,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return content_service.save_scene_plan(conn, content_id, body.plan, user["username"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/content/{content_id}/assets/link")
def link_project_asset(
    content_id: str,
    body: ProjectAssetLinkRequest,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return asset_service.link_asset_to_content(conn, content_id, body.asset_id, body.role, actor=user["username"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/content/{content_id}/shorts/extract")
def extract_shorts(
    content_id: str,
    body: ShortsExtractRequest,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    try:
        return shorts_service.extract_short_candidates_from_long(conn, content_id, body.count, user["username"])
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/short-candidates/{candidate_id}/promote")
def promote_short_candidate(
    candidate_id: int,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return shorts_service.promote_candidate_to_short(conn, candidate_id, user["username"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/content/{content_id}/audio/upload")
async def upload_audio(
    content_id: str,
    file: UploadFile = File(...),
    source_type: str = Form("google_ai_studio_manual"),
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    limits = quota_service.get_effective_limits(conn, settings)
    raw = await read_upload_limited(file, limits["max_upload_mb"] * 1024 * 1024)
    try:
        return audio_service.ingest_voiceover_audio(
            conn, settings, content_id, file.filename or "voiceover.mp3", raw, source_type=source_type, actor=user["username"]
        )
    except PermissionError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/content/{content_id}/audio/mix")
def set_audio_mix(
    content_id: str,
    body: AudioMixUpdateRequest,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return content_service.update_audio_mix(
            conn,
            content_id,
            voice_gain=body.voice_gain,
            bg_music_gain=body.bg_music_gain,
            bg_music_asset_id=body.bg_music_asset_id,
            actor=user["username"],
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/content/{content_id}/audio/normalize")
def normalize_audio(
    content_id: str,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    try:
        return audio_service.normalize_latest_audio(conn, settings, content_id, actor=user["username"])
    except (KeyError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/content/{content_id}/subtitles/align")
def align_subtitles(
    content_id: str,
    body: SubtitleAlignRequest,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    try:
        return audio_service.align_subtitles_from_actual_audio(
            conn, settings, content_id, custom_segments=body.custom_segments, verify_human=body.verify_human, actor=user["username"]
        )
    except (KeyError, ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/content/{content_id}/metadata/generate")
def generate_metadata(
    content_id: str,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> list[dict[str, Any]]:
    try:
        return metadata_service.generate_platform_metadata_bundle(conn, settings, content_id, actor=user["username"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.put("/content/{content_id}/metadata/{platform}")
def update_metadata(
    content_id: str,
    platform: str,
    body: MetadataUpdateRequest,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return metadata_service.upsert_platform_metadata(
            conn,
            content_id,
            platform,
            body.title,
            body.description_or_caption,
            body.tags,
            body.hashtags,
            body.pinned_comment_draft,
            body.story_poll,
            cover_asset_id=body.cover_asset_id,
            actor=user["username"],
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/content/{content_id}/render")
def queue_render(
    content_id: str,
    request: Request,
    execute_immediately: bool = False,
    worker_mode: str | None = None,
    trigger_cloud: bool = False,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    try:
        job = render_service.enqueue_render_job(
            conn,
            content_id,
            actor=user["username"],
            settings=settings,
            worker_mode=worker_mode,
            trigger_cloud=trigger_cloud,
            backend_public_url=str(request.base_url).rstrip("/"),
        )
        if execute_immediately:
            job = render_service.execute_render_job(conn, settings, job["id"], actor=user["username"])
        return job
    except PermissionError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    except (KeyError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/renders/{job_id}/run")
def run_render_now(
    job_id: int,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    try:
        return render_service.execute_render_job(conn, settings, job_id, actor=user["username"])
    except PermissionError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    except (KeyError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/renders/{job_id}/cancel")
def cancel_render(
    job_id: int,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return render_service.cancel_render_job(conn, job_id, actor=user["username"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/renders/{job_id}/retry")
def retry_render(
    job_id: int,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    try:
        return render_service.retry_render_job(conn, settings, job_id, actor=user["username"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/renders")
def list_renders(
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT rj.*, ci.title AS content_title, ci.format AS content_format "
        "FROM render_jobs rj LEFT JOIN content_items ci ON rj.content_id = ci.content_id "
        "ORDER BY rj.id DESC LIMIT 100"
    ).fetchall()
    return [dict(r) for r in rows]


@router.get("/renders/{job_id}")
def get_render_job(
    job_id: int,
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM render_jobs WHERE id = ?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Render job not found")
    return dict(row)


# ==============================================================================
# V3.1 Cloud Worker Protocol & Quota Management
# ==============================================================================

@router.get("/worker/list")
def get_workers(
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    return render_service.list_cloud_workers(conn)


@router.post("/worker/heartbeat")
def worker_heartbeat(
    body: WorkerHeartbeatRequest,
    _: dict[str, Any] = Depends(require_worker_or_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    return render_service.register_cloud_worker(
        conn,
        body.worker_id,
        body.display_name,
        provider=body.provider,
        status=body.status,
        max_concurrent=body.max_concurrent,
        capabilities=body.capabilities,
    )


@router.post("/worker/claim-render")
def worker_claim_render(
    body: WorkerClaimRequest,
    _: dict[str, Any] = Depends(require_worker_or_editor),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> Any:
    try:
        claimed = render_service.claim_render_job(
            conn, settings, worker_id=body.worker_id, worker_mode=body.provider, target_job_id=body.job_id
        )
    except PermissionError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    if claimed is None:
        return FastAPIResponse(status_code=status.HTTP_204_NO_CONTENT)
    return claimed


@router.post("/worker/render/{job_id}/progress")
def worker_progress(
    job_id: int,
    body: WorkerProgressRequest,
    _: dict[str, Any] = Depends(require_worker_or_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return render_service.update_remote_render_progress(conn, job_id, body.worker_id, body.progress_pct)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/worker/render/{job_id}/complete")
async def worker_complete(
    job_id: int,
    file: UploadFile = File(...),
    worker_id: str = Form("cloud_worker"),
    elapsed_seconds: float = Form(0.0),
    _: dict[str, Any] = Depends(require_worker_or_editor),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    limits = quota_service.get_effective_limits(conn, settings)
    raw = await read_upload_limited(file, max(limits["max_upload_mb"], 250) * 1024 * 1024)
    try:
        return render_service.complete_remote_render(
            conn, settings, job_id, worker_id, raw, file.filename or f"render_{job_id}.mp4", elapsed_seconds
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/worker/render/{job_id}/fail")
def worker_fail(
    job_id: int,
    body: WorkerFailRequest,
    _: dict[str, Any] = Depends(require_worker_or_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return render_service.fail_remote_render(conn, job_id, body.worker_id, body.error_message)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/cloud/providers")
def list_cloud_providers(
    _: dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    return {
        "active": {
            "compute_provider": settings.compute_provider,
            "storage": get_storage_provider(settings).health(),
            "database": get_database_backend_info(settings),
        },
        "catalog": get_cloud_provider_catalog(),
    }


@router.get("/quota/status")
def get_quota(
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    return quota_service.get_quota_status(conn, settings)


@router.put("/quota/limits")
def put_quota_limits(
    body: QuotaLimitsUpdateRequest,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    try:
        return quota_service.update_quota_limits(conn, settings, body.model_dump(), actor=user["username"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/quota/pause")
def pause_quota(
    body: QuotaPauseRequest,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    return quota_service.pause_for_quota(conn, body.reason, actor=user["username"])


@router.post("/quota/resume")
def resume_quota(
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    return quota_service.resume_from_quota(conn, actor=user["username"])


@router.post("/quota/simulate")
def simulate_quota(
    body: QuotaSimulateRequest,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    if body.add_render_minutes > 0:
        quota_service.record_render_consumption(conn, settings, body.add_render_minutes * 60.0, actor=user["username"])
    if body.force_pause:
        quota_service.pause_for_quota(conn, body.reason, actor=user["username"])
    return quota_service.get_quota_status(conn, settings)


@router.post("/content/{content_id}/qc/run")
def run_qc(
    content_id: str,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    try:
        return qc_service.run_qc_checks(conn, settings, content_id, actor=user["username"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/content/{content_id}/qc/acknowledge")
def ack_qc(
    content_id: str,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    return qc_service.acknowledge_qc_warnings(conn, content_id, actor=user["username"])


@router.post("/content/{content_id}/approval")
def decide_approval(
    content_id: str,
    body: ApprovalDecisionRequest,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return approval_service.record_human_decision(
            conn, content_id, body.decision, reviewer=user["username"], reviewer_note=body.reviewer_note
        )
    except approval_service.ApprovalBlockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ==============================================================================
# Module 7: Media & Asset Library
# ==============================================================================

@router.get("/assets")
def list_assets(
    category: str | None = None,
    q: str | None = None,
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    return asset_service.list_assets(conn, category=category, query=q)


@router.post("/assets/upload")
async def upload_asset(
    file: UploadFile = File(...),
    category: str = Form("image"),
    content_id: str | None = Form(None),
    role: str | None = Form(None),
    is_reusable: bool = Form(True),
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    limits = quota_service.get_effective_limits(conn, settings)
    raw = await read_upload_limited(file, limits["max_upload_mb"] * 1024 * 1024)
    try:
        return asset_service.register_file_asset(
            conn, settings, file.filename or "asset.bin", raw, category, content_id=content_id, role=role, is_reusable=is_reusable, actor=user["username"]
        )
    except PermissionError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/assets/scan")
def scan_assets(
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    return asset_service.scan_missing_and_duplicates(conn)


@router.get("/assets/{asset_id}/file")
def get_asset_file(
    asset_id: str,
    download: bool = False,
    _: dict[str, Any] = Depends(require_worker_or_user),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> Any:
    try:
        asset = asset_service.get_asset(conn, asset_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    path = Path(asset["storage_path"])
    disposition_type = "attachment" if download else "inline"
    if path.exists():
        headers = {"Content-Disposition": f'{disposition_type}; filename="{asset["filename"]}"'}
        return FileResponse(path=str(path), media_type=asset["mime_type"], filename=asset["filename"], headers=headers)
    storage = get_storage_provider(settings)
    if asset.get("storage_key") and storage.exists(asset["storage_path"], asset["storage_key"]):
        blob = storage.get_bytes(asset["storage_path"], asset["storage_key"])
        return FastAPIResponse(
            content=blob,
            media_type=asset["mime_type"],
            headers={"Content-Disposition": f'{disposition_type}; filename="{asset["filename"]}"'},
        )
    raise HTTPException(status_code=404, detail="Asset file missing on storage")


# ==============================================================================
# Module 11 & 12: Scheduler, Publishing, Manual Tasks
# ==============================================================================

@router.get("/scheduler/slots")
def get_slots(
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    return scheduler_service.list_schedule_slots(conn)


@router.put("/scheduler/slots/{slot_id}")
def update_slot(
    slot_id: int,
    body: ScheduleSlotUpdateRequest,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return scheduler_service.update_schedule_slot(
            conn, slot_id, time_wib=body.time_wib, enabled=body.enabled, slot_label=body.slot_label, actor=user["username"]
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/publishing/capabilities")
def publish_capabilities(_: dict[str, Any] = Depends(get_current_user)) -> list[dict[str, Any]]:
    return publishing_service.get_platform_capabilities()


@router.get("/publishing/queue")
def publish_queue(
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    return scheduler_service.list_publish_queue(conn)


@router.post("/content/{content_id}/publish/schedule")
def schedule_publish(
    content_id: str,
    body: PublishScheduleRequest,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> list[dict[str, Any]]:
    try:
        return scheduler_service.schedule_publish_jobs(
            conn,
            content_id,
            body.platforms,
            scheduled_at_jakarta=body.scheduled_at_jakarta,
            dry_run=body.dry_run,
            actor=user["username"],
            settings=settings,
        )
    except approval_service.ApprovalBlockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/publishing/jobs/{job_id}/run")
def run_publish_job(
    job_id: int,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    try:
        return publishing_service.execute_publish_job(conn, settings, job_id, actor=user["username"])
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/publishing/jobs/{job_id}/pause")
def pause_job(
    job_id: int,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    return scheduler_service.pause_or_resume_job(conn, job_id, pause=True, actor=user["username"])


@router.post("/publishing/jobs/{job_id}/resume")
def resume_job(
    job_id: int,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    return scheduler_service.pause_or_resume_job(conn, job_id, pause=False, actor=user["username"])


@router.post("/publishing/jobs/{job_id}/retry")
def retry_job(
    job_id: int,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return scheduler_service.retry_failed_job(conn, job_id, actor=user["username"])
    except approval_service.ApprovalBlockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/manual-tasks")
def list_manual_tasks(
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM manual_tasks ORDER BY id DESC").fetchall()]


@router.post("/manual-tasks/{task_id}/complete")
def complete_manual_task(
    task_id: int,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    return publishing_service.complete_manual_task(conn, task_id, actor=user["username"])


# ==============================================================================
# Module 13, 14, 15: Analytics, Notifications, Google Workspace Sync
# ==============================================================================

@router.get("/analytics")
def get_analytics(
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    return analytics_service.get_analytics_overview(conn)


@router.post("/analytics/{content_id}")
def add_analytics(
    content_id: str,
    body: AnalyticsRecordRequest,
    user: dict[str, Any] = Depends(require_editor),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return analytics_service.record_analytics_snapshot(
            conn, content_id, body.platform, body.model_dump(), actor=user["username"]
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/notifications")
def get_notifications(
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    return notification_service.list_notifications(conn)


@router.post("/notifications/{notif_id}/dispatch")
def dispatch_notification(
    notif_id: int,
    _: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return notification_service.dispatch_notification(conn, notif_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/workspace/export")
def export_workspace(
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
    settings: Settings = Depends(get_cfg),
) -> dict[str, Any]:
    return workspace_service.export_control_center_bundle(conn, settings, actor=user["username"])


@router.post("/workspace/import")
def import_workspace(
    body: WorkspaceImportRequest,
    user: dict[str, Any] = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    try:
        return workspace_service.import_calendar_csv_rows(conn, body.csv_text, body.conflict_policy, actor=user["username"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/workspace/logs")
def workspace_logs(
    _: dict[str, Any] = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM workspace_sync_logs ORDER BY id DESC LIMIT 50").fetchall()]
