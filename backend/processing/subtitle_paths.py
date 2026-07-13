"""Stage subtitle files on a local temp path for FFmpeg/libass (Windows + OneDrive safe)."""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

# Characters that can break libavfilter / libass when embedded in paths or cues
_ASS_META_RE = re.compile(r"[{}\\]")


def sanitize_srt_content(text: str) -> str:
    """Strip characters that break libass parsing."""
    lines_out: list[str] = []
    for line in text.splitlines():
        if "-->" in line:
            lines_out.append(line)
        else:
            lines_out.append(_ASS_META_RE.sub("", line))
    return "\n".join(lines_out)


def stage_subtitle_for_ffmpeg(
    subtitle_path: str,
    job_id: str,
    clip_index: int,
) -> str:
    """
    Copy SRT/ASS to %TEMP%/ysg_subs/{job_id}/clip_NN.* (no spaces, not on OneDrive).
    Rewrites as UTF-8 with BOM for libass on Windows.
    """
    src = Path(subtitle_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Subtitle file not found: {src}")
    size = src.stat().st_size
    if size < 8:
        raise ValueError(f"Subtitle file empty or too small ({size} bytes): {src}")

    tmp_dir = Path(tempfile.gettempdir()) / "ysg_subs" / job_id
    tmp_dir.mkdir(parents=True, exist_ok=True)
    dest = tmp_dir / f"clip_{clip_index:02d}{src.suffix.lower()}"

    raw = src.read_text(encoding="utf-8")
    cleaned = sanitize_srt_content(raw) if src.suffix.lower() == ".srt" else raw
    dest.write_text(cleaned, encoding="utf-8-sig")

    if dest.stat().st_size < 8:
        raise ValueError(f"Staged subtitle file invalid: {dest}")
    return str(dest.resolve())


def stage_srt_for_ffmpeg(
    srt_path: str,
    job_id: str,
    clip_index: int,
) -> str:
    """Backward-compatible wrapper for SRT staging."""
    return stage_subtitle_for_ffmpeg(srt_path, job_id, clip_index)


def cleanup_staged_job(job_id: str) -> None:
    tmp_dir = Path(tempfile.gettempdir()) / "ysg_subs" / job_id
    if tmp_dir.is_dir():
        shutil.rmtree(tmp_dir, ignore_errors=True)
