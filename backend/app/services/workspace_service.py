from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path
from typing import Any

import openpyxl

from ..config import Settings
from ..db.database import utc_now_iso
from .audit_service import record_audit
from .content_service import create_content_item_direct


def export_control_center_bundle(conn: sqlite3.Connection, settings: Settings, actor: str = "owner") -> dict[str, Any]:
    """Export canonical database state into CSVs and a synced copy of RUANG_NALAR_Content_Control_Center.xlsx."""
    settings.ensure_dirs()
    ts = utc_now_iso().replace(":", "-").replace(".", "-")
    export_dir = settings.exports_dir / f"control_center_{ts}"
    export_dir.mkdir(parents=True, exist_ok=True)

    items = [dict(r) for r in conn.execute("SELECT * FROM content_items ORDER BY created_at DESC").fetchall()]
    assets = [dict(r) for r in conn.execute("SELECT * FROM assets ORDER BY created_at DESC").fetchall()]
    pub_jobs = [
        dict(r)
        for r in conn.execute(
            "SELECT pj.*, pm.title AS platform_title FROM publish_jobs pj "
            "LEFT JOIN platform_metadata pm ON pj.content_id = pm.content_id AND pj.platform = pm.platform "
            "ORDER BY pj.id DESC"
        ).fetchall()
    ]

    cal_csv = export_dir / "content_calendar.csv"
    with cal_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "Content ID", "Tanggal", "Format", "Judul / Topik", "Pilar",
            "Status Produksi", "Slot WIB", "VO MP3", "Video Final", "QC", "Status Publikasi", "Catatan"
        ])
        for it in items:
            w.writerow([
                it["content_id"],
                it["created_at"][:10],
                "Long" if it["format"] == "long" else "Short",
                it["title"],
                it["pillar"],
                it["state"],
                it["scheduled_for"] or "",
                "ADA" if it["actual_audio_duration_seconds"] else "BELUM",
                "ADA" if it["actual_video_duration_seconds"] else "BELUM",
                it["qc_status"],
                it["state"] if it["state"] in {"SCHEDULED", "PUBLISHED"} else "BELUM DIJADWALKAN",
                f"canonical_hash={it['current_version_hash'][:12]}",
            ])

    asset_csv = export_dir / "asset_tracker.csv"
    with asset_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Content ID", "Jenis Aset", "Nama File", "Status", "Lokasi / Link Drive", "Tanggal Upload", "Catatan"])
        for a in assets:
            w.writerow([
                "",
                a["category"],
                a["filename"],
                "HILANG" if a["is_missing"] else "SUDAH DIUPLOAD",
                a["storage_path"],
                a["created_at"][:10],
                a["sha256"][:16],
            ])

    # Export updated Excel workbook copy (preserving canonical template without overwriting source template)
    template_xlsx = settings.repo_root / "control-center" / "RUANG_NALAR_Content_Control_Center.xlsx"
    out_xlsx = export_dir / "RUANG_NALAR_Content_Control_Center_SYNCED.xlsx"
    if template_xlsx.exists():
        wb = openpyxl.load_workbook(template_xlsx)
        if "CONTENT CALENDAR" in wb.sheetnames:
            ws = wb["CONTENT CALENDAR"]
            for idx, it in enumerate(items[:190], start=2):
                ws.cell(idx, 1, it["content_id"])
                ws.cell(idx, 2, it["created_at"][:10])
                ws.cell(idx, 3, "Long" if it["format"] == "long" else "Short")
                ws.cell(idx, 4, it["title"])
                ws.cell(idx, 5, it["pillar"])
                ws.cell(idx, 6, it["state"])
                ws.cell(idx, 7, it["scheduled_for"] or "")
                ws.cell(idx, 8, "ADA" if it["actual_audio_duration_seconds"] else "BELUM")
                ws.cell(idx, 9, "ADA" if it["actual_video_duration_seconds"] else "BELUM")
                ws.cell(idx, 10, it["qc_status"])
                ws.cell(idx, 11, "TERBIT" if it["state"] == "PUBLISHED" else ("TERJADWAL" if it["state"] == "SCHEDULED" else "BELUM DIJADWALKAN"))
        if "PUBLISH LOG" in wb.sheetnames:
            ws_p = wb["PUBLISH LOG"]
            for idx, pj in enumerate(pub_jobs[:190], start=2):
                ws_p.cell(idx, 1, pj["content_id"])
                ws_p.cell(idx, 2, (pj["scheduled_at_jakarta"] or "")[:16])
                ws_p.cell(idx, 3, pj["platform"].capitalize())
                ws_p.cell(idx, 4, pj.get("platform_title") or "")
                ws_p.cell(idx, 5, pj.get("platform_post_url") or "")
                ws_p.cell(idx, 6, pj["status"])
        wb.save(out_xlsx)

    now = utc_now_iso()
    conn.execute(
        "INSERT INTO workspace_sync_logs (direction, target_format, records_count, conflicts_json, file_path, created_at) "
        "VALUES ('EXPORT', 'xlsx_csv', ?, '[]', ?, ?)",
        (len(items), str(out_xlsx if out_xlsx.exists() else cal_csv), now),
    )
    record_audit(conn, actor, "WORKSPACE_EXPORTED", "workspace", ts, {"items": len(items), "dir": str(export_dir)})
    return {
        "export_dir": str(export_dir),
        "calendar_csv": str(cal_csv),
        "asset_csv": str(asset_csv),
        "xlsx_path": str(out_xlsx) if out_xlsx.exists() else None,
        "records_exported": len(items),
    }


def import_calendar_csv_rows(
    conn: sqlite3.Connection,
    csv_text: str,
    conflict_policy: str = "db_wins",
    actor: str = "owner",
) -> dict[str, Any]:
    """Controlled CSV import where application DB remains canonical unless new items are imported."""
    if conflict_policy not in {"db_wins", "update_title_only"}:
        raise ValueError("Unsupported conflict_policy. Use 'db_wins' or 'update_title_only'.")

    reader = csv.DictReader(csv_text.splitlines())
    imported = 0
    conflicts: list[dict[str, str]] = []
    for row in reader:
        cid = (row.get("Content ID") or "").strip()
        title = (row.get("Judul / Topik") or "").strip()
        fmt_raw = (row.get("Format") or "Long").strip().lower()
        fmt = "short" if "short" in fmt_raw else "long"
        pillar = (row.get("Pilar") or "Psikologi Diri").strip() or "Psikologi Diri"
        if not title:
            continue
        if cid:
            existing = conn.execute("SELECT * FROM content_items WHERE content_id = ?", (cid,)).fetchone()
            if existing:
                if existing["title"] != title or existing["state"] != (row.get("Status Produksi") or existing["state"]):
                    conflicts.append(
                        {
                            "content_id": cid,
                            "db_state": existing["state"],
                            "sheet_state": row.get("Status Produksi") or "",
                            "resolution": conflict_policy,
                        }
                    )
                    if conflict_policy == "update_title_only" and existing["state"] not in {"APPROVED", "SCHEDULED", "PUBLISHED"}:
                        conn.execute(
                            "UPDATE content_items SET title = ?, updated_at = ? WHERE content_id = ?",
                            (title, utc_now_iso(), cid),
                        )
                continue
        create_content_item_direct(
            conn,
            {"content_id": cid or None, "format": fmt, "title": title, "pillar": pillar},
            actor=actor,
        )
        imported += 1

    conn.execute(
        "INSERT INTO workspace_sync_logs (direction, target_format, records_count, conflicts_json, file_path, created_at) "
        "VALUES ('IMPORT', 'csv', ?, ?, '', ?)",
        (imported, json.dumps(conflicts, ensure_ascii=False), utc_now_iso()),
    )
    record_audit(conn, actor, "WORKSPACE_IMPORTED", "workspace", "csv", {"imported": imported, "conflicts": len(conflicts)})
    return {"imported": imported, "conflicts": conflicts, "canonical_source": "application_database"}
