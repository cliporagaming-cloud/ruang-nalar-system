from __future__ import annotations

import os
from typing import Any

import httpx

from .base import BasePublishAdapter, PublishRequest, PublishResult


class FacebookAdapter(BasePublishAdapter):
    platform = "facebook"
    supports_native_schedule = True
    supports_auto_pin_comment = False
    supports_tags_field = False
    requires_public_media_url = False
    implemented_features = ("dry_run", "multipart_video_upload", "native_scheduled_publish_time")
    oauth_required_features = ("page_access_token_upload", "page_insights_read")
    api_limitations = (
        "No official Graph API support for auto-pinning comments under Page videos",
        "Tags field not exposed identically to YouTube keyword tags",
    )
    manual_only_tasks = ("PIN_COMMENT",)

    def check_credentials(self) -> tuple[bool, list[str]]:
        required = ["FACEBOOK_PAGE_ACCESS_TOKEN", "FACEBOOK_PAGE_ID"]
        missing = [k for k in required if not os.getenv(k, "").strip()]
        return len(missing) == 0, missing

    def map_payload(self, req: PublishRequest) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "title": req.title,
            "description": req.description_or_caption,
            "format": req.format,
        }
        if req.scheduled_at_jakarta:
            payload["scheduled_publish_time"] = req.scheduled_at_jakarta
            payload["published"] = False
        return payload

    def _execute_live_publish(self, req: PublishRequest, mapped: dict[str, Any]) -> PublishResult:
        try:
            page_id = os.environ["FACEBOOK_PAGE_ID"]
            token = os.environ["FACEBOOK_PAGE_ACCESS_TOKEN"]
            with req.video_path.open("rb") as f:
                resp = httpx.post(
                    f"https://graph-video.facebook.com/v21.0/{page_id}/videos",
                    data={
                        "title": mapped["title"],
                        "description": mapped["description"],
                        "access_token": token,
                    },
                    files={"source": (req.video_path.name, f, "video/mp4")},
                    timeout=300.0,
                )
            resp.raise_for_status()
            vid_id = str(resp.json().get("id", ""))
            post_url = f"https://www.facebook.com/{page_id}/videos/{vid_id}" if vid_id else ""
            return PublishResult(
                ok=True,
                dry_run=False,
                platform=self.platform,
                status="PUBLISHED",
                platform_post_id=vid_id,
                platform_post_url=post_url,
                api_response={"id": vid_id},
                manual_tasks=self.build_manual_tasks(req, post_url),
            )
        except Exception as exc:
            return PublishResult(
                ok=False,
                dry_run=False,
                platform=self.platform,
                status="FAILED",
                error=f"Facebook publish error: {exc}",
            )
