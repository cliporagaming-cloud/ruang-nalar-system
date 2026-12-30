from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote, urlparse

import httpx

from ..config import Settings
from ..security import safe_resolve_within


class StorageProvider(Protocol):
    name: str

    def put_bytes(self, category: str, key: str, data: bytes, content_type: str = "application/octet-stream") -> dict[str, Any]:
        ...

    def get_bytes(self, storage_path: str, storage_key: str = "") -> bytes:
        ...

    def exists(self, storage_path: str, storage_key: str = "") -> bool:
        ...

    def health(self) -> dict[str, Any]:
        ...


class LocalStorageProvider:
    name = "local"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def put_bytes(
        self,
        category: str,
        key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> dict[str, Any]:
        self.settings.ensure_dirs()
        cat_dir = self.settings.media_dir / category
        cat_dir.mkdir(parents=True, exist_ok=True)
        safe_name = Path(key).name
        target = safe_resolve_within(cat_dir, safe_name)
        target.write_bytes(data)
        return {
            "storage_backend": self.name,
            "storage_path": str(target),
            "storage_key": f"{category}/{safe_name}",
        }

    def get_bytes(self, storage_path: str, storage_key: str = "") -> bytes:
        return Path(storage_path).read_bytes()

    def exists(self, storage_path: str, storage_key: str = "") -> bool:
        return bool(storage_path) and Path(storage_path).exists()

    def health(self) -> dict[str, Any]:
        self.settings.ensure_dirs()
        return {
            "provider": self.name,
            "configured": True,
            "cost_idr": 0,
            "root": str(self.settings.media_dir),
        }


def _sign_sigv4_headers(
    method: str,
    endpoint_url: str,
    bucket: str,
    key: str,
    region: str,
    access_key: str,
    secret_key: str,
    payload: bytes,
    content_type: str = "application/octet-stream",
) -> tuple[str, dict[str, str]]:
    parsed = urlparse(endpoint_url.rstrip("/"))
    host = parsed.netloc
    scheme = parsed.scheme or "https"
    clean_key = "/".join(quote(part, safe="~._-") for part in key.lstrip("/").split("/"))
    canonical_uri = f"/{quote(bucket, safe='~._-')}/{clean_key}"
    url = f"{scheme}://{host}{canonical_uri}"

    now = datetime.now(timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(payload).hexdigest()

    headers_lower = {
        "content-type": content_type,
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    signed_headers = ";".join(sorted(headers_lower.keys()))
    canonical_headers = "".join(f"{k}:{headers_lower[k]}\n" for k in sorted(headers_lower.keys()))
    canonical_req = f"{method}\n{canonical_uri}\n\n{canonical_headers}\n{signed_headers}\n{payload_hash}"

    scope = f"{date_stamp}/{region}/s3/aws4_request"
    string_to_sign = f"AWS4-HMAC-SHA256\n{amz_date}\n{scope}\n{hashlib.sha256(canonical_req.encode('utf-8')).hexdigest()}"

    def _hmac(k: bytes, msg: str) -> bytes:
        return hmac.new(k, msg.encode("utf-8"), hashlib.sha256).digest()

    k_date = _hmac(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_region = _hmac(k_date, region)
    k_service = _hmac(k_region, "s3")
    k_signing = _hmac(k_service, "aws4_request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    auth = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    req_headers = {
        "Content-Type": content_type,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
        "Authorization": auth,
    }
    return url, req_headers


class S3CompatibleStorageProvider:
    """S3-compatible object storage adapter (e.g. Backblaze B2 10 GB free cardless, MinIO local)."""

    name = "s3_compatible"

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self.settings = settings
        self.local_fallback = LocalStorageProvider(settings)
        self._client = client

    def is_configured(self) -> bool:
        return all(
            [
                self.settings.s3_endpoint_url.strip(),
                self.settings.s3_bucket.strip(),
                self.settings.s3_access_key_id.strip(),
                self.settings.s3_secret_access_key.strip(),
            ]
        )

    def _post_put(self, url: str, headers: dict[str, str], data: bytes) -> httpx.Response:
        if self._client is not None:
            return self._client.put(url, headers=headers, content=data, timeout=60.0)
        with httpx.Client(timeout=60.0) as cl:
            return cl.put(url, headers=headers, content=data)

    def _http_get(self, url: str, headers: dict[str, str]) -> httpx.Response:
        if self._client is not None:
            return self._client.get(url, headers=headers, timeout=60.0)
        with httpx.Client(timeout=60.0) as cl:
            return cl.get(url, headers=headers)

    def put_bytes(
        self,
        category: str,
        key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> dict[str, Any]:
        if not self.is_configured():
            raise RuntimeError(
                "S3-compatible storage (Backblaze B2 / MinIO) dipilih namun kredensial belum dikonfigurasi."
            )
        # Keep local working copy cache for FFprobe/Remotion processing while mirroring object to S3
        local_meta = self.local_fallback.put_bytes(category, key, data, content_type=content_type)
        obj_key = f"ruang-nalar/{category}/{Path(key).name}"
        url, headers = _sign_sigv4_headers(
            "PUT",
            self.settings.s3_endpoint_url,
            self.settings.s3_bucket,
            obj_key,
            self.settings.s3_region,
            self.settings.s3_access_key_id,
            self.settings.s3_secret_access_key,
            data,
            content_type=content_type,
        )
        resp = self._post_put(url, headers, data)
        resp.raise_for_status()
        return {
            "storage_backend": self.name,
            "storage_path": local_meta["storage_path"],
            "storage_key": obj_key,
        }

    def get_bytes(self, storage_path: str, storage_key: str = "") -> bytes:
        if storage_path and Path(storage_path).exists():
            return Path(storage_path).read_bytes()
        if not self.is_configured() or not storage_key:
            raise FileNotFoundError(f"Object not found locally or in S3: {storage_key or storage_path}")
        url, headers = _sign_sigv4_headers(
            "GET",
            self.settings.s3_endpoint_url,
            self.settings.s3_bucket,
            storage_key,
            self.settings.s3_region,
            self.settings.s3_access_key_id,
            self.settings.s3_secret_access_key,
            b"",
            content_type="application/octet-stream",
        )
        resp = self._http_get(url, headers)
        resp.raise_for_status()
        return resp.content

    def exists(self, storage_path: str, storage_key: str = "") -> bool:
        return (bool(storage_path) and Path(storage_path).exists()) or (self.is_configured() and bool(storage_key))

    def health(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "configured": self.is_configured(),
            "bucket": self.settings.s3_bucket or None,
            "endpoint": self.settings.s3_endpoint_url or None,
            "requires_credit_card": False,
            "free_allowance": "10 GB (Backblaze B2 cardless)",
        }


def get_storage_provider(settings: Settings, client: httpx.Client | None = None) -> StorageProvider:
    prov = (settings.storage_provider or "local").strip().lower()
    if prov == "s3_compatible":
        return S3CompatibleStorageProvider(settings, client=client)
    return LocalStorageProvider(settings)
