"""
Start API safely on Windows (Hindi/Hinglish transcripts supported).
"""
from __future__ import annotations

import os
import sys
import warnings

_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("PYTHONPATH", _ROOT)
os.environ["PYTHONUTF8"] = "1"
os.environ["PYTHONIOENCODING"] = "utf-8"

warnings.filterwarnings("ignore", category=FutureWarning)

# Patch console + logging before uvicorn (stops charmap spam for Devanagari)
from backend.config import get_settings
from backend.utils.encoding import configure_utf8, install_root_logging, patch_console_writes

configure_utf8()
patch_console_writes()
install_root_logging()

import uvicorn

if __name__ == "__main__":
    settings = get_settings()
    port = int(os.environ.get("API_PORT", str(settings.api_port)))
    host = os.environ.get("API_HOST", settings.api_host)
    uvicorn.run(
        "backend.main:app",
        host=host,
        port=port,
        reload=False,
        log_level="info",
        log_config=None,
    )
