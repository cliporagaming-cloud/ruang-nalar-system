from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..db.database import utc_now_iso
from .audit_service import record_audit
from .content_service import (
    MANDATORY_SHORTS_CTA,
    create_content_item_direct,
    generate_scene_plan_from_script,
    get_content_detail,
    save_script_revision,
    transition_content_state,
)


def extract_short_candidates_from_long(
    conn: sqlite3.Connection,
    parent_long_id: str,
    count: int = 4,
    actor: str = "owner",
) -> list[dict[str, Any]]:
    detail = get_content_detail(conn, parent_long_id)
    item = detail["item"]
    if item["format"] != "long":
        raise ValueError(f"Parent item {parent_long_id} must be a 'long' video")

    count = max(3, min(5, count))
    audio = detail["latest_audio"]
    sp = detail["latest_scene_plan"]
    script = detail["latest_script"]

    # Derive timestamps ONLY from verified Long audio or scene plan if audio was measured.
    has_verified_audio = bool(audio and float(audio.get("duration_seconds") or 0) > 0)
    total_dur = (
        float(audio["duration_seconds"])
        if has_verified_audio
        else (float(sp["plan"]["duration_seconds"]) if sp else 0.0)
    )

    scenes = sp["plan"]["scenes"] if sp else []
    script_text = script["script_text"] if script else item["title"]
    sentences = [s.strip() for s in script_text.replace("\n", " ").split(".") if len(s.strip()) > 15]

    conn.execute("DELETE FROM short_candidates WHERE parent_long_id = ? AND child_short_content_id IS NULL", (parent_long_id,))
    created: list[dict[str, Any]] = []
    now = utc_now_iso()

    for idx in range(count):
        code = f"S{idx + 1}"
        if has_verified_audio and total_dur >= 60.0:
            # Slice 50-second windows evenly inside measured audio duration
            step = max(45.0, (total_dur - 52.0) / max(1, count - 1)) if count > 1 else 0.0
            start_sec = round(min(total_dur - 50.0, idx * step), 2)
            end_sec = round(min(total_dur, start_sec + 52.0), 2)
            ts_verified = 1
        elif scenes and idx < len(scenes) and has_verified_audio:
            sc = scenes[idx]
            start_sec = float(sc["start"])
            end_sec = float(min(sc["end"], start_sec + 55.0))
            ts_verified = 1
        else:
            # Never invent timestamps when audio/video source timing is not yet measured
            start_sec = None
            end_sec = None
            ts_verified = 0

        core_excerpt = sentences[idx % len(sentences)] if sentences else item["title"]
        hook = f"Tahukah kamu soal '{item['title'][:55]}'?" if idx == 0 else f"Sudut pandang #{idx + 1}: {core_excerpt[:70]}"
        context = "Dalam keseharian, pola ini sering muncul tanpa kita sadari."
        payoff = "Kenali pemicunya secara tenang sebelum bereaksi impulsif."
        poll = {
            "question": f"Kamu paling sering mengalami hal ini saat kapan?",
            "options": ["Saat sendirian", "Saat di tengah orang ramai"],
        }

        cur = conn.execute(
            "INSERT INTO short_candidates "
            "(parent_long_id, candidate_code, source_start_seconds, source_end_seconds, timestamps_verified, "
            "hook, context, core_point, payoff, cta, story_poll_json, selected, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
            (
                parent_long_id,
                code,
                start_sec,
                end_sec,
                ts_verified,
                hook,
                context,
                core_excerpt,
                payoff,
                MANDATORY_SHORTS_CTA,
                json.dumps(poll, ensure_ascii=False),
                now,
            ),
        )
        cid = int(cur.lastrowid)
        row = dict(conn.execute("SELECT * FROM short_candidates WHERE id = ?", (cid,)).fetchone())
        row["story_poll"] = json.loads(row.pop("story_poll_json") or "{}")
        created.append(row)

    record_audit(
        conn,
        actor,
        "SHORT_CANDIDATES_EXTRACTED",
        "content_item",
        parent_long_id,
        {"count": len(created), "timestamps_verified": bool(has_verified_audio)},
    )
    return created


def promote_candidate_to_short(
    conn: sqlite3.Connection,
    candidate_id: int,
    actor: str = "owner",
) -> dict[str, Any]:
    cand = conn.execute("SELECT * FROM short_candidates WHERE id = ?", (candidate_id,)).fetchone()
    if not cand:
        raise KeyError(f"Short candidate {candidate_id} not found")
    parent = conn.execute("SELECT * FROM content_items WHERE content_id = ?", (cand["parent_long_id"],)).fetchone()
    if not parent:
        raise KeyError(f"Parent Long {cand['parent_long_id']} not found")

    if cand["child_short_content_id"]:
        return get_content_detail(conn, cand["child_short_content_id"])

    short_title = f"{parent['title'][:90]} ({cand['candidate_code']})"
    detail = create_content_item_direct(
        conn,
        {
            "format": "short",
            "topic_id": parent["topic_id"],
            "parent_long_id": parent["content_id"],
            "parent_long_url": parent["published_url"] or parent["parent_long_url"],
            "title": short_title,
            "pillar": parent["pillar"],
            "target_duration_seconds": 52.0,
        },
        actor=actor,
    )
    short_id = detail["item"]["content_id"]

    full_script = (
        f"[HOOK 0-3s]\n{cand['hook']}\n\n"
        f"[CONTEXT 3-12s]\n{cand['context']}\n\n"
        f"[CORE 12-44s]\n{cand['core_point']}\n{cand['payoff']}\n\n"
        f"[CTA 44-52s]\n{MANDATORY_SHORTS_CTA}"
    )
    save_script_revision(
        conn,
        short_id,
        script_text=full_script,
        outline=[
            {"beat": "hook", "range": "0-3s", "text": cand["hook"]},
            {"beat": "context", "range": "3-12s", "text": cand["context"]},
            {"beat": "core", "range": "12-44s", "text": cand["core_point"]},
            {"beat": "cta", "range": "44-52s", "text": MANDATORY_SHORTS_CTA},
        ],
        hook_text=cand["hook"],
        cta_text=MANDATORY_SHORTS_CTA,
        revision_note=f"Promoted from {parent['content_id']} candidate {cand['candidate_code']}",
        actor=actor,
    )
    generate_scene_plan_from_script(conn, short_id, actor=actor)
    for nxt in ("RESEARCHING", "SCRIPT_DRAFT", "SCRIPT_APPROVED", "PRODUCTION_READY"):
        transition_content_state(conn, short_id, nxt, actor, "Promoted Short candidate ready for production")
    conn.execute(
        "UPDATE short_candidates SET child_short_content_id = ?, selected = 1 WHERE id = ?",
        (short_id, candidate_id),
    )
    record_audit(
        conn,
        actor,
        "SHORT_CANDIDATE_PROMOTED",
        "content_item",
        short_id,
        {"parent_long_id": parent["content_id"], "candidate_id": candidate_id},
    )
    return get_content_detail(conn, short_id)
