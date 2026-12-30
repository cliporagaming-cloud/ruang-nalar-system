"""Modular platform publishing adapters for RUANG NALAR SYSTEM."""

from .youtube import YouTubeAdapter
from .instagram import InstagramAdapter
from .facebook import FacebookAdapter
from .tiktok import TikTokAdapter

ADAPTER_REGISTRY = {
    "youtube": YouTubeAdapter(),
    "instagram": InstagramAdapter(),
    "facebook": FacebookAdapter(),
    "tiktok": TikTokAdapter(),
}


def get_adapter(platform: str):
    key = platform.lower().strip()
    if key not in ADAPTER_REGISTRY:
        raise ValueError(f"Unsupported publishing platform: {platform}")
    return ADAPTER_REGISTRY[key]
