# Backup & Restore Guide — RUANG NALAR SYSTEM V3.0

## 1. What Backups Include
Each backup archive (`data/backups/ruang_nalar_backup_<TIMESTAMP>.zip`) contains:
1. `ruang_nalar.db`: Consistent online SQLite snapshot captured via `sqlite3.Connection.backup()`, ensuring WAL transactions and schema migrations (`001_initial`, `002_v3_enhancements`) are cleanly included.
2. `config_redacted.json`: System settings, integration status metadata (with all secrets redacted), and media asset inventory (`asset_id`, `sha256`, `storage_path`).

> **Note:** Large MP4/MP3/PNG files live in `data/media/`, `data/covers/`, and `data/renders/` rather than inside SQLite blobs. Keep a filesystem/Drive copy of `data/media/` alongside database backups.

## 2. Creating & Verifying Backups
- **UI:** **Admin -> Backup & Recovery -> Buat Backup Sekarang**.
- **API:** `POST /api/v1/admin/backups` followed by `POST /api/v1/admin/backups/{id}/verify`.
- Verification checks ZIP integrity (`testzip()`), presence of `ruang_nalar.db` & `config_redacted.json`, and SHA-256 checksum match.
- Retention defaults to `10` newest archives (`backup_retention_count` setting).

## 3. Restore Procedure
1. Stop `uvicorn` and `backend.app.worker` (recommended for clean file replacement) or invoke `POST /api/v1/admin/backups/{id}/restore` from Admin UI.
2. Before overwriting `data/ruang_nalar.db`, the restore routine verifies the archive and runs `PRAGMA integrity_check` on the extracted SQLite database.
3. Restart `backend` and `worker`. On startup, `recover_interrupted_jobs()` resets any interrupted `RUNNING` render jobs back to `QUEUED` and flags interrupted `RUNNING` publish jobs for human inspection so duplicate live uploads never occur.
