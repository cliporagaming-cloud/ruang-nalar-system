from __future__ import annotations

from typing import Any

# Official free-tier evaluation verified against documentation (December 2026).
# Never fabricate free availability or hide credit-card verification requirements.
CLOUD_PROVIDER_CATALOG: list[dict[str, Any]] = [
    {
        "id": "github_actions_runner",
        "role": "cloud_render_worker",
        "name": "GitHub Actions (Cloud Render Worker)",
        "docs_url": "https://docs.github.com/en/actions/concepts/billing-and-usage",
        "requires_credit_card": False,
        "rp0_without_card": True,
        "free_limits": {
            "private_repo_minutes_per_month": 2000,
            "public_repo_minutes_per_month": "Unlimited (standard ubuntu-latest runners)",
            "ubuntu_runner_specs": "2-4 vCPU, 7-16 GB RAM, 14 GB SSD (standard runner)",
            "max_job_timeout_minutes": 360,
        },
        "render_capability": {
            "shorts_45_60s": "VIABLE (~3-6 min per Short)",
            "long_10_20m": "LIMITED (60-120 min CPU per Long video; 2 Long/day exceeds 2000 min/mo private quota)",
        },
        "notes": "Memerlukan budget cap $0 di akun GitHub (default akun gratis); jangan simpan rahasia di repo publik.",
    },
    {
        "id": "render_web_free",
        "role": "backend_api_hosting",
        "name": "Render Free Web Service",
        "docs_url": "https://render.com/docs/free",
        "requires_credit_card": False,
        "rp0_without_card": True,
        "free_limits": {
            "monthly_hours": 750,
            "sleep_idle_minutes": 15,
            "persistent_disk": False,
            "free_postgres_expiry_days": 30,
        },
        "render_capability": {
            "shorts_45_60s": "NOT RECOMMENDED inside web free tier (low RAM/ephemeral disk)",
            "long_10_20m": "UNSUITABLE inside web tier (use async cloud worker)",
        },
        "notes": "Cocok untuk API & PWA Dashboard tanpa kartu kredit; jangan pakai Render Free Postgres permanen karena kedaluwarsa 30 hari—pasangkan dengan Neon Free Postgres + Backblaze B2.",
    },
    {
        "id": "neon_postgres_free",
        "role": "managed_database",
        "name": "Neon Serverless Postgres Free",
        "docs_url": "https://neon.com/pricing",
        "requires_credit_card": False,
        "rp0_without_card": True,
        "free_limits": {
            "storage_per_project_mb": 1024,
            "egress_gb_per_project": 5,
            "time_limit": "Permanent ($0 forever plan)",
        },
        "render_capability": {"shorts_45_60s": "DB only", "long_10_20m": "DB only"},
        "notes": "Database permanen Rp0 tanpa kartu kredit; cocok menyimpan metadata, queue, audit log, dan user auth (media biner tetap di Backblaze B2 / Google Drive).",
    },
    {
        "id": "supabase_free",
        "role": "managed_database",
        "name": "Supabase Free Tier",
        "docs_url": "https://supabase.com/pricing",
        "requires_credit_card": False,
        "rp0_without_card": True,
        "free_limits": {
            "postgres_storage_mb": 500,
            "active_projects": 2,
            "pause_after_inactivity": True,
        },
        "render_capability": {"shorts_45_60s": "DB/Auth/Storage", "long_10_20m": "DB only"},
        "notes": "Tanpa kartu kredit; project dapat di-pause bila tidak aktif >7 hari.",
    },
    {
        "id": "backblaze_b2_free",
        "role": "object_storage",
        "name": "Backblaze B2 Cloud Storage (10 GB Free)",
        "docs_url": "https://www.backblaze.com/cloud-storage",
        "requires_credit_card": False,
        "rp0_without_card": True,
        "free_limits": {
            "storage_gb": 10,
            "egress": "Free 3x average monthly stored data",
            "daily_download_calls": 2500,
        },
        "render_capability": {"shorts_45_60s": "S3-compatible asset & MP4 storage", "long_10_20m": "Monitor 10 GB limit closely"},
        "notes": "Salah satu object storage S3-compatible tanpa kartu kredit dengan 10 GB gratis permanen.",
    },
    {
        "id": "google_drive_personal",
        "role": "object_storage_and_workspace",
        "name": "Google Drive + Sheets (Personal Google Account)",
        "docs_url": "https://drive.google.com/",
        "requires_credit_card": False,
        "rp0_without_card": True,
        "free_limits": {"storage_gb": 15},
        "render_capability": {"shorts_45_60s": "Asset backup/archive", "long_10_20m": "Control Center sync & output export"},
        "notes": "Sudah terhubung pada lingkungan ini untuk arsip; kapasitas 15 GB berbagi dengan Gmail/Photos.",
    },
    {
        "id": "oracle_cloud_always_free",
        "role": "cloud_vm_worker",
        "name": "Oracle Cloud Infrastructure Always Free (Ampere A1)",
        "docs_url": "https://docs.oracle.com/iaas/Content/FreeTier/freetier.htm",
        "requires_credit_card": True,
        "rp0_without_card": False,
        "free_limits": {
            "arm_ocpu": "Up to 4 Ampere A1 OCPUs & 24 GB RAM (capacity dependent)",
            "block_storage_gb": 200,
        },
        "render_capability": {
            "shorts_45_60s": "VIABLE if provisioned",
            "long_10_20m": "VIABLE (~25-45 min per Long, CPU dependent)",
        },
        "notes": "Always Free bernilai tinggi NAMUN verifikasi akun mewajibkan kartu kredit/debit internasional; ditandai sebagai requires_credit_card=True sesuai aturan Rp0 ketat.",
    },
    {
        "id": "huggingface_spaces",
        "role": "docker_hosting",
        "name": "Hugging Face Spaces",
        "docs_url": "https://huggingface.co/pricing",
        "requires_credit_card": False,
        "rp0_without_card": False,
        "free_limits": {
            "static_spaces": "Free (HTML/CSS/JS only)",
            "docker_cpu_spaces_2026": "Requires PRO ($9/mo) on new accounts as of 2026 docs",
        },
        "render_capability": {"shorts_45_60s": "Static SPA only on free personal plan", "long_10_20m": "PRO required for Docker"},
        "notes": "Per pembaruan dokumentasi 2026, Docker/Gradio CPU Space memerlukan paket berbayar PRO; hanya Static Space yang tetap gratis.",
    },
    {
        "id": "fly_io_free",
        "role": "app_hosting",
        "name": "Fly.io",
        "docs_url": "https://docs.fly.io/about/pricing",
        "requires_credit_card": True,
        "rp0_without_card": False,
        "free_limits": {"no_card_trial": "$1 / 7 days (5-min auto-stop)", "monthly_5usd_plan": "Requires credit card"},
        "render_capability": {"shorts_45_60s": "Trial limited", "long_10_20m": "Requires credit card"},
        "notes": "Tidak disarankan untuk produksi Rp0 permanen tanpa kartu.",
    },
    {
        "id": "railway_free",
        "role": "app_hosting",
        "name": "Railway",
        "docs_url": "https://docs.railway.com/pricing/faqs",
        "requires_credit_card": False,
        "rp0_without_card": True,
        "free_limits": {"free_plan": "$5 monthly credit (services sleep)", "trial": "$5 30-day grant"},
        "render_capability": {"shorts_45_60s": "Web/API ringan saja", "long_10_20m": "Kredit $5 cepat habis untuk render CPU"},
        "notes": "Dapat menjalankan API/UI ringan tanpa kartu, namun render video intensif akan menghentikan layanan saat kredit bulanan $5 habis.",
    },
]


def get_cloud_provider_catalog() -> list[dict[str, Any]]:
    return CLOUD_PROVIDER_CATALOG
