from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class PublishRequest:
    content_id: str
    format: str
    video_path: Path
    cover_path: Path | None
    title: str
    description_or_caption: str
    tags: list[str]
    hashtags: list[str]
    pinned_comment_draft: str
    parent_long_url: str | None
    story_poll: dict[str, Any]
    scheduled_at_jakarta: str | None
    idempotency_key: str
    approved_version_hash: str
    dry_run: bool = True


@dataclass
class ManualTaskSpec:
    platform: str
    task_type: str
    instructions: str
    copy_text: str
    target_url: str = ""


@dataclass
class PublishResult:
    ok: bool
    dry_run: bool
    platform: str
    status: str
    platform_post_id: str = ""
    platform_post_url: str = ""
    api_response: dict[str, Any] = field(default_factory=dict)
    manual_tasks: list[ManualTaskSpec] = field(default_factory=list)
    error: str = ""


class BasePublishAdapter:
    platform: str = "base"
    supports_native_schedule: bool = False
    supports_auto_pin_comment: bool = False
    supports_tags_field: bool = False
    requires_public_media_url: bool = False
    implemented_features: tuple[str, ...] = ("dry_run", "payload_validation", "metadata_mapping")
    oauth_required_features: tuple[str, ...] = ("live_upload",)
    api_limitations: tuple[str, ...] = ()
    manual_only_tasks: tuple[str, ...] = ("PIN_COMMENT",)

    def capability_summary(self) -> dict[str, Any]:
        creds_ok, missing = self.check_credentials()
        return {
            "platform": self.platform,
            "credentials_configured": creds_ok,
            "missing_env_vars": missing,
            "supports_native_schedule": self.supports_native_schedule,
            "supports_auto_pin_comment": self.supports_auto_pin_comment,
            "supports_tags_field": self.supports_tags_field,
            "requires_public_media_url": self.requires_public_media_url,
            "implemented_in_system": list(self.implemented_features),
            "requires_oauth_credentials": list(self.oauth_required_features),
            "platform_api_limitations": list(self.api_limitations),
            "manual_only_tasks": list(self.manual_only_tasks),
        }

    def check_credentials(self) -> tuple[bool, list[str]]:
        raise NotImplementedError

    def validate_request(self, req: PublishRequest) -> list[str]:
        errs: list[str] = []
        if not req.video_path.exists():
            errs.append(f"Video file missing: {req.video_path}")
        if not req.title.strip():
            errs.append(f"{self.platform}: title is required")
        if not req.description_or_caption.strip():
            errs.append(f"{self.platform}: description/caption is required")
        return errs

    def map_payload(self, req: PublishRequest) -> dict[str, Any]:
        raise NotImplementedError

    def build_manual_tasks(self, req: PublishRequest, post_url: str = "") -> list[ManualTaskSpec]:
        tasks: list[ManualTaskSpec] = []
        if req.pinned_comment_draft.strip():
            pin_text = req.pinned_comment_draft
            if req.parent_long_url and "[Lengkapi URL video Long setelah tayang]" in pin_text:
                pin_text = pin_text.replace("[Lengkapi URL video Long setelah tayang]", req.parent_long_url)
            tasks.append(
                ManualTaskSpec(
                    platform=self.platform,
                    task_type="PIN_COMMENT",
                    instructions=(
                        f"Buka postingan {self.platform} lalu tempel dan sematkan (Pin) komentar di bawah ini "
                        f"(API resmi {self.platform} tidak mendukung auto-pin)."
                    ),
                    copy_text=pin_text,
                    target_url=post_url,
                )
            )
        return tasks

    def publish(self, req: PublishRequest) -> PublishResult:
        errors = self.validate_request(req)
        if errors:
            return PublishResult(
                ok=False,
                dry_run=req.dry_run,
                platform=self.platform,
                status="FAILED",
                error="; ".join(errors),
            )

        mapped = self.map_payload(req)
        if req.dry_run:
            sim_id = f"dryrun_{self.platform}_{req.content_id}"
            sim_url = f"https://dryrun.ruangnalar.id/{self.platform}/{req.content_id}"
            return PublishResult(
                ok=True,
                dry_run=True,
                platform=self.platform,
                status="DRY_RUN_OK",
                platform_post_id=sim_id,
                platform_post_url=sim_url,
                api_response={
                    "mode": "DRY_RUN",
                    "external_request_sent": False,
                    "mapped_payload": mapped,
                    "capabilities": self.capability_summary(),
                },
                manual_tasks=self.build_manual_tasks(req, sim_url),
            )

        creds_ok, missing = self.check_credentials()
        if not creds_ok:
            return PublishResult(
                ok=False,
                dry_run=False,
                platform=self.platform,
                status="BLOCKED",
                error=f"Missing credentials for live {self.platform} publish: {', '.join(missing)}",
            )

        return self._execute_live_publish(req, mapped)

    def _execute_live_publish(self, req: PublishRequest, mapped: dict[str, Any]) -> PublishResult:
        raise NotImplementedError
