# API Setup Guide — RUANG NALAR SYSTEM V2.0

All external APIs are **disabled by default** and carry **no additional subscription cost** when used within official free developer quotas. Follow these steps only when ready for authorized live testing.

## 1. YouTube Data API v3
1. Create a Google Cloud Project (do **not** enable paid billing).
2. Enable **YouTube Data API v3**.
3. Configure OAuth Consent Screen and create Desktop/Web OAuth 2.0 Client credentials (`YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`).
4. Request least-privilege scope: `https://www.googleapis.com/auth/youtube.upload` (add `youtube.force-ssl` only if automated comment insertion is later authorized).
5. Obtain refresh token (`YOUTUBE_REFRESH_TOKEN`) and target `YOUTUBE_CHANNEL_ID`.
6. **Important:** Unverified GCP apps restrict API uploads to private. Pinning comments and linking Shorts Related Video are **manual tasks** in YouTube Studio.

## 2. Instagram Graph API (Reels)
1. Ensure the Instagram account is switched to **Business** or **Creator** and linked to a Facebook Page.
2. Create a Meta Developer App and add the Instagram API product.
3. Obtain an authorized token with `instagram_basic` and `instagram_content_publish` (`INSTAGRAM_ACCESS_TOKEN`, `INSTAGRAM_IG_USER_ID`).
4. Instagram Graph API requires Reels videos to be fetched from a **public HTTPS URL** (`INSTAGRAM_PUBLIC_MEDIA_BASE_URL`). Local private LAN files cannot be pulled by Meta servers.
5. **Important:** Scheduling is handled by RUANG NALAR's internal queue; Story Poll stickers and pinned comments generate **manual tasks**.

## 3. Facebook Pages Video & Reels API
1. Create a Meta App and obtain a Page Access Token (`FACEBOOK_PAGE_ACCESS_TOKEN`, `FACEBOOK_PAGE_ID`) with `pages_manage_posts` and `pages_read_engagement`.
2. Direct binary video upload and native `scheduled_publish_time` are supported for authorized Pages.
3. Comment pinning generates a **manual task**.

## 4. TikTok Content Posting API
1. Register an app at TikTok for Developers and enable **Content Posting API (Direct Post)**.
2. Request `video.publish` scope and store `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TIKTOK_ACCESS_TOKEN`, `TIKTOK_REFRESH_TOKEN`.
3. **Critical Audit Gate:** Unaudited TikTok API clients can only post with `privacy_level=SELF_ONLY` (private). Submit app audit on TikTok Portal before expecting public posts.
4. Comments, pinning, and native API scheduling are not provided by Content Posting API — handled via RUANG NALAR queue and **manual tasks**.

## 5. Google AI Studio (Voiceover)
- RUANG NALAR uses **manual MP3/WAV export** from Google AI Studio at Rp0 cost.
- Upload the exported `.mp3` / `.wav` in the **Produksi** tab; the system probes duration/codec, aligns subtitles to actual audio, and builds the Remotion timeline.

## 6. Private Notifications (Optional Telegram Bot)
1. Create a private bot via `@BotFather` (`TELEGRAM_BOT_TOKEN`).
2. Obtain your personal numeric chat ID (`TELEGRAM_CHAT_ID`). Do not use public groups/channels.
3. Set `NOTIFICATION_PROVIDER=telegram` in `.env` and enable `notifications` in **Admin -> Integrations**.
