# Platform Publishing Capability Matrix — RUANG NALAR SYSTEM

> Last researched: 2026-12-29 against official developer specifications (YouTube Data API v3, Meta Instagram Platform / Graph API, Meta Facebook Pages Video/Reels API, TikTok Content Posting API).
> **Important:** All publishing adapters remain **DISABLED** by default until the owner configures OAuth credentials, passes connection tests, and authorizes a live upload test.

## 1. Capability Comparison Table

| Capability | YouTube (Data API v3) | Instagram (Graph API) | Facebook (Pages Video & Reels API) | TikTok (Content Posting API) |
|---|---|---|---|---|
| **Auth Model** | OAuth 2.0 (`youtube.upload`; `youtube.force-ssl` for comments) | Meta OAuth 2.0 (`instagram_basic`, `instagram_content_publish`) + Business/Creator account | Meta OAuth 2.0 Page token (`pages_manage_posts`, `pages_read_engagement`) | OAuth 2.0 (`video.publish` Direct Post / `video.upload` Inbox Draft) |
| **Video Upload Method** | Resumable direct byte upload (`videos.insert`) | **Public HTTPS `video_url` only** (async container poll -> `media_publish`) | Resumable direct byte upload (`rupload.facebook.com`) | Chunked direct byte upload OR verified-domain `PULL_FROM_URL` |
| **Native API Scheduling** | **Supported** (`status.publishAt` when `privacyStatus=private`) | **Not supported** natively (scheduler triggers `media_publish` at due time) | **Supported** (`scheduled_publish_time` / `video_state=SCHEDULED`) | **Not supported** natively (scheduler calls `/v2/post/publish/video/init/` at due time) |
| **Custom Cover / Thumbnail API** | **Long only** (`thumbnails.set`); **NOT supported for Shorts** | Reels `thumb_offset` or `cover_url` (public HTTPS URL) | Video thumbnail upload supported on Page video | `video_cover_timestamp_ms` supported |
| **Tags vs Hashtags** | Supports `snippet.tags` (array, max 500 chars) + hashtags in description | No separate `tags` array; hashtags in caption (max 30; 3–8 recommended) | No separate `tags` array; hashtags in description | No separate `tags` array; hashtags in post title/caption |
| **Post Comment via API** | Supported (`commentThreads.insert` — requires broad `youtube.force-ssl` scope) | Supported (`POST /{ig-media-id}/comments` with `instagram_manage_comments`) | Supported (`POST /{post-id}/comments`) | **Not supported** in Content Posting API |
| **Pin Comment via API** | **NOT SUPPORTED** (manual in YouTube Studio) | **NOT SUPPORTED** (manual in Instagram app) | **NOT SUPPORTED** reliably via Graph API (manual on Page) | **NOT SUPPORTED** (manual in TikTok app) |
| **Shorts Related Video Link API** | **NOT SUPPORTED** (manual in YouTube Studio) | N/A | N/A | N/A |
| **IG Story Poll Sticker API** | N/A | **NOT SUPPORTED** (Stories API uploads media only; Poll stickers cannot be added via API) | N/A | N/A |
| **Unverified / Audit Restrictions** | Unverified GCP apps restrict API uploads to private until verification | Requires Business/Creator + App Review for non-owner accounts | Requires Meta App Review for public/external pages | **Unaudited clients restricted to `SELF_ONLY` (private)** & max 5 users / 24h |
| **Quota / Rate Limits (Free API)** | 10,000 units/day pool + ~100 video uploads/day bucket | 100 API-published posts / 24 hours per account | App rate limits (`4800 * impressions / 24h` call budget) | ~15 Direct Posts / creator / day |

## 2. Media Constraints Enforced Before Publish

- **YouTube Long (16:9):** MP4 (H.264 + AAC), `1920x1080`, `30 fps`, 10–20 min target; Title <= 100 chars; Description <= 5000 chars.
- **YouTube Shorts (9:16):** MP4 (H.264 + AAC), `1080x1920`, `30 fps`, 45–60s target (<= 60s strictly for reliable Shorts shelf classification), `#Shorts` tag/marker optional in description/title.
- **Instagram Reels (9:16):** MP4 (H.264 + AAC), `1080x1920`, `30 fps`, max 100 MB (Reels container limit), caption <= 2200 chars, public HTTPS media URL required at publish time.
- **Facebook Reels / Video:** MP4 (H.264 + AAC), `1080x1920` (Reels, <= 90s) or `1920x1080` (Page Video), `30 fps`.
- **TikTok (9:16):** MP4 (H.264 + AAC), `1080x1920`, `30 fps`, caption <= 2200 chars (UTF-16 units); `privacy_level` constrained by Creator Info API & client audit status.

## 3. Automatic Manual-Task Fallback Contract

Whenever an operation is unsupported by a platform's official API or lacks approved scopes, RUANG NALAR SYSTEM **never fabricates success**. Instead, the publishing engine automatically generates a persistent **Manual Publishing Task** attached to the `content_id` containing:
1. Target platform and published post URL/ID.
2. Exact action required (e.g., `PIN_COMMENT`, `SET_RELATED_VIDEO`, `POST_STORY_POLL`, `PUBLIC_VISIBILITY_PROMOTION`).
3. Ready-to-copy text (exact pinned comment with parent Long URL, Story Poll question + options).
4. Owner completion checkbox with timestamp and reviewer record.
