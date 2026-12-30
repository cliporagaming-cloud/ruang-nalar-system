from __future__ import annotations

import json
import sqlite3
import textwrap
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from ..config import Settings
from ..db.database import utc_now_iso
from ..security import sha256_json
from .asset_service import register_existing_path_asset
from .audit_service import record_audit
from .content_service import (
    MANDATORY_SHORTS_CTA,
    get_content_detail,
    invalidate_approval_if_needed,
    recompute_version_hash,
)

PALETTE = {
    "navy": (16, 24, 43),
    "teal": (23, 76, 80),
    "ivory": (243, 235, 221),
    "amber": (242, 182, 93),
}


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for c in candidates:
        if Path(c).exists():
            return ImageFont.truetype(c, size=size)
    return ImageFont.load_default()


def generate_cover_image(
    conn: sqlite3.Connection,
    settings: Settings,
    content_id: str,
    title: str,
    fmt: str,
    actor: str = "owner",
) -> dict[str, Any]:
    settings.ensure_dirs()
    w, h = (1280, 720) if fmt == "long" else (1080, 1920)
    img = Image.new("RGB", (w, h), PALETTE["navy"])
    draw = ImageDraw.Draw(img)

    # Geometric 2D faceless accents (Teal & Amber)
    draw.rectangle([0, 0, w, int(h * 0.06)], fill=PALETTE["teal"])
    draw.ellipse([int(w * 0.65), int(h * 0.12), int(w * 1.15), int(h * 0.62)], outline=PALETTE["teal"], width=12)
    draw.ellipse([int(w * 0.72), int(h * 0.2), int(w * 0.92), int(h * 0.4)], fill=PALETTE["amber"])

    brand_font = _load_font(36 if fmt == "long" else 42)
    title_font = _load_font(62 if fmt == "long" else 74)
    sub_font = _load_font(30 if fmt == "long" else 34)

    margin_x = int(w * 0.08)
    safe_top = int(h * 0.16) if fmt == "long" else int(h * 0.24)
    draw.text((margin_x, safe_top), "RUANG NALAR  •  PSIKOLOGI", font=brand_font, fill=PALETTE["amber"])

    wrapped = textwrap.wrap(title.upper(), width=24 if fmt == "long" else 18)[:4]
    y = safe_top + 80
    for line in wrapped:
        draw.text((margin_x, y), line, font=title_font, fill=PALETTE["ivory"])
        y += 84 if fmt == "long" else 96

    draw.rectangle([margin_x, y + 20, margin_x + 220, y + 30], fill=PALETTE["amber"])
    draw.text(
        (margin_x, y + 55),
        "ruangnalar.id  |  Evidence-Informed Explainer",
        font=sub_font,
        fill=PALETTE["ivory"],
    )

    out_path = settings.covers_dir / f"{content_id}_{fmt}_cover.png"
    img.save(out_path, format="PNG")
    asset = register_existing_path_asset(
        conn,
        out_path,
        category="cover",
        content_id=content_id,
        role=f"cover_{fmt}",
        metadata={"width": w, "height": h, "format": fmt},
        actor=actor,
    )
    return asset


def generate_platform_metadata_bundle(
    conn: sqlite3.Connection,
    settings: Settings,
    content_id: str,
    actor: str = "owner",
) -> list[dict[str, Any]]:
    detail = get_content_detail(conn, content_id)
    item = detail["item"]
    fmt = item["format"]
    title = item["title"]
    parent_url = item.get("parent_long_url") or "[Lengkapi URL video Long setelah tayang]"

    cta_line = MANDATORY_SHORTS_CTA if fmt == "short" else "Bagaimana pengalamanmu? Bagikan di kolom komentar."
    pinned = (
        f"Pembahasan lengkapnya ada di sini: {parent_url}\nMenurutmu, mana bagian yang paling relate dengan keseharianmu?"
        if fmt == "short"
        else f"Terima kasih sudah menonton {title}. Pertanyaan atau topik psikologi apa yang ingin dibahas berikutnya?"
    )
    story_poll = {
        "question": f"Relate dengan topik '{title[:45]}'?",
        "options": ["Sering banget", "Kadang-kadang"],
    }
    hashtags = ["#RuangNalar", "#Psikologi", "#KesadaranDiri", "#EdukasiPsikologi"]
    yt_tags = ["ruang nalar", "psikologi sehari hari", item["pillar"].lower(), title.lower()[:40]]

    cover_asset = generate_cover_image(conn, settings, content_id, title, fmt, actor=actor)

    defaults = {
        "youtube": {
            "title": (f"{title[:88]} #Shorts" if fmt == "short" else title[:100]),
            "description": f"{title}\n\n{cta_line}\n\nKanal edukasi psikologi sehari-hari berbasis bukti — ruangnalar.id",
            "tags": yt_tags,
            "hashtags": hashtags + (["#Shorts"] if fmt == "short" else []),
        },
        "instagram": {
            "title": title,
            "caption": f"{title}\n\n{cta_line}\n\n{' '.join(hashtags)}",
            "hashtags": hashtags,
        },
        "facebook": {
            "title": title,
            "description": f"{title} — Edukasi psikologi sehari-hari RUANG NALAR.\n\n{cta_line}",
            "hashtags": hashtags,
        },
        "tiktok": {
            "title": title[:90],
            "caption": f"{title} — {cta_line} {' '.join(hashtags)}",
            "hashtags": hashtags,
        },
    }

    for platform, data in defaults.items():
        upsert_platform_metadata(
            conn,
            content_id=content_id,
            platform=platform,
            title=data["title"],
            description_or_caption=data.get("description") or data.get("caption", ""),
            tags=data.get("tags", []),
            hashtags=data["hashtags"],
            pinned_comment_draft=pinned,
            story_poll=story_poll if platform == "instagram" else {},
            cover_asset_id=cover_asset["asset_id"],
            actor=actor,
        )
    return get_content_detail(conn, content_id)["platform_metadata"]


def upsert_platform_metadata(
    conn: sqlite3.Connection,
    content_id: str,
    platform: str,
    title: str,
    description_or_caption: str,
    tags: list[str],
    hashtags: list[str],
    pinned_comment_draft: str,
    story_poll: dict[str, Any],
    cover_asset_id: str | None = None,
    actor: str = "owner",
) -> dict[str, Any]:
    if platform not in {"youtube", "instagram", "facebook", "tiktok"}:
        raise ValueError(f"Unsupported platform: {platform}")
    if platform != "youtube":
        # Respect platform distinction: tags array is YouTube-specific
        tags = []

    meta_payload = {
        "platform": platform,
        "title": title,
        "description_or_caption": description_or_caption,
        "tags": tags,
        "hashtags": hashtags,
        "pinned_comment_draft": pinned_comment_draft,
        "story_poll": story_poll,
        "cover_asset_id": cover_asset_id,
    }
    meta_hash = sha256_json(meta_payload)
    now = utc_now_iso()
    conn.execute(
        "INSERT INTO platform_metadata "
        "(content_id, platform, title, description_or_caption, tags_json, hashtags_json, pinned_comment_draft, story_poll_json, cover_asset_id, metadata_hash, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(content_id, platform) DO UPDATE SET "
        "title=excluded.title, description_or_caption=excluded.description_or_caption, tags_json=excluded.tags_json, "
        "hashtags_json=excluded.hashtags_json, pinned_comment_draft=excluded.pinned_comment_draft, "
        "story_poll_json=excluded.story_poll_json, cover_asset_id=COALESCE(excluded.cover_asset_id, platform_metadata.cover_asset_id), "
        "metadata_hash=excluded.metadata_hash, updated_at=excluded.updated_at",
        (
            content_id,
            platform,
            title,
            description_or_caption,
            json.dumps(tags, ensure_ascii=False),
            json.dumps(hashtags, ensure_ascii=False),
            pinned_comment_draft,
            json.dumps(story_poll, ensure_ascii=False),
            cover_asset_id,
            meta_hash,
            now,
        ),
    )
    invalidate_approval_if_needed(conn, content_id, actor, f"Platform metadata ({platform}) edited after approval")
    recompute_version_hash(conn, content_id)
    record_audit(conn, actor, "METADATA_UPDATED", "content_item", content_id, {"platform": platform})
    row = dict(
        conn.execute(
            "SELECT * FROM platform_metadata WHERE content_id = ? AND platform = ?", (content_id, platform)
        ).fetchone()
    )
    row["tags"] = json.loads(row.pop("tags_json") or "[]")
    row["hashtags"] = json.loads(row.pop("hashtags_json") or "[]")
    row["story_poll"] = json.loads(row.pop("story_poll_json") or "{}")
    return row
