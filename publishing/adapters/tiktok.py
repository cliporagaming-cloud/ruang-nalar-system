from __future__ import annotations

import os
from typing import Any

import httpx

from .base import BasePublishAdapter, ManualTaskSpec, PublishRequest, PublishResult


class TikTokAdapter(BasePublishAdapter):
    platform = "tiktok"
    supports_native_schedule = False
    supports_auto_pin_comment = False
    supports_tags_field = False
    requires_public_media_url = False
    implemented_features = ("dry_run", "caption_validation", "direct_post_chunk_upload_flow", "internal_queue_scheduling")
    oauth_required_features = ("tiktok_oauth_user_token", "video_publish_init")
    api_limitations = (
        "Unaudited TikTok client apps are restricted to SELF_ONLY (private) visibility",
        "No native API post scheduling",
        "No API support for pinning comments or clickable pinned URLs",
    )
    manual_only_tasks = ("PIN_COMMENT", "VERIFY_PRIVACY_VISIBILITY")

    def check_credentials(self) -> tuple[bool, list[str]]:
        required = ["TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_ACCESS_TOKEN"]
        missing = [k for k in required if not os.getenv(k, "").strip()]
        return len(missing) == 0, missing

    def validate_request(self, req: PublishRequest) -> list[str]:
        errs = super().validate_request(req)
        if len(req.description_or_caption) > 2200:
            errs.append("TikTok caption exceeds 2200 characters")
        return errs

    def map_payload(self, req: PublishRequest) -> dict[str, Any]:
        return {
            "post_info": {
                "title": req.description_or_caption[:2200],
                "privacy_level": "SELF_ONLY",  # Safe default; unaudited clients only support SELF_ONLY
                "disable_duet": False,
                "disable_comment": False,
                "disable_stitch": False,
            },
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": req.video_path.stat().st_size if req.video_path.exists() else 0,
            },
        }

    def build_manual_tasks(self, req: PublishRequest, post_url: str = "") -> list[ManualTaskSpec]:
        tasks = super().build_manual_tasks(req, post_url)
        tasks.append(
            ManualTaskSpec(
                platform="tiktok",
                task_type="VERIFY_PRIVACY_VISIBILITY",
                instructions=(
                    "Jika TikTok Developer client belum lulus audit resmi, unggahan API otomatis berstatus "
                    "SELF_ONLY (Privat). Ubah visibilitas ke publik secara manual bila diperlukan."
                ),
                copy_text=req.description_or_caption,
                target_url=post_url,
            )
        )
        return tasks

    def _execute_live_publish(self, req: PublishRequest, mapped: dict[str, Any]) -> PublishResult:
        try:
            token = os.environ["TIKTOK_ACCESS_TOKEN"]
            size = req.video_path.stat().st_size
            init_resp = httpx.post(
                "https://open.tiktokapis.com/v2/post/publish/video/init/",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"},
                json={
                    "post_info": mapped["post_info"],
                    "source_info": {
                        "source": "FILE_UPLOAD",
                        "video_size": size,
                        "chunk_size": size,
                        "total_chunk_count": 1,
                    },
                },
                timeout=30.0,
            )
            init_resp.raise_for_status()
            data = init_resp.json().get("data", {})
            upload_url = data["upload_url"]
            pub_id = data.get("publish_id", "")
            raw = req.video_path.read_bytes()
            put_resp = httpx.put(
                upload_url,
                headers={
                    "Content-Range": f"bytes 0-{size - 1}/{size}",
                    "Content-Type": "video/mp4",
                },
                content=raw,
                timeout=300.0,
            )
            put_resp.raise_for_status()
            return PublishResult(
                ok=True,
                dry_run=False,
                platform=self.platform,
                status="PUBLISHED",
                platform_post_id=pub_id,
                api_response={"publish_id": pub_id},
                manual_tasks=self.build_manual_tasks(req),
            )
        except Exception as exc:
            return PublishResult(
                ok=False,
                dry_run=False,
                platform=self.platform,
                status="FAILED",
                error=f"TikTok publish error: {exc}",
            )
