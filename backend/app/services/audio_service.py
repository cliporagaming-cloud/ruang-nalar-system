from __future__ import annotations

import array
import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

from ..config import Settings
from ..db.database import utc_now_iso
from .asset_service import register_file_asset
from .audit_service import record_audit
from .content_service import get_content_detail, invalidate_approval_if_needed, recompute_version_hash

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "orchestrator"))
from qc_checks import find_media_binary, probe_media


def _extract_waveform_peaks(audio_path: Path, repo_root: Path, buckets: int = 64) -> list[float]:
    ffmpeg = find_media_binary("ffmpeg", repo_root)
    if not ffmpeg:
        return []
    cmd = [
        ffmpeg,
        "-v",
        "error",
        "-i",
        str(audio_path),
        "-ac",
        "1",
        "-ar",
        "4000",
        "-f",
        "s16le",
        "pipe:1",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=20, check=False)
        if proc.returncode != 0 or not proc.stdout:
            return []
        samples = array.array("h")
        even_len = len(proc.stdout) - (len(proc.stdout) % 2)
        samples.frombytes(proc.stdout[:even_len])
        if not samples:
            return []
        step = max(1, len(samples) // buckets)
        peaks = []
        for i in range(0, len(samples), step):
            chunk = samples[i : i + step]
            peak = max(abs(x) for x in chunk) / 32768.0
            peaks.append(round(peak, 3))
            if len(peaks) >= buckets:
                break
        return peaks
    except Exception:
        return []


def _detect_speech_segments(audio_path: Path, duration: float, repo_root: Path) -> list[tuple[float, float]]:
    ffmpeg = find_media_binary("ffmpeg", repo_root)
    if not ffmpeg or duration <= 0:
        return []
    cmd = [
        ffmpeg,
        "-i",
        str(audio_path),
        "-af",
        "silencedetect=noise=-32dB:d=0.35",
        "-f",
        "null",
        "-",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=25, check=False)
        stderr = proc.stderr or ""
    except Exception:
        return []

    silences: list[tuple[float, float]] = []
    cur_start: float | None = None
    for line in stderr.splitlines():
        m_start = re.search(r"silence_start:\s*([0-9.]+)", line)
        m_end = re.search(r"silence_end:\s*([0-9.]+)", line)
        if m_start:
            cur_start = float(m_start.group(1))
        elif m_end and cur_start is not None:
            silences.append((cur_start, float(m_end.group(1))))
            cur_start = None
    if cur_start is not None:
        silences.append((cur_start, duration))

    speech: list[tuple[float, float]] = []
    cursor = 0.0
    for s_start, s_end in silences:
        if s_start - cursor >= 0.25:
            speech.append((round(cursor, 2), round(s_start, 2)))
        cursor = max(cursor, s_end)
    if duration - cursor >= 0.25:
        speech.append((round(cursor, 2), round(duration, 2)))
    return speech


def _format_srt_ts(seconds: float) -> str:
    ms = int(round(max(0.0, seconds) * 1000))
    hrs, rem = divmod(ms, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def build_srt(segments: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for idx, seg in enumerate(segments, start=1):
        lines.append(str(idx))
        lines.append(f"{_format_srt_ts(seg['start'])} --> {_format_srt_ts(seg['end'])}")
        lines.append(seg["text"].strip())
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def ingest_voiceover_audio(
    conn: sqlite3.Connection,
    settings: Settings,
    content_id: str,
    filename: str,
    raw_bytes: bytes,
    source_type: str = "google_ai_studio_manual",
    actor: str = "owner",
) -> dict[str, Any]:
    detail = get_content_detail(conn, content_id)
    ext = Path(filename).suffix.lower()
    if ext not in {".mp3", ".wav", ".m4a", ".ogg"}:
        raise ValueError(f"Unsupported audio format '{ext}'. Expected MP3/WAV.")

    asset = register_file_asset(
        conn,
        settings,
        filename=filename,
        raw_bytes=raw_bytes,
        category="audio",
        content_id=content_id,
        role="voiceover",
        metadata={"source_type": source_type},
        actor=actor,
    )
    audio_path = Path(asset["storage_path"])
    probe = probe_media(audio_path, settings.repo_root)
    if not probe.ok or not probe.has_audio or not probe.duration_seconds:
        raise ValueError(f"Uploaded audio could not be verified: {probe.error or 'no audio stream'}")

    peaks = _extract_waveform_peaks(audio_path, settings.repo_root)

    # Check script consistency against actual measured audio duration
    script = detail["latest_script"]
    consistency_status = "UNCHECKED"
    consistency_notes = "No script revision present yet."
    if script:
        word_count = len((script["script_text"] or "").split())
        minutes = max(0.05, probe.duration_seconds / 60.0)
        wpm = word_count / minutes
        if 80.0 <= wpm <= 210.0:
            consistency_status = "CONSISTENT"
            consistency_notes = f"Script {word_count} words matches {probe.duration_seconds:.1f}s ({wpm:.0f} WPM)."
        else:
            consistency_status = "DURATION_MISMATCH"
            consistency_notes = (
                f"Script ({word_count} words) vs actual audio ({probe.duration_seconds:.1f}s) yields "
                f"{wpm:.0f} WPM (outside natural 80–210 WPM range). Review script or VO pacing."
            )

    now = utc_now_iso()
    cur = conn.execute(
        "INSERT INTO audio_tracks "
        "(content_id, asset_id, source_type, duration_seconds, sample_rate, channels, codec, normalized, "
        "waveform_peaks_json, script_consistency_status, script_consistency_notes, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)",
        (
            content_id,
            asset["asset_id"],
            source_type,
            round(float(probe.duration_seconds), 3),
            probe.sample_rate,
            probe.channels,
            probe.audio_codec,
            json.dumps(peaks),
            consistency_status,
            consistency_notes,
            now,
        ),
    )
    track_id = int(cur.lastrowid)
    conn.execute(
        "UPDATE content_items SET actual_audio_duration_seconds = ?, updated_at = ? WHERE content_id = ?",
        (round(float(probe.duration_seconds), 3), now, content_id),
    )
    invalidate_approval_if_needed(conn, content_id, actor, "Voiceover audio updated after approval")
    recompute_version_hash(conn, content_id)
    record_audit(
        conn,
        actor,
        "VOICEOVER_INGESTED",
        "content_item",
        content_id,
        {"asset_id": asset["asset_id"], "duration_seconds": probe.duration_seconds, "consistency": consistency_status},
    )
    return dict(conn.execute("SELECT * FROM audio_tracks WHERE id = ?", (track_id,)).fetchone())


def normalize_latest_audio(
    conn: sqlite3.Connection,
    settings: Settings,
    content_id: str,
    actor: str = "owner",
) -> dict[str, Any]:
    detail = get_content_detail(conn, content_id)
    audio = detail["latest_audio"]
    if not audio:
        raise ValueError(f"No audio track uploaded for {content_id}")
    ffmpeg = find_media_binary("ffmpeg", settings.repo_root)
    if not ffmpeg:
        raise RuntimeError("ffmpeg binary unavailable for audio normalization")

    src = Path(audio["storage_path"])
    out_path = src.with_name(f"{src.stem}_norm.mp3")
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(src),
        "-af",
        "loudnorm=I=-16:TP=-1.5:LRA=11",
        "-ar",
        "44100",
        "-b:a",
        "192k",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    if proc.returncode != 0 or not out_path.exists():
        raise RuntimeError(f"ffmpeg normalization failed: {proc.stderr[-300:]}")

    raw = out_path.read_bytes()
    out_path.unlink(missing_ok=True)
    new_track = ingest_voiceover_audio(
        conn,
        settings,
        content_id,
        filename=f"{content_id}_VO_norm.mp3",
        raw_bytes=raw,
        source_type=audio["source_type"],
        actor=actor,
    )
    conn.execute("UPDATE audio_tracks SET normalized = 1 WHERE id = ?", (new_track["id"],))
    return dict(conn.execute("SELECT * FROM audio_tracks WHERE id = ?", (new_track["id"],)).fetchone())


def align_subtitles_from_actual_audio(
    conn: sqlite3.Connection,
    settings: Settings,
    content_id: str,
    custom_segments: list[dict[str, Any]] | None = None,
    verify_human: bool = False,
    actor: str = "owner",
) -> dict[str, Any]:
    detail = get_content_detail(conn, content_id)
    audio = detail["latest_audio"]
    if not audio:
        raise ValueError("Cannot align subtitles without an uploaded & probed voiceover audio file")

    duration = float(audio["duration_seconds"])
    audio_path = Path(audio["storage_path"])
    if not audio_path.exists():
        raise FileNotFoundError(f"Voiceover file missing on disk: {audio_path}")

    if custom_segments:
        segments = []
        for s in custom_segments:
            st = max(0.0, float(s["start"]))
            en = min(duration, float(s["end"]))
            if en <= st:
                raise ValueError(f"Subtitle segment has end <= start ({st}..{en})")
            segments.append({"start": round(st, 2), "end": round(en, 2), "text": str(s["text"]).strip()})
        status = "HUMAN_VERIFIED" if verify_human else "ENERGY_ALIGNED"
    else:
        script = detail["latest_script"]
        raw_text = script["script_text"] if script else detail["item"]["title"]
        # Split into readable short phrases (max ~10 words per subtitle)
        clean_lines = [
            re.sub(r"\[.*?\]", "", p).strip()
            for p in re.split(r"(?<=[.!?])\s+|\n+", raw_text)
        ]
        phrases = [p for p in clean_lines if p]
        if not phrases:
            phrases = [detail["item"]["title"]]

        speech_windows = _detect_speech_segments(audio_path, duration, settings.repo_root)
        segments = []
        if speech_windows:
            status = "ENERGY_ALIGNED"
            if len(speech_windows) >= len(phrases):
                # Merge extra acoustic windows proportionally
                ratio = len(speech_windows) / len(phrases)
                for idx, phrase in enumerate(phrases):
                    w_start_idx = min(len(speech_windows) - 1, int(idx * ratio))
                    w_end_idx = min(len(speech_windows) - 1, max(w_start_idx, int((idx + 1) * ratio) - 1))
                    segments.append(
                        {
                            "start": speech_windows[w_start_idx][0],
                            "end": speech_windows[w_end_idx][1],
                            "text": phrase,
                        }
                    )
            else:
                # Split contiguous speech windows proportionally across phrases by word weight
                total_speech_dur = sum(e - s for s, e in speech_windows) or duration
                total_words = sum(max(1, len(p.split())) for p in phrases)
                # Map sequentially over concatenated speech spans
                w_idx = 0
                w_cursor = speech_windows[0][0]
                for p in phrases:
                    frac = max(1, len(p.split())) / total_words
                    needed = total_speech_dur * frac
                    seg_start = w_cursor
                    rem = needed
                    while w_idx < len(speech_windows) - 1 and (speech_windows[w_idx][1] - w_cursor) < rem:
                        rem -= speech_windows[w_idx][1] - w_cursor
                        w_idx += 1
                        w_cursor = speech_windows[w_idx][0]
                    seg_end = min(speech_windows[w_idx][1], w_cursor + rem)
                    w_cursor = seg_end
                    if seg_end <= seg_start:
                        seg_end = min(duration, seg_start + 0.5)
                    segments.append({"start": round(seg_start, 2), "end": round(seg_end, 2), "text": p})
        else:
            # No distinct silence windows detected — mark UNALIGNED explicitly rather than pretending synced
            status = "UNALIGNED"
            total_words = sum(max(1, len(p.split())) for p in phrases)
            cursor = 0.0
            for p in phrases:
                span = duration * (max(1, len(p.split())) / total_words)
                segments.append({"start": round(cursor, 2), "end": round(min(duration, cursor + span), 2), "text": p})
                cursor += span

    srt_text = build_srt(segments)
    now = utc_now_iso()
    cur = conn.execute(
        "INSERT INTO subtitle_tracks (content_id, audio_track_id, alignment_status, srt_text, segments_json, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (content_id, audio["id"], status, srt_text, json.dumps(segments, ensure_ascii=False), now),
    )
    sub_id = int(cur.lastrowid)
    register_file_asset(
        conn,
        settings,
        filename=f"{content_id}_subtitles.srt",
        raw_bytes=srt_text.encode("utf-8"),
        category="subtitle",
        content_id=content_id,
        role="subtitles",
        metadata={"alignment_status": status},
        actor=actor,
    )
    invalidate_approval_if_needed(conn, content_id, actor, "Subtitles updated after approval")
    recompute_version_hash(conn, content_id)
    record_audit(
        conn,
        actor,
        "SUBTITLES_ALIGNED",
        "content_item",
        content_id,
        {"subtitle_id": sub_id, "alignment_status": status, "segment_count": len(segments)},
    )
    return dict(conn.execute("SELECT * FROM subtitle_tracks WHERE id = ?", (sub_id,)).fetchone())
