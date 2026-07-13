"""Loaded when PYTHONPATH includes project root."""

import io
import os
import sys

os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("GRPC_PYTHON_LOG_LEVEL", "error")
os.environ.setdefault("TQDM_DISABLE", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")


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
                return orig_write(data.encode("ascii", errors="replace").decode("ascii"))
        return orig_write(data)

    stream.write = safe_write
    stream._utf8_write_patched = True


for _name in ("stdout", "stderr"):
    _patch_stream(getattr(sys, _name))
if getattr(sys, "__stdout__", None) and sys.__stdout__ is not sys.stdout:
    _patch_stream(sys.__stdout__)
if getattr(sys, "__stderr__", None) and sys.__stderr__ is not sys.stderr:
    _patch_stream(sys.__stderr__)

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
