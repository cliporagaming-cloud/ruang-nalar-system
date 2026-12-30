from __future__ import annotations

import os
from typing import Any

import httpx

from .base import BasePublishAdapter, ManualTaskSpec, PublishRequest, PublishResult


class YouTubeAdapter(BasePublishAdapter):
    platform = "youtube"
    supports_native_schedule = True
    supports_auto_pin_comment = False
    supports_tags_field = True
    requires_public_media_url = False
    implemented_features = ("dry_run", "payload_validation", "metadata_mapping", "resumable_upload_flow", "native_publishAt_schedule")
    oauth_required_features = ("oauth_token_refresh", "live_video_upload", "channel_analytics_read")
    api_limitations = (
        "No official API field for YouTube Shorts Related Video linking",
        "No official API endpoint for auto-pinning comments",
        "Unverified API projects may have newly uploaded videos locked to private until audit",
    )
    manual_only_tasks = ("PIN_COMMENT", "SET_RELATED_VIDEO")

    def check_credentials(self) -> tuple[bool, list[str]]:
        required = ["YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"]
        missing = [k for k in required if not os.getenv(k, "").strip()]
        return len(missing) == 0, missing

    def validate_request(self, req: PublishRequest) -> list[str]:
        errs = super().validate_request(req)
        if len(req.title) > 100:
            errs.append("YouTube title exceeds 100 characters")
        if len(req.description_or_caption) > 5000:
            errs.append("YouTube description exceeds 5000 characters")
        return errs

    def map_payload(self, req: PublishRequest) -> dict[str, Any]:
        tags_chars = sum(len(t) for t in req.tags)
        trimmed_tags = req.tags if tags_chars <= 480 else req.tags[:10]
        body: dict[str, Any] = {
            "snippet": {
                "title": req.title[:100],
                "description": req.description_or_caption[:5000],
                "tags": trimmed_tags,
                "categoryId": "27",  # Education
                "defaultLanguage": "id",
            },
            "status": {
                "privacyStatus": "private",
                "selfDeclaredMadeForKids": False,
            },
            "custom_thumbnail_supported": req.format == "long",
        }
        if req.scheduled_at_jakarta:
            body["status"]["publishAt"] = req.scheduled_at_jakarta
        return body

    def build_manual_tasks(self, req: PublishRequest, post_url: str = "") -> list[ManualTaskSpec]:
        tasks = super().build_manual_tasks(req, post_url)
        if req.format == "short":
            tasks.append(
                ManualTaskSpec(
                    platform="youtube",
                    task_type="SET_RELATED_VIDEO",
                    instructions=(
                        "Buka YouTube Studio -> Shorts -> Related Video, lalu tautkan ke video Long induk "
                        "(YouTube Data API v3 belum menyediakan field Related Video)."
                    ),
                    copy_text=req.parent_long_url or "[Isi URL Video Long Induk]",
                    target_url=post_url,
                )
            )
        return tasks

    def _execute_live_publish(self, req: PublishRequest, mapped: dict[str, Any]) -> PublishResult:
        # Refresh OAuth access token and verify connection cleanly before attempting resumable upload
        try:
            tok_resp = httpx.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": os.environ["YOUTUBE_CLIENT_ID"],
                    "client_secret": os.environ["YOUTUBE_CLIENT_SECRET"],
                    "refresh_token": os.environ["YOUTUBE_REFRESH_TOKEN"],
                    "grant_type": "refresh_token",
                },
                timeout=20.0,
            )
            tok_resp.raise_for_status()
            access_token = tok_resp.json()["access_token"]

            init_resp = httpx.post(
                "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json; charset=UTF-8",
                    "X-Upload-Content-Length": str(req.video_path.stat().st_size),
                    "X-Upload-Content-Type": "video/mp4",
                },
                json={"snippet": mapped["snippet"], "status": mapped["status"]},
                timeout=30.0,
            )
            init_resp.raise_for_status()
            upload_url = init_resp.headers["Location"]
            video_bytes = req.video_path.read_bytes()
            up_resp = httpx.put(
                upload_url,
                headers={"Content-Type": "video/mp4", "Content-Length": str(len(video_bytes))},
                content=video_bytes,
                timeout=300.0,
            )
            up_resp.raise_for_status()
            data = up_resp.json()
            vid_id = data.get("id", "")
            post_url = f"https://youtu.be/{vid_id}" if vid_id else ""
            return PublishResult(
                ok=True,
                dry_run=False,
                platform=self.platform,
                status="PUBLISHED",
                platform_post_id=vid_id,
                platform_post_url=post_url,
                api_response={"id": vid_id, "privacy": data.get("status", {})},
                manual_tasks=self.build_manual_tasks(req, post_url),
            )
        except Exception as exc:
            return PublishResult(
                ok=False,
                dry_run=False,
                platform=self.platform,
                status="FAILED",
                error=f"YouTube upload error: {exc}",
            )
