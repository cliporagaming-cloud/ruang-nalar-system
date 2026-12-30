-- V3.1 Mobile-First Cloud Edition: cloud worker orchestration, job retry/cancel, quota tracking, storage provider metadata.

CREATE TABLE render_jobs_v31 (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_id TEXT NOT NULL REFERENCES content_items(content_id) ON DELETE CASCADE,
    composition TEXT NOT NULL CHECK (composition IN ('RNLong', 'RNShort')),
    status TEXT NOT NULL CHECK (status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED', 'PAUSED_QUOTA')),
    progress_pct INTEGER NOT NULL DEFAULT 0,
    worker_mode TEXT NOT NULL DEFAULT 'local',
    worker_id TEXT DEFAULT '',
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 2,
    pid INTEGER,
    heartbeat_at TEXT,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    duration_rendered_seconds REAL DEFAULT 0.0,
    output_asset_id TEXT REFERENCES assets(asset_id) ON DELETE SET NULL,
    output_path TEXT DEFAULT '',
    probe_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT DEFAULT '',
    started_at TEXT,
    finished_at TEXT,
    created_at TEXT NOT NULL
);

INSERT INTO render_jobs_v31 (
    id, content_id, composition, status, progress_pct,
    output_asset_id, output_path, probe_json, error_message, started_at, finished_at, created_at
)
SELECT
    id, content_id, composition, status, progress_pct,
    output_asset_id, output_path, probe_json, error_message, started_at, finished_at, created_at
FROM render_jobs;

DROP TABLE render_jobs;
ALTER TABLE render_jobs_v31 RENAME TO render_jobs;

CREATE INDEX IF NOT EXISTS idx_render_jobs_status_created ON render_jobs(status, created_at);

CREATE TABLE IF NOT EXISTS cloud_workers (
    worker_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'local',
    status TEXT NOT NULL CHECK (status IN ('ONLINE', 'BUSY', 'OFFLINE', 'PAUSED')) DEFAULT 'ONLINE',
    max_concurrent INTEGER NOT NULL DEFAULT 1,
    capabilities_json TEXT NOT NULL DEFAULT '{}',
    last_heartbeat_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quota_usage_periods (
    period_key TEXT PRIMARY KEY,
    render_minutes_used REAL NOT NULL DEFAULT 0.0,
    render_jobs_count INTEGER NOT NULL DEFAULT 0,
    upload_bytes_used INTEGER NOT NULL DEFAULT 0,
    publish_jobs_count INTEGER NOT NULL DEFAULT 0,
    storage_bytes_current INTEGER NOT NULL DEFAULT 0,
    quota_paused INTEGER NOT NULL DEFAULT 0,
    pause_reason TEXT DEFAULT '',
    updated_at TEXT NOT NULL
);

ALTER TABLE assets ADD COLUMN storage_backend TEXT NOT NULL DEFAULT 'local';
ALTER TABLE assets ADD COLUMN storage_key TEXT DEFAULT '';
