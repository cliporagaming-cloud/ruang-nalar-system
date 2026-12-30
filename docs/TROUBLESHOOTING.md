# Troubleshooting

## Validator says missing files
Check `project.json` and required paths. Do not rename assets without updating the manifest.

## MP3 cannot be probed
Re-export from Google AI Studio; verify file is not zero bytes and is a valid MP3/WAV.

## Scene timing exceeds audio
Adjust scene boundaries using measured audio duration. Do not speed up/cut narration without approval.

## Remotion render fails
Check Node LTS, npm install, package versions, available RAM/disk, and that media paths are under `public/` or correctly referenced. If running inside a headless container/Linux host, verify `RN_CHROME_EXECUTABLE` points to an installed Chromium/Google Chrome binary (`which google-chrome`).

## Upload fails
Do not repeatedly retry blindly. Check platform response, token validity, permission scopes, rate limit, and whether the prior request created a post. Use idempotency/post lookup where platform supports it.

## Free quota exhausted
Pause the affected job. Do not switch to a paid plan, create extra accounts to evade limits, or enable billing.

## Approval blocked or invalidated
If a post was edited (script, voiceover, subtitles, scene plan, metadata, or new render) after approval, the backend automatically revokes the prior approval hash and sets status to `AWAITING_APPROVAL`. Re-run QC Gate and re-approve the updated version before scheduling.

## Interrupted jobs after worker restart
Start `python -m backend.app.worker`. On startup, `recover_interrupted_jobs()` automatically re-queues interrupted `RUNNING` render jobs and flags interrupted `RUNNING` publish jobs for manual inspection so duplicates are avoided.

## Excel / Google Sheets conflict
The SQLite/PostgreSQL database is canonical. Re-export the Control Center bundle via **Admin -> Export Control Center** (`RUANG_NALAR_Content_Control_Center.xlsx` + CSVs) rather than editing operational states manually in spreadsheets.

## Frontend returns HTTP 503 ("Frontend belum di-build")
`frontend/dist/` has not been compiled yet. Run:
```bash
cd frontend && npm ci && npm run build
```
Then reload `/`.

## FFmpeg blackdetect / stream decode warnings
RUANG NALAR V3.0 prioritizes full `imageio-ffmpeg` (which includes `blackdetect` and `null` mux decode checks) before Remotion's minimal compositor binary. Verify `pip install -r backend/requirements.txt` succeeded or set `RN_FFMPEG_PATH` to a full system `ffmpeg` binary.

## Permission denied (HTTP 403) when approving or scheduling
Only users with `owner` or `admin` role may approve content, modify scheduler slots, execute publishing jobs, or manage backups/integrations. Check user roles under **Admin -> Manajemen Pengguna**.
