PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK (role IN ('owner', 'admin')),
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    user_agent TEXT DEFAULT '',
    expires_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS system_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS integration_configs (
    provider TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    category TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK (
        status IN (
            'NOT_CONFIGURED',
            'CONFIGURED_NOT_TESTED',
            'CONNECTED',
            'EXPIRED',
            'FAILED',
            'DISABLED'
        )
    ),
    config_json TEXT NOT NULL DEFAULT '{}',
    last_tested_at TEXT,
    last_test_result TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS error_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    component TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('INFO', 'WARNING', 'ERROR', 'CRITICAL')),
    message TEXT NOT NULL,
    context_json TEXT NOT NULL DEFAULT '{}',
    resolved INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS backups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL,
    file_path TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    verified INTEGER NOT NULL DEFAULT 0,
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS topics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    premise TEXT NOT NULL,
    audience_problem TEXT NOT NULL,
    psychological_concept TEXT NOT NULL,
    story_angle TEXT NOT NULL,
    key_message TEXT NOT NULL,
    pillar TEXT NOT NULL DEFAULT 'Psikologi Diri',
    relevance_score REAL NOT NULL DEFAULT 0.0,
    novelty_score REAL NOT NULL DEFAULT 0.0,
    total_score REAL NOT NULL DEFAULT 0.0,
    duplicate_similarity REAL NOT NULL DEFAULT 0.0,
    duplicate_of_topic_id INTEGER REFERENCES topics(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'IDEA',
    outline_json TEXT NOT NULL DEFAULT '[]',
    suggested_shorts_json TEXT NOT NULL DEFAULT '[]',
    editorial_notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS research_references (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic_id INTEGER REFERENCES topics(id) ON DELETE CASCADE,
    content_id TEXT,
    claim_text TEXT NOT NULL,
    source_title TEXT NOT NULL,
    publisher TEXT NOT NULL,
    published_date TEXT,
    url TEXT NOT NULL DEFAULT '',
    verification_status TEXT NOT NULL CHECK (
        verification_status IN ('VERIFIED', 'NEEDS_HUMAN_REVIEW', 'UNSUPPORTED')
    ) DEFAULT 'NEEDS_HUMAN_REVIEW',
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS content_items (
    content_id TEXT PRIMARY KEY,
    topic_id INTEGER REFERENCES topics(id) ON DELETE SET NULL,
    format TEXT NOT NULL CHECK (format IN ('long', 'short')),
    parent_long_id TEXT REFERENCES content_items(content_id) ON DELETE SET NULL,
    parent_long_url TEXT,
    title TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'IDEA',
    pillar TEXT NOT NULL DEFAULT 'Psikologi Diri',
    target_duration_seconds REAL NOT NULL,
    actual_audio_duration_seconds REAL,
    actual_video_duration_seconds REAL,
    current_version_hash TEXT DEFAULT '',
    approved_version_hash TEXT DEFAULT '',
    qc_status TEXT NOT NULL DEFAULT 'PENDING' CHECK (qc_status IN ('PENDING', 'PASS', 'WARNING', 'FAIL')),
    qc_warnings_acknowledged INTEGER NOT NULL DEFAULT 0,
    scheduled_for TEXT,
    published_url TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS content_state_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_id TEXT NOT NULL REFERENCES content_items(content_id) ON DELETE CASCADE,
    from_state TEXT NOT NULL,
    to_state TEXT NOT NULL,
    actor TEXT NOT NULL,
    reason TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS script_revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_id TEXT NOT NULL REFERENCES content_items(content_id) ON DELETE CASCADE,
    version_no INTEGER NOT NULL,
    script_text TEXT NOT NULL,
    outline_json TEXT NOT NULL DEFAULT '[]',
    hook_text TEXT DEFAULT '',
    cta_text TEXT DEFAULT '',
    estimated_duration_seconds REAL NOT NULL DEFAULT 0.0,
    revision_note TEXT DEFAULT '',
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(content_id, version_no)
);

CREATE TABLE IF NOT EXISTS scene_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_id TEXT NOT NULL REFERENCES content_items(content_id) ON DELETE CASCADE,
    version_no INTEGER NOT NULL,
    plan_json TEXT NOT NULL,
    plan_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(content_id, version_no)
);

CREATE TABLE IF NOT EXISTS assets (
    asset_id TEXT PRIMARY KEY,
    category TEXT NOT NULL CHECK (category IN ('audio', 'image', 'video', 'font', 'scene_plan', 'cover', 'subtitle')),
    filename TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    is_reusable INTEGER NOT NULL DEFAULT 0,
    is_missing INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS project_assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_id TEXT NOT NULL REFERENCES content_items(content_id) ON DELETE CASCADE,
    asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(content_id, asset_id, role)
);

CREATE TABLE IF NOT EXISTS audio_tracks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_id TEXT NOT NULL REFERENCES content_items(content_id) ON DELETE CASCADE,
    asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
    source_type TEXT NOT NULL DEFAULT 'google_ai_studio_manual',
    duration_seconds REAL NOT NULL,
    sample_rate INTEGER,
    channels INTEGER,
    codec TEXT,
    normalized INTEGER NOT NULL DEFAULT 0,
    waveform_peaks_json TEXT NOT NULL DEFAULT '[]',
    script_consistency_status TEXT NOT NULL DEFAULT 'UNCHECKED',
    script_consistency_notes TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subtitle_tracks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_id TEXT NOT NULL REFERENCES content_items(content_id) ON DELETE CASCADE,
    audio_track_id INTEGER REFERENCES audio_tracks(id) ON DELETE SET NULL,
    alignment_status TEXT NOT NULL CHECK (
        alignment_status IN ('UNALIGNED', 'ENERGY_ALIGNED', 'HUMAN_VERIFIED')
    ) DEFAULT 'UNALIGNED',
    srt_text TEXT NOT NULL,
    segments_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS short_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    parent_long_id TEXT NOT NULL REFERENCES content_items(content_id) ON DELETE CASCADE,
    child_short_content_id TEXT REFERENCES content_items(content_id) ON DELETE SET NULL,
    candidate_code TEXT NOT NULL,
    source_start_seconds REAL,
    source_end_seconds REAL,
    timestamps_verified INTEGER NOT NULL DEFAULT 0,
    hook TEXT NOT NULL,
    context TEXT NOT NULL,
    core_point TEXT NOT NULL,
    payoff TEXT NOT NULL,
    cta TEXT NOT NULL,
    story_poll_json TEXT NOT NULL DEFAULT '{}',
    selected INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS platform_metadata (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_id TEXT NOT NULL REFERENCES content_items(content_id) ON DELETE CASCADE,
    platform TEXT NOT NULL CHECK (platform IN ('youtube', 'instagram', 'facebook', 'tiktok')),
    title TEXT NOT NULL,
    description_or_caption TEXT NOT NULL,
    tags_json TEXT NOT NULL DEFAULT '[]',
    hashtags_json TEXT NOT NULL DEFAULT '[]',
    pinned_comment_draft TEXT NOT NULL DEFAULT '',
    story_poll_json TEXT NOT NULL DEFAULT '{}',
    cover_asset_id TEXT REFERENCES assets(asset_id) ON DELETE SET NULL,
    metadata_hash TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(content_id, platform)
);

CREATE TABLE IF NOT EXISTS render_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_id TEXT NOT NULL REFERENCES content_items(content_id) ON DELETE CASCADE,
    composition TEXT NOT NULL CHECK (composition IN ('RNLong', 'RNShort')),
    status TEXT NOT NULL CHECK (status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED')),
    progress_pct INTEGER NOT NULL DEFAULT 0,
    output_asset_id TEXT REFERENCES assets(asset_id) ON DELETE SET NULL,
    output_path TEXT DEFAULT '',
    probe_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT DEFAULT '',
    started_at TEXT,
    finished_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS qc_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_id TEXT NOT NULL REFERENCES content_items(content_id) ON DELETE CASCADE,
    overall_status TEXT NOT NULL CHECK (overall_status IN ('PASS', 'WARNING', 'FAIL')),
    checks_json TEXT NOT NULL,
    warnings_acknowledged_by TEXT,
    warnings_acknowledged_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approval_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_id TEXT NOT NULL REFERENCES content_items(content_id) ON DELETE CASCADE,
    decision TEXT NOT NULL CHECK (decision IN ('APPROVED', 'REJECTED', 'REVISION_REQUESTED')),
    approved_version_hash TEXT NOT NULL,
    reviewer TEXT NOT NULL,
    reviewer_note TEXT DEFAULT '',
    invalidated INTEGER NOT NULL DEFAULT 0,
    invalidated_reason TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS schedule_slots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slot_label TEXT NOT NULL UNIQUE,
    time_wib TEXT NOT NULL,
    format TEXT NOT NULL CHECK (format IN ('long', 'short')),
    slot_order INTEGER NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS publish_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_id TEXT NOT NULL REFERENCES content_items(content_id) ON DELETE CASCADE,
    platform TEXT NOT NULL CHECK (platform IN ('youtube', 'instagram', 'facebook', 'tiktok')),
    idempotency_key TEXT NOT NULL UNIQUE,
    approved_version_hash TEXT NOT NULL,
    dry_run INTEGER NOT NULL DEFAULT 1,
    scheduled_at_jakarta TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('QUEUED', 'PAUSED', 'RUNNING', 'DRY_RUN_OK', 'PUBLISHED', 'FAILED', 'BLOCKED')
    ),
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    platform_post_id TEXT DEFAULT '',
    platform_post_url TEXT DEFAULT '',
    api_response_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS manual_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_id TEXT NOT NULL REFERENCES content_items(content_id) ON DELETE CASCADE,
    publish_job_id INTEGER REFERENCES publish_jobs(id) ON DELETE CASCADE,
    platform TEXT NOT NULL,
    task_type TEXT NOT NULL,
    instructions TEXT NOT NULL,
    copy_text TEXT NOT NULL DEFAULT '',
    target_url TEXT DEFAULT '',
    status TEXT NOT NULL CHECK (status IN ('PENDING', 'DONE')) DEFAULT 'PENDING',
    completed_by TEXT,
    completed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_id TEXT NOT NULL REFERENCES content_items(content_id) ON DELETE CASCADE,
    platform TEXT NOT NULL,
    platform_post_id TEXT DEFAULT '',
    views INTEGER,
    watch_time_seconds INTEGER,
    avg_view_duration_seconds REAL,
    retention_pct REAL,
    likes INTEGER,
    comments INTEGER,
    shares INTEGER,
    followers_gained INTEGER,
    metric_source TEXT NOT NULL,
    retrieved_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'INFO',
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'none',
    delivery_status TEXT NOT NULL CHECK (
        delivery_status IN ('PENDING', 'SENT', 'SKIPPED_DISABLED', 'FAILED')
    ) DEFAULT 'PENDING',
    error_message TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    sent_at TEXT
);

CREATE TABLE IF NOT EXISTS workspace_sync_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    direction TEXT NOT NULL CHECK (direction IN ('EXPORT', 'IMPORT')),
    target_format TEXT NOT NULL,
    records_count INTEGER NOT NULL DEFAULT 0,
    conflicts_json TEXT NOT NULL DEFAULT '[]',
    file_path TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
