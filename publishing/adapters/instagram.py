from __future__ import annotations

import os
from typing import Any

import httpx

from .base import BasePublishAdapter, ManualTaskSpec, PublishRequest, PublishResult


class InstagramAdapter(BasePublishAdapter):
    platform = "instagram"
    supports_native_schedule = False
    supports_auto_pin_comment = False
    supports_tags_field = False
    requires_public_media_url = True
    implemented_features = ("dry_run", "caption_and_size_validation", "reels_container_flow", "internal_queue_scheduling")
    oauth_required_features = ("meta_graph_reels_upload", "ig_insights_read")
    api_limitations = (
        "Graph API requires publicly reachable HTTPS video_url (cannot upload raw local MP4 bytes directly)",
        "No native API Reels scheduling in v21.0 publishing container flow",
        "No API support for interactive Instagram Story Poll stickers or auto-pinned comments",
    )
    manual_only_tasks = ("PIN_COMMENT", "POST_STORY_POLL")

    def check_credentials(self) -> tuple[bool, list[str]]:
        required = ["INSTAGRAM_ACCESS_TOKEN", "INSTAGRAM_IG_USER_ID", "INSTAGRAM_PUBLIC_MEDIA_BASE_URL"]
        missing = [k for k in required if not os.getenv(k, "").strip()]
        return len(missing) == 0, missing

    def validate_request(self, req: PublishRequest) -> list[str]:
        errs = super().validate_request(req)
        if len(req.description_or_caption) > 2200:
            errs.append("Instagram caption exceeds 2200 characters")
        if req.video_path.exists() and req.video_path.stat().st_size > 100 * 1024 * 1024:
            errs.append("Instagram Reels video exceeds 100 MB limit")
        return errs

    def map_payload(self, req: PublishRequest) -> dict[str, Any]:
        base_url = os.getenv("INSTAGRAM_PUBLIC_MEDIA_BASE_URL", "https://media.example.invalid").rstrip("/")
        return {
            "media_type": "REELS",
            "caption": req.description_or_caption[:2200],
            "video_url": f"{base_url}/{req.video_path.name}",
            "share_to_feed": True,
            "note": "Instagram Graph API requires a publicly reachable HTTPS video_url; scheduling is handled by internal queue.",
        }

    def build_manual_tasks(self, req: PublishRequest, post_url: str = "") -> list[ManualTaskSpec]:
        tasks = super().build_manual_tasks(req, post_url)
        if req.story_poll and req.story_poll.get("question"):
            opts = " / ".join(req.story_poll.get("options") or [])
            tasks.append(
                ManualTaskSpec(
                    platform="instagram",
                    task_type="POST_STORY_POLL",
                    instructions=(
                        "Bagikan Reels ke Instagram Story lalu tambahkan stiker Poll secara manual "
                        "(Instagram Stories API tidak mendukung stiker interaktif)."
                    ),
                    copy_text=f"Pertanyaan: {req.story_poll['question']}\nOpsi: {opts}",
                    target_url=post_url,
                )
            )
        return tasks

    def _execute_live_publish(self, req: PublishRequest, mapped: dict[str, Any]) -> PublishResult:
        try:
            ig_user_id = os.environ["INSTAGRAM_IG_USER_ID"]
            token = os.environ["INSTAGRAM_ACCESS_TOKEN"]
            create_resp = httpx.post(
                f"https://graph.facebook.com/v21.0/{ig_user_id}/media",
                data={
                    "media_type": "REELS",
                    "video_url": mapped["video_url"],
                    "caption": mapped["caption"],
                    "share_to_feed": "true",
                    "access_token": token,
                },
                timeout=30.0,
            )
            create_resp.raise_for_status()
            creation_id = create_resp.json()["id"]
            pub_resp = httpx.post(
                f"https://graph.facebook.com/v21.0/{ig_user_id}/media_publish",
                data={"creation_id": creation_id, "access_token": token},
                timeout=30.0,
            )
            pub_resp.raise_for_status()
            media_id = pub_resp.json().get("id", "")
            return PublishResult(
                ok=True,
                dry_run=False,
                platform=self.platform,
                status="PUBLISHED",
                platform_post_id=media_id,
                api_response={"creation_id": creation_id, "id": media_id},
                manual_tasks=self.build_manual_tasks(req),
            )
        except Exception as exc:
            return PublishResult(
                ok=False,
                dry_run=False,
                platform=self.platform,
                status="FAILED",
                error=f"Instagram publish error: {exc}",
            )
