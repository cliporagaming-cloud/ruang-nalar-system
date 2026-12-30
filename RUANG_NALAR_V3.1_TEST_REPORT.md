# RUANG NALAR SYSTEM V3.1 — TEST REPORT

**Tanggal Pengujian:** 29 Desember 2026  
**Versi Sistem:** `3.1.0` (`Mobile-First Cloud Edition`)  
**Lingkungan Eksekusi:** Linux Devbox (`Python 3.12.16`, `Node.js v22.23.5`, `Vite v5.4.21`, `Remotion 3.0.0`, `imageio-ffmpeg`, `@remotion/compositor ffprobe`, Chromium Headless Android Viewport `390x844`)  
**Kebijakan Uji:** Biaya tambahan **`Rp0`**, mode publikasi **`DRY-RUN` / HTTP Mock** (nol unggahan ke akun media sosial nyata).  
**Klasifikasi Kesiapan:** **`READY FOR CONFIGURATION`**

---

## 1. Perintah Pengujian Terbaru & Hasil Aktual

Seluruh perintah dijalankan ulang setelah perubahan source code V3.1 final (termasuk perbaikan `<title>` PWA di `frontend/index.html` dan rebuild `frontend/dist`):

| # | Perintah Uji | Status | Ringkasan Output Aktual |
|---|---|---|---|
| 1 | `find backend orchestrator scripts tests -name '*.py' -exec .venv/bin/python -m py_compile {} +` | **PASS** | Exit code `0`, seluruh file `.py` bebas syntax error |
| 2 | `.venv/bin/python -m unittest discover -s tests -p 'test_validator.py'` | **PASS** | `Ran 3 tests in 0.007s — OK` |
| 3 | `.venv/bin/python orchestrator/rnctl.py schema-check` | **PASS** | 4 schema JSON valid (`handoff`, `project`, `publishing-metadata`, `scene-plan`) |
| 4 | `.venv/bin/python orchestrator/rnctl.py validate examples/project` | **PASS (Expected Fail)** | Exit code `1` (`Missing voiceover audio file: voiceover.mp3`) — verifikasi negative case sesuai aturan |
| 5 | `cd frontend && npm ci --no-audit --no-fund && npm run build` | **PASS** | `added 67 packages in 2s`, `tsc -b`, `✓ 41 modules transformed`, `dist/assets/index-BloiJnLg.js 233.97 kB`, `✓ built in 1.44s` |
| 6 | `cd engine/remotion && npm ci --no-audit --no-fund && npx tsc --noEmit` | **PASS** | `added 244 packages in 26s`, 0 error TypeScript |
| 7 | `TMPDIR=/dev/shm/rn_tmp .venv/bin/pytest -v --basetemp=/dev/shm/rn_pytest tests/test_validator.py tests/test_adapters_and_analytics.py tests/test_platform_e2e.py tests/test_v3_comprehensive.py tests/test_v31_mobile_cloud.py` | **PASS** | **`22 passed, 0 failed` (`1 warning` Starlette deprecation) dalam `188.24s` (`0:03:08`)** |
| 8 | `TMPDIR=/dev/shm/rn_tmp .venv/bin/python scripts/verify_production_render.py` | **PASS (Portrait 46s Proof)** | `TEST_ASSET_PORTRAIT_46S_VO.mp3` (`46.03s`, `736,905 bytes`), render `RNShort` `1080x1920 @ 30.0 fps`, `46.033333s`, `h264`/`aac`, `6,137,320 bytes`, waktu render `218.33s`, `subtitle_status: ENERGY_ALIGNED`, `scene_asset_linked: true`, `ffmpeg_decode_errors: "none"`, `qc_overall_status: WARNING` (0 FAIL) |
| 9 | Browser Subagent Live Android Viewport (`390x844`, `http://127.0.0.1:8131`) | **PASS** | Verified via `BROWSER_HOST_FACTS` & screenshot `final_step_20.png`: Login, Beranda (`/`), Director (`/director`), Produksi (`/studio`), Render (`/renders`), Drawer menu (`.mobile-drawer`), Admin (`/admin`); `.mobile-nav` 5 tombol tampil (`65px`), `.desktop-nav` tersembunyi, `<link rel="manifest" href="/manifest.webmanifest">`, `0` elemen overflow horizontal, 0 error runtime pasca-login |

---

## 2. Daftar Lengkap 22 Kasus `pytest` (Lulus 22/22)

1. `tests/test_validator.py::ValidatorTests::test_example_reports_missing_audio_not_crash` — **PASS**
2. `tests/test_validator.py::ValidatorTests::test_missing_files_fail` — **PASS**
3. `tests/test_validator.py::ValidatorTests::test_scene_plan_schema` — **PASS**
4. `tests/test_adapters_and_analytics.py::test_spa_serving_and_security_headers` — **PASS**
5. `tests/test_adapters_and_analytics.py::test_all_four_platform_adapters_constraints_and_mocked_live` — **PASS**
6. `tests/test_adapters_and_analytics.py::test_analytics_notifications_redaction_and_workspace_conflicts` — **PASS**
7. `tests/test_platform_e2e.py::test_auth_security_and_session_revocation` — **PASS**
8. `tests/test_platform_e2e.py::test_state_machine_and_approval_invalidation_enforcement` — **PASS**
9. `tests/test_platform_e2e.py::test_scheduler_jakarta_timezone_and_backup_restore` — **PASS**
10. `tests/test_platform_e2e.py::test_publishing_adapters_with_mocks_and_idempotency` — **PASS**
11. `tests/test_platform_e2e.py::test_full_end_to_end_pipeline_with_real_remotion_renders` — **PASS**
12. `tests/test_v3_comprehensive.py::test_migrations_from_empty_and_v2_upgrade_plus_persistence` — **PASS**
13. `tests/test_v3_comprehensive.py::test_rbac_user_permissions_and_zero_cost_guardrails` — **PASS**
14. `tests/test_v3_comprehensive.py::test_spa_deep_routes_and_missing_dist_fallback` — **PASS**
15. `tests/test_v3_comprehensive.py::test_qc_negative_gates_asset_linking_and_v3_states_with_render` — **PASS**
16. `tests/test_v3_comprehensive.py::test_v3_analytics_origin_separation_and_capability_taxonomy` — **PASS**
17. `tests/test_v3_comprehensive.py::test_black_frame_detection_and_decode_check` — **PASS**
18. `tests/test_v31_mobile_cloud.py::test_v31_migration_cloud_catalog_and_pwa_serving` — **PASS**
19. `tests/test_v31_mobile_cloud.py::test_security_login_rate_limit_and_upload_size_quota` — **PASS**
20. `tests/test_v31_mobile_cloud.py::test_render_cancel_retry_limit_and_quota_exhaustion_auto_pause` — **PASS**
21. `tests/test_v31_mobile_cloud.py::test_remote_cloud_worker_protocol_audio_mixing_and_download_real_render` — **PASS**
22. `tests/test_v31_mobile_cloud.py::test_s3_compatible_storage_and_github_dispatch_with_mocks` — **PASS**

---

## 3. Matriks Status Uji Wajib V3.1 (Section 10)

Kategori status mengikuti instruksi persis Section 10: **`PASS`**, **`FAIL`**, **`NOT TESTED`**, dan **`NOT CONFIGURED`**.

| No | Area Pengujian (Section 10) | Status | Bukti Uji Aktual / Alasan Jujur |
|---|---|---|---|
| 1 | Backend tests | **PASS** | `py_compile` exit `0`, `unittest` 3/3 OK, `pytest` 22/22 PASS (`188.24s`). |
| 2 | Database migration tests | **PASS** | Migrasi `001_initial.sql` + `002_v3_enhancements.sql` + `003_v31_cloud_quota.sql` dari DB kosong + upgrade V2->V3.1 + FK clean + persistensi pasca-restart (`test_v3_comprehensive`, `test_v31_mobile_cloud`). Koneksi live Neon Postgres: **NOT CONFIGURED**. |
| 3 | API integration | **PASS** | Seluruh router FastAPI (`91` routes HTTP) diuji via `TestClient` dan server Uvicorn live pada `127.0.0.1:8131`. |
| 4 | Authentication | **PASS** | PBKDF2-SHA256, 4 role RBAC (`owner`, `admin`, `editor`, `viewer`), pencabutan sesi, sliding-window login rate limit HTTP `429` (`test_security_login_rate_limit_and_upload_size_quota`), constant-time `X-RN-Worker-Secret`. |
| 5 | Frontend build | **PASS** | `npm ci` (`67` paket) + `tsc -b` + `vite build` (`41` modul, `1.44s`), output bersih ke `frontend/dist/`. |
| 6 | Android responsive tests | **PASS** | Chromium headless live di viewport Android `390x844` atas 6 route/drawer (`.mobile-nav` `65px`, `.desktop-nav` tersembunyi, `0` overflow horizontal) + `manifest.webmanifest`/`sw.js` HTTP `200`. Uji instalasi PWA di perangkat Android fisik via HTTPS: **NOT TESTED**. |
| 7 | Mobile upload | **PASS** | Upload aset & MP3 (`POST /api/v1/assets/upload`, `POST /api/v1/content/{id}/audio/upload`) + chunked guard HTTP `413` melebihi `RN_MAX_UPLOAD_MB`. |
| 8 | Job queue | **PASS** | Antrean `render_jobs` & `publishing_jobs` dengan transisi status, `PAUSED_QUOTA`, concurrency guard (`429`), dan klaim atomik worker. |
| 9 | Worker execution | **PASS** | `backend/app/worker.py` (lokal) & `backend/app/cloud_worker.py` (protokol pull/claim/progress/complete/fail over HTTP dengan render nyata Remotion) **PASS**. Eksekusi live di GitHub Actions runner jarak jauh: **NOT CONFIGURED**. |
| 10 | Shorts rendering | **PASS** | `RNShort` `1080x1920 @ 30fps` H.264/AAC: render end-to-end singkat (`pytest`) + render produksi **`46,03 detik`** (`218,33s`, `6,13 MB`, `ffmpeg_decode_errors="none"`) via `scripts/verify_production_render.py`. |
| 11 | Long rendering | **PASS (Short Sample)** / **NOT TESTED (10–20m Kontinyu)** | `RNLong` `1920x1080 @ 30fps` render nyata singkat **PASS** di `test_platform_e2e` & `test_v3_comprehensive`. Render penuh `10–20 menit` kontinyu berstatus **NOT TESTED** (~47–95 mnt estimasi CPU devbox/runner gratis). |
| 12 | Audio synchronization | **PASS** | Inspeksi durasi/stream MP3 `ffprobe`, deteksi corrupt, normalisasi EBU R128, serta audio mixing 2-track (`bgMusicFile`, `voiceGain`, `bgMusicGain`) teruji dalam render MP4 nyata (`test_remote_cloud_worker_protocol_audio_mixing_and_download_real_render`). |
| 13 | Subtitle synchronization | **PASS** | Alignment subtitle berbasis akustik FFmpeg `silencedetect` (`ENERGY_ALIGNED`) tersinkron dengan audio MP3 aktual pada render 46 detik maupun E2E. |
| 14 | QC | **PASS** | Content QC (termasuk blokir Nara 3D, CTA wajib Shorts, comment CTA Long), Audio QC, Video QC (`blackdetect`, `_verify_mp4_decode`), Metadata QC, missing asset check, & publishing eligibility. `FAIL` terbukti memblokir Approval. |
| 15 | Approval lock | **PASS** | Backend SHA-256 `current_version_hash` invalidation lock; mengedit script/aset/metadata/mix otomatis membatalkan approval. |
| 16 | Scheduler | **PASS (Unit & Restart)** / **NOT TESTED (7/hari Load)** | Slot `Asia/Jakarta`, anti-duplikasi, revalidasi approval, pemulihan pasca-restart **PASS**. Benchmark throughput berkelanjutan `2 Long + 5 Shorts / hari`: **NOT TESTED**. |
| 17 | Retry | **PASS** | Bounded retry render (`max_attempts=2`, gagal pada attempt ke-2 ditolak retry ulang -> **PASS**) & retry terbatas publishing job. |
| 18 | Cancellation | **PASS** | `POST /api/v1/renders/{job_id}/cancel` membatalkan job `QUEUED`/`RUNNING` menjadi `CANCELLED` & mencatat `cancel_requested`. |
| 19 | Quota exhaustion simulation | **PASS** | `POST /api/v1/quota/simulate`, alert `quota_warning` (`>=80%`), auto-pause (`PAUSED_QUOTA`, `quota_exhausted`), `POST /api/v1/quota/resume`, penolakan upload/storage melebihi kuota, dan penolakan `allow_paid_services=true`. |
| 20 | Storage | **PASS (Lokal & S3 Mock)** / **NOT CONFIGURED (B2/Drive Live)** | `LocalStorageProvider` live **PASS**; `S3CompatibleStorageProvider` AWS SigV4 lulus uji `httpx.MockTransport`. Koneksi live Backblaze B2 & Google Drive runtime backend: **NOT CONFIGURED**. |
| 21 | Download | **PASS** | `GET /api/v1/assets/{asset_id}/file?download=true` mengembalikan `Content-Disposition: attachment` dan stream MP4 valid (`test_v31_mobile_cloud`). |
| 22 | Publishing DRY-RUN | **PASS** / **NOT CONFIGURED (Live OAuth)** | `YouTube`, `Instagram`, `Facebook`, `TikTok` dalam mode `DRY-RUN` & HTTP mock lengkap (`test_adapters_and_analytics`, `test_platform_e2e`) **PASS**. Publikasi ke akun sosial media sungguhan: **NOT CONFIGURED**. |
| 23 | Security | **PASS** | RBAC 4 role, PBKDF2-SHA256, rate limit `15/menit`, worker secret constant-time, chunked HTTP `413`, CSP & `Permissions-Policy`, redaksi secret di log/backup, zero-cost policy lock. |
| 24 | End-to-end workflow | **PASS** | Alur lengkap Topic -> Draft -> MP3 -> Align -> Scene Plan -> Audio Mix -> Render MP4 -> QC -> Approval -> DRY-RUN Publish -> Analytics + Backup/Restore lulus otomatis. |
| 25 | Integrasi Eksternal Opsional & Docker | **NOT CONFIGURED** / **NOT TESTED** | OAuth `YouTube/Instagram/Facebook/TikTok`, `Google Workspace` OAuth, `Telegram Bot`, `Neon`, `Backblaze B2`, `GitHub Actions` runner live: **NOT CONFIGURED**. Container `docker compose up` di VM (`Docker 29.10.0` terdeteksi): **NOT TESTED** (`.env` tidak dibuat di source tree). |

---

## 4. Kesimpulan Pengujian

- **Total Kegagalan Otomatis (`FAIL`):** **`0`** (dari 22 pytest + 3 unittest + TypeScript/Vite build + 46s Portrait render + Android Chromium `390x844`).
- **Kejujuran Status:** Sistem dinyatakan **`READY FOR CONFIGURATION`**, **bukan** `PRODUCTION READY`, karena kredensial cloud/OAuth eksternal masih **NOT CONFIGURED** dan render kontinyu Long `10–20 menit` serta load harian 7 video/hari masih **NOT TESTED** pada infrastruktur produksi final.
