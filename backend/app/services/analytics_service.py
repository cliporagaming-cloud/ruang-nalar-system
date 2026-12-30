from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from ..db.database import utc_now_iso
from .audit_service import record_audit

JAKARTA_TZ = ZoneInfo("Asia/Jakarta")
ALLOWED_ORIGINS = {"REAL_OBSERVED", "SIMULATED_DRY_RUN", "IMPORTED_REPORT"}


def _engagement_rate_pct(views: int | None, likes: int | None, comments: int | None, shares: int | None) -> float | None:
    if not views or views <= 0:
        return None
    if likes is None and comments is None and shares is None:
        return None
    interactions = int(likes or 0) + int(comments or 0) + int(shares or 0)
    return round((interactions / float(views)) * 100.0, 2)


def record_analytics_snapshot(
    conn: sqlite3.Connection,
    content_id: str,
    platform: str,
    data: dict[str, Any],
    actor: str = "owner",
) -> dict[str, Any]:
    origin = str(data.get("data_origin") or "REAL_OBSERVED").strip().upper()
    if origin not in ALLOWED_ORIGINS:
        raise ValueError(f"Unsupported data_origin: {origin}. Must be one of {sorted(ALLOWED_ORIGINS)}")

    item = conn.execute("SELECT content_id FROM content_items WHERE content_id = ?", (content_id,)).fetchone()
    if not item:
        raise KeyError(f"Content item {content_id} not found")

    now = utc_now_iso()
    cur = conn.execute(
        "INSERT INTO analytics_snapshots "
        "(content_id, platform, platform_post_id, views, watch_time_seconds, avg_view_duration_seconds, "
        "retention_pct, ctr_pct, likes, comments, shares, followers_gained, data_origin, metric_source, retrieved_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            content_id,
            platform,
            data.get("platform_post_id", ""),
            data.get("views"),
            data.get("watch_time_seconds"),
            data.get("avg_view_duration_seconds"),
            data.get("retention_pct"),
            data.get("ctr_pct"),
            data.get("likes"),
            data.get("comments"),
            data.get("shares"),
            data.get("followers_gained"),
            origin,
            data.get("metric_source", "manual_entry"),
            data.get("retrieved_at") or now,
        ),
    )
    snap_id = int(cur.lastrowid)
    record_audit(
        conn,
        actor,
        "ANALYTICS_RECORDED",
        "analytics",
        str(snap_id),
        {"content_id": content_id, "platform": platform, "data_origin": origin},
    )
    row = dict(conn.execute("SELECT * FROM analytics_snapshots WHERE id = ?", (snap_id,)).fetchone())
    row["engagement_rate_pct"] = _engagement_rate_pct(row["views"], row["likes"], row["comments"], row["shares"])
    return row


def _aggregate_group(rows: list[dict[str, Any]]) -> dict[str, Any]:
    views_vals = [int(r["views"]) for r in rows if r.get("views") is not None]
    wt_vals = [int(r["watch_time_seconds"]) for r in rows if r.get("watch_time_seconds") is not None]
    avd_vals = [float(r["avg_view_duration_seconds"]) for r in rows if r.get("avg_view_duration_seconds") is not None]
    ret_vals = [float(r["retention_pct"]) for r in rows if r.get("retention_pct") is not None]
    ctr_vals = [float(r["ctr_pct"]) for r in rows if r.get("ctr_pct") is not None]
    likes_vals = [int(r["likes"]) for r in rows if r.get("likes") is not None]
    comm_vals = [int(r["comments"]) for r in rows if r.get("comments") is not None]
    share_vals = [int(r["shares"]) for r in rows if r.get("shares") is not None]
    foll_vals = [int(r["followers_gained"]) for r in rows if r.get("followers_gained") is not None]

    total_views = sum(views_vals) if views_vals else None
    total_likes = sum(likes_vals) if likes_vals else 0
    total_comments = sum(comm_vals) if comm_vals else 0
    total_shares = sum(share_vals) if share_vals else 0
    eng_rate = (
        round(((total_likes + total_comments + total_shares) / total_views) * 100.0, 2)
        if total_views and total_views > 0 and (likes_vals or comm_vals or share_vals)
        else None
    )

    return {
        "snapshots_count": len(rows),
        "views": total_views,
        "watch_time_seconds": sum(wt_vals) if wt_vals else None,
        "avg_view_duration_seconds": round(sum(avd_vals) / len(avd_vals), 2) if avd_vals else None,
        "avg_retention_pct": round(sum(ret_vals) / len(ret_vals), 2) if ret_vals else None,
        "avg_ctr_pct": round(sum(ctr_vals) / len(ctr_vals), 2) if ctr_vals else None,
        "likes": total_likes if likes_vals else None,
        "comments": total_comments if comm_vals else None,
        "shares": total_shares if share_vals else None,
        "engagement_rate_pct": eng_rate,
        "followers_gained": sum(foll_vals) if foll_vals else None,
    }


def get_analytics_overview(conn: sqlite3.Connection) -> dict[str, Any]:
    total_items = conn.execute("SELECT COUNT(*) AS cnt FROM content_items").fetchone()["cnt"]
    by_state = {
        r["state"]: r["cnt"]
        for r in conn.execute("SELECT state, COUNT(*) AS cnt FROM content_items GROUP BY state").fetchall()
    }
    by_format = {
        r["format"]: r["cnt"]
        for r in conn.execute("SELECT format, COUNT(*) AS cnt FROM content_items GROUP BY format").fetchall()
    }

    pub_stats = conn.execute("SELECT status, COUNT(*) AS cnt FROM publish_jobs GROUP BY status").fetchall()
    pub_counts = {r["status"]: r["cnt"] for r in pub_stats}
    succeeded_live = pub_counts.get("PUBLISHED", 0)
    failed_pub = pub_counts.get("FAILED", 0)
    total_attempts = succeeded_live + failed_pub
    success_rate = round((succeeded_live / total_attempts) * 100.0, 1) if total_attempts > 0 else None

    raw_snapshots = [
        dict(r)
        for r in conn.execute(
            "SELECT a.*, ci.title, ci.format FROM analytics_snapshots a "
            "JOIN content_items ci ON a.content_id = ci.content_id "
            "ORDER BY a.retrieved_at DESC LIMIT 250"
        ).fetchall()
    ]
    snapshots: list[dict[str, Any]] = []
    for s in raw_snapshots:
        s["data_origin"] = s.get("data_origin") or "REAL_OBSERVED"
        s["engagement_rate_pct"] = _engagement_rate_pct(s.get("views"), s.get("likes"), s.get("comments"), s.get("shares"))
        snapshots.append(s)

    real_snaps = [s for s in snapshots if s["data_origin"] in {"REAL_OBSERVED", "IMPORTED_REPORT"}]
    sim_snaps = [s for s in snapshots if s["data_origin"] == "SIMULATED_DRY_RUN"]

    real_summary = _aggregate_group(real_snaps)
    simulated_summary = _aggregate_group(sim_snaps)

    # Platform comparison strictly separated by data origin (real observed default)
    platform_comparison: dict[str, Any] = {}
    for plat in ("youtube", "instagram", "facebook", "tiktok"):
        p_real = [s for s in real_snaps if s["platform"] == plat]
        p_sim = [s for s in sim_snaps if s["platform"] == plat]
        platform_comparison[plat] = {
            "real_observed": _aggregate_group(p_real),
            "simulated_dry_run": _aggregate_group(p_sim),
        }

    # Content performance list (grouped by content_id using real observed metrics)
    by_content: dict[str, list[dict[str, Any]]] = {}
    for s in real_snaps:
        by_content.setdefault(s["content_id"], []).append(s)
    content_performance = []
    for cid, rows in by_content.items():
        agg = _aggregate_group(rows)
        content_performance.append(
            {
                "content_id": cid,
                "title": rows[0]["title"],
                "format": rows[0]["format"],
                "platforms_reported": sorted({r["platform"] for r in rows}),
                **agg,
            }
        )
    content_performance.sort(key=lambda x: (x["views"] or 0, x["avg_retention_pct"] or 0.0), reverse=True)

    # Daily & Weekly reports in Asia/Jakarta
    daily_buckets: dict[str, dict[str, Any]] = {}
    weekly_buckets: dict[str, dict[str, Any]] = {}

    def _bucket_keys(iso_ts: str) -> tuple[str, str]:
        try:
            dt = datetime.fromisoformat(iso_ts)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=JAKARTA_TZ)
            jkt = dt.astimezone(JAKARTA_TZ)
        except Exception:
            return iso_ts[:10], iso_ts[:7]
        iso_cal = jkt.isocalendar()
        return jkt.strftime("%Y-%m-%d"), f"{iso_cal.year}-W{iso_cal.week:02d}"

    for s in real_snaps:
        d_key, w_key = _bucket_keys(s["retrieved_at"])
        d_b = daily_buckets.setdefault(d_key, {"date_wib": d_key, "produced_items": 0, "_snaps": []})
        w_b = weekly_buckets.setdefault(w_key, {"week_iso": w_key, "produced_items": 0, "_snaps": []})
        d_b["_snaps"].append(s)
        w_b["_snaps"].append(s)

    for ci in conn.execute("SELECT created_at FROM content_items").fetchall():
        d_key, w_key = _bucket_keys(ci["created_at"])
        daily_buckets.setdefault(d_key, {"date_wib": d_key, "produced_items": 0, "_snaps": []})["produced_items"] += 1
        weekly_buckets.setdefault(w_key, {"week_iso": w_key, "produced_items": 0, "_snaps": []})["produced_items"] += 1

    daily_report = [
        {"date_wib": k, "produced_items": v["produced_items"], **_aggregate_group(v["_snaps"])}
        for k, v in sorted(daily_buckets.items(), reverse=True)[:14]
    ]
    weekly_report = [
        {"week_iso": k, "produced_items": v["produced_items"], **_aggregate_group(v["_snaps"])}
        for k, v in sorted(weekly_buckets.items(), reverse=True)[:12]
    ]

    unavailable_metrics: list[str] = []
    if not real_snaps:
        unavailable_metrics.extend(
            [
                "views",
                "watch_time_seconds",
                "avg_view_duration_seconds",
                "retention_pct",
                "ctr_pct",
                "engagement_rate_pct",
                "followers_gained",
            ]
        )
    else:
        for field_name, agg_key in (
            ("views", "views"),
            ("watch_time_seconds", "watch_time_seconds"),
            ("avg_view_duration_seconds", "avg_view_duration_seconds"),
            ("retention_pct", "avg_retention_pct"),
            ("ctr_pct", "avg_ctr_pct"),
            ("engagement_rate_pct", "engagement_rate_pct"),
            ("followers_gained", "followers_gained"),
        ):
            if real_summary.get(agg_key) is None:
                unavailable_metrics.append(field_name)

    # Observed data-only recommendations (never fabricate projections or promise virality)
    recommendations: list[str] = []
    if not real_snaps:
        recommendations.append(
            "Belum ada metrik observasi akun live (REAL_OBSERVED). Data DRY-RUN / simulasi dipisahkan "
            "agar tidak tercampur dengan metrik platform nyata."
        )
    else:
        with_ret = [s for s in real_snaps if s.get("retention_pct") is not None]
        if with_ret:
            best = max(with_ret, key=lambda s: float(s["retention_pct"]))
            recommendations.append(
                f"Retensi tertinggi teramati pada {best['content_id']} ({best['platform']}): "
                f"{best['retention_pct']}% (sumber: {best['metric_source']}, asal: {best['data_origin']})."
            )
        with_ctr = [s for s in real_snaps if s.get("ctr_pct") is not None]
        if with_ctr:
            best_ctr = max(with_ctr, key=lambda s: float(s["ctr_pct"]))
            recommendations.append(
                f"CTR tertinggi teramati pada {best_ctr['content_id']} ({best_ctr['platform']}): "
                f"{best_ctr['ctr_pct']}%."
            )
    if by_state.get("QC_FAILED", 0) > 0:
        recommendations.append(
            f"Ada {by_state['QC_FAILED']} konten dengan status QC_FAILED yang perlu diperbaiki sebelum approval."
        )

    return {
        "throughput": {
            "total_content_items": total_items,
            "by_state": by_state,
            "by_format": by_format,
        },
        "publishing": {
            "counts_by_status": pub_counts,
            "live_success_rate_pct": success_rate,
        },
        "summary": {
            "real_observed": real_summary,
            "simulated_dry_run": simulated_summary,
            "unavailable_metrics": unavailable_metrics,
        },
        "platform_comparison": platform_comparison,
        "content_performance": content_performance,
        "daily_report": daily_report,
        "weekly_report": weekly_report,
        "snapshots": snapshots,
        "recommendations": recommendations,
    }
