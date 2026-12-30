# Deployment Guide — RUANG NALAR SYSTEM V3.0

## 1. Zero-Cost (Rp0) Deployment & Android Host Limitations
- Do **not** deploy to paid cloud VMs, managed Kubernetes, Cloud Run with active billing, or paid GPU workers without explicit owner cost approval.
- **Android Hardware Boundary:** Android phones run the responsive web dashboard via **Android Chrome** (`http://<HOST_LAN_IP>:8000`), while Chromium/Remotion rendering and FFmpeg processing execute on the compatible local Linux/macOS/Windows host or self-hosted server.
- Recommended Rp0 setups:
  1. **Local Workstation / Existing PC** accessed by Android Chrome over local LAN or private VPN (e.g. Tailscale/WireGuard).
  2. **Always-Free Self-Hosted Server / Home PC** using Docker Compose behind an HTTPS reverse proxy (e.g. Caddy / Cloudflare Tunnel / WireGuard) with `RN_COOKIE_SECURE=true`.

## 2. Local Deployment (Python + Node.js)

### Prerequisites
- Python 3.10+ (tested on Python 3.12.16)
- Node.js 20/22 LTS + npm (tested on Node v22.23.5)
- Chromium / Google Chrome (for Remotion rendering)
- FFmpeg (`imageio-ffmpeg` bundled automatically in Python virtualenv) & FFprobe (bundled inside `engine/remotion/node_modules/@remotion/compositor-*` or OS PATH)

### Clean Setup & Run
```bash
cp .env.example .env
# Edit .env: set strong RN_ADMIN_PASSWORD and RN_SESSION_SECRET

python3 -m venv .venv
source .venv/bin/activate
pip install -r orchestrator/requirements.txt -r backend/requirements.txt

cd engine/remotion && npm ci && cd ../..
cd frontend && npm ci && npm run build && cd ..

# Terminal 1: API + Mobile/Desktop SPA
uvicorn backend.app.main:app --host 0.0.0.0 --port 8000

# Terminal 2: Background Worker (renders + scheduled queue)
python -m backend.app.worker
```

Open `http://<HOST_LAN_IP>:8000` in **Android Chrome**. Note: if `frontend/dist/` has not been built yet, `/` responds with HTTP `503` showing build instructions rather than a silent `404`.

## 3. Docker Compose Deployment

```bash
cp .env.example .env
# Set RN_ADMIN_PASSWORD and RN_SESSION_SECRET in .env
docker compose up -d --build
```

Services started:
- `backend` (port `8000`): FastAPI API + React SPA + SQLite WAL volume `./data:/app/data`
- `worker`: Persistent render, QC, and `Asia/Jakarta` scheduled publishing worker sharing `./data:/app/data`

## 4. PostgreSQL Migration Path (Multi-Worker Scaling)
SQLite WAL handles single-owner local and small VPS deployments cleanly with zero cost. When scaling to concurrent external workers:
1. Provision a PostgreSQL instance.
2. Port DDL types in `backend/app/db/migrations/001_initial.sql` and `002_v3_enhancements.sql` (`INTEGER PRIMARY KEY AUTOINCREMENT` -> `SERIAL PRIMARY KEY`, `PRAGMA` removed).
3. Swap `get_connection()` in `backend/app/db/database.py` to return a `psycopg` connection pool with `RealDictCursor`-equivalent row mapping.
