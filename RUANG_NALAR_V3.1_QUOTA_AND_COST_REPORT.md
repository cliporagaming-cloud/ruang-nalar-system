# RUANG NALAR SYSTEM V3.1 — QUOTA AND COST REPORT (Rp0 AUDIT)

**Tanggal Evaluasi:** 29 Desember 2026  
**Versi Sistem:** `3.1.0`  
**Kebijakan Biaya:** **Rp0 tambahan** (`RN_ZERO_COST_POLICY=true`, `RN_ALLOW_PAID_SERVICES=false`, tanpa kartu kredit, tanpa billing aktif, tanpa auto-upgrade).

---

## 1. Jaminan Biaya Rp0 pada Arsitektur & Kode

Sistem memproteksi biaya nol di tiga lapisan:
1. **Lapisan Konfigurasi & Guardrail API (`backend/app/services/admin_service.py`):**
   - Mengubah `allow_paid_services` menjadi `true` via UI/API (`PUT /api/v1/admin/settings/allow_paid_services`) ketika `RN_ZERO_COST_POLICY=true` ditolak keras dengan HTTP `400`.
   - Seluruh adapter cloud eksternal (`compute_provider`, `storage_provider`) dan sosial media (`YouTube`, `Instagram`, `Facebook`, `TikTok`) nonaktif / `DRY-RUN` secara default.
2. **Lapisan Pemilihan Cloud (`backend/app/providers/cloud_catalog.py`):**
   - Provider yang mewajibkan kartu kredit atau paket berbayar pada akun baru (`Oracle Cloud Always Free` [verifikasi kartu wajib], `Hugging Face Docker Spaces` [$9/bln PRO], `Fly.io` [butuh kartu pasca trial]) ditandai eksplisit sebagai `requires_credit_card=True` atau `rp0_without_card=False`.
   - Katalog merekomendasikan hanya layanan tanpa kartu kredit: `GitHub Actions Free`, `Render Free Web Service`, `Neon Serverless Postgres Free`, `Supabase Free`, `Backblaze B2 10 GB Free`, dan `Google Drive Personal 15 GB`.
3. **Lapisan Quota Engine & Auto-Pause (`backend/app/services/quota_service.py`):**
   - Memantau real-time `quota_usage_periods` (menit render bulanan, penggunaan storage MB, publikasi harian WIB, dan job concurrent).
   - Memicu peringatan notifikasi `quota_warning` pada ambang `RN_QUOTA_WARN_PCT` (default `80%`) dan otomatis menjeda antrean (`PAUSED_QUOTA` + alert `quota_exhausted`) saat kuota menyentuh batas sehingga **tidak pernah** terjadi eksekusi berlebih atau pemicu tagihan.

---

## 2. Matematika Kuota vs Target Produksi (2 Long + 5 Shorts / Hari)

Target jadwal harian RUANG NALAR adalah:
- **5 Shorts/hari** (`45–60 detik`, `1080x1920 @ 30fps`) -> **150 Shorts / 30 hari**
- **2 Long/hari** (`10–20 menit`, `1920x1080 @ 30fps`) -> **60 Long / 30 hari**

### A. Analisis Waktu Render CPU (Berdasarkan Pengukuran Nyata V3.1)
Berdasarkan hasil eksekusi aktual [`scripts/verify_production_render.py`](scripts/verify_production_render.py) di devbox Linux CPU (`concurrency=4`):
- Durasi output Shorts: **`46,03 detik`** (`1.381 frame` @ `30fps`)
- Waktu render aktual: **`218,33 detik`** (`3,64 menit`) — rasio `~4,74x` waktu nyata video pada CPU tanpa GPU.
- Ukuran file output: **`6,14 MB`** (`6.137.320 bytes`).

Estimasi konservatif kebutuhan komputasi bulanan (`150 Shorts + 60 Long`) menggunakan rasio CPU `~4,7x` (sama dengan `~2–4 vCPU` standard runner gratis `ubuntu-latest`):

| Beban Produksi | Estimasi Waktu / Video | Volume 30 Hari | Total Menit CPU / Bulan | Kesesuaian Free Tier GitHub Actions Privat (`2.000 mnt/bln`) |
|---|---|---|---|---|
| **Shorts (`45–60s`)** | `~3,6 – 5,0 menit` | `150` video | **`~540 – 750 menit/bln`** | **MUAT** (tersisa `1.250+` menit di batas privat `2.000` menit) |
| **Long (`10–20m`)** | `~47 – 95 menit` | `60` video | **`~2.820 – 5.700 menit/bln`** | **MELEBIHI KUOTA** (butuh `>2.000` menit/bln) |
| **Kombinasi Penuh (2 Long + 5 Shorts)** | — | `210` video | **`~3.360 – 6.450 menit/bln`** | **TIDAK CUKUP di Private GH Actions Free** |

> **Keterusterangan Penting:** Sesuai aturan proyek, kami **tidak mengklaim** layanan cloud gratis privat mampu merender `2 Long 10–20 menit/hari` setiap hari tanpa keterbatasan.

### B. Solusi Operasional Rp0 yang Realistis
1. **Shorts di Cloud Gratis + Long di PC/Laptop Lokal (`Opsi Hybrid Rp0`):**
   - Antrekan **5 Shorts/hari** (`~540–750 menit/bulan`) ke `GitHub Actions Free` repo privat (aman jauh di bawah batas `RN_MONTHLY_RENDER_MINUTES_LIMIT=1800` / kuota GitHub `2.000 mnt`).
   - Jalankan **2 Long/hari** menggunakan `python -m backend.app.cloud_worker` di komputer pribadi Anda (listrik/PC sendiri, Rp0 tambahan ke cloud) sambil tetap memantau dan memberi Approval penuh dari **HP Android**.
2. **Repo Publik GitHub Actions (Opsional Hati-hati):**
   - Dokumentasi resmi GitHub (Desember 2026) memberikan menit runner standar `ubuntu-latest` **unlimited** untuk repository **publik** (`timeout-minutes: 360` per job cukup untuk 1 video Long `~47–95 mnt`).
   - **Syarat wajib:** repository publik hanya boleh berisi source code bersih — **dilarang keras** memasukkan file `.env`, audio pribadi, atau database; rahasia hanya disimpan dalam GitHub Encrypted Actions Secrets (`RN_BACKEND_URL`, `RN_WORKER_SECRET`) dan hanya jika Anda nyaman log build workflow bersifat publik.

---

## 3. Analisis Kuota Storage, Upload & Database Gratis

| Komponen | Kapasitas Free Tier | Guardrail Default V3.1 | Estimasi Penggunaan Bulanan | Cara Menjaga Tetap Rp0 |
|---|---|---|---|---|
| **Backblaze B2 Storage** | `10 GB` (`10.240 MB`) permanen | `RN_STORAGE_QUOTA_MB=9500` (`auto-pause`) | `150 Shorts (~6 MB) = ~0,9 GB` + `60 Long (~100–200 MB) = ~6–12 GB` + MP3 VO | Arsipkan MP4 yang sudah dipublish >14 hari ke **Google Drive Personal (`15 GB`)** atau hapus render duplikat via Asset Manager. |
| **Upload MP3 / Aset dari HP** | — | `RN_MAX_UPLOAD_MB=50` (HTTP `413`) | MP3 `20 mnt @ 128 kbps` ≈ `19,2 MB` | Sangat aman di bawah batas `50 MB`. |
| **Neon Serverless Postgres** | `1 GB` DB, `5 GB` egress | Hanya simpan teks/metadata/JSON | `< 50 MB / tahun` (naskah & log teks) | Jauh di bawah `1 GB`; asset media **tidak pernah** disimpan sebagai BLOB database. |
| **Render Free Web Service** | `750 jam/bln` (`1 service = 744 jam/bln`) | 1 web service cukup 24/7 (`< 750 jam`) | `<= 744 jam/bln` | Jalankan hanya **1 instance** web service gratis; gunakan DB Neon agar tidak hilang tiap restart. |
| **Jadwal Publish Harian** | Quota API gratis tiap platform | `RN_DAILY_PUBLISH_LIMIT=14` | `7 slot x 1–2 platform` | Cegah loop tak disengaja dengan batas harian + `max_attempts=2` pada render. |

---

## 4. Kontraktor Kontrol Kuota dari Android (`Admin -> Kuota & Cloud`)

Melalui tab **Admin** di Chrome Android, Anda dapat kapan saja:
- Melihat bar persentase pemakaian Menit Render Bulanan, Storage MB, Job Concurrent, dan Publish Harian.
- Menekan **Jeda Kuota (Pause)** secara manual atau menguji skenario kuota penuh (**Simulasi Kuota Penuh**) lalu memulihkannya (**Pulihkan / Resume Kuota**) setelah arsip aset lama dibersihkan.
- Mengubah nilai `max_concurrent_renders`, `max_upload_mb`, `monthly_render_minutes_limit`, `storage_quota_mb`, `daily_publish_limit`, `render_max_attempts`, `quota_warn_pct`, dan `auto_pause_on_quota` sesuai kuota akun pribadi Anda.
