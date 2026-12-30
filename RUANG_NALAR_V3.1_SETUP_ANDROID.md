# RUANG NALAR SYSTEM V3.1 — PANDUAN SETUP ANDROID (MOBILE-FIRST PWA)

Dokumen ini menjelaskan cara menginstal, mengonfigurasi, dan mengoperasikan **RUANG NALAR SYSTEM V3.1 (`3.1.0`)** dari **HP Android (Chrome Android)** sebagai pusat kendali utama dengan kebijakan **biaya tambahan Rp0**.

> **Prinsip Arsitektur V3.1:** HP Android bertindak sebagai **Mobile Control Center (PWA)** untuk riset ide, kurasi naskah, upload MP3/aset, memicu & memantau render, Quality Control, Human Approval, serta jadwal/publikasi. Proses berat (FFmpeg, Python backend, antrean job, dan rendering Remotion H.264/AAC) dijalankan pada **host backend / cloud worker gratis**, bukan secara native di browser HP.

---

## 1. Pilihan Topologi Deployment Rp0 untuk Kendali Android

Pilih salah satu arsitektur di bawah sesuai kebutuhan Anda (keduanya 100% Rp0 dan tanpa kartu kredit):

### Opsi A — Hybrid Lokal + Akses HP (Stabil untuk Long Video 10–20 Menit)
Cocok jika Anda memiliki PC/laptop/mini-server pribadi yang menjalankan Docker atau Python + Node.js 22:
1. Clone atau ekstrak paket proyek `RUANG_NALAR_SYSTEM_V3.1_MOBILE_CLOUD.zip` di komputer host.
2. Siapkan `.env` dari `.env.example` dengan nilai secret pribadi (`RN_ADMIN_PASSWORD`, `RN_SESSION_SECRET`, `RN_WORKER_SECRET`).
3. Jalankan backend FastAPI (`uvicorn backend.app.main:app --host 0.0.0.0 --port 8000`) dan background worker (`python -m backend.app.worker`).
4. Hubungkan HP Android ke Wi-Fi yang sama dan buka `http://<IP_LAN_HOST>:8000` di **Chrome Android** (atau akses dari mana saja menggunakan tunnel HTTPS gratis pribadi ke host Anda).

### Opsi B — Cloud Cardless Stack (Kendali Penuh via Internet dari Android)
Cocok bila Anda ingin mengoperasikan backend & render Shorts sepenuhnya dari cloud gratis tanpa menyalakan komputer:
1. **Backend + PWA UI:** Render Free Web Service (`750 jam/bulan`, HTTPS otomatis — wajib untuk instalasi PWA penuh di Android Chrome).
2. **Database Kanonis:** Neon Serverless Postgres Free (`1 GB` penyimpanan permanen, tanpa kedaluwarsa 30 hari).
3. **Object Storage Aset & Video:** Backblaze B2 (`10 GB` selalu gratis, kompatibel S3 SigV4).
4. **Cloud Render Worker:** GitHub Actions Free (`ubuntu-latest`, `.github/workflows/cloud-render-worker.yml`, `2.000 menit/bulan` pada repo privat dengan budget cap `$0`).
5. Ikuti konfigurasi detail variabel environment di [RUANG_NALAR_V3.1_CLOUD_CONFIGURATION.md](RUANG_NALAR_V3.1_CLOUD_CONFIGURATION.md).

---

## 2. Langkah Menjalankan Host Backend (Untuk Opsi A / Uji Lokal)

Pastikan di mesin host tersedia:
- **Python 3.12+**
- **Node.js 22+ & npm**
- **FFmpeg** (atau `imageio-ffmpeg` yang otomatis terpasang dari `backend/requirements.txt`)

```bash
# 1. Salin konfigurasi contoh
cp .env.example .env

# 2. Edit .env minimal ubah:
# RN_ADMIN_PASSWORD=<password-kuat-anda>
# RN_SESSION_SECRET=<random-secret-minimal-32-karakter>
# RN_WORKER_SECRET=<random-worker-secret>
# (Pastikan RN_ZERO_COST_POLICY=true dan RN_ALLOW_PAID_SERVICES=false tetap aktif)

# 3. Setup Python virtual environment & dependensi
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r orchestrator/requirements.txt -r backend/requirements.txt

# 4. Build Frontend Mobile-First PWA
cd frontend && npm ci --no-audit --no-fund && npm run build && cd ..

# 5. Siapkan Remotion 2D Render Engine
cd engine/remotion && npm ci --no-audit --no-fund && cd ../..

# 6. Jalankan Backend API (Terminal 1)
uvicorn backend.app.main:app --host 0.0.0.0 --port 8000

# 7. Jalankan Background Worker Lokal (Terminal 2)
python -m backend.app.worker
```

Jika menggunakan **Docker Compose**:
```bash
cp .env.example .env
# isi variabel rahasia di .env terlebih dahulu
docker compose up --build
```
*(Catatan: di lingkungan sandbox V3.1, verifikasi runtime container Docker penuh belum dijalankan dan tercatat sebagai `NOT TESTED` di [RUANG_NALAR_V3.1_TEST_REPORT.md](RUANG_NALAR_V3.1_TEST_REPORT.md).)*

---

## 3. Memasang PWA RUANG NALAR di Chrome Android

1. Buka aplikasi di **Google Chrome Android**:
   - Gunakan URL **HTTPS** (`https://<app-anda>.onrender.com` atau HTTPS tunnel) agar Android Chrome menampilkan prompt instalasi PWA Standalone + Service Worker (`sw.js`).
   - Pada jaringan LAN HTTP biasa (`http://<IP_LAN>:8000`), UI mobile tetap berfungsi penuh di Chrome tab, namun fitur *Add to Home screen (Standalone PWA)* pada sebagian versi Android memerlukan origin `https://` atau `localhost`.
2. Ketuk ikon menu **⋮ (tiga titik)** di pojok kanan atas Chrome Android.
3. Pilih **Add to Home screen** / **Install app** (nama aplikasi di manifest: **RUANG NALAR V3.1**, `manifest.webmanifest`, ikon SVG 192x192 & 512x512).
4. Buka ikon **RUANG NALAR** dari layar utama Android:
   - Aplikasi terbuka tanpa bar alamat browser (`display: standalone`, theme Navy `#10182B`).
   - Navigasi bawah (**5 tombol sentuh ramah jempol**): `Beranda`, `Director`, `Produksi`, `Render`, dan `Menu` (membuka drawer untuk `Approval`, `Jadwal & Publish`, `Aset`, `Analitik`, dan `Admin & Kuota`).

---

## 4. Pengaturan Google AI Studio Voiceover dari HP Android

Karena kebijakan biaya Rp0 dan kualitas suara natural Bahasa Indonesia:
1. Buka Google AI Studio di tab Chrome Android terpisah.
2. Tempelkan naskah Long atau Shorts yang sudah disiapkan di modul **Produksi**, lalu unduh audio hasil suara ke penyimpanan HP Android (`.mp3` atau `.wav`, ukuran maksimal default **`50 MB`** per file).
3. Kembali ke aplikasi **RUANG NALAR V3.1** -> tab **Produksi** -> pilih item konten -> ketuk area unggah **Voiceover MP3** untuk mengunggah langsung dari galeri/file manager Android.
4. Gunakan tab **Aset** untuk mengunggah musik latar (`music` / `bgMusicFile`) atau gambar vektor/PNG, lalu atur mixer **Voice Gain** & **BG Music Gain** sebelum mengantrekan render ke cloud/worker.

---

## 5. Checklist Keamanan Operasional dari HP

- Jangan gunakan password default; ubah password akun `owner` segera di `.env` sebelum mengakses dari internet publik.
- Jika backend diekspos melalui HTTPS, aktifkan `RN_COOKIE_SECURE=true` agar cookie sesi hanya dikirim melalui HTTPS.
- Semua login dilindungi *sliding-window rate limit* (default `15 percobaan/menit` via `RN_LOGIN_RATE_LIMIT_PER_MIN`).
- Seluruh publishing tetap berada pada mode **`DRY-RUN`** (`RN_PUBLISHING_DRY_RUN=true`) dan dikunci **Human Approval** di backend hingga Anda secara eksplisit menyiapkan kredensial OAuth dan menyetujui pengujian live terbatas.
