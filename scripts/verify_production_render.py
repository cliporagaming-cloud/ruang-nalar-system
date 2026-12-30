"""Production-duration Remotion verification runner for RUANG NALAR SYSTEM V3.0.

Executes a full >=45s Portrait Short (1080x1920 @ 30fps) render with a linked Asset Library
image, test-labeled synthesized multi-segment voice-cadence MP3 audio, acoustic subtitle alignment,
ffprobe stream verification, ffmpeg decode integrity check, and automatic QC validation inside an
isolated temporary directory so workspace data remains untouched.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "orchestrator"))

from backend.app.config import Settings
from backend.app.db.database import db_session, init_db
from backend.app.services import asset_service, audio_service, content_service, metadata_service, qc_service, render_service
from qc_checks import find_media_binary, probe_media


def synthesize_labeled_test_mp3(out_path: Path, target_seconds: float = 46.0) -> Path:
    """Create a multi-segment speech-cadence test MP3 labeled explicitly as test audio asset."""
    ffmpeg = find_media_binary("ffmpeg", REPO_ROOT)
    assert ffmpeg, "ffmpeg binary not found"
    cycle_s = 2.3  # 1.8s tone + 0.5s pause
    cycles = max(1, int(round(target_seconds / cycle_s)))
    inputs = []
    parts = []
    for idx in range(cycles):
        freq = 280 + (idx % 6) * 45
        inputs.extend(["-f", "lavfi", "-t", "1.8", "-i", f"sine=frequency={freq}:sample_rate=44100"])
        inputs.extend(["-f", "lavfi", "-t", "0.5", "-i", "anullsrc=r=44100:cl=mono"])
        parts.append(f"[{2 * idx}:a][{2 * idx + 1}:a]")
    filt = "".join(parts) + f"concat=n={cycles * 2}:v=0:a=1[out]"
    proc = subprocess.run(
        [ffmpeg, "-y", *inputs, "-filter_complex", filt, "-map", "[out]", "-b:a", "128k", str(out_path)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0 and out_path.exists(), proc.stderr
    return out_path


def main() -> int:
    ffmpeg = find_media_binary("ffmpeg", REPO_ROOT)
    assert ffmpeg, "ffmpeg binary required"

    base_tmp = Path("/dev/shm/rn_prod_verify")
    base_tmp.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base_tmp) as td:
        tmp = Path(td)
        cfg = Settings(
            data_dir=tmp / "data",
            db_path=tmp / "data" / "ruang_nalar.db",
            remotion_dir=REPO_ROOT / "engine" / "remotion",
            render_concurrency=4,
            render_timeout_seconds=1800,
        )
        init_db(cfg)

        img = Image.new("RGB", (720, 720), (16, 24, 43))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        png_bytes = buf.getvalue()

        mp3_path = synthesize_labeled_test_mp3(tmp / "TEST_ASSET_PORTRAIT_46S_VO.mp3", target_seconds=46.0)
        mp3_probe = probe_media(mp3_path, REPO_ROOT)
        print(f"[AUDIO] Test MP3 duration={mp3_probe.duration_seconds:.2f}s size={mp3_probe.file_size_bytes} bytes")

        with db_session(cfg) as conn:
            long_parent = content_service.create_content_item_direct(
                conn, {"format": "long", "title": "Parent Long Ref 46s Proof"}, actor="verify_runner"
            )["item"]["content_id"]
            detail = content_service.create_content_item_direct(
                conn,
                {
                    "format": "short",
                    "title": "Kenapa Pikiran Lebih Bising Malam Hari",
                    "parent_long_id": long_parent,
                },
                actor="verify_runner",
            )
            cid = detail["item"]["content_id"]

            ast = asset_service.register_file_asset(
                conn,
                cfg,
                filename="TEST_ASSET_DIAGRAM.png",
                raw_bytes=png_bytes,
                category="image",
                content_id=cid,
                role="visual_diagram",
                is_reusable=True,
                actor="verify_runner",
            )

            content_service.save_script_revision(
                conn,
                cid,
                script_text=(
                    "Pernah merasa pikiran paling berisik tepat saat lampu kamar dimatikan? "
                    "Siang hari penuh distraksi kerja dan notifikasi. "
                    "Malam memberi ruang sunyi sehingga emosi tertunda muncul ke permukaan. "
                    "Pembahasan lengkapnya ada di link pin komentar. Klik link yang sudah kami sematkan di komentar."
                ),
                outline=[],
                hook_text="Otak Berisik Saat Lampu Mati?",
                cta_text="Pembahasan lengkapnya ada di link pin komentar. Klik link yang sudah kami sematkan di komentar.",
                revision_note="46s portrait production verify",
                actor="verify_runner",
            )
            audio_service.ingest_voiceover_audio(
                conn,
                cfg,
                cid,
                filename="TEST_ASSET_PORTRAIT_46S_VO.mp3",
                raw_bytes=mp3_path.read_bytes(),
                source_type="google_ai_studio_manual",
                actor="verify_runner",
            )
            sub_res = audio_service.align_subtitles_from_actual_audio(conn, cfg, cid, actor="verify_runner")
            sp_res = content_service.generate_scene_plan_from_script(conn, cid, actor="verify_runner")
            metadata_service.generate_platform_metadata_bundle(conn, cfg, cid, actor="verify_runner")

            job = render_service.enqueue_render_job(conn, cid, actor="verify_runner")
            t0 = time.time()
            done_job = render_service.execute_render_job(conn, cfg, int(job["id"]), actor="verify_runner")
            elapsed = time.time() - t0

            out_mp4 = Path(done_job["output_path"])
            vprobe = probe_media(out_mp4, REPO_ROOT)

            dec = subprocess.run(
                [ffmpeg, "-v", "error", "-i", str(out_mp4), "-f", "null", "-"],
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            qc = qc_service.run_qc_checks(conn, cfg, cid, actor="verify_runner")

            assert vprobe.ok and vprobe.has_video and vprobe.has_audio
            assert (vprobe.width, vprobe.height) == (1080, 1920)
            assert abs((vprobe.fps or 0) - 30.0) < 0.5
            assert (vprobe.duration_seconds or 0) >= 45.0
            assert dec.returncode == 0 and not dec.stderr.strip(), f"ffmpeg decode error: {dec.stderr}"
            assert qc["overall_status"] in {"PASS", "WARNING"}, qc
            assert not any(c["name"] == "Short audio target duration" and c["status"] != "PASS" for c in qc["checks"])

            report = {
                "content_id": cid,
                "composition": "RNShort",
                "render_elapsed_seconds": round(elapsed, 2),
                "output_size_bytes": vprobe.file_size_bytes,
                "duration_seconds": vprobe.duration_seconds,
                "width": vprobe.width,
                "height": vprobe.height,
                "fps": vprobe.fps,
                "video_codec": vprobe.video_codec,
                "audio_codec": vprobe.audio_codec,
                "subtitle_status": sub_res["alignment_status"],
                "scene_asset_linked": sp_res["plan"]["scenes"][0].get("visual_asset_id") == ast["asset_id"],
                "ffmpeg_decode_errors": dec.stderr.strip() or "none",
                "qc_overall_status": qc["overall_status"],
            }
            print("PORTRAIT_46S_PROOF=" + json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
