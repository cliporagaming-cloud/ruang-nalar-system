# Live Publishing Authorization & Test Checklist

> **Do not run live platform tests without explicit owner authorization and verified credentials.**

## Pre-Flight Checklist
1. Confirm `RN_APPROVAL_MODE=true` in `.env`.
2. Confirm dry-run end-to-end tests pass (`pytest`).
3. Confirm target test account is an authorized sandbox/private/owner account:
   - YouTube: `privacy_status = "private"` or `"unlisted"` first.
   - Instagram: Business/Creator account + public HTTPS media URL reachable by Meta servers.
   - Facebook: Authorized test Page + `pages_manage_posts` permission.
   - TikTok: Expect `SELF_ONLY` privacy if app has not passed TikTok Content Posting API audit.
4. Set required OAuth environment variables in `.env` (never paste into UI logs or code).
5. Enable the single target integration in **Admin -> Integrations** and click **Test Connection**.
6. Approve one test item via the **Human Approval Dashboard**.
7. Schedule or trigger one job with `dry_run=false` only after confirming the target platform privacy is `private`/`SELF_ONLY`.
8. Inspect the resulting platform post ID, title, description/caption, thumbnail/cover, and verify that duplicate-retry protection blocks a second upload with the same `idempotency_key`.
9. Complete generated **Manual Tasks** (pinning comment, YouTube Shorts Related Video link, Instagram Story Poll sticker) in the platform's official app/studio.
10. Verify **Analytics** retrieval records real observed metrics with retrieval timestamp.
