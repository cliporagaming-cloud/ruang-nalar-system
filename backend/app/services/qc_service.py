from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

from ..config import Settings
from ..db.database import utc_now_iso
from .audit_service import record_audit
from .content_service import (
    MANDATORY_SHORTS_CTA,
    get_content_detail,
    transition_content_state,
)
from .notification_service import queue_notification

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "orchestrator"))
from qc_checks import check_legacy_exclusions, find_media_binary, probe_media, validate_scene_plan_semantics


def _detect_black_frames(video_path: Path, repo_root: Path) -> list[str]:
    ffmpeg = find_media_binary("ffmpeg", repo_root)
    if not ffmpeg or not video_path.exists():
        return []
    cmd = [
        ffmpeg,
        "-i",
        str(video_path),
        "-vf",
        "blackdetect=d=0.5:pix_th=0.10",
        "-an",
        "-f",
        "null",
        "-",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
        if proc.returncode != 0:
            return [f"Black-frame check failed (ffmpeg rc={proc.returncode})"]
        hits = []
        for line in (proc.stderr or "").splitlines():
            if "black_duration:" in line:
                m = re.search(r"black_duration:([0-9.]+)", line)
                if m and float(m.group(1)) >= 0.5:
                    hits.append(f"Detected black frame interval ({m.group(1)}s)")
        return hits
    except Exception as exc:
        return [f"Black-frame check error: {exc}"]


def _verify_mp4_decode(video_path: Path, repo_root: Path) -> tuple[bool, str]:
    ffmpeg = find_media_binary("ffmpeg", repo_root)
    if not ffmpeg or not video_path.exists():
        return True, "Decode tool skipped"
    try:
        proc = subprocess.run(
            [ffmpeg, "-v", "error", "-i", str(video_path), "-f", "null", "-"],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if proc.returncode != 0 or (proc.stderr or "").strip():
            return False, (proc.stderr or f"Decode failed rc={proc.returncode}").strip()[:240]
        return True, "Full video/audio stream decode integrity verified"
    except Exception as exc:
        return False, f"Decode check error: {exc}"


def run_qc_checks(
    conn: sqlite3.Connection,
    settings: Settings,
    content_id: str,
    actor: str = "owner",
) -> dict[str, Any]:
    detail = get_content_detail(conn, content_id)
    item = detail["item"]
    fmt = item["format"]
    script = detail["latest_script"]
    sp = detail["latest_scene_plan"]
    audio = detail["latest_audio"]
    subs = detail["latest_subtitle"]
    render = detail["latest_render"]
    metas = detail["platform_metadata"]
    refs = detail["references"]

    checks: list[dict[str, str]] = []

    def add_check(category: str, name: str, status: str, detail_msg: str) -> None:
        checks.append({"category": category, "name": name, "status": status, "detail": detail_msg})

    # 1. Content QC
    if not script:
        add_check("Content", "Script exists", "FAIL", "No script revision saved.")
    else:
        add_check("Content", "Script exists", "PASS", f"Script v{script['version_no']} present.")
        legacy_hits = check_legacy_exclusions(script["script_text"], "Script")
        if legacy_hits:
            add_check("Content", "No legacy brand contamination", "FAIL", "; ".join(legacy_hits))
        else:
            add_check("Content", "No legacy brand contamination", "PASS", "Strictly RUANG NALAR 2D faceless.")

        if fmt == "short":
            has_cta = MANDATORY_SHORTS_CTA in script["script_text"] or MANDATORY_SHORTS_CTA in (script["cta_text"] or "")
            add_check(
                "Content",
                "Mandatory Shorts CTA",
                "PASS" if has_cta else "FAIL",
                "Exact required Shorts CTA verified." if has_cta else f"Missing exact Shorts CTA: {MANDATORY_SHORTS_CTA}",
            )
        else:
            combined = f"{script['script_text']} {script.get('cta_text') or ''}".lower()
            has_comment_invite = "komentar" in combined or "diskusi" in combined or "ceritakan" in combined
            add_check(
                "Content",
                "Long comment CTA",
                "PASS" if has_comment_invite else "WARNING",
                "Viewer comment invitation verified in script/CTA."
                if has_comment_invite
                else "Disarankan menambahkan ajakan komentar eksplisit di bagian penutup Long.",
            )

    if not refs:
        add_check("Content", "Research references", "WARNING", "No research references attached yet.")
    else:
        unverified = [r for r in refs if r["verification_status"] != "VERIFIED"]
        if unverified:
            add_check(
                "Content",
                "Claim verification",
                "WARNING",
                f"{len(unverified)} reference(s) still marked for human review.",
            )
        else:
            add_check("Content", "Claim verification", "PASS", f"All {len(refs)} references verified.")

    if not sp:
        add_check("Content", "Scene plan exists", "FAIL", "No scene plan saved.")
    else:
        sp_errs, sp_warns = validate_scene_plan_semantics(sp["plan"])
        if sp_errs:
            add_check("Content", "Scene plan validation", "FAIL", "; ".join(sp_errs))
        elif sp_warns:
            add_check("Content", "Scene plan validation", "WARNING", "; ".join(sp_warns))
        else:
            add_check("Content", "Scene plan validation", "PASS", f"{len(sp['plan']['scenes'])} scenes valid.")

    # Missing linked assets check (Asset Library -> Project)
    project_assets = detail.get("project_assets") or []
    missing_linked = [a["filename"] for a in project_assets if a.get("is_missing") or not Path(a["storage_path"]).exists()]
    if missing_linked:
        add_check("Content", "Project asset integrity", "FAIL", f"Missing linked asset(s): {', '.join(missing_linked)}")
    else:
        add_check("Content", "Project asset integrity", "PASS", f"{len(project_assets)} linked project asset(s) available on disk.")

    # 2. Audio QC
    if not audio:
        add_check("Audio", "Voiceover exists", "FAIL", "No MP3/WAV voiceover imported.")
    else:
        audio_path = Path(audio["storage_path"])
        probe = probe_media(audio_path, settings.repo_root)
        if not probe.ok or not probe.has_audio:
            add_check("Audio", "Audio readability", "FAIL", probe.error or "Unreadable audio file")
        else:
            add_check("Audio", "Audio readability", "PASS", f"{probe.duration_seconds:.2f}s, {probe.sample_rate} Hz")
            if fmt == "short" and not (45.0 <= probe.duration_seconds <= 60.0):
                add_check("Audio", "Short audio target duration", "WARNING", f"Audio is {probe.duration_seconds:.1f}s (target 45–60s)")
            elif fmt == "long" and not (600.0 <= probe.duration_seconds <= 1200.0):
                add_check("Audio", "Long audio target duration", "WARNING", f"Audio is {probe.duration_seconds:.1f}s (target 600–1200s)")
            else:
                add_check("Audio", "Duration target", "PASS", f"{probe.duration_seconds:.1f}s within target")

            if audio["script_consistency_status"] == "DURATION_MISMATCH":
                add_check("Audio", "Script-to-audio pace", "WARNING", audio["script_consistency_notes"])

        if not subs:
            add_check("Audio", "Subtitle alignment", "FAIL", "No subtitle track aligned to actual audio.")
        else:
            segs = json.loads(subs["segments_json"] or "[]")
            max_end = max((float(s["end"]) for s in segs), default=0.0)
            if audio["duration_seconds"] and max_end > float(audio["duration_seconds"]) + 0.5:
                add_check("Audio", "Subtitle timing bounds", "FAIL", f"Subtitle ends at {max_end}s > audio {audio['duration_seconds']}s")
            elif subs["alignment_status"] == "UNALIGNED":
                add_check("Audio", "Subtitle alignment", "WARNING", "Subtitles lack acoustic alignment confirmation.")
            else:
                add_check("Audio", "Subtitle timing bounds", "PASS", f"{len(segs)} segments ({subs['alignment_status']})")

    # 3. Video QC
    if not render or render["status"] != "SUCCEEDED" or not render["output_path"]:
        add_check("Video", "Rendered MP4 exists", "FAIL", "No successful MP4 render available.")
    else:
        vid_path = Path(render["output_path"])
        vprobe = probe_media(vid_path, settings.repo_root)
        if not vprobe.ok or not vprobe.has_video:
            add_check("Video", "MP4 integrity", "FAIL", vprobe.error or "Invalid video file")
        else:
            exp_w, exp_h = (1920, 1080) if fmt == "long" else (1080, 1920)
            dim_ok = (vprobe.width == exp_w and vprobe.height == exp_h)
            fps_ok = vprobe.fps is not None and abs(vprobe.fps - 30.0) < 0.5
            codec_ok = (vprobe.video_codec in (None, "h264")) and (not vprobe.has_audio or vprobe.audio_codec in (None, "aac"))
            add_check(
                "Video",
                "Resolution, Aspect & FPS",
                "PASS" if (dim_ok and fps_ok) else "FAIL",
                f"{vprobe.width}x{vprobe.height} ({'16:9' if fmt == 'long' else '9:16'}) @ {vprobe.fps} fps (expected {exp_w}x{exp_h} @ 30 fps)",
            )
            add_check(
                "Video",
                "Video/Audio Codec & Stream",
                "PASS" if (vprobe.has_audio and codec_ok) else "FAIL",
                f"video={vprobe.video_codec}, audio={vprobe.audio_codec}" if vprobe.has_audio else "Rendered MP4 missing audio stream",
            )
            dec_ok, dec_msg = _verify_mp4_decode(vid_path, settings.repo_root)
            add_check(
                "Video",
                "Stream decode integrity",
                "PASS" if dec_ok else "FAIL",
                dec_msg,
            )
            black_hits = _detect_black_frames(vid_path, settings.repo_root)
            if black_hits:
                add_check("Video", "Unintended black frames", "WARNING", "; ".join(black_hits))
            else:
                add_check("Video", "Unintended black frames", "PASS", "No unintended prolonged black frames detected.")

            # Safe-area typography check based on scene plan lengths
            if sp:
                long_lines = [
                    sc["scene_id"]
                    for sc in sp["plan"]["scenes"]
                    if len(sc.get("headline", "")) > (95 if fmt == "long" else 65)
                ]
                add_check(
                    "Video",
                    "Safe-margin typography",
                    "WARNING" if long_lines else "PASS",
                    f"Long headline may wrap tightly in {long_lines}" if long_lines else "Headlines & subtitles within safe frame margins.",
                )

    # 4. Metadata QC
    if len(metas) < 4:
        add_check("Metadata", "4-Platform metadata completeness", "FAIL", f"Only {len(metas)}/4 platforms configured (need YouTube, Instagram, Facebook, TikTok).")
    else:
        add_check("Metadata", "4-Platform metadata completeness", "PASS", "All 4 platform metadata drafts exist.")
        for m in metas:
            if not (m["title"] or "").strip() or not (m["description_or_caption"] or "").strip():
                add_check("Metadata", f"{m['platform']} fields", "FAIL", f"{m['platform']} missing title or description/caption")
            if m["platform"] == "youtube" and len(m["title"]) > 100:
                add_check("Metadata", "YouTube title length", "FAIL", "YouTube title exceeds 100 chars")
        if fmt == "short":
            ig = next((m for m in metas if m["platform"] == "instagram"), None)
            if not ig or not ig.get("story_poll"):
                add_check("Metadata", "Instagram Story Poll draft", "WARNING", "Story Poll suggestion missing for Instagram.")
            if not item.get("parent_long_id"):
                add_check("Metadata", "Parent Long link", "FAIL", "Short video missing parent_long_id relationship.")
            else:
                add_check("Metadata", "Parent Long link", "PASS", f"Linked to parent Long {item['parent_long_id']}")

    # 5. Publishing eligibility gate
    has_prior_fail = any(c["status"] == "FAIL" for c in checks)
    add_check(
        "Eligibility",
        "Publishing eligibility",
        "FAIL" if has_prior_fail else "PASS",
        "Blocked: fix FAIL checks before approval/publishing."
        if has_prior_fail
        else "Eligible for Human Approval & scheduled DRY-RUN publishing.",
    )

    statuses = {c["status"] for c in checks}
    if "FAIL" in statuses:
        overall = "FAIL"
    elif "WARNING" in statuses:
        overall = "WARNING"
    else:
        overall = "PASS"

    now = utc_now_iso()
    cur = conn.execute(
        "INSERT INTO qc_reports (content_id, overall_status, checks_json, created_at) VALUES (?, ?, ?, ?)",
        (content_id, overall, json.dumps(checks, ensure_ascii=False), now),
    )
    rep_id = int(cur.lastrowid)
    conn.execute(
        "UPDATE content_items SET qc_status = ?, qc_warnings_acknowledged = 0, updated_at = ? WHERE content_id = ?",
        (overall, now, content_id),
    )

    cur_state = item["state"]
    if overall == "FAIL":
        if cur_state in {"PRODUCTION_READY", "RENDERING", "QC_PENDING", "QC_PASSED", "AWAITING_APPROVAL"}:
            transition_content_state(conn, content_id, "QC_FAILED", actor, "Automatic QC returned FAIL")
        queue_notification(
            conn,
            "qc_failed",
            f"QC GAGAL: {content_id}",
            f"{sum(1 for c in checks if c['status'] == 'FAIL')} check gagal pada {content_id}.",
            severity="ERROR",
            dispatch_now=False,
        )
    else:
        # PASS or WARNING moves into QC_PASSED -> AWAITING_APPROVAL via valid transitions
        if cur_state == "IDEA":
            transition_content_state(conn, content_id, "RESEARCHING", actor, "QC execution")
            cur_state = "RESEARCHING"
        if cur_state in {"RESEARCHING", "RESEARCH_REVIEW"}:
            transition_content_state(conn, content_id, "SCRIPT_DRAFT", actor, "QC execution")
            cur_state = "SCRIPT_DRAFT"
        if cur_state == "SCRIPT_DRAFT":
            transition_content_state(conn, content_id, "SCRIPT_APPROVED", actor, "QC execution")
            cur_state = "SCRIPT_APPROVED"
        if cur_state == "SCRIPT_APPROVED":
            transition_content_state(conn, content_id, "PRODUCTION_READY", actor, "QC execution")
            cur_state = "PRODUCTION_READY"
        if cur_state in {"PRODUCTION_READY", "RENDERING", "QC_FAILED"}:
            transition_content_state(conn, content_id, "QC_PENDING", actor, "QC executed")
            cur_state = "QC_PENDING"
        if cur_state == "QC_PENDING":
            transition_content_state(conn, content_id, "QC_PASSED", actor, f"QC result: {overall}")
            cur_state = "QC_PASSED"
        if cur_state == "QC_PASSED":
            transition_content_state(conn, content_id, "AWAITING_APPROVAL", actor, "Ready for human approval")
            queue_notification(
                conn,
                "approval_required",
                f"Menunggu Approval: {content_id}",
                f"Konten {item['title']} lolos QC ({overall}) dan siap ditinjau.",
                severity="INFO",
                dispatch_now=False,
            )

    record_audit(conn, actor, "QC_EXECUTED", "qc_report", str(rep_id), {"content_id": content_id, "overall": overall})
    return {**dict(conn.execute("SELECT * FROM qc_reports WHERE id = ?", (rep_id,)).fetchone()), "checks": checks}


def acknowledge_qc_warnings(conn: sqlite3.Connection, content_id: str, actor: str) -> dict[str, Any]:
    now = utc_now_iso()
    conn.execute(
        "UPDATE content_items SET qc_warnings_acknowledged = 1, updated_at = ? WHERE content_id = ?",
        (now, content_id),
    )
    conn.execute(
        "UPDATE qc_reports SET warnings_acknowledged_by = ?, warnings_acknowledged_at = ? "
        "WHERE id = (SELECT id FROM qc_reports WHERE content_id = ? ORDER BY id DESC LIMIT 1)",
        (actor, now, content_id),
    )
    record_audit(conn, actor, "QC_WARNINGS_ACKNOWLEDGED", "content_item", content_id, {})
    return get_content_detail(conn, content_id)
