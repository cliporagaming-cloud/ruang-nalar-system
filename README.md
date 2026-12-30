# RUANG NALAR SYSTEM V3.1 — MOBILE-FIRST CLOUD EDITION

Platform produksi dan publikasi terintegrasi untuk **RUANG NALAR** (`ruangnalar.id`) — **2D faceless motion graphics** edukasi psikologi sehari-hari berbasis bukti, dioptimalkan untuk kendali penuh dari **Chrome Android (PWA Mobile-First)** dengan backend & worker render **biaya tambahan Rp0**.

## Klasifikasi Kesiapan
- **Status:** **READY FOR CONFIGURATION** (seluruh pipeline inti V3.0 + upgrade V3.1 telah dibangun dan teruji: migrasi `001`+`002`+`003`, abstraksi cloud/storage `S3` & `GitHub Actions`, Quota Engine & Auto-Pause, sliding-window rate limiting, render cancel/retry, audio mixing 2-track, remote cloud worker pull/claim protocol, PWA manifest/service worker + UI mobile Android `390x844` terverifikasi, serta `22 passed` pytest + `3/3` unittest + render Portrait `46,03 detik`. Integrasi live cloud & OAuth platform menunggu kredensial pengguna; render Long kontinyu `>=10 menit` belum diuji penuh pada cloud host).

## Target editorial dan operasional
- Target kapasitas harian: 5 Shorts + 2 video panjang per hari, 7 hari per minggu *(target kapasitas jadwal — lihat analisis batas kuota Rp0 di [RUANG_NALAR_V3.1_QUOTA_AND_COST_REPORT.md](RUANG_NALAR_V3.1_QUOTA_AND_COST_REPORT.md))*.
- Shorts: 45–60 detik, 1080x1920 (9:16), 30 fps.
- Long: 10–20 menit, 1920x1080 (16:9), 30 fps.
- Setiap Long menghasilkan 3–5 kandidat Shorts dengan timestamp terverifikasi dari audio/scene terukur.
- CTA Shorts wajib: “Pembahasan lengkapnya ada di link pin komentar. Klik link yang sudah kami sematkan di komentar.”
- Approval manusia wajib (dikunci di backend dengan SHA-256 version lock) sebelum penjadwalan/publikasi.
- **Kebijakan biaya tambahan Rp0:** dilarang kartu kredit, billing aktif, maupun auto-upgrade berbayar (`RN_ZERO_COST_POLICY=true`, `RN_ALLOW_PAID_SERVICES=false`).

## Panduan Utama V3.1
- [RUANG_NALAR_V3.1_SETUP_ANDROID.md](RUANG_NALAR_V3.1_SETUP_ANDROID.md) — Instalasi PWA & pengoperasian dari HP Android.
- [RUANG_NALAR_V3.1_CLOUD_CONFIGURATION.md](RUANG_NALAR_V3.1_CLOUD_CONFIGURATION.md) — Konfigurasi stack Rp0 tanpa kartu kredit (`Render`, `Neon`, `Backblaze B2`, `GitHub Actions`).
- [RUANG_NALAR_V3.1_TEST_REPORT.md](RUANG_NALAR_V3.1_TEST_REPORT.md) — Hasil uji aktual dengan status `PASS`, `FAIL`, `NOT TESTED`, `NOT CONFIGURED`.
- [RUANG_NALAR_V3.1_QUOTA_AND_COST_REPORT.md](RUANG_NALAR_V3.1_QUOTA_AND_COST_REPORT.md) — Evaluasi kuota gratis & guardrail auto-pause.
- [RUANG_NALAR_V3.1_USER_GUIDE.md](RUANG_NALAR_V3.1_USER_GUIDE.md) — Panduan operasional harian dari Android.

## Struktur Proyek
- `backend/`: FastAPI modular monolith (`app/main.py`, `app/worker.py`, `app/cloud_worker.py`, `app/providers/` [catalog, S3 SigV4 storage, GitHub Actions dispatch], `app/services/quota_service.py`, SQLite/PostgreSQL migrations `001`–`003`, RBAC 4 peran).
- `frontend/`: PWA Mobile-First responsif **Android-first** (React + TypeScript + Vite, bottom navigation, drawer menu, `Render Center`, editor Kuota & Katalog Cloud).
- `engine/remotion/`: Engine Remotion 2D berbasis JSON (`RNLong` 16:9 & `RNShort` 9:16) dengan dukungan audio mixing 2-track (`voiceGain` & `bgMusicGain`).
- `.github/workflows/`: Worker render cloud (`cloud-render-worker.yml`) & CI build/validasi (`ci.yml`) via GitHub Actions gratis (`ubuntu-latest`).
- `orchestrator/`, `schemas/`, `publishing/`, `control-center/`, `skills/`, `docs/`, `scripts/`, `tests/`.

## Quick start (Lokal / Rp0)
Lihat panduan lengkap di [RUANG_NALAR_V3.1_SETUP_ANDROID.md](RUANG_NALAR_V3.1_SETUP_ANDROID.md).

```bash
cp .env.example .env
# Ubah RN_ADMIN_PASSWORD, RN_SESSION_SECRET, dan RN_WORKER_SECRET di .env

python3 -m venv .venv
source .venv/bin/activate
pip install -r orchestrator/requirements.txt -r backend/requirements.txt

cd engine/remotion && npm ci && cd ../..
cd frontend && npm ci && npm run build && cd ..

uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
python -m backend.app.worker
```

Akses dari **Chrome Android** di `http://<IP_HOST>:8000` atau URL HTTPS Render Free Web Service.

## Batasan yang tetap dijaga
- Semua adapter platform (`YouTube`, `Instagram`, `Facebook`, `TikTok`) nonaktif dan berjalan dalam mode `DRY-RUN` sampai kredensial OAuth diisi di `.env`, diuji koneksi, dan diotorisasi pengguna.
- Voiceover menggunakan file MP3/WAV yang dibuat manual di Google AI Studio lalu diunggah dari HP/komputer ke sistem.
- Fitur pin komentar, Shorts Related Video (YouTube), dan stiker Poll Instagram Story tidak didukung oleh API resmi sehingga sistem otomatis membuat **Tugas Manual** beserta teks siap salin.

Baca [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md), [RUANG_NALAR_V3.1_TEST_REPORT.md](RUANG_NALAR_V3.1_TEST_REPORT.md), dan [docs/SECURITY.md](docs/SECURITY.md) sebelum mengaktifkan integrasi eksternal.
