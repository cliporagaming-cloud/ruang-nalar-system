"""Remote Cloud Render Worker CLI for RUANG NALAR SYSTEM V3.1.

Runs cleanly on GitHub Actions free Ubuntu runners, Render background hosts, self-hosted
PCs, or Oracle Free VMs without requiring paid infrastructure. Communicates with the
control backend strictly over authenticated HTTPS/HTTP APIs using RN_WORKER_SECRET or
an authorized bearer session token.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx


def _auth_headers(worker_secret: str, bearer_token: str) -> dict[str, str]:
    headers: dict[str, str] = {}
    if worker_secret:
        headers["X-RN-Worker-Secret"] = worker_secret
    elif bearer_token:
        headers["Authorization"] = f"Bearer {bearer_token}"
    return headers


def execute_cloud_render_cycle(
    api_base: str,
    remotion_dir: Path,
    worker_id: str,
    provider: str = "cloud_worker",
    worker_secret: str = "",
    bearer_token: str = "",
    target_job_id: int | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Claim one QUEUED render job over HTTP, render MP4 locally via Remotion, and upload result."""
    base = api_base.rstrip("/")
    headers = _auth_headers(worker_secret, bearer_token)
    owns_client = client is None
    cl = client or httpx.Client(timeout=120.0)
    try:
        claim_payload: dict[str, Any] = {"worker_id": worker_id, "provider": provider}
        if target_job_id is not None:
            claim_payload["job_id"] = target_job_id

        resp = cl.post(f"{base}/api/v1/worker/claim-render", json=claim_payload, headers=headers)
        if resp.status_code == 204:
            return {"claimed": False, "reason": "No eligible queued render jobs"}
        if resp.status_code in {409, 429}:
            return {"claimed": False, "reason": resp.json().get("detail", f"HTTP {resp.status_code}")}
        resp.raise_for_status()
        bundle = resp.json()
        job = bundle["job"]
        job_id = int(job["id"])
        plan = dict(bundle["plan"])
        assets = bundle.get("assets", [])

        remotion_bin = remotion_dir / "node_modules" / ".bin" / "remotion"
        if not remotion_bin.exists():
            err = f"Remotion binary missing at {remotion_bin}"
            cl.post(f"{base}/api/v1/worker/render/{job_id}/fail", json={"worker_id": worker_id, "error_message": err}, headers=headers)
            return {"claimed": True, "job_id": job_id, "ok": False, "error": err}

        staging_dir = remotion_dir / "public" / "render_staging"
        staging_dir.mkdir(parents=True, exist_ok=True)
        staged_files: list[Path] = []
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            for item in assets:
                dl_path = item["download_path"]
                dl_url = dl_path if dl_path.startswith("http") else f"{base}{dl_path}"
                r_dl = cl.get(dl_url, headers=headers)
                r_dl.raise_for_status()
                staged_name = f"cw_{job_id}_{item['asset_id']}_{Path(item['filename']).name}"
                staged_dst = staging_dir / staged_name
                staged_dst.write_bytes(r_dl.content)
                staged_files.append(staged_dst)
                role = item["role"]
                if role == "voiceover":
                    plan["audioFile"] = f"render_staging/{staged_name}"
                elif role == "bg_music":
                    plan["bgMusicFile"] = f"render_staging/{staged_name}"
                elif role.startswith("scene_visual:"):
                    idx = int(role.split(":", 1)[1])
                    if 0 <= idx < len(plan.get("scenes", [])):
                        plan["scenes"][idx]["visual_asset_file"] = f"render_staging/{staged_name}"

            props_file = tmp_dir / f"job_{job_id}_props.json"
            out_mp4 = tmp_dir / f"{job['content_id']}_{job['composition'].lower()}_job{job_id}.mp4"
            props_file.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")

            cmd = [
                str(remotion_bin),
                "render",
                "src/index.ts",
                job["composition"],
                str(out_mp4),
                f"--props={props_file}",
                "--codec=h264",
                "--audio-codec=aac",
                f"--concurrency={os.getenv('RN_RENDER_CONCURRENCY', '2')}",
                "--log=info",
            ]
            chrome_exe = os.getenv("RN_CHROME_EXECUTABLE") or shutil.which("google-chrome") or shutil.which("chromium")
            if chrome_exe:
                cmd.append(f"--browser-executable={chrome_exe}")

            t0 = time.monotonic()
            try:
                proc = subprocess.Popen(cmd, cwd=str(remotion_dir), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                last_pct = 5
                tail: list[str] = []
                assert proc.stdout is not None
                for line in proc.stdout:
                    tail.append(line.rstrip())
                    if len(tail) > 30:
                        tail.pop(0)
                    m = re.search(r"(\d{1,3})%", line)
                    if m:
                        pct = min(95, max(5, int(m.group(1))))
                        if pct >= last_pct + 10 or pct == 95:
                            last_pct = pct
                            pr = cl.post(
                                f"{base}/api/v1/worker/render/{job_id}/progress",
                                json={"worker_id": worker_id, "progress_pct": pct},
                                headers=headers,
                            )
                            if pr.status_code == 200 and pr.json().get("cancel_requested"):
                                proc.terminate()
                                return {"claimed": True, "job_id": job_id, "ok": False, "cancelled": True}
                rc = proc.wait(timeout=int(os.getenv("RN_RENDER_TIMEOUT_SECONDS", "3600")))
                elapsed = time.monotonic() - t0
                if rc != 0 or not out_mp4.exists():
                    err = f"Remotion exited {rc}: " + " | ".join(tail[-6:])
                    cl.post(f"{base}/api/v1/worker/render/{job_id}/fail", json={"worker_id": worker_id, "error_message": err}, headers=headers)
                    return {"claimed": True, "job_id": job_id, "ok": False, "error": err}

                with out_mp4.open("rb") as f:
                    up = cl.post(
                        f"{base}/api/v1/worker/render/{job_id}/complete",
                        files={"file": (out_mp4.name, f, "video/mp4")},
                        data={"worker_id": worker_id, "elapsed_seconds": f"{elapsed:.2f}"},
                        headers=headers,
                    )
                up.raise_for_status()
                return {"claimed": True, "job_id": job_id, "ok": True, "result": up.json()}
            except Exception as exc:
                cl.post(
                    f"{base}/api/v1/worker/render/{job_id}/fail",
                    json={"worker_id": worker_id, "error_message": str(exc)},
                    headers=headers,
                )
                return {"claimed": True, "job_id": job_id, "ok": False, "error": str(exc)}
            finally:
                for sf in staged_files:
                    sf.unlink(missing_ok=True)
    finally:
        if owns_client:
            cl.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RUANG NALAR V3.1 Cloud Render Worker")
    parser.add_argument("--api-url", default=os.getenv("RN_BACKEND_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--worker-id", default=os.getenv("RN_WORKER_ID", "cloud-worker-1"))
    parser.add_argument("--provider", default=os.getenv("RN_COMPUTE_PROVIDER", "cloud_worker"))
    parser.add_argument("--worker-secret", default=os.getenv("RN_WORKER_SECRET", ""))
    parser.add_argument("--bearer-token", default=os.getenv("RN_WORKER_BEARER_TOKEN", ""))
    parser.add_argument("--remotion-dir", default=os.getenv("RN_REMOTION_DIR", "engine/remotion"))
    parser.add_argument("--job-id", type=int, default=None)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--poll-seconds", type=float, default=5.0)
    args = parser.parse_args(argv)

    rem_dir = Path(args.remotion_dir).resolve()
    while True:
        res = execute_cloud_render_cycle(
            api_base=args.api_url,
            remotion_dir=rem_dir,
            worker_id=args.worker_id,
            provider=args.provider,
            worker_secret=args.worker_secret,
            bearer_token=args.bearer_token,
            target_job_id=args.job_id,
        )
        print(json.dumps(res, ensure_ascii=False))
        if args.once or args.job_id is not None:
            return 0 if res.get("ok", True) else 1
        time.sleep(args.poll_seconds)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
