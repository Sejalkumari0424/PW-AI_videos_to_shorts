"""Build ZIP archives of rendered shorts for download."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path


def build_shorts_zip(render_dir: Path, include_srt: bool = True) -> bytes:
    """Pack all rendered MP4s (and optional SRTs) into a ZIP byte stream."""
    if not render_dir.exists():
        raise FileNotFoundError(f"Render directory not found: {render_dir}")

    buffer = io.BytesIO()
    added = 0
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for mp4 in sorted(render_dir.glob("*.mp4")):
            zf.write(mp4, arcname=mp4.name)
            added += 1
        if include_srt:
            for srt in sorted(render_dir.glob("*.srt")):
                zf.write(srt, arcname=srt.name)
                added += 1

    if added == 0:
        raise FileNotFoundError("No rendered shorts found to zip")

    buffer.seek(0)
    return buffer.read()


def safe_filename(name: str) -> str:
    """Prevent path traversal in download paths."""
    return Path(name).name
