"""Safe string helpers for logs and API error fields."""

from __future__ import annotations

from backend.utils.encoding import sanitize_unicode


def safe_error_message(exc: BaseException, max_len: int = 500) -> str:
    msg = str(exc) or type(exc).__name__
    return sanitize_unicode(msg)[:max_len]
