from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime
from typing import Any

from app.core.config import settings

_LOGGING_CONFIGURED = False


def configure_logging() -> None:
    global _LOGGING_CONFIGURED
    if _LOGGING_CONFIGURED:
        return

    if not settings.LOG:
        _LOGGING_CONFIGURED = True
        return

    log_level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)
    log_path = settings.LOG_FILE_PATH
    log_dir = os.path.dirname(log_path)
    if log_dir:
        os.makedirs(log_dir, exist_ok=True)

    formatter = logging.Formatter("%(message)s")
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    root_logger.handlers.clear()
    root_logger.addHandler(stream_handler)
    root_logger.addHandler(file_handler)

    _LOGGING_CONFIGURED = True


def _normalize_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, (list, dict)):
        return value
    return str(value)


def log_event(
    logger: logging.Logger,
    *,
    level: int,
    event: str,
    service: str,
    exc_info: bool = False,
    **fields: Any,
) -> None:
    if not settings.LOG:
        return
    configure_logging()

    payload: dict[str, Any] = {
        "timestamp": datetime.now(UTC).isoformat(),
        "level": logging.getLevelName(level),
        "service": service,
        "event": event,
    }
    for key, value in fields.items():
        payload[key] = _normalize_value(value)
    logger.log(level, json.dumps(payload, ensure_ascii=False), exc_info=exc_info)
