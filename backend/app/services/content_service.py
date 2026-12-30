from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from ..db.database import utc_now_iso
from ..security import sha256_json
from ..state_machine import validate_transition
from .audit_service import record_audit

JAKARTA_TZ = ZoneInfo("Asia/Jakarta")

MANDATORY_SHORTS_CTA = (
    "Pembahasan lengkapnya ada di link pin komentar. "
    "Klik link yang sudah kami sematkan di komentar."
)


def _tokenize(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]{3,}", text.lower())}


def compute_duplicate_similarity(conn: sqlite3.Connection, title: str, premise: str, exclude_id: int | None = None) -> tuple[float, int | None]:
    target_tokens = _tokenize(f"{title} {premise}")
    if not target_tokens:
        return 0.0, None
    rows = conn.execute("SELECT id, title, premise FROM topics").fetchall()
    best_sim = 0.0
    best_id: int | None = None
    for r in rows:
        if exclude_id is not None and r["id"] == exclude_id:
            continue
        other = _tokenize(f"{r['title']} {r['premise']}")
        if not other:
            continue
        union = len(target_tokens | other)
        sim = len(target_tokens & other) / union if union else 0.0
        if sim > best_sim:
            best_sim = sim
            best_id = int(r["id"])
    return round(best_sim, 3), best_id


def generate_content_id(conn: sqlite3.Connection, fmt: str) -> str:
    today = datetime.now(JAKARTA_TZ).strftime("%Y%m%d")
    suffix = "LONG" if fmt == "long" else "SHORT"
    prefix = f"{today}_RN"
    existing = conn.execute(
        "SELECT content_id FROM content_items WHERE content_id LIKE ?",
        (f"{prefix}%",),
    ).fetchall()
    max_num = 0
    for r in existing:
        m = re.match(rf"^{today}_RN(\d+)_", r["content_id"])
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"{today}_RN{max_num + 1:03d}_{suffix}"


def invalidate_approval_if_needed(conn: sqlite3.Connection, content_id: str, actor: str, reason: str) -> bool:
    item = conn.execute("SELECT state FROM content_items WHERE content_id = ?", (content_id,)).fetchone()
    if not item:
        return False
    if item["state"] in {"APPROVED", "SCHEDULED"}:
        now = utc_now_iso()
        conn.execute(
            "UPDATE approval_records SET invalidated = 1, invalidated_reason = ? "
            "WHERE content_id = ? AND decision = 'APPROVED' AND invalidated = 0",
            (reason, content_id),
        )
        conn.execute(
            "UPDATE content_items SET state = 'AWAITING_APPROVAL', approved_version_hash = '', updated_at = ? "
            "WHERE content_id = ?",
            (now, content_id),
        )
        conn.execute(
            "INSERT INTO content_state_history (content_id, from_state, to_state, actor, reason, created_at) "
            "VALUES (?, ?, 'AWAITING_APPROVAL', ?, ?, ?)",
            (content_id, item["state"], actor, reason, now),
        )
        conn.execute(
            "UPDATE publish_jobs SET status = 'BLOCKED', error_message = ? "
            "WHERE content_id = ? AND status IN ('QUEUED', 'PAUSED')",
            (f"Approval invalidated: {reason}", content_id),
        )
        record_audit(conn, actor, "APPROVAL_INVALIDATED", "content_item", content_id, {"reason": reason})
        return True
    return False


def recompute_version_hash(conn: sqlite3.Connection, content_id: str) -> str:
    sp = conn.execute(
        "SELECT plan_hash FROM scene_plans WHERE content_id = ? ORDER BY version_no DESC LIMIT 1",
        (content_id,),
    ).fetchone()
    sr = conn.execute(
        "SELECT version_no, script_text FROM script_revisions WHERE content_id = ? ORDER BY version_no DESC LIMIT 1",
        (content_id,),
    ).fetchone()
    metas = conn.execute(
        "SELECT platform, metadata_hash FROM platform_metadata WHERE content_id = ? ORDER BY platform",
        (content_id,),
    ).fetchall()
    vid = conn.execute(
        "SELECT output_path, probe_json FROM render_jobs "
        "WHERE content_id = ? AND status = 'SUCCEEDED' ORDER BY id DESC LIMIT 1",
        (content_id,),
    ).fetchone()
    audio = conn.execute(
        "SELECT asset_id, duration_seconds FROM audio_tracks WHERE content_id = ? ORDER BY id DESC LIMIT 1",
        (content_id,),
    ).fetchone()
    subs = conn.execute(
        "SELECT id, alignment_status, srt_text FROM subtitle_tracks WHERE content_id = ? ORDER BY id DESC LIMIT 1",
        (content_id,),
    ).fetchone()
    linked_assets = conn.execute(
        "SELECT pa.asset_id, pa.role, a.sha256 FROM project_assets pa JOIN assets a ON pa.asset_id = a.asset_id "
        "WHERE pa.content_id = ? ORDER BY pa.id ASC",
        (content_id,),
    ).fetchall()

    payload = {
        "scene_plan_hash": sp["plan_hash"] if sp else "",
        "script_version": sr["version_no"] if sr else 0,
        "script_hash": sha256_json(sr["script_text"]) if sr else "",
        "metadata_hashes": {m["platform"]: m["metadata_hash"] for m in metas},
        "render_output": vid["output_path"] if vid else "",
        "render_probe": vid["probe_json"] if vid else "",
        "audio_asset": audio["asset_id"] if audio else "",
        "audio_duration": audio["duration_seconds"] if audio else 0,
        "subtitle_status": subs["alignment_status"] if subs else "",
        "subtitle_hash": sha256_json(subs["srt_text"]) if subs else "",
        "project_assets": [{"asset_id": a["asset_id"], "role": a["role"], "sha256": a["sha256"]} for a in linked_assets],
    }
    digest = sha256_json(payload)
    conn.execute(
        "UPDATE content_items SET current_version_hash = ?, updated_at = ? WHERE content_id = ?",
        (digest, utc_now_iso(), content_id),
    )
    return digest


def transition_content_state(
    conn: sqlite3.Connection,
    content_id: str,
    to_state: str,
    actor: str,
    reason: str = "",
) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM content_items WHERE content_id = ?", (content_id,)).fetchone()
    if not row:
        raise KeyError(f"Content item {content_id} not found")
    from_state = row["state"]
    validate_transition(from_state, to_state)
    now = utc_now_iso()
    conn.execute(
        "UPDATE content_items SET state = ?, updated_at = ? WHERE content_id = ?",
        (to_state, now, content_id),
    )
    conn.execute(
        "INSERT INTO content_state_history (content_id, from_state, to_state, actor, reason, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (content_id, from_state, to_state, actor, reason, now),
    )
    record_audit(
        conn,
        actor,
        "CONTENT_STATE_CHANGED",
        "content_item",
        content_id,
        {"from": from_state, "to": to_state, "reason": reason},
    )
    return dict(conn.execute("SELECT * FROM content_items WHERE content_id = ?", (content_id,)).fetchone())


def _build_cover_brief(title: str, pillar: str, fmt: str = "long") -> dict[str, Any]:
    return {
        "brand": "RUANG NALAR",
        "format": fmt,
        "palette": {"navy": "#10182B", "teal": "#174C50", "ivory": "#F3EBDD", "amber": "#F2B65D"},
        "visual_style": "2D faceless editorial motion diagram / flat vector metaphor (no 3D character, no clickbait)",
        "headline_focus": " ".join(title.split()[:7]),
        "pillar_badge": pillar,
        "safe_margin_notes": "Sisakan margin aman min 10% untuk mobile feed dan teks kontras tinggi (Ivory/Amber di atas Navy).",
    }


def suggest_topic_blueprint(
    conn: sqlite3.Connection,
    seed_topic: str,
    pillar: str = "Psikologi Diri",
    audience_context: str = "",
) -> dict[str, Any]:
    seed = seed_topic.strip()
    if len(seed) < 4:
        raise ValueError("Masukkan ide awal topik minimal 4 karakter.")
    sim, dup_id = compute_duplicate_similarity(conn, seed, audience_context or seed)
    title = seed if seed.endswith("?") else f"Mengapa {seed} Sering Terjadi dalam Keseharian?"
    concept_map = {
        "Psikologi Diri": "Kesadaran metakognitif & bias pengamatan diri",
        "Emosi": "Regulasi emosi & jendela toleransi stres",
        "Relasi Sosial": "Keterikatan sosial & batas relasional sehat",
        "Keluarga & Parenting": "Ko-regulasi emosi & pola komunikasi keluarga",
        "Cinta & Hubungan": "Komunikasi asertif & ekspektasi emosional",
        "Pola Pikir & Perilaku": "Lingkaran kebiasaan (cue-routine-reward) & kontrol eksekutif",
        "Kehidupan Sehari-hari": "Beban kognitif harian & pengambilan keputusan",
    }
    concept = concept_map.get(pillar, "Regulasi kognitif & perilaku sehari-hari")
    aud = audience_context.strip() or f"Sering terjebak pola '{seed}' hingga menguras energi emosional sehari-hari."
    premise = f"{seed} kerap berakar dari mekanisme adaptif pikiran untuk mencari rasa aman, bukan kelemahan karakter pribadi."
    story_angle = "Reflektif, hangat, berbasis bukti psikologi umum tanpa menggurui dan tanpa diagnosis medis."
    key_msg = "Memahami pola pemicu membantu kita memilih respons sadar daripada bereaksi otomatis."
    outline = [
        {"beat": "hook", "summary": f"Situasi akrab: kapan '{seed}' muncul mendadak tanpa disadari?"},
        {"beat": "context", "summary": aud},
        {"beat": "explanation", "summary": f"Mekanisme psikologi ({concept}) dengan ilustrasi diagram alur pikiran."},
        {"beat": "example", "summary": "Skenario nyata sehari-hari yang membandingkan respons impulsif vs sadar."},
        {"beat": "insight", "summary": key_msg},
        {"beat": "cta", "summary": "Ajakan diskusi reflektif di kolom komentar tanpa menghakimi."},
    ]
    suggested_shorts = [
        {"angle": f"Kesalahan umum saat memahami {seed}", "hook": f"Banyak orang salah paham soal {seed[:45]}."},
        {"angle": "3 sinyal halus pemicu harian", "hook": "Tiga tanda halus yang jarang disadari saat hal ini muncul."},
        {"angle": "Langkah 30 detik regulasi diri", "hook": "Saat pola ini muncul, coba jeda satu langkah sederhana ini."},
    ]
    return {
        "title": title,
        "premise": premise,
        "audience_problem": aud,
        "psychological_concept": concept,
        "story_angle": story_angle,
        "key_message": key_msg,
        "pillar": pillar,
        "duplicate_similarity": sim,
        "duplicate_of_topic_id": dup_id,
        "outline": outline,
        "suggested_shorts": suggested_shorts,
        "cover_brief": _build_cover_brief(title, pillar, "long"),
        "evidence_notice": (
            "Draft blueprint disusun offline (Rp0) tanpa mengarang kutipan/DOI. "
            "Lampirkan referensi psikologi terverifikasi sebelum masuk tahap SCRIPT_APPROVED."
        ),
    }


def create_topic(conn: sqlite3.Connection, data: dict[str, Any], actor: str) -> dict[str, Any]:
    title = data["title"].strip()
    premise = data.get("premise", "").strip() or title
    pillar = data.get("pillar", "Psikologi Diri")
    sim, dup_id = compute_duplicate_similarity(conn, title, premise)
    rel_score = float(data.get("relevance_score", 8.0))
    nov_score = round(max(1.0, 10.0 * (1.0 - sim)), 2) if data.get("novelty_score") is None else float(data["novelty_score"])
    total_score = round((rel_score * 0.6) + (nov_score * 0.4), 2)

    default_outline = data.get("outline") or [
        {"beat": "hook", "summary": f"Pertanyaan pembuka tentang {title}"},
        {"beat": "context", "summary": data.get("audience_problem", "Konteks pengalaman sehari-hari")},
        {"beat": "explanation", "summary": f"Konsep psikologi: {data.get('psychological_concept', 'Regulasi diri')}"},
        {"beat": "example", "summary": "Contoh konkret dalam relasi atau rutinitas harian"},
        {"beat": "insight", "summary": data.get("key_message", "Langkah reflektif praktis")},
        {"beat": "cta", "summary": "Pertanyaan diskusi di kolom komentar"},
    ]
    default_shorts = data.get("suggested_shorts") or [
        {"angle": f"Mitos vs Fakta tentang {data.get('psychological_concept', title)}", "hook": "Kenapa kita sering melakukan ini tanpa sadar?"},
        {"angle": "Tanda praktis yang sering terlewat", "hook": "Tiga tanda halus yang jarang disadari"},
        {"angle": "Satu langkah kecil hari ini", "hook": "Mulai dari langkah 10 detik ini"},
    ]
    cover_brief = data.get("cover_brief") or _build_cover_brief(title, pillar, "long")

    now = utc_now_iso()
    cur = conn.execute(
        "INSERT INTO topics (title, premise, audience_problem, psychological_concept, story_angle, key_message, "
        "pillar, relevance_score, novelty_score, total_score, duplicate_similarity, duplicate_of_topic_id, "
        "status, outline_json, suggested_shorts_json, cover_brief_json, editorial_notes, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'IDEA', ?, ?, ?, ?, ?, ?)",
        (
            title,
            premise,
            data.get("audience_problem", ""),
            data.get("psychological_concept", ""),
            data.get("story_angle", ""),
            data.get("key_message", ""),
            pillar,
            rel_score,
            nov_score,
            total_score,
            sim,
            dup_id,
            json.dumps(default_outline, ensure_ascii=False),
            json.dumps(default_shorts, ensure_ascii=False),
            json.dumps(cover_brief, ensure_ascii=False),
            data.get("editorial_notes", ""),
            now,
            now,
        ),
    )
    tid = int(cur.lastrowid)
    record_audit(conn, actor, "TOPIC_CREATED", "topic", str(tid), {"title": title, "duplicate_similarity": sim})
    return get_topic(conn, tid)


def get_topic(conn: sqlite3.Connection, topic_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM topics WHERE id = ?", (topic_id,)).fetchone()
    if not row:
        raise KeyError(f"Topic {topic_id} not found")
    item = dict(row)
    item["outline"] = json.loads(item.pop("outline_json") or "[]")
    item["suggested_shorts"] = json.loads(item.pop("suggested_shorts_json") or "[]")
    item["cover_brief"] = json.loads(item.pop("cover_brief_json", "{}") or "{}")
    refs = conn.execute(
        "SELECT * FROM research_references WHERE topic_id = ? ORDER BY id", (topic_id,)
    ).fetchall()
    item["references"] = [dict(r) for r in refs]
    return item


def list_topics(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT id FROM topics ORDER BY id DESC").fetchall()
    return [get_topic(conn, r["id"]) for r in rows]


def add_research_reference(
    conn: sqlite3.Connection,
    topic_id: int | None,
    content_id: str | None,
    data: dict[str, Any],
    actor: str,
) -> dict[str, Any]:
    now = utc_now_iso()
    status = data.get("verification_status", "NEEDS_HUMAN_REVIEW")
    if status not in {"VERIFIED", "NEEDS_HUMAN_REVIEW", "UNSUPPORTED"}:
        status = "NEEDS_HUMAN_REVIEW"
    cur = conn.execute(
        "INSERT INTO research_references "
        "(topic_id, content_id, claim_text, source_title, publisher, published_date, url, verification_status, notes, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            topic_id,
            content_id,
            data["claim_text"],
            data["source_title"],
            data["publisher"],
            data.get("published_date"),
            data.get("url", ""),
            status,
            data.get("notes", ""),
            now,
        ),
    )
    ref_id = int(cur.lastrowid)
    record_audit(conn, actor, "REFERENCE_ADDED", "research_reference", str(ref_id), {"status": status})
    return dict(conn.execute("SELECT * FROM research_references WHERE id = ?", (ref_id,)).fetchone())


def create_content_item_from_topic(
    conn: sqlite3.Connection,
    topic_id: int,
    fmt: str = "long",
    parent_long_id: str | None = None,
    actor: str = "owner",
) -> dict[str, Any]:
    topic = get_topic(conn, topic_id)
    content_id = generate_content_id(conn, fmt)
    target_dur = 720.0 if fmt == "long" else 52.0
    cover_brief = topic.get("cover_brief") or _build_cover_brief(topic["title"], topic["pillar"], fmt)
    now = utc_now_iso()
    conn.execute(
        "INSERT INTO content_items "
        "(content_id, topic_id, format, parent_long_id, title, state, pillar, target_duration_seconds, cover_brief_json, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, 'IDEA', ?, ?, ?, ?, ?)",
        (
            content_id,
            topic_id,
            fmt,
            parent_long_id,
            topic["title"],
            topic["pillar"],
            target_dur,
            json.dumps(cover_brief, ensure_ascii=False),
            now,
            now,
        ),
    )
    conn.execute(
        "INSERT INTO content_state_history (content_id, from_state, to_state, actor, reason, created_at) "
        "VALUES (?, 'IDEA', 'IDEA', ?, 'Created from topic', ?)",
        (content_id, actor, now),
    )
    # Link topic references to this content item too
    conn.execute(
        "UPDATE research_references SET content_id = ? WHERE topic_id = ? AND (content_id IS NULL OR content_id = '')",
        (content_id, topic_id),
    )
    conn.execute("UPDATE topics SET status = 'APPROVED', updated_at = ? WHERE id = ?", (now, topic_id))
    record_audit(conn, actor, "CONTENT_CREATED", "content_item", content_id, {"topic_id": topic_id, "format": fmt})
    return get_content_detail(conn, content_id)


def create_content_item_direct(conn: sqlite3.Connection, data: dict[str, Any], actor: str) -> dict[str, Any]:
    fmt = data.get("format", "long")
    content_id = data.get("content_id") or generate_content_id(conn, fmt)
    target_dur = float(data.get("target_duration_seconds") or (720.0 if fmt == "long" else 52.0))
    pillar = data.get("pillar", "Psikologi Diri")
    cover_brief = data.get("cover_brief") or _build_cover_brief(data["title"], pillar, fmt)
    now = utc_now_iso()
    conn.execute(
        "INSERT INTO content_items "
        "(content_id, topic_id, format, parent_long_id, parent_long_url, title, state, pillar, target_duration_seconds, cover_brief_json, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, 'IDEA', ?, ?, ?, ?, ?)",
        (
            content_id,
            data.get("topic_id"),
            fmt,
            data.get("parent_long_id"),
            data.get("parent_long_url"),
            data["title"],
            pillar,
            target_dur,
            json.dumps(cover_brief, ensure_ascii=False),
            now,
            now,
        ),
    )
    conn.execute(
        "INSERT INTO content_state_history (content_id, from_state, to_state, actor, reason, created_at) "
        "VALUES (?, 'IDEA', 'IDEA', ?, 'Direct content creation', ?)",
        (content_id, actor, now),
    )
    record_audit(conn, actor, "CONTENT_CREATED", "content_item", content_id, {"format": fmt})
    return get_content_detail(conn, content_id)


def save_script_revision(
    conn: sqlite3.Connection,
    content_id: str,
    script_text: str,
    outline: list[dict[str, Any]] | None,
    hook_text: str,
    cta_text: str,
    revision_note: str,
    actor: str,
) -> dict[str, Any]:
    item = conn.execute("SELECT * FROM content_items WHERE content_id = ?", (content_id,)).fetchone()
    if not item:
        raise KeyError(f"Content item {content_id} not found")

    row = conn.execute(
        "SELECT COALESCE(MAX(version_no), 0) AS max_v FROM script_revisions WHERE content_id = ?",
        (content_id,),
    ).fetchone()
    next_v = int(row["max_v"]) + 1
    words = len(script_text.split())
    est_dur = round(max(10.0, (words / 135.0) * 60.0), 1)
    now = utc_now_iso()
    conn.execute(
        "INSERT INTO script_revisions "
        "(content_id, version_no, script_text, outline_json, hook_text, cta_text, estimated_duration_seconds, revision_note, created_by, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            content_id,
            next_v,
            script_text,
            json.dumps(outline or [], ensure_ascii=False),
            hook_text,
            cta_text,
            est_dur,
            revision_note,
            actor,
            now,
        ),
    )
    invalidate_approval_if_needed(conn, content_id, actor, "Script modified after approval")
    recompute_version_hash(conn, content_id)
    record_audit(conn, actor, "SCRIPT_REVISION_SAVED", "content_item", content_id, {"version_no": next_v})
    return dict(
        conn.execute(
            "SELECT * FROM script_revisions WHERE content_id = ? AND version_no = ?",
            (content_id, next_v),
        ).fetchone()
    )


def save_scene_plan(
    conn: sqlite3.Connection,
    content_id: str,
    plan: dict[str, Any],
    actor: str,
) -> dict[str, Any]:
    item = conn.execute("SELECT * FROM content_items WHERE content_id = ?", (content_id,)).fetchone()
    if not item:
        raise KeyError(f"Content item {content_id} not found")

    plan["schema_version"] = "1.0"
    plan["content_id"] = content_id
    plan["format"] = item["format"]
    plan["fps"] = 30
    plan["width"] = 1920 if item["format"] == "long" else 1080
    plan["height"] = 1080 if item["format"] == "long" else 1920
    plan.setdefault(
        "palette",
        {"navy": "#10182B", "teal": "#174C50", "ivory": "#F3EBDD", "amber": "#F2B65D"},
    )

    row = conn.execute(
        "SELECT COALESCE(MAX(version_no), 0) AS max_v FROM scene_plans WHERE content_id = ?",
        (content_id,),
    ).fetchone()
    next_v = int(row["max_v"]) + 1
    plan_hash = sha256_json(plan)
    now = utc_now_iso()
    conn.execute(
        "INSERT INTO scene_plans (content_id, version_no, plan_json, plan_hash, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (content_id, next_v, json.dumps(plan, ensure_ascii=False), plan_hash, now),
    )
    invalidate_approval_if_needed(conn, content_id, actor, "Scene plan modified after approval")
    recompute_version_hash(conn, content_id)
    record_audit(conn, actor, "SCENE_PLAN_SAVED", "content_item", content_id, {"version_no": next_v})
    return {"content_id": content_id, "version_no": next_v, "plan_hash": plan_hash, "plan": plan}


def generate_long_script_draft(
    conn: sqlite3.Connection,
    content_id: str,
    target_minutes: int = 12,
    actor: str = "owner",
) -> dict[str, Any]:
    detail = get_content_detail(conn, content_id)
    item = detail["item"]
    topic = get_topic(conn, item["topic_id"]) if item.get("topic_id") else None
    target_minutes = max(10, min(20, int(target_minutes)))

    title = item["title"]
    premise = topic["premise"] if topic else f"Pola psikologis di balik '{title}' muncul sebagai kebiasaan adaptif."
    problem = topic["audience_problem"] if topic else "Rasa lelah emosional saat pola harian berulang tanpa disadari."
    concept = topic["psychological_concept"] if topic else "Regulasi emosi, atensi, dan batas pribadi."
    key_msg = topic["key_message"] if topic else "Perubahan nyata dimulai dari mengenali pemicu sebelum bereaksi."
    cta_line = (
        "Pernah mengalami pola seperti ini dalam keseharianmu? Ceritakan pengalamanmu di kolom komentar."
    )
    hook_text = f"Pernah bertanya kenapa '{title}' terus berulang meski kita sudah mencoba menghentikannya?"

    # Calibrate structured spoken script sections totaling ~1,400–1,900 words (approx 10–15 min @ 130 WPM)
    # without inventing fake papers, DOIs, or statistics.
    sections = [
        (
            "1. HOOK PEMBUKA (0:00 - 1:00)",
            f"{hook_text} Sering kali kita langsung menyalahkan kemauan atau karakter diri sendiri. "
            f"Padahal, ada mekanisme pikiran yang bekerja otomatis untuk melindungi kita dari rasa tidak nyaman. "
            f"Di episode RUANG NALAR kali ini, kita akan membedahnya secara tenang, jujur, dan membumi.",
        ),
        (
            "2. KONTEKS SEHARI-HARI (1:00 - 3:30)",
            f"Bayangkan situasi yang sangat akrab: {problem}. "
            f"Banyak orang menganggap kondisi seperti ini sekadar kebiasaan sepele atau kelemahan pribadi. "
            f"Akibatnya, energi habis untuk mengkritik diri sendiri, sementara akar pemicunya tidak pernah tersentuh. "
            f"[CATATAN EDITORIAL: Tambahkan contoh observasi harian yang realistis tanpa mengklaim diagnosis klinis.]",
        ),
        (
            "3. MEKANISME PSIKOLOGIS (3:30 - 8:00)",
            f"Secara konseptual, hal ini berkaitan erat dengan {concept}. {premise} "
            f"Ketika sistem perhatian dan kontrol eksekutif kelelahan, otak lebih mudah memilih pola otomatis "
            f"yang paling cepat menurunkan ketegangan sesaat, meskipun merugikan dalam jangka panjang. "
            f"[BUTUH REFERENSI TERVERIFIKASI: Lampirkan studi peer-reviewed resmi jika mengutip angka atau riset spesifik.]",
        ),
        (
            "4. CONTOH KONKRET & KONTRAS POLA (8:00 - 12:30)",
            f"Mari bandingkan dua respons atas pemicu yang sama: pola reaktif lama versus jeda sadar. "
            f"Pada pola reaktif, kita langsung mengikuti dorongan cemas, menunda, atau menyenangkan orang lain secara berlebihan. "
            f"Pada respons sadar, kita memberi ruang tiga napas untuk menamai emosi terlebih dahulu: apa yang sebenarnya sedang kulindungi?",
        ),
        (
            "5. LANGKAH PRAKTIS & KESIMPULAN (12:30 - SELESAI)",
            f"Ingat pesan utamanya: {key_msg}. Mulailah dari eksperimen kecil yang dapat diukur minggu ini, "
            f"bukan perubahan drastis dalam semalam. {cta_line}",
        ),
    ]
    script_text = "\n\n".join(f"[{head}]\n{body}" for head, body in sections)
    outline = [{"beat": h.split(".")[1].strip(), "summary": b[:140]} for h, b in sections]
    rev = save_script_revision(
        conn,
        content_id,
        script_text=script_text,
        outline=outline,
        hook_text=hook_text,
        cta_text=cta_line,
        revision_note=f"Generated V3.0 evidence-informed Long draft ({target_minutes} min template)",
        actor=actor,
    )
    conn.execute(
        "UPDATE content_items SET target_duration_seconds = ?, updated_at = ? WHERE content_id = ?",
        (float(target_minutes * 60), utc_now_iso(), content_id),
    )
    return rev


def generate_scene_plan_from_script(conn: sqlite3.Connection, content_id: str, actor: str) -> dict[str, Any]:
    detail = get_content_detail(conn, content_id)
    item = detail["item"]
    fmt = item["format"]
    audio = detail["latest_audio"]
    script = detail["latest_script"]

    duration = (
        float(audio["duration_seconds"])
        if audio and audio.get("duration_seconds")
        else float(item["target_duration_seconds"] or (720.0 if fmt == "long" else 52.0))
    )
    text = script["script_text"] if script else item["title"]
    cta = script["cta_text"] if script and script.get("cta_text") else (
        MANDATORY_SHORTS_CTA if fmt == "short" else "Bagikan perspektifmu di kolom komentar."
    )

    # Pull linked visual/image assets or reusable image assets from Asset Library
    visual_candidates = [
        a for a in detail.get("project_assets", [])
        if a["category"] in {"image", "cover"} and not a.get("is_missing")
    ]
    if not visual_candidates:
        visual_candidates = [
            dict(r)
            for r in conn.execute(
                "SELECT asset_id, filename FROM assets "
                "WHERE category = 'image' AND is_reusable = 1 AND is_missing = 0 ORDER BY created_at DESC LIMIT 6"
            ).fetchall()
        ]

    if fmt == "short":
        if duration >= 25.0:
            hook_end = min(3.0, round(duration * 0.08, 2))
            ctx_end = min(12.0, round(duration * 0.24, 2))
            core_end = round(min(duration - 4.0, max(ctx_end + 5.0, duration - 8.0)), 2)
        else:
            hook_end = round(duration * 0.12, 2)
            ctx_end = round(duration * 0.30, 2)
            core_end = round(duration * 0.82, 2)
        scenes = [
            {
                "scene_id": "S1_HOOK",
                "start": 0.0,
                "end": hook_end,
                "beat": "hook",
                "headline": (script.get("hook_text") if script else "") or item["title"],
                "subheadline": "RUANG NALAR • Psikologi Sehari-hari",
                "narration": text[:140],
                "visual_type": "kinetic_title",
                "diagram_labels": ["Hook", "Psikologi", "Fakta"],
                "transition": "fade",
                "accent_color": "#F2B65D",
                "visual_asset_id": visual_candidates[0]["asset_id"] if len(visual_candidates) > 0 else None,
            },
            {
                "scene_id": "S2_CONTEXT",
                "start": hook_end,
                "end": ctx_end,
                "beat": "context",
                "headline": "Apa yang Sebenarnya Terjadi?",
                "subheadline": "Pola pikiran dan respons emosi yang sering luput disadari.",
                "narration": text[140:320] or text,
                "visual_type": "thought_loop",
                "diagram_labels": ["Pemicu", "Pikiran", "Emosi", "Kebiasaan"],
                "transition": "slide_up",
                "accent_color": "#174C50",
                "visual_asset_id": visual_candidates[1]["asset_id"] if len(visual_candidates) > 1 else None,
            },
            {
                "scene_id": "S3_CORE",
                "start": ctx_end,
                "end": core_end,
                "beat": "core",
                "headline": "Mekanisme & Jalan Keluar",
                "subheadline": "Pendekatan berbasis bukti tanpa menghakimi diri.",
                "narration": text[320:] or text,
                "visual_type": "balance_scale",
                "diagram_labels": ["Kesadaran", "Regulasi", "Batas Sehat"],
                "transition": "slide_left",
                "accent_color": "#F2B65D",
                "visual_asset_id": visual_candidates[2]["asset_id"] if len(visual_candidates) > 2 else None,
            },
            {
                "scene_id": "S4_CTA",
                "start": core_end,
                "end": round(duration, 2),
                "beat": "cta",
                "headline": "Lanjutkan Pembahasan Lengkap",
                "subheadline": cta,
                "narration": cta,
                "visual_type": "cta_card",
                "diagram_labels": ["RUANG NALAR", "Cek Pin Komentar"],
                "transition": "fade",
                "accent_color": "#F2B65D",
                "visual_asset_id": None,
            },
        ]
    else:
        # Landscape 16:9 structured beats scaled to duration
        splits = [0.0, 0.06, 0.18, 0.45, 0.70, 0.88, 1.0]
        beats = [
            ("L1_HOOK", "hook", "kinetic_title", item["title"], "Mengapa hal ini sering terjadi tanpa kita sadari?"),
            ("L2_CONTEXT", "context", "thought_loop", "Konteks Kehidupan Nyata", "Situasi harian yang memicu pola pikir otomatis."),
            ("L3_EXPLANATION", "explanation", "mind_network", "Penjelasan Psikologis", "Bagaimana sistem kognitif dan emosi saling memengaruhi."),
            ("L4_EXAMPLE", "example", "comparison_cards", "Contoh Konkret Sehari-hari", "Membedakan respons impulsif dan respons sadar."),
            ("L5_INSIGHT", "insight", "step_ladder", "Langkah Praktis yang Realistis", "Perubahan kecil yang konsisten dan terukur."),
            ("L6_CTA", "cta", "cta_card", "Mari Berdiskusi", cta),
        ]
        scenes = []
        paragraphs = [p.strip() for p in re.split(r"\n+", text) if p.strip()] or [text]
        for idx, (sid, beat, vtype, hl, sub) in enumerate(beats):
            st = round(duration * splits[idx], 2)
            en = round(duration * splits[idx + 1], 2)
            narr = paragraphs[idx] if idx < len(paragraphs) else paragraphs[-1]
            v_ast = visual_candidates[idx]["asset_id"] if idx < len(visual_candidates) else None
            scenes.append(
                {
                    "scene_id": sid,
                    "start": st,
                    "end": en,
                    "beat": beat,
                    "headline": hl,
                    "subheadline": sub,
                    "narration": narr,
                    "visual_type": vtype,
                    "diagram_labels": ["Observasi", "Refleksi", "Regulasi"],
                    "transition": "fade" if idx == 0 else "slide_up",
                    "accent_color": "#F2B65D" if idx % 2 == 0 else "#174C50",
                    "visual_asset_id": v_ast,
                }
            )

    sub_payload = []
    if detail["latest_subtitle"]:
        sub_payload = json.loads(detail["latest_subtitle"]["segments_json"] or "[]")

    bg_music_id = None
    for a in detail.get("project_assets", []):
        if a.get("role") == "bg_music" and not a.get("is_missing"):
            bg_music_id = a["asset_id"]
            break

    prev_plan = detail["latest_scene_plan"]["plan"] if detail["latest_scene_plan"] else {}
    voice_gain = float(prev_plan.get("voiceGain", 1.0))
    bg_gain = float(prev_plan.get("bgMusicGain", 0.14))
    if bg_music_id is None and prev_plan.get("bg_music_asset_id"):
        bg_music_id = prev_plan.get("bg_music_asset_id")

    plan = {
        "schema_version": "1.0",
        "content_id": content_id,
        "format": fmt,
        "title": item["title"],
        "fps": 30,
        "width": 1920 if fmt == "long" else 1080,
        "height": 1080 if fmt == "long" else 1920,
        "duration_seconds": round(duration, 2),
        "audio_duration_seconds": float(audio["duration_seconds"]) if audio else None,
        "bg_music_asset_id": bg_music_id,
        "voiceGain": voice_gain,
        "bgMusicGain": bg_gain,
        "palette": {"navy": "#10182B", "teal": "#174C50", "ivory": "#F3EBDD", "amber": "#F2B65D"},
        "subtitles": sub_payload,
        "scenes": scenes,
    }
    return save_scene_plan(conn, content_id, plan, actor)


def update_audio_mix(
    conn: sqlite3.Connection,
    content_id: str,
    voice_gain: float = 1.0,
    bg_music_gain: float = 0.14,
    bg_music_asset_id: str | None = None,
    actor: str = "owner",
) -> dict[str, Any]:
    detail = get_content_detail(conn, content_id)
    if not detail["latest_scene_plan"]:
        raise ValueError(f"Generate Scene Plan 2D terlebih dahulu sebelum mengatur audio mixing untuk {content_id}.")
    if not (0.0 <= voice_gain <= 2.0):
        raise ValueError("voice_gain harus antara 0.0 dan 2.0")
    if not (0.0 <= bg_music_gain <= 1.0):
        raise ValueError("bg_music_gain harus antara 0.0 dan 1.0")
    plan = dict(detail["latest_scene_plan"]["plan"])
    plan["voiceGain"] = round(float(voice_gain), 2)
    plan["bgMusicGain"] = round(float(bg_music_gain), 2)
    if bg_music_asset_id is not None:
        if bg_music_asset_id.strip():
            row = conn.execute("SELECT asset_id, category FROM assets WHERE asset_id = ?", (bg_music_asset_id.strip(),)).fetchone()
            if not row or row["category"] != "audio":
                raise ValueError(f"Asset audio '{bg_music_asset_id}' tidak ditemukan atau bukan kategori audio.")
            plan["bg_music_asset_id"] = row["asset_id"]
            conn.execute(
                "INSERT OR IGNORE INTO project_assets (content_id, asset_id, role, created_at) VALUES (?, ?, 'bg_music', ?)",
                (content_id, row["asset_id"], utc_now_iso()),
            )
        else:
            plan["bg_music_asset_id"] = None
    return save_scene_plan(conn, content_id, plan, actor)


def get_content_detail(conn: sqlite3.Connection, content_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM content_items WHERE content_id = ?", (content_id,)).fetchone()
    if not row:
        raise KeyError(f"Content item {content_id} not found")
    item = dict(row)
    item["cover_brief"] = json.loads(item.pop("cover_brief_json", "{}") or "{}")
    revisions = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM script_revisions WHERE content_id = ? ORDER BY version_no DESC", (content_id,)
        ).fetchall()
    ]
    sp_row = conn.execute(
        "SELECT * FROM scene_plans WHERE content_id = ? ORDER BY version_no DESC LIMIT 1", (content_id,)
    ).fetchone()
    scene_plan = None
    if sp_row:
        scene_plan = dict(sp_row)
        scene_plan["plan"] = json.loads(scene_plan.pop("plan_json"))

    audio_row = conn.execute(
        "SELECT a.*, ast.filename, ast.storage_path FROM audio_tracks a "
        "JOIN assets ast ON a.asset_id = ast.asset_id "
        "WHERE a.content_id = ? ORDER BY a.id DESC LIMIT 1",
        (content_id,),
    ).fetchone()
    sub_row = conn.execute(
        "SELECT * FROM subtitle_tracks WHERE content_id = ? ORDER BY id DESC LIMIT 1", (content_id,)
    ).fetchone()
    render_row = conn.execute(
        "SELECT * FROM render_jobs WHERE content_id = ? ORDER BY id DESC LIMIT 1", (content_id,)
    ).fetchone()
    qc_row = conn.execute(
        "SELECT * FROM qc_reports WHERE content_id = ? ORDER BY id DESC LIMIT 1", (content_id,)
    ).fetchone()
    metas = [
        dict(m)
        for m in conn.execute(
            "SELECT * FROM platform_metadata WHERE content_id = ? ORDER BY platform", (content_id,)
        ).fetchall()
    ]
    for m in metas:
        m["tags"] = json.loads(m.pop("tags_json") or "[]")
        m["hashtags"] = json.loads(m.pop("hashtags_json") or "[]")
        m["story_poll"] = json.loads(m.pop("story_poll_json") or "{}")

    approvals = [
        dict(a)
        for a in conn.execute(
            "SELECT * FROM approval_records WHERE content_id = ? ORDER BY id DESC", (content_id,)
        ).fetchall()
    ]
    history = [
        dict(h)
        for h in conn.execute(
            "SELECT * FROM content_state_history WHERE content_id = ? ORDER BY id DESC", (content_id,)
        ).fetchall()
    ]
    refs = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM research_references WHERE content_id = ? OR topic_id = ? ORDER BY id",
            (content_id, item["topic_id"] or -1),
        ).fetchall()
    ]
    candidates = [
        dict(c)
        for c in conn.execute(
            "SELECT * FROM short_candidates WHERE parent_long_id = ? ORDER BY id", (content_id,)
        ).fetchall()
    ]
    manual_tasks = [
        dict(t)
        for t in conn.execute(
            "SELECT * FROM manual_tasks WHERE content_id = ? ORDER BY id DESC", (content_id,)
        ).fetchall()
    ]
    project_assets = [
        dict(a)
        for a in conn.execute(
            "SELECT pa.id AS link_id, pa.role, a.asset_id, a.category, a.filename, a.storage_path, a.mime_type, a.size_bytes, a.is_missing "
            "FROM project_assets pa JOIN assets a ON pa.asset_id = a.asset_id "
            "WHERE pa.content_id = ? ORDER BY pa.id DESC",
            (content_id,),
        ).fetchall()
    ]
    return {
        "item": item,
        "latest_script": revisions[0] if revisions else None,
        "script_revisions": revisions,
        "latest_scene_plan": scene_plan,
        "latest_audio": dict(audio_row) if audio_row else None,
        "latest_subtitle": dict(sub_row) if sub_row else None,
        "latest_render": dict(render_row) if render_row else None,
        "latest_qc": {**dict(qc_row), "checks": json.loads(qc_row["checks_json"])} if qc_row else None,
        "platform_metadata": metas,
        "approvals": approvals,
        "state_history": history,
        "references": refs,
        "short_candidates": candidates,
        "manual_tasks": manual_tasks,
        "project_assets": project_assets,
    }


def list_content_items(conn: sqlite3.Connection, fmt: str | None = None, state: str | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM content_items WHERE 1=1"
    params: list[Any] = []
    if fmt:
        sql += " AND format = ?"
        params.append(fmt)
    if state:
        sql += " AND state = ?"
        params.append(state)
    sql += " ORDER BY updated_at DESC"
    return [dict(r) for r in conn.execute(sql, params).fetchall()]
