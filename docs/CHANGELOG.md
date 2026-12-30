# CHANGELOG — RUANG NALAR SYSTEM

Seluruh perubahan tercatat di bawah mengikuti evolusi proyek **RUANG NALAR SYSTEM** (`ruangnalar.id`) dengan kebijakan **biaya tambahan Rp0**, **2D faceless motion graphics**, dan **Human Approval wajib** sebelum publikasi.

---

## [3.1.0] — Mobile-First Cloud Edition (Rp0 Guardrails & Android PWA)

### Infrastruktur Cloud Rp0 & Abstraksi Provider
- **Verified Cloud Catalog (`backend/app/providers/cloud_catalog.py`):** Dokumentasi katalog terverifikasi Desember 2026 tanpa kartu kredit (`GitHub Actions Free`, `Render Free Web Service`, `Neon Serverless Postgres Free`, `Supabase Free`, `Backblaze B2 10 GB Free`, `Google Drive Personal`) dan penandaan provider wajib kartu/berbayar (`Oracle Cloud Always Free` [card verification required], `Hugging Face Docker Spaces` [PRO $9/mo], `Fly.io` [trial/card]).
- **Storage & Compute Adapters (`backend/app/providers/storage.py`, `backend/app/providers/compute.py`):** Abstraksi storage lokal (`LocalStorageProvider`) vs S3-compatible AWS SigV4 stdlib (`S3CompatibleStorageProvider`), serta `GitHubActionsDispatcher` (`workflow_dispatch` gratis).
- **Database Migration `003_v31_cloud_quota.sql`:** Penambahan status `PAUSED_QUOTA`, kontrol pembatalan/retry/worker mode (`worker_mode`, `worker_id`, `attempts`, `max_attempts`, `cancel_requested`, `heartbeat_at`), tabel `cloud_workers` dan `quota_usage_periods`, kolom `storage_backend`/`storage_key` pada `assets`, serta seed integrasi `cloud_storage_s3` dan `cloud_worker_github`.

### Quota Engine, Keamanan & Kontrol Worker
- **Quota & Auto-Pause (`backend/app/services/quota_service.py`):** Batas upload (`RN_MAX_UPLOAD_MB`), kuota storage (`RN_STORAGE_QUOTA_MB`), kuota menit render bulanan (`RN_MONTHLY_RENDER_MINUTES_LIMIT`), batas job concurrent (`RN_MAX_CONCURRENT_RENDERS`), kuota publikasi harian (`RN_DAILY_PUBLISH_LIMIT`), peringatan ambang `RN_QUOTA_WARN_PCT` (`quota_warning`), dan penghentian otomatis (`PAUSED_QUOTA` + `quota_exhausted`) beserta simulasi/pause/resume.
- **Keamanan (`backend/app/security.py`, `backend/app/deps.py`, `backend/app/main.py`):** Sliding-window login rate limiting (`RN_LOGIN_RATE_LIMIT_PER_MIN`), verifikasi constant-time worker secret (`X-RN-Worker-Secret`), chunked upload size enforcement HTTP `413`, serta CSP & `Permissions-Policy` header.
- **Remote Cloud Worker & Download (`backend/app/cloud_worker.py`, `.github/workflows/cloud-render-worker.yml`, `routers/api.py`):** Protokol worker pull/claim (`heartbeat`, `claim-render`, `progress`, `complete`, `fail`), `cancel`/`retry` render job, endpoint `GET /api/v1/assets/{id}/file?download=true`, serta **2-track audio mixing** (`bgMusicFile`, `voiceGain`, `bgMusicGain`) pada `RNLong`/`RNShort`.

### Android-First PWA & Pengujian V3.1
- **PWA & UI Mobile (`frontend/public/manifest.webmanifest`, `frontend/public/sw.js`, `frontend/src/`):** Bottom navigation 5 tombol, drawer menu, `RenderCenterView`, kontrol audio mixing & selector worker pada `StudioView`, manajemen batas kuota & katalog cloud di `AdminView`, serta verifikasi live headless Chromium Android `390x844`.
- **Automated Tests & Docs:** Penambahan `tests/test_v31_mobile_cloud.py` (total `22 passed` pytest + `3/3` unittest + proof Portrait `46.03s`), serta 5 panduan V3.1 (`SETUP_ANDROID`, `CLOUD_CONFIGURATION`, `TEST_REPORT`, `QUOTA_AND_COST_REPORT`, `USER_GUIDE`).

---

## [3.0.0] — V3.0 FINAL Complete Build & Remediation

### Perbaikan Audit V2.0 (Root-Cause Remediation)
- **FFmpeg Binary Resolution & QC Integrity (`orchestrator/qc_checks.py`, `backend/app/services/qc_service.py`):**
  - Mengatasi bug compositor FFmpeg Remotion yang tidak mendukung filter `blackdetect` maupun `-f null -` (`wrapped_avframe` exit code 8). Mengubah prioritas resolusi ke: environment override -> OS PATH -> `imageio_ffmpeg` (`ffmpeg` v9.0.2 dengan `blackdetect=True`, `silencedetect=True`, decode penuh `rc=0`) -> Remotion compositor (khusus `ffprobe` / fallback).
  - Menambahkan verifikasi integritas stream penuh `_verify_mp4_decode` dan QC `Video/Audio Codec & Stream`, `Project asset integrity`, `Long comment CTA`, serta `Publishing eligibility`.
- **Enforce Mandatory Shorts CTA (`backend/app/services/content_service.py`):**
  - Menghapus penimpaan diam-diam `cta_text` di `save_script_revision` agar pelanggaran CTA Shorts (`Pembahasan lengkapnya ada di link pin komentar. Klik link yang sudah kami sematkan di komentar.`) benar-benar terdeteksi sebagai `FAIL` pada QC gate.
- **SPA Serving & Deep Routing (`backend/app/main.py`, `frontend/src/App.tsx`, `Dockerfile.backend`):**
  - Menghapus perilaku HTTP 404 pada `/`; ketika `frontend/dist/` belum tersedia, `/` mengembalikan HTTP `503` berisi instruksi `cd frontend && npm ci && npm run build`.
  - Menambahkan URL-backed SPA routing (`/director`, `/studio`, `/approval`, `/publish`, `/assets`, `/analytics`, `/admin`) dengan `history.pushState` dan `popstate`.
  - Menghapus fallback `|| true` yang menyembunyikan kegagalan build pada `Dockerfile.backend`.

### Penambahan Fitur & Integrasi V3.0
- **Database Migration V2 -> V3 & RBAC (`backend/app/db/migrations/002_v3_enhancements.sql`, `database.py`, `deps.py`, `admin_service.py`, `routers/api.py`):**
  - Migrasi aman terhadap SQLite FK (`PRAGMA foreign_keys = OFF` per transaksi + `PRAGMA foreign_key_check`), perluasan peran ke 4 level (`owner`, `admin`, `editor`, `viewer`), endpoint manajemen pengguna `/api/v1/admin/users`, serta kolom `cover_brief_json`, `ctr_pct`, dan `data_origin`.
- **State Machine & Approval Lock (`backend/app/state_machine.py`, `approval_service.py`, `schemas/project.schema.json`):**
  - Mendukung status `DRAFT`, `PROCESSING`, `PENDING_APPROVAL` selain state granular V2.0. Approval lock wajib memverifikasi hasil QC non-FAIL dan keberadaan file MP4 di disk.
- **Content Director Offline Rp0 & Asset Library Linking (`content_service.py`, `asset_service.py`, `render_service.py`, `engine/remotion/src/`):**
  - Menambahkan asisten ide topik offline Rp0 (`/api/v1/topics/suggest`), generator draft naskah Long Bahasa Indonesia (`/api/v1/content/{id}/scripts/generate-draft`), `cover_brief_json`, serta penautan aset visual (`/api/v1/content/{id}/assets/link`).
  - Memperluas `engine/remotion/src/components/SceneRenderer.tsx` & `render_service.py` untuk staging aman aset visual dari Asset Library ke `public/render_staging/` dengan cleanup di `finally` dan konfigurasi `--concurrency` / timeout.
- **Analytics Origin Separation & Publishing Capability Taxonomy (`analytics_service.py`, `publishing/adapters/*.py`):**
  - Memisahkan tegas metrik `REAL_OBSERVED`, `SIMULATED_DRY_RUN`, dan daftar metrik tak tersedia; menambah laporan harian (14 hari WIB), mingguan, perbandingan platform, serta performa per konten.
  - Setiap adapter (`youtube`, `instagram`, `facebook`, `tiktok`) melaporkan kapabilitas terpisah: `implemented_in_system`, `requires_oauth_credentials`, `platform_api_limitations`, dan `manual_only_tasks`.
- **Pengujian & Dokumentasi Final:**
  - Penambahan `tests/test_v3_comprehensive.py` (6 suite test baru), `scripts/verify_production_render.py` (pembuktian render Portrait `46.03s` `1080x1920 @ 30fps`), `RUANG_NALAR_QUICK_START.md`, `RUANG_NALAR_MANUAL_TEST_CHECKLIST.md`, `RUANG_NALAR_FINAL_AUDIT_REPORT.md`, dan pembaruan dokumen operasional.

---

## [2.0.0] — Integrated Modular Monolith & Platform Foundation

- Membangun arsitektur terintegrasi FastAPI + SQLite + Background Worker + React Vite TypeScript (Android-first UI) + Remotion 2D compositions (`RNLong` 16:9, `RNShort` 9:16).
- Mengimplementasikan 16 modul inti: Auth/PBKDF2-SHA256, Content Director, Long & Shorts pipeline, Audio alignment berbasis `silencedetect`, Metadata & Cover PNG generator, Automatic QC Engine, Human Approval invalidation via SHA-256 `current_version_hash`, Scheduler `Asia/Jakarta` (7 slot/hari), Modular DRY-RUN publishing adapters, Backup & Restore terverifikasi checksum.

---

## [1.0.0] — Starter Specification & Schema Foundation

- Berkas spesifikasi awal `SOURCE_SELECTION.json`, skills (`RUANG-NALAR-CONTENT-DIRECTOR.md`, `RUANG-NALAR-LONG.md`, `RUANG-NALAR-SHORTS.md`), JSON schemas, validator CLI awal (`orchestrator/rnctl.py`), starter Remotion, dan workbook `RUANG_NALAR_Content_Control_Center.xlsx`.
