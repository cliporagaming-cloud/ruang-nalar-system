-- V3.0 Enhancements: extended RBAC roles, cover brief columns, analytics CTR/origin tracking, and indexes.

CREATE TABLE users_v3 (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK (role IN ('owner', 'admin', 'editor', 'viewer')),
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

INSERT INTO users_v3 (id, username, role, password_hash, is_active, created_at)
SELECT id, username, role, password_hash, is_active, created_at FROM users;

DROP TABLE users;
ALTER TABLE users_v3 RENAME TO users;

ALTER TABLE topics ADD COLUMN cover_brief_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE content_items ADD COLUMN cover_brief_json TEXT NOT NULL DEFAULT '{}';

ALTER TABLE analytics_snapshots ADD COLUMN ctr_pct REAL;
ALTER TABLE analytics_snapshots ADD COLUMN data_origin TEXT NOT NULL DEFAULT 'REAL_OBSERVED';

CREATE INDEX IF NOT EXISTS idx_content_items_state ON content_items(state);
CREATE INDEX IF NOT EXISTS idx_content_items_format ON content_items(format);
CREATE INDEX IF NOT EXISTS idx_publish_jobs_status_sched ON publish_jobs(status, scheduled_at_jakarta);
CREATE INDEX IF NOT EXISTS idx_analytics_content_platform_time ON analytics_snapshots(content_id, platform, retrieved_at);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON audit_logs(created_at);
CREATE INDEX IF NOT EXISTS idx_notifications_status ON notifications(delivery_status, created_at);
