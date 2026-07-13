from __future__ import annotations

import logging
from pathlib import Path

from backend.config import get_settings

_LOGGER_NAME = "backend.ai.gemini.timestamp"
_LOG_FILE_NAME = "gemini_timestamp.log"


def _configure_gemini_logger() -> logging.Logger:
    settings = get_settings()
    log_dir = Path(settings.storage_path) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / _LOG_FILE_NAME

    gemini_logger = logging.getLogger(_LOGGER_NAME)
    if not any(
        isinstance(handler, logging.FileHandler)
        and Path(getattr(handler, "baseFilename", "")).resolve() == log_path.resolve()
        for handler in gemini_logger.handlers
    ):
        handler = logging.FileHandler(str(log_path), encoding="utf-8")
        formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        handler.setFormatter(formatter)
        # Keep detailed Gemini logs for debugging (includes exception traces)
        handler.setLevel(logging.DEBUG)
        gemini_logger.addHandler(handler)
        # Allow debug logging here so callers can write full exception traces
        gemini_logger.setLevel(logging.DEBUG)
        gemini_logger.propagate = False

    return gemini_logger


def get_gemini_logger() -> logging.Logger:
    return _configure_gemini_logger()
