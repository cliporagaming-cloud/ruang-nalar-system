from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MANDATORY_SHORTS_CTA = (
    "Pembahasan lengkapnya ada di link pin komentar. "
    "Klik link yang sudah kami sematkan di komentar."
)

FORBIDDEN_LEGACY_TERMS = (
    "nara 3d",
    "karakter nara",
    "blender 3d",
    "elevenlabs alam",
    "clipor",
)


@dataclass
class ProbeResult:
    ok: bool
    format_name: str | None = None
    duration_seconds: float | None = None
    has_video: bool = False
    has_audio: bool = False
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    sample_rate: int | None = None
    channels: int | None = None
    file_size_bytes: int = 0
    error: str | None = None


def find_media_binary(name: str, repo_root: Path | None = None) -> str | None:
    """Resolve ffmpeg or ffprobe across env override, PATH, imageio-ffmpeg (full filters), and Remotion compositor."""
    import os

    env_key = "RN_FFMPEG_PATH" if name == "ffmpeg" else "RN_FFPROBE_PATH"
    env_val = os.getenv(env_key, "").strip()
    if env_val and Path(env_val).is_file():
        return env_val

    direct = shutil.which(name)
    if direct:
        return direct

    if name == "ffmpeg":
        try:
            import imageio_ffmpeg  # type: ignore

            exe = imageio_ffmpeg.get_ffmpeg_exe()
            if exe and Path(exe).is_file():
                return exe
        except Exception:
            pass

    root = repo_root or Path(__file__).resolve().parents[1]
    remotion_comp = root / "engine" / "remotion" / "node_modules" / "@remotion"
    if remotion_comp.exists():
        for cand in remotion_comp.glob(f"compositor-*/{name}"):
            if cand.is_file():
                return str(cand)
    return None


def _parse_rate(rate_str: str | None) -> float | None:
    if not rate_str or rate_str == "0/0":
        return None
    if "/" in rate_str:
        num_s, den_s = rate_str.split("/", 1)
        try:
            den = float(den_s)
            return round(float(num_s) / den, 3) if den else None
        except ValueError:
            return None
    try:
        return round(float(rate_str), 3)
    except ValueError:
        return None


def probe_media(path: Path, repo_root: Path | None = None) -> ProbeResult:
    if not path.exists():
        return ProbeResult(ok=False, error=f"File does not exist: {path}")
    size = path.stat().st_size
    if size == 0:
        return ProbeResult(ok=False, file_size_bytes=0, error=f"File is empty (0 bytes): {path}")

    ffprobe = find_media_binary("ffprobe", repo_root)
    if ffprobe:
        cmd = [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=format_name,duration:stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,sample_rate,channels",
            "-of",
            "json",
            str(path),
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
        except Exception as exc:
            return ProbeResult(ok=False, file_size_bytes=size, error=f"ffprobe execution failed: {exc}")
        if proc.returncode != 0:
            return ProbeResult(
                ok=False,
                file_size_bytes=size,
                error=proc.stderr.strip() or f"ffprobe failed with code {proc.returncode}",
            )
        try:
            payload = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            return ProbeResult(ok=False, file_size_bytes=size, error=f"Invalid ffprobe output: {exc}")
        fmt = payload.get("format") or {}
        streams = payload.get("streams") or []
        duration = float(fmt["duration"]) if fmt.get("duration") else None
        res = ProbeResult(
            ok=bool(streams),
            format_name=fmt.get("format_name"),
            duration_seconds=duration,
            file_size_bytes=size,
        )
        for st in streams:
            ctype = st.get("codec_type")
            if ctype == "video":
                res.has_video = True
                res.width = st.get("width")
                res.height = st.get("height")
                res.video_codec = st.get("codec_name")
                res.fps = _parse_rate(st.get("avg_frame_rate")) or _parse_rate(st.get("r_frame_rate"))
            elif ctype == "audio":
                res.has_audio = True
                res.audio_codec = st.get("codec_name")
                if st.get("sample_rate"):
                    res.sample_rate = int(st["sample_rate"])
                if st.get("channels"):
                    res.channels = int(st["channels"])
        if not res.ok:
            res.error = "No audio or video streams found"
        return res

    # Fallback via ffmpeg -i if ffprobe binary is unavailable
    ffmpeg = find_media_binary("ffmpeg", repo_root)
    if not ffmpeg:
        return ProbeResult(ok=False, file_size_bytes=size, error="Neither ffprobe nor ffmpeg is installed")

    proc = subprocess.run([ffmpeg, "-i", str(path)], capture_output=True, text=True, timeout=20, check=False)
    stderr = proc.stderr or ""
    dur_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
    if not dur_match:
        return ProbeResult(ok=False, file_size_bytes=size, error="Could not determine duration via ffmpeg")
    h, m, s = dur_match.groups()
    duration = int(h) * 3600 + int(m) * 60 + float(s)
    has_video = "Video:" in stderr
    has_audio = "Audio:" in stderr
    dim_match = re.search(r"Video:.*?(\d{3,4})x(\d{3,4})", stderr)
    fps_match = re.search(r"(\d+(?:\.\d+)?)\s*fps", stderr)
    return ProbeResult(
        ok=(has_video or has_audio),
        duration_seconds=round(duration, 3),
        has_video=has_video,
        has_audio=has_audio,
        width=int(dim_match.group(1)) if dim_match else None,
        height=int(dim_match.group(2)) if dim_match else None,
        fps=float(fps_match.group(1)) if fps_match else None,
        file_size_bytes=size,
    )


def validate_scene_plan_semantics(scene_plan: dict[str, Any]) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    fmt = scene_plan.get("format")
    width = scene_plan.get("width")
    height = scene_plan.get("height")
    fps = scene_plan.get("fps")
    duration = scene_plan.get("duration_seconds")
    scenes = scene_plan.get("scenes") or []

    if fps != 30:
        errors.append(f"Expected fps=30, got {fps}")
    if fmt == "long" and (width, height) != (1920, 1080):
        errors.append(f"Long video must be 1920x1080, got {width}x{height}")
    if fmt == "short" and (width, height) != (1080, 1920):
        errors.append(f"Short video must be 1080x1920, got {width}x{height}")

    if isinstance(duration, (int, float)):
        if fmt == "short" and not (45.0 <= duration <= 60.0):
            warnings.append(f"Short target duration is 45–60s (got {duration}s)")
        elif fmt == "long" and not (600.0 <= duration <= 1200.0):
            warnings.append(f"Long target duration is 10–20 min (got {duration}s)")

    if not scenes:
        errors.append("scene_plan.json must contain at least one scene")
        return errors, warnings

    prev_end = 0.0
    for idx, sc in enumerate(scenes):
        st = sc.get("start")
        en = sc.get("end")
        if not isinstance(st, (int, float)) or not isinstance(en, (int, float)):
            errors.append(f"Scene {idx} missing numeric start/end")
            continue
        if st >= en:
            errors.append(f"Scene {sc.get('scene_id', idx)} has start >= end ({st} >= {en})")
        if idx == 0 and abs(st) > 1e-6:
            warnings.append(f"First scene starts at {st}s instead of 0.0s")
        elif idx > 0 and abs(st - prev_end) > 0.05:
            warnings.append(f"Scene {sc.get('scene_id', idx)} start {st}s differs from previous end {prev_end}s")
        prev_end = float(en)

    if isinstance(duration, (int, float)) and scenes:
        last_end = scenes[-1].get("end")
        if isinstance(last_end, (int, float)) and abs(float(last_end) - float(duration)) > 0.05:
            errors.append(f"Last scene end ({last_end}s) does not match duration_seconds ({duration}s)")

    return errors, warnings


def check_legacy_exclusions(payload: Any, source_label: str) -> list[str]:
    text = json.dumps(payload, ensure_ascii=False).lower()
    hits = [term for term in FORBIDDEN_LEGACY_TERMS if term in text]
    if hits:
        return [f"{source_label} references excluded legacy assets/terms: {', '.join(hits)}"]
    return []
