"""UTF-8 / Hindi-safe console and logging on Windows."""

from __future__ import annotations

import logging
import os
import sys
import warnings

_PATCHED = False
_UTF8_CONFIGURED = False


def configure_utf8() -> None:
    global _UTF8_CONFIGURED
    if _UTF8_CONFIGURED:
        return
    _UTF8_CONFIGURED = True
    os.environ.setdefault("PYTHONUTF8", "1")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    os.environ.setdefault("GRPC_PYTHON_LOG_LEVEL", "error")
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def patch_console_writes() -> None:
    """
    Patch stdout/stderr .write() so Hindi/Devanagari never raises UnicodeEncodeError.
    Does not replace stream objects (safe with uvicorn).
    """
    global _PATCHED
    if _PATCHED:
        return
    _PATCHED = True

    def _patch_stream(stream):
        if getattr(stream, "_utf8_write_patched", False):
            return
        buffer = getattr(stream, "buffer", None)
        orig_write = stream.write
        orig_flush = getattr(stream, "flush", lambda: None)

        def safe_write(data):
            if isinstance(data, str):
                try:
                    return orig_write(data)
                except UnicodeEncodeError:
                    if buffer is not None:
                        buffer.write(data.encode("utf-8", errors="replace"))
                        orig_flush()
                        return len(data)
                    return orig_write(
                        data.encode("ascii", errors="replace").decode("ascii")
                    )
            return orig_write(data)

        stream.write = safe_write  # type: ignore[method-assign]
        stream._utf8_write_patched = True  # type: ignore[attr-defined]

    _patch_stream(sys.stdout)
    _patch_stream(sys.stderr)
    if hasattr(sys, "__stdout__") and sys.__stdout__ is not sys.stdout:
        _patch_stream(sys.__stdout__)
    if hasattr(sys, "__stderr__") and sys.__stderr__ is not sys.stderr:
        _patch_stream(sys.__stderr__)

    _patch_warnings()
    _patch_excepthook()


def _patch_warnings() -> None:
    _orig = warnings.showwarning

    def safe_showwarning(message, category, filename, lineno, file=None, line=None):
        try:
            _orig(message, category, filename, lineno, file, line)
        except UnicodeEncodeError:
            text = warnings.formatwarning(message, category, filename, lineno, line)
            target = file or sys.stderr
            buf = getattr(target, "buffer", None)
            if buf is not None:
                buf.write(text.encode("utf-8", errors="replace"))
            else:
                target.write(sanitize_unicode(text, ascii_console=True))

    warnings.showwarning = safe_showwarning  # type: ignore[assignment]


def _patch_excepthook() -> None:
    _orig = sys.excepthook

    def safe_excepthook(exc_type, exc_val, exc_tb):
        try:
            _orig(exc_type, exc_val, exc_tb)
        except UnicodeEncodeError:
            import traceback

            text = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))
            sys.__stderr__.buffer.write(text.encode("utf-8", errors="replace"))

    sys.excepthook = safe_excepthook


def sanitize_unicode(text: str, *, ascii_console: bool = False) -> str:
    if not text:
        return text
    text = text.encode("utf-8", errors="replace").decode("utf-8")
    if ascii_console and sys.platform == "win32":
        return text.encode("ascii", errors="replace").decode("ascii")
    return text


class SafeUnicodeFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = _safe_log_part(record.msg, ascii_console=True)
        if record.args:
            record.args = tuple(
                _safe_log_part(a, ascii_console=True) if isinstance(a, str) else a
                for a in record.args
            )
        return True


class Utf8StreamHandler(logging.StreamHandler):
    def __init__(self, stream=None):
        super().__init__(stream or sys.__stdout__)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            line = sanitize_unicode(msg, ascii_console=True) + self.terminator
            target = getattr(self.stream, "buffer", None) or getattr(
                sys.__stdout__, "buffer", None
            )
            if target is not None:
                target.write(line.encode("utf-8", errors="replace"))
                target.flush()
            else:
                self.stream.write(line)
                self.flush()
        except Exception:
            self.handleError(record)


def _safe_log_part(value: object, *, ascii_console: bool = False) -> object:
    return (
        sanitize_unicode(value, ascii_console=ascii_console)
        if isinstance(value, str)
        else value
    )


def _clear_logger_handlers(logger: logging.Logger) -> None:
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        try:
            handler.close()
        except Exception:
            pass


def install_root_logging(level: str = "INFO") -> None:
    configure_utf8()
    patch_console_writes()

    from pythonjsonlogger import jsonlogger

    filt = SafeUnicodeFilter()
    handler = Utf8StreamHandler()
    handler.setFormatter(
        jsonlogger.JsonFormatter("%(asctime)s %(name)s %(levelname)s %(message)s")
    )
    handler.addFilter(filt)

    root = logging.getLogger()
    _clear_logger_handlers(root)
    root.addHandler(handler)
    root.addFilter(filt)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access", "fastapi"):
        log = logging.getLogger(logger_name)
        _clear_logger_handlers(log)
        log.propagate = True
        log.addFilter(filt)
