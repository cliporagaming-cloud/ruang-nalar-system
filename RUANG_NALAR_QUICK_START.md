# Quick Start Guide — RUANG NALAR SYSTEM V3.0 FINAL

Panduan cepat menjalankan platform produksi & publikasi **RUANG NALAR** (`ruangnalar.id`) secara lokal dengan kebijakan **biaya tambahan Rp0** dan operasional **Android-first**.

---

## 1. Arsitektur Perangkat & Batasan Android

- **Host / Server Lokal (Linux / macOS / Windows PC):** Menjalankan API FastAPI, React Web App, database SQLite, worker latar belakang, FFmpeg, Google Chrome/Chromium, dan engine **Remotion 2D**.
- **Perangkat Android (Android Chrome):** Mengakses seluruh antarmuka web melalui browser (`http://<IP_HOST>:8000`) untuk membuat ide, menyusun naskah, mengimpor MP3 Google AI Studio, melihat preview video, menjalankan QC, melakukan **Human Approval**, mengatur jadwal WIB, dan memantau analitik.
- **Keterbatasan Android Native:** Ponsel Android **tidak** menjalankan rendering video Remotion/Chromium 1080p secara native. Seluruh rendering berat dilakukan oleh host PC/server lokal yang kompatibel.

---

## 2. Prasyarat Host (Biaya Rp0)

- **Python** `3.10+` (teruji pada `3.12.16`)
- **Node.js** `20+` / `22 LTS` & **npm**
- **Google Chrome** atau **Chromium** (terpasang di OS)
- *(FFmpeg tersedia otomatis lewat `imageio-ffmpeg` di Python virtualenv serta bundled `ffprobe` di `@remotion/compositor`.)*

---

## 3. Instalasi dari Awal (Clean Setup)

Masuk ke folder proyek `RUANG_NALAR_SYSTEM_V1`:

```bash
# 1. Siapkan file environment lokal (jangan pernah commit .env)
cp .env.example .env
# Edit .env dan ubah minimal:
#   RN_ADMIN_PASSWORD=<password_kuat_owner>
#   RN_SESSION_SECRET=<64_karakter_hex_acak>
# Pastikan tetap aman (default):
#   RN_ZERO_COST_POLICY=true
#   RN_PUBLISHING_DRY_RUN=true
#   RN_ENABLE_LIVE_PUBLISHING=false

# 2. Pasang dependency Python
python3 -m venv .venv
source .venv/bin/activate
pip install -r orchestrator/requirements.txt -r backend/requirements.txt

# 3. Pasang dependency Remotion Engine
cd engine/remotion && npm ci --no-audit --no-fund && cd ../..

# 4. Pasang & build Frontend SPA (WAJIB agar "/" menyajikan dashboard, bukan 503)
cd frontend && npm ci --no-audit --no-fund && npm run build && cd ..
```

---

## 4. Menjalankan Sistem (Host + Android)

Buka dua terminal di direktori `RUANG_NALAR_SYSTEM_V1` (dengan `.venv` aktif):

**Terminal 1 — Server API & Web Dashboard:**
```bash
uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

**Terminal 2 — Background Worker (Render Queue, Scheduler WIB, Recovery):**
```bash
python -m backend.app.worker
```

**Akses dari Android Chrome:**
1. Pastikan ponsel Android dan PC/server host berada di jaringan Wi-Fi / VPN privat (seperti Tailscale/WireGuard) yang sama.
2. Cek IP lokal host (`ip addr` / `ifconfig` / `ipconfig`).
3. Buka Android Chrome ke `http://<IP_HOST>:8000`.
4. Login memakai `RN_ADMIN_USERNAME` dan `RN_ADMIN_PASSWORD` dari `.env`.

*(Catatan: Jangan membuka port `8000` langsung ke internet publik tanpa HTTPS reverse proxy dan `RN_COOKIE_SECURE=true`.)*

---

## 5. Menjalankan via Docker Compose (Alternatif)

```bash
cp .env.example .env
# Edit RN_ADMIN_PASSWORD dan RN_SESSION_SECRET
docker compose up -d --build
```

Perintah tersebut otomatis mem-build Remotion (`npm ci`), frontend SPA (`npm ci && npm run build`), API `backend` di port `8000`, serta `worker` dengan volume persisten `./data:/app/data`.

---

## 6. Menjaga Data Tetap Aman & Backup

1. Seluruh database SQLite dan aset tersimpan lokal di `./data/`.
2. Buat backup terverifikasi SHA-256 kapan saja melalui **Admin -> Backup & Recovery -> Buat Backup Sekarang**.
3. Mode publikasi tetap **DRY-RUN** secara default. Lihat [docs/API_SETUP_GUIDE.md](docs/API_SETUP_GUIDE.md) dan [publishing/LIVE_TEST_CHECKLIST.md](publishing/LIVE_TEST_CHECKLIST.md) sebelum menghubungkan kredensial OAuth platform mana pun.
