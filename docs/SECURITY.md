# Security rules

- Never put passwords, OAuth refresh tokens, API keys, bot tokens, private voice IDs, or cookies in this ZIP, source code, Skills, Google Sheets, or chat messages.
- Use environment variables or a local secret manager. `.env` is gitignored.
- Do not expose a local server or n8n instance publicly without authentication and HTTPS.
- Do not use public notification topics for private operational data.
- Do not bypass platform quotas, rate limits, account restrictions, or API approval.
- Do not auto-enable billing.
- Publishing requires an explicit approval record.
- Logs must redact secrets and authorization headers.

## V3.0 Enforcement Controls
- **Authentication, Sessions & 4-Role RBAC:** Login hashes passwords with PBKDF2-HMAC-SHA256 (200,000 iterations) and signs session tokens via HMAC-SHA256 in `HttpOnly`, `SameSite=Lax` cookies (`RN_COOKIE_SECURE=true` when behind HTTPS). Backend dependencies enforce `owner`, `admin`, `editor`, and `viewer` permissions across every endpoint (deactivated accounts immediately purge active sessions).
- **Backend-Enforced Approval Lock:** Scheduling and publishing endpoints verify `qc_status`, non-failing `qc_reports`, rendered MP4 file existence on disk, `approval_records.decision == 'APPROVED'`, and matching SHA-256 `approved_version_hash`. Any change to script, audio, subtitles, scene plan, linked project assets, metadata, or rendered MP4 automatically revokes prior approval back to `AWAITING_APPROVAL`.
- **Dry-Run & Disabled-Adapter Guard:** `RN_PUBLISHING_DRY_RUN=true`, `RN_ENABLE_LIVE_PUBLISHING=false`, and `RN_ALLOW_PAID_SERVICES=false` prevent external uploads and paid service activation until explicit user configuration and authorization.
- **Path Traversal & File Safety:** Media/asset storage and serving validate resolved paths against the configured `data/` root via `safe_resolve_within()`.
- **Secret Redaction:** `backend/app/logging_utils.py` masks secret fields (`*token*`, `*secret*`, `*password*`, `Bearer ...`) in JSON logs, audit logs, error logs, notifications, and backup config snapshots.

