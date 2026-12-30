# RUANG NALAR SYSTEM V3.1 — KONFIGURASI INFRASTRUKTUR CLOUD (Rp0 / TANPA KARTU)

Dokumen ini merinci seluruh abstraksi cloud V3.1, evaluasi penyedia gratis berdasarkan dokumentasi resmi Desember 2026, serta langkah konfigurasi variabel lingkungan tanpa kartu kredit, tanpa billing aktif, dan tanpa auto-upgrade berbayar.

> **Status Konfigurasi Saat Ini:** Abstraksi storage S3 SigV4 (`backend/app/providers/storage.py`), dispatcher GitHub Actions (`backend/app/providers/compute.py`), worker pull/claim (`backend/app/cloud_worker.py`), dan workflow `.github/workflows/cloud-render-worker.yml` **sudah terimplementasi dan teruji via mock/lokal**. Eksekusi live terhadap layanan eksternal berstatus **`NOT CONFIGURED`** hingga Anda mengisi kredensial akun gratis pribadi.

---

## 1. Evaluasi Resmi Layanan Cloud Rp0 (Desember 2026)

Sumber kebenaran katalog tersimpan dalam kode di [`backend/app/providers/cloud_catalog.py`](backend/app/providers/cloud_catalog.py) dan dapat dilihat langsung melalui tab **Admin** di dashboard (`GET /api/v1/cloud/providers`):

| ID Provider | Peran | Kartu Kredit? | Status Rp0 | Batas Gratis Resmi (Des 2026) | Penilaian & Catatan V3.1 |
|---|---|---|---|---|---|
| `github_actions_runner` | Cloud Render Worker | **Tidak** | **LAYAK (Shorts)** / **TERBATAS (Long)** | Repo privat: `2.000 mnt/bln` (budget cap `$0` default). Repo publik: unlimited runner `ubuntu-latest` (`2–4 vCPU`, `7–16 GB RAM`, maks `360 mnt/job`). | Shorts 45–60s (`~3–6 mnt/render`) aman. Video Long 10–20m (`~47–95 mnt/render` CPU) melebihi kuota repo privat bila 2 Long/hari. |
| `render_web_free` | Backend API + PWA Host | **Tidak** | **LAYAK (API & UI)** | `750 jam/bln`, sleep setelah `15 mnt` idle, disk ephemeral. *Render Free Postgres kadaluwarsa 30 hari.* | Cocok untuk hosting FastAPI & PWA HTTPS Android. **Dilarang** render video berat di web tier maupun menyimpan media/DB jangka panjang di disk ephemeral. |
| `neon_postgres_free` | Database Kanonis | **Tidak** | **LAYAK (Permanen)** | `1 GB` storage/project, `5 GB` egress/project, plan `$0` permanen. | Pasangan ideal Render Free karena tidak hangus setelah 30 hari. Simpan metadata, queue, audit, dan auth saja (bukan file MP4). |
| `supabase_free` | Alternatif DB Postgres | **Tidak** | **CADANGAN** | `500 MB` DB, 2 proyek aktif, pause jika idle >7 hari. | Opsi cadangan jika tidak memakai Neon; perlu ping berkala agar tidak auto-pause. |
| `backblaze_b2_free` | Object Storage (MP3/MP4/PNG) | **Tidak** | **LAYAK** | `10 GB` gratis permanen, egress gratis `3x` rata-rata data tersimpan, `2.500` download API/hari. | Kompatibel penuh dengan `S3CompatibleStorageProvider` (AWS SigV4 murni tanpa SDK berbayar). |
| `google_drive_personal` | Arsip & Control Center | **Tidak** | **LAYAK (Arsip)** | `15 GB` (berbagi dengan Gmail/Photos). | Sesuai untuk arsip output MP4 lama agar Backblaze B2 `10 GB` tetap lega & sinkronisasi Workbook Control Center. |
| `railway_free` | Hosting Alternatif | **Tidak** | **TIDAK DISARANKAN UNTUK RENDER** | Kredit gratis `$5/bulan` (service sleep saat habis). | API ringan aman, namun worker CPU akan menguras kredit `$5` sangat cepat. |
| `oracle_cloud_always_free` | Cloud VM ARM | **YA (Wajib Kartu)** | **DITOLAK KEBIJAKAN** | Up to 4 Ampere A1 OCPUs / 24 GB RAM. | Meskipun Always Free besar, verifikasi akun mewajibkan kartu kredit/debit (`requires_credit_card=True`). |
| `huggingface_spaces` | Docker Hosting | Tidak / Pro | **DITOLAK (Docker)** | Static HTML/CSS/JS gratis; **Docker/Gradio CPU Space wajib PRO `$9/bln`** untuk akun baru (2026). | Hanya berguna untuk frontend statis, tidak dapat menjalankan backend Docker/FFmpeg gratis di akun baru. |
| `fly_io_free` | App Hosting | **YA (Pasca Trial)** | **DITOLAK KEBIJAKAN** | Trial `$1 / 7 hari` (auto-stop 5 mnt) tanpa kartu; plan bulanan butuh kartu. | Tidak menyediakan tier permanen Rp0 tanpa kartu kredit. |

---

## 2. Arsitektur Integrasi Backend <-> Cloud Worker

Komponen [`backend/app/cloud_worker.py`](backend/app/cloud_worker.py) berkomunikasi lewat HTTPS menggunakan header otentikasi `X-RN-Worker-Secret` (dicek dengan perbandingan *constant-time* `hmac.compare_digest` pada backend):

1. Android / UI menekan tombol render (mode `local`, `cloud_pull`, atau `github_actions`).
2. Jika `trigger_cloud=true` dan `RN_GITHUB_ACTIONS_REPO` + `RN_GITHUB_ACTIONS_TOKEN` terisi, `GitHubActionsDispatcher` memanggil GitHub API `workflow_dispatch` untuk menjalankan [`.github/workflows/cloud-render-worker.yml`](.github/workflows/cloud-render-worker.yml).
3. Worker remote menjalankan `python -m backend.app.cloud_worker --once`:
   - `POST /api/v1/worker/heartbeat` — mendaftarkan status worker.
   - `POST /api/v1/worker/claim-render` — mengambil 1 job `QUEUED` secara atomik (hanya jika tidak dibatalkan & kuota tersedia).
   - Mengunduh scene plan, aset visual Asset Library, VO MP3, & optional background music via `/api/v1/assets/{asset_id}/file`.
   - Menjalankan `npx remotion render` (`RNShort` atau `RNLong`), mengirim progres ke `POST /api/v1/worker/render/{job_id}/progress` (dan membatalkan jika `cancel_requested=true`).
   - Mengunggah MP4 hasil & data probe `ffprobe` ke `POST /api/v1/worker/render/{job_id}/complete` (atau `fail` untuk retry terbatas `max_attempts`).

---

## 3. Daftar Variabel Environment V3.1 (`.env`)

Gunakan `.env.example` sebagai templat. **Jangan pernah melakukan commit file `.env`.**

### Inti, Database & Kebijakan Biaya
| Variabel | Default V3.1 | Fungsi |
|---|---|---|
| `RN_ZERO_COST_POLICY` | `true` | Memaksa kebijakan Rp0 sistem; memblokir pengubahan ke layanan berbayar. |
| `RN_ALLOW_PAID_SERVICES` | `false` | Ditolak keras (`400 Bad Request`) di API jika diset `true` saat zero-cost aktif. |
| `RN_DATABASE_URL` | `""` | Kosongkan untuk SQLite WAL lokal (`data/ruang_nalar.db`). Isi connection string Neon Postgres (`postgresql://...`) untuk deployment cloud persisten. |
| `RN_COOKIE_SECURE` | `false` | Set `true` bila diakses via HTTPS (Render Free / reverse proxy). |
| `RN_LOGIN_RATE_LIMIT_PER_MIN` | `15` | Batas percobaan login per IP per menit (HTTP `429`). |

### Storage & Cloud Worker
| Variabel | Default V3.1 | Fungsi |
|---|---|---|
| `RN_STORAGE_PROVIDER` | `local` | Pilih `local` atau `s3` (Backblaze B2 S3-compatible). |
| `RN_S3_ENDPOINT_URL` | `""` | Endpoint S3 Backblaze B2, contoh `https://s3.us-west-004.backblazeb2.com`. |
| `RN_S3_REGION` | `us-west-004` | Region bucket S3 Anda. |
| `RN_S3_BUCKET` | `""` | Nama bucket Backblaze B2. |
| `RN_S3_ACCESS_KEY_ID` | `""` | Key ID Backblaze B2 (App Key dengan akses minimal ke 1 bucket). |
| `RN_S3_SECRET_ACCESS_KEY` | `""` | Application Key rahasia Backblaze B2. |
| `RN_COMPUTE_PROVIDER` | `local` | Pilih `local`, `cloud_pull`, atau `github_actions`. |
| `RN_WORKER_SECRET` | `""` *(isi di `.env`)* | Rahasia bersama antara Backend API (`X-RN-Worker-Secret`), `cloud_worker.py`, dan GitHub Actions Secret `RN_WORKER_SECRET`. |
| `RN_GITHUB_ACTIONS_REPO` | `""` | Format `owner/repo` untuk dispatch workflow cloud worker. |
| `RN_GITHUB_ACTIONS_WORKFLOW` | `cloud-render-worker.yml` | Nama file workflow di `.github/workflows/`. |
| `RN_GITHUB_ACTIONS_REF` | `main` | Branch tempat workflow berada. |
| `RN_GITHUB_ACTIONS_TOKEN` | `""` | Fine-grained GitHub PAT berizin hanya `Actions: Read and write` pada repo target. |

### Kuota & Guardrail Otomatis
| Variabel | Default V3.1 | Fungsi |
|---|---|---|
| `RN_MAX_CONCURRENT_RENDERS` | `1` | Batas maksimum render berjalan serentak (HTTP `429` saat melebihi). |
| `RN_MAX_UPLOAD_MB` | `50` | Batas ukuran file per upload MP3/aset (HTTP `413 Payload Too Large`). |
| `RN_MONTHLY_RENDER_MINUTES_LIMIT` | `1800` | Batas menit render bulanan sebelum auto-pause (`PAUSED_QUOTA`, aman di bawah `2.000` mnt private GH Actions). |
| `RN_STORAGE_QUOTA_MB` | `9500` | Batas total penyimpanan (menjaga aman di bawah limit `10 GB` Backblaze B2). |
| `RN_DAILY_PUBLISH_LIMIT` | `14` | Batas entri job publish per hari (WIB). |
| `RN_RENDER_MAX_ATTEMPTS` | `2` | Batas retry otomatis saat render gagal. |
| `RN_QUOTA_WARN_PCT` | `80` | Ambang persentase pemakaian untuk memicu notifikasi `quota_warning`. |
| `RN_AUTO_PAUSE_ON_QUOTA` | `true` | Menghentikan antrean otomatis ketika kuota penuh. |

---

## 4. Langkah Mengaktifkan GitHub Actions Worker (Opsional, Gratis)

1. Buat repository **privat** atau hubungkan repository bersih (`owner/ruang-nalar-system` tanpa `.env`/DB/media pribadi).
2. Pastikan akun GitHub Personal memiliki **Spending limit Actions & Packages = `$0`** (bawaan akun gratis tanpa kartu kredit).
3. Pada **Settings -> Secrets and variables -> Actions**, tambahkan dua Repository Secrets:
   - `RN_BACKEND_URL`: URL HTTPS publik backend Anda (misalnya Render Free Web Service).
   - `RN_WORKER_SECRET`: Sama persis dengan nilai `RN_WORKER_SECRET` di `.env` backend.
4. Pada backend `.env`, set `RN_COMPUTE_PROVIDER=github_actions`, `RN_GITHUB_ACTIONS_REPO=owner/repo`, dan `RN_GITHUB_ACTIONS_TOKEN=<fine-grained PAT>`.
5. Uji dari menu **Admin -> Integrasi** atau jalankan **Workflow Dispatch** manual dari repo GitHub Actions.
6. **Catatan Penting Database Neon (`RN_DATABASE_URL`):** Saat memakai Render Free Web Service, disk lokal terhapus tiap restart/sleep; oleh karena itu pastikan `RN_DATABASE_URL` diarahkan ke **Neon Postgres Free** pada deployment produksi cloud dan lakukan verifikasi skema (`backend/app/db/migrations/`) sebelum memproduksi video nyata. *(Saat ini modul runtime backend aktif menggunakan SQLite WAL teruji penuh dan adapter `get_database_backend_info`; sinkronisasi end-to-end live pada Neon Postgres berstatus `NOT CONFIGURED`.)*
