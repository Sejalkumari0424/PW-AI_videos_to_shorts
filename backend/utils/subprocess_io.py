"""Subprocess helpers with UTF-8 on Windows."""

from __future__ import annotations

import subprocess
from typing import Any


def run_text(
    cmd: list[str],
    *,
    timeout: int | float | None = None,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=check,
    )
