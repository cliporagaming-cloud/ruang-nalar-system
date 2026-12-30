from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        os.environ.setdefault(k, v)


_load_dotenv(REPO_ROOT / ".env")


def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = "RUANG NALAR SYSTEM"
    version: str = "3.1.0"
    app_env: str = os.getenv("RN_APP_ENV", "development")
    host: str = os.getenv("RN_HOST", "0.0.0.0")
    port: int = int(os.getenv("RN_PORT", "8000"))
    timezone: str = os.getenv("RN_TIMEZONE", "Asia/Jakarta")
    repo_root: Path = REPO_ROOT
    data_dir: Path = (REPO_ROOT / os.getenv("RN_DATA_DIR", "./data")).resolve()
    db_path: Path = (REPO_ROOT / os.getenv("RN_DB_PATH", "./data/ruang_nalar.db")).resolve()
    database_url: str = os.getenv("RN_DATABASE_URL", "")
    remotion_dir: Path = (REPO_ROOT / os.getenv("RN_REMOTION_DIR", "./engine/remotion")).resolve()
    render_concurrency: int = int(os.getenv("RN_RENDER_CONCURRENCY", str(max(1, min(4, os.cpu_count() or 2)))))
    render_timeout_seconds: int = int(os.getenv("RN_RENDER_TIMEOUT_SECONDS", "3600"))
    admin_username: str = os.getenv("RN_ADMIN_USERNAME", "owner")
    admin_password: str = os.getenv("RN_ADMIN_PASSWORD", "ruangnalar-owner-dev")
    session_secret: str = os.getenv("RN_SESSION_SECRET", "dev-session-secret-change-before-prod")
    cookie_secure: bool = _env_bool("RN_COOKIE_SECURE", False)
    zero_cost_policy: bool = _env_bool("RN_ZERO_COST_POLICY", True)
    allow_paid_services: bool = _env_bool("RN_ALLOW_PAID_SERVICES", False)
    approval_mode: bool = _env_bool("RN_APPROVAL_MODE", True)
    publishing_dry_run: bool = _env_bool("RN_PUBLISHING_DRY_RUN", True)
    enable_live_publishing: bool = _env_bool("RN_ENABLE_LIVE_PUBLISHING", False)

    # V3.1 Cloud & Storage Provider Abstractions (Rp0 cardless defaults)
    compute_provider: str = os.getenv("RN_COMPUTE_PROVIDER", "local")  # local | cloud_worker | github_actions | render_free
    storage_provider: str = os.getenv("RN_STORAGE_PROVIDER", "local")  # local | s3_compatible | google_drive
    s3_endpoint_url: str = os.getenv("RN_S3_ENDPOINT_URL", "")
    s3_region: str = os.getenv("RN_S3_REGION", "us-west-004")
    s3_bucket: str = os.getenv("RN_S3_BUCKET", "")
    s3_access_key_id: str = os.getenv("RN_S3_ACCESS_KEY_ID", "")
    s3_secret_access_key: str = os.getenv("RN_S3_SECRET_ACCESS_KEY", "")
    worker_shared_secret: str = os.getenv("RN_WORKER_SECRET", "")
    github_actions_repo: str = os.getenv("RN_GITHUB_ACTIONS_REPO", "")
    github_actions_workflow: str = os.getenv("RN_GITHUB_ACTIONS_WORKFLOW", "cloud-render-worker.yml")
    github_actions_token: str = os.getenv("RN_GITHUB_ACTIONS_TOKEN", "")
    github_actions_ref: str = os.getenv("RN_GITHUB_ACTIONS_REF", "main")

    # V3.1 Quota Management & Security Guardrails (Strict Rp0 Hard Caps)
    max_concurrent_renders: int = int(os.getenv("RN_MAX_CONCURRENT_RENDERS", "1"))
    max_upload_mb: int = int(os.getenv("RN_MAX_UPLOAD_MB", "50"))
    monthly_render_minutes_limit: int = int(os.getenv("RN_MONTHLY_RENDER_MINUTES_LIMIT", "1800"))
    storage_quota_mb: int = int(os.getenv("RN_STORAGE_QUOTA_MB", "9500"))
    daily_publish_limit: int = int(os.getenv("RN_DAILY_PUBLISH_LIMIT", "14"))
    render_max_attempts: int = int(os.getenv("RN_RENDER_MAX_ATTEMPTS", "2"))
    quota_warn_pct: int = int(os.getenv("RN_QUOTA_WARN_PCT", "80"))
    auto_pause_on_quota: bool = _env_bool("RN_AUTO_PAUSE_ON_QUOTA", True)
    login_rate_limit_per_min: int = int(os.getenv("RN_LOGIN_RATE_LIMIT_PER_MIN", "15"))

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def renders_dir(self) -> Path:
        return self.data_dir / "renders"

    @property
    def covers_dir(self) -> Path:
        return self.data_dir / "covers"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    def ensure_dirs(self) -> None:
        for d in (
            self.data_dir,
            self.media_dir,
            self.renders_dir,
            self.covers_dir,
            self.backups_dir,
            self.exports_dir,
            self.logs_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)


def get_settings() -> Settings:
    return Settings()
