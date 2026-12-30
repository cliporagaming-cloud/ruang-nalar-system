from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SECRET_KEY_PATTERNS = re.compile(
    r"(password|secret|token|api_key|apikey|authorization|cookie|refresh_token|client_secret)",
    re.IGNORECASE,
)

BEARER_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)


def mask_secret(value: str | None) -> str:
    if not value:
        return ""
    if len(value) <= 6:
        return "******"
    return f"{value[:2]}***{value[-2:]}"


def redact_data(obj: Any) -> Any:
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            if SECRET_KEY_PATTERNS.search(str(k)):
                cleaned[k] = "***REDACTED***" if v else ""
            else:
                cleaned[k] = redact_data(v)
        return cleaned
    if isinstance(obj, list):
        return [redact_data(i) for i in obj]
    if isinstance(obj, str):
        return BEARER_PATTERN.sub(r"\1***REDACTED***", obj)
    return obj


class RedactingJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        msg = BEARER_PATTERN.sub(r"\1***REDACTED***", record.getMessage())
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": msg,
        }
        if hasattr(record, "extra_data"):
            payload["data"] = redact_data(getattr(record, "extra_data"))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(logs_dir: Path) -> logging.Logger:
    logs_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("ruang_nalar")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fmt = RedactingJsonFormatter()

    fh = logging.FileHandler(logs_dir / "app.log", encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger
