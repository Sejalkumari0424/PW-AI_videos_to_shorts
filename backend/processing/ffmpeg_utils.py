"""FFmpeg helpers — single-pass render (cut + 9:16 + optional subtitles)."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from backend.utils.encoding import sanitize_unicode
from backend.utils.subprocess_io import run_text

logger = logging.getLogger(__name__)


def run_ffmpeg(args: list[str], timeout: int = 900) -> None:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"] + args
    result = run_text(cmd, timeout=timeout)
    if result.returncode != 0:
        err = sanitize_unicode(result.stderr or result.stdout or "", ascii_console=True)
        raise RuntimeError(f"FFmpeg error: {err[:500]}")


def probe_video_dimensions(video_path: str) -> tuple[int, int]:
    """Return (width, height) of the first video stream."""
    cmd = [
        "ffprobe",
        "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height",
        "-of", "json",
        video_path,
    ]
    result = run_text(cmd, timeout=60)
    if result.returncode != 0:
        logger.warning("ffprobe failed, defaulting to 1920x1080")
        return 1920, 1080
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    if not streams:
        return 1920, 1080
    w = int(streams[0].get("width", 1920))
    h = int(streams[0].get("height", 1080))
    return w, h


def probe_video_fps(video_path: str) -> float:
    """Return average frame rate of the first video stream."""
    cmd = [
        "ffprobe",
        "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=avg_frame_rate,r_frame_rate",
        "-of", "json",
        video_path,
    ]
    result = run_text(cmd, timeout=60)
    if result.returncode != 0:
        return 30.0
    try:
        data = json.loads(result.stdout)
        stream = (data.get("streams") or [{}])[0]
        rate = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "30/1"
        if "/" in str(rate):
            num, den = str(rate).split("/", 1)
            return float(num) / max(float(den), 1.0)
        return float(rate)
    except (ValueError, ZeroDivisionError, IndexError):
        return 30.0


def _build_vertical_filter(
    width: int,
    height: int,
    source_width: int,
    source_height: int,
    crop_x: int | None = None,
    crop_y: int | None = None,
    crop_w: int | None = None,
    crop_h: int | None = None,
    crop_x_end: int | None = None,
    crop_y_end: int | None = None,
    clip_duration: float | None = None,
    source_fps: float = 30.0,
    srt_path: str | None = None,
    caption_font_size: int = 44,
    caption_margin_v: int = 100,
    caption_outline: int = 3,
) -> str:
    """Build video filter chain: crop/scale to 9:16, optional burned subtitles."""
    target_ratio = width / height
    src_ratio = source_width / source_height

    if crop_x is not None and crop_y is not None:
        if crop_w is None or crop_h is None:
            crop_w = int(source_height * target_ratio)
            crop_h = source_height
        cx = max(0, min(int(crop_x), source_width - crop_w))
        cy = max(0, min(int(crop_y), source_height - crop_h))
        dur = clip_duration if clip_duration and clip_duration > 0.1 else None
        pan_x = (
            crop_x_end is not None
            and dur
            and abs(int(crop_x_end) - cx) >= 50
        )
        if pan_x:
            x_end = max(0, min(int(crop_x_end), source_width - crop_w))
            fps = max(1.0, source_fps)
            n_frames = max(1, int(dur * fps))
            x_expr = f"{cx}+({x_end}-{cx})*n/{n_frames}"
            vf = (
                f"crop={crop_w}:{crop_h}:x='{x_expr}':y={cy},"
                f"scale={width}:{height}"
            )
            logger.info(
                "FFmpeg face pan: x %d→%d over %d frames (~%.1fs)",
                cx,
                x_end,
                n_frames,
                dur,
            )
        else:
            vf = f"crop={crop_w}:{crop_h}:{cx}:{cy},scale={width}:{height}"
            logger.info("FFmpeg face crop: %dx%d @ (%d,%d)", crop_w, crop_h, cx, cy)
    elif src_ratio > target_ratio:
        crop_w = int(source_height * target_ratio)
        x = (source_width - crop_w) // 2
        vf = f"crop={crop_w}:{source_height}:{x}:0,scale={width}:{height}"
    else:
        vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height}"
        )

    if srt_path and Path(srt_path).exists():
        sub_file = Path(srt_path).resolve()
        sub_escaped = sub_file.as_posix().replace("\\", "/").replace(":", "\\:")
        if sub_file.suffix.lower() == ".ass":
            vf = f"{vf},subtitles='{sub_escaped}'"
        else:
            outline = max(2, min(4, caption_outline))
            style = (
                f"FontSize={caption_font_size},PrimaryColour=&HFFFFFF,"
                f"OutlineColour=&H000000,Outline={outline},Bold=-1,Shadow=2,"
                f"Alignment=2,MarginV={caption_margin_v}"
            )
            vf = f"{vf},subtitles='{sub_escaped}':force_style='{style}'"

    return vf


def render_short_single_pass(
    input_path: str,
    output_path: str,
    start: float,
    end: float,
    srt_path: str | None = None,
    width: int = 1080,
    height: int = 1920,
    crop_x: int | None = None,
    crop_y: int | None = None,
    crop_w: int | None = None,
    crop_h: int | None = None,
    crop_x_end: int | None = None,
    crop_y_end: int | None = None,
    clip_duration: float | None = None,
    source_fps: float = 30.0,
    source_width: int | None = None,
    source_height: int | None = None,
    preset: str = "fast",
    crf: int = 20,
    caption_font_size: int = 44,
    caption_margin_v: int = 100,
    caption_outline: int = 3,
) -> str:
    """
    Single FFmpeg encode: seek → cut → 9:16 crop/scale → optional subtitle burn-in.
    Replaces separate cut, vertical, and burn_subtitles passes.
    """
    duration = max(0.1, end - start)
    if source_width is None or source_height is None:
        source_width, source_height = probe_video_dimensions(input_path)
    source_fps = source_fps if source_fps > 0 else probe_video_fps(input_path)

    vf = _build_vertical_filter(
        width=width,
        height=height,
        source_width=source_width,
        source_height=source_height,
        crop_x=crop_x,
        crop_y=crop_y,
        crop_w=crop_w,
        crop_h=crop_h,
        crop_x_end=crop_x_end,
        crop_y_end=crop_y_end,
        clip_duration=clip_duration,
        source_fps=source_fps,
        srt_path=srt_path,
        caption_font_size=caption_font_size,
        caption_margin_v=caption_margin_v,
        caption_outline=caption_outline,
    )

    out = str(Path(output_path).resolve())
    src = str(Path(input_path).resolve())

    run_ffmpeg([
        "-ss", str(start),
        "-i", src,
        "-t", str(duration),
        "-vf", vf,
        "-c:v", "libx264",
        "-preset", preset,
        "-crf", str(crf),
        "-c:a", "aac",
        "-b:a", "192k",
        "-movflags", "+faststart",
        out,
    ])
    return out


def burn_subtitles_only(
    input_path: str,
    output_path: str,
    subtitle_path: str,
    caption_font_size: int = 44,
    caption_margin_v: int = 100,
    caption_outline: int = 3,
    preset: str = "fast",
    crf: int = 20,
) -> str:
    """
    Burn subtitles onto an already-vertical clip (no crop).
    Re-encodes video; keeps audio.
    """
    src = str(Path(input_path).resolve())
    out = str(Path(output_path).resolve())
    sub = str(Path(subtitle_path).resolve())

    # Reuse filter builder by passing same dims and no crop.
    w, h = probe_video_dimensions(src)
    vf = _build_vertical_filter(
        width=w,
        height=h,
        source_width=w,
        source_height=h,
        srt_path=sub,
        caption_font_size=caption_font_size,
        caption_margin_v=caption_margin_v,
        caption_outline=caption_outline,
    )
    run_ffmpeg(
        [
            "-i",
            src,
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-crf",
            str(crf),
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            out,
        ]
    )
    return out


# REMOVED: Legacy dead code functions
# These were replaced by render_short_single_pass() which handles all operations in a single FFmpeg pass
# Removed functions:
#  - cut_clip() - replaced by render_short_single_pass with srt_path=None
#  - to_vertical_9_16() - replaced by render_short_single_pass with crop params
#  - burn_subtitles() - replaced by burn_subtitles_only()
# Keeping them would add ~50 lines of dead code and maintenance burden

