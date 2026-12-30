# Environment Variables Reference — RUANG NALAR SYSTEM V3.0

Copy `.env.example` to `.env`. Never commit `.env` or paste secrets into code, skills, sheets, or logs.

## Core Application & Security
| Variable | Default | Description |
|---|---|---|
| `RN_APP_ENV` | `development` | Environment label (`development` or `production`). |
| `RN_HOST` | `0.0.0.0` | API bind host. |
| `RN_PORT` | `8000` | API bind port. |
| `RN_TIMEZONE` | `Asia/Jakarta` | Scheduler timezone (WIB). |
| `RN_DATA_DIR` | `./data` | Root directory for media, renders, covers, exports, backups, logs. |
| `RN_DB_PATH` | `./data/ruang_nalar.db` | SQLite database file path. |
| `RN_ADMIN_USERNAME` | `owner` | Initial owner username seeded on first startup. |
| `RN_ADMIN_PASSWORD` | `CHANGE_ME...` | Initial owner password (hashed with PBKDF2-HMAC-SHA256). |
| `RN_SESSION_SECRET` | `CHANGE_ME...` | Random 64-hex secret for HMAC session token hashing. |
| `RN_COOKIE_SECURE` | `false` | Set `true` when serving over HTTPS. |
| `RN_CORS_ORIGINS` | `http://localhost:5173,...` | Comma-separated allowed CORS origins. |

## Cost & Approval Guardrails
| Variable | Default | Description |
|---|---|---|
| `RN_ZERO_COST_POLICY` | `true` | Enforces Rp0 additional cost policy. |
| `RN_ALLOW_PAID_SERVICES` | `false` | Prevents enabling paid billing/APIs. |
| `RN_APPROVAL_MODE` | `true` | Enforces backend Human Approval lock. |
| `RN_PUBLISHING_DRY_RUN` | `true` | Forces dry-run mode (never posts externally when `true`). |
| `RN_ENABLE_LIVE_PUBLISHING` | `false` | Global kill-switch for live platform writes. |

## Media Tools & Remotion Render Tuning (Optional Overrides)
| Variable | Default | Description |
|---|---|---|
| `RN_FFMPEG_PATH` | *(auto)* | Optional override path for `ffmpeg`. |
| `RN_FFPROBE_PATH` | *(auto)* | Optional override path for `ffprobe`. |
| `RN_REMOTION_DIR` | `./engine/remotion` | Path to Remotion workspace. |
| `RN_CHROME_EXECUTABLE` | *(auto)* | Optional path to Chromium / Google Chrome for Remotion renders. |
| `RN_RENDER_CONCURRENCY` | `4` *(or CPU count cap)* | Parallel browser workers passed to Remotion CLI `--concurrency`. |
| `RN_RENDER_TIMEOUT_SECONDS` | `3600` | Render subprocess timeout in seconds before aborting hung renders. |

## Platform OAuth & Integrations (Optional — Disabled by Default)
- **YouTube (`youtube`):** `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`, `YOUTUBE_CHANNEL_ID`
- **Instagram (`instagram`):** `INSTAGRAM_APP_ID`, `INSTAGRAM_APP_SECRET`, `INSTAGRAM_ACCESS_TOKEN`, `INSTAGRAM_IG_USER_ID`, `INSTAGRAM_PUBLIC_MEDIA_BASE_URL`
- **Facebook (`facebook`):** `FACEBOOK_APP_ID`, `FACEBOOK_APP_SECRET`, `FACEBOOK_PAGE_ACCESS_TOKEN`, `FACEBOOK_PAGE_ID`
- **TikTok (`tiktok`):** `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TIKTOK_ACCESS_TOKEN`, `TIKTOK_REFRESH_TOKEN`
- **Google Workspace (`google_workspace`):** `GOOGLE_WORKSPACE_CLIENT_ID`, `GOOGLE_WORKSPACE_CLIENT_SECRET`, `GOOGLE_WORKSPACE_REFRESH_TOKEN`, `GOOGLE_DRIVE_ROOT_FOLDER_ID`, `GOOGLE_SHEETS_CONTROL_CENTER_ID`
- **Notifications (`notifications`):** `NOTIFICATION_PROVIDER` (`none`/`telegram`/`webhook`), `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `NOTIFICATION_WEBHOOK_URL`
