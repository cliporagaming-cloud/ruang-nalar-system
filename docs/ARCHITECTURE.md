# System Architecture — RUANG NALAR SYSTEM V2.0

## 1. Architectural Pattern: Modular Monolith + Persistent Background Worker

To keep additional infrastructure cost at **Rp0** and avoid operational overhead across single-owner local/VPS deployments while preserving strict separation of concerns, RUANG NALAR SYSTEM uses a **modular monolith** backed by a shared relational database and a dedicated background worker process:

```text
+-------------------------------------------------------------------+
|  Android-First Mobile & Desktop Web UI (React + TypeScript/Vite)  |
|  Palette: Navy #10182B | Teal #174C50 | Ivory #F3EBDD | #F2B65D  |
+---------------------------------+---------------------------------+
                                  | HTTP/REST (/api/v1/*) + Cookie Auth
                                  v
+-------------------------------------------------------------------+
|                   FastAPI Backend (backend/app/)                  |
|  Auth/RBAC | State Machine | Content Director | Long/Shorts       |
|  Audio/Subtitles | Metadata/Cover | QC Engine | Approval Lock     |
|  Scheduler (Asia/Jakarta) | Publishing Guard | Analytics | Backup |
+----------------+---------------------------------+----------------+
                 |                                 |
                 v                                 v
+---------------------------------+   +-----------------------------+
| SQLite (WAL, versioned SQL mig) |   |  Background Worker          |
| (PostgreSQL adapter ready)      |   |  (backend/app/worker.py)    |
+---------------------------------+   |  - Remotion MP4 Renders     |
                                      |  - Audio Probe & Normalize  |
                                      |  - Scheduled Publish Jobs   |
                                      |  - Restart Recovery         |
                                      +--------------+--------------+
                                                     |
          +------------------------------------------+---------------------------+
          |                                          |                           |
          v                                          v                           v
+------------------------+             +---------------------------+   +-------------------+
| Remotion 2D Engine     |             | Publishing Adapters       |   | Storage & Exports |
| (engine/remotion/)     |             | (publishing/adapters/)    |   | - data/media/     |
| - RNLong  (1920x1080)  |             | - YouTube (disabled def.) |   | - data/renders/   |
| - RNShort (1080x1920)  |             | - Instagram (disabled)    |   | - data/backups/   |
| - JSON scene-plan      |             | - Facebook (disabled)     |   | - Control Center  |
|   driven, 30 fps       |             | - TikTok (disabled)       |   |   (.xlsx / CSV)   |
+------------------------+             +---------------------------+   +-------------------+
```

## 2. Shared Identity & Content Lifecycle

Every item in the pipeline is bound by a canonical `content_id` (e.g., `RN-20261229-001` or `20261229_RN001`) shared across topics, research dossiers, script revisions, scene plans, voiceover MP3s, subtitles, rendered MP4s, covers, approval locks, publishing jobs, manual tasks, and analytics.

Asset naming convention:
`YYYYMMDD_CONTENTID_FORMAT_ASSET.ext` (Example: `20261229_RN001_SHORT_VO.mp3`)

### Explicit State Machine

Allowed states:
- `IDEA` -> `RESEARCHING` -> `RESEARCH_REVIEW` -> `SCRIPT_DRAFT` -> `SCRIPT_APPROVED`
- `SCRIPT_APPROVED` -> `PRODUCTION_READY` -> `RENDERING` -> `QC_PENDING`
- `QC_PENDING` -> `QC_PASSED` | `QC_FAILED`
- `QC_PASSED` -> `AWAITING_APPROVAL`
- `AWAITING_APPROVAL` -> `APPROVED` | `SCRIPT_DRAFT` (revision requested) | `ARCHIVED`
- `APPROVED` -> `SCHEDULED` -> `PUBLISHING` -> `PUBLISHED` | `PUBLISH_FAILED`
- `PUBLISH_FAILED` -> `SCHEDULED` | `AWAITING_APPROVAL` | `ARCHIVED`
- Any non-archived active state can transition to `ARCHIVED` when cancelled/retired, and edits to approved media/metadata automatically revert `APPROVED` or `SCHEDULED` back to `AWAITING_APPROVAL`.

Invalid transitions are rejected at the backend service layer (`409 Conflict`).

## 3. Core Subsystems & Data Model

### Database Schema (`backend/app/db/migrations/001_initial.sql`)
- `users`, `sessions`: PBKDF2-HMAC-SHA256 password hashing, HMAC-signed HTTP-only session cookies, owner/admin roles.
- `system_settings`, `integration_configs`, `audit_logs`, `error_logs`, `backups`: system control, masked integration states (`NOT_CONFIGURED`, `CONFIGURED_NOT_TESTED`, `CONNECTED`, `EXPIRED`, `FAILED`, `DISABLED`), backup inventory and restore tracking.
- `topics`, `research_references`, `content_items`, `script_revisions`: Content Director discovery, novelty/duplicate scoring, traceable references, unverified claim flags, and versioned Long/Shorts scripts.
- `assets`, `project_assets`: SHA-256 deduplicated asset catalog (`audio`, `image`, `video`, `font`, `scene_plan`, `cover`, `subtitle`), missing-file checks, storage metrics.
- `audio_tracks`, `subtitle_tracks`, `scene_plans`: measured `ffprobe` audio properties, audio-derived subtitle segments (never fake timings), and schema-validated 2D faceless scene plans.
- `render_jobs`, `qc_reports`: deterministic render queue, progress %, error states, output `ffprobe` validation, and Content/Audio/Video/Metadata QC checks (`PASS`, `WARNING`, `FAIL`).
- `platform_metadata`, `approval_records`: per-platform metadata (`youtube`, `instagram`, `facebook`, `tiktok`), Instagram Story Poll drafts, SHA-256 `version_hash` lock over approved artifacts, reviewer notes, and immutable approval history.
- `schedule_slots`, `publish_jobs`, `manual_tasks`: `Asia/Jakarta` editable daily schedule (default: `06:00 S1`, `07:00 L1`, `10:00 S2`, `13:00 S3`, `16:00 L2`, `17:00 S4`, `21:00 S5`), idempotent publish attempts, `DRY_RUN` mode, and manual pinning/related-video tasks.
- `analytics_snapshots`, `notifications`: observed metrics with explicit source and `retrieved_at` timestamps, plus provider-neutral notification queue/dispatch log.

## 4. Security, Approval Lock & Zero-Cost Enforcement

1. **Zero-Cost Policy (Rp0):** No paid cloud compute, paid API billing, or paid subscriptions are enabled. Local execution uses Python, FastAPI, SQLite, FFmpeg, and Remotion OSS. Quota-limited external APIs pause on exhaustion.
2. **Backend-Enforced Approval Lock:** Publishing and scheduling check (a) `qc_status == 'PASS'`, (b) latest `approval_records.decision == 'APPROVED'`, (c) current SHA-256 digest of video + metadata + scene plan + subtitles matches `approval_records.approved_version_hash`, and (d) target integration enabled & authorized (unless `DRY_RUN`).
3. **Secret Hygiene:** `.env` is gitignored; API secrets are never returned in API responses or logs (redacted via `logging_utils.py`).
4. **Canonical Source of Truth:** The application SQLite/PostgreSQL database is the canonical source of operational state; `control-center/RUANG_NALAR_Content_Control_Center.xlsx` and CSV exports synchronize through controlled import/export with explicit conflict policies.

## 5. Deployment Topology

- **Local / Single-Host (Recommended Rp0):** Run `uvicorn` backend + `python -m app.worker` + built React SPA served by FastAPI or Vite dev server, accessible from Android Chrome over local LAN/VPN or authenticated HTTPS reverse proxy.
- **Docker Compose:** `docker-compose.yml` defines `backend`, `worker`, and `frontend` services sharing `/app/data` media/SQLite volume.
- **PostgreSQL Migration Path:** Database access is isolated behind SQL repository helpers in `backend/app/db/database.py` with documented schema mapping for multi-worker PostgreSQL scaling.
