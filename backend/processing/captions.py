"""Caption generation: SRT export and word-level segments."""

from __future__ import annotations

import logging
from pathlib import Path

from shared.schemas.transcript import FullTranscript, TranscriptSegment

logger = logging.getLogger(__name__)


def wrap_caption_text(
    text: str,
    max_chars: int = 34,
    max_lines: int = 2,
) -> str:
    """Break long caption text into at most max_lines for 9:16 burn-in."""
    text = " ".join(text.split())
    if not text:
        return ""
    if len(text) <= max_chars:
        return text

    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip() if current else word
        if len(trial) <= max_chars:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
            if len(lines) >= max_lines:
                break
    if current and len(lines) < max_lines:
        lines.append(current)

    if not lines:
        return text[: max_chars * max_lines]

    if len(lines) > max_lines:
        lines = lines[:max_lines]
    if len(lines) == max_lines and len(words) > len(" ".join(lines).split()):
        last = lines[-1]
        if len(last) > max_chars - 1:
            lines[-1] = last[: max_chars - 1].rstrip() + "…"
        elif not last.endswith("…"):
            lines[-1] = last + "…"
    return "\n".join(lines)


def prepare_burn_segments(
    segments: list[TranscriptSegment],
    transcript_language: str = "",
    translate: bool = True,
    max_chars: int = 34,
    max_lines: int = 2,
) -> list[TranscriptSegment]:
    """Translate (if needed) and wrap segments for SRT burn-in."""
    from backend.services.caption_translator import CaptionTranslator

    originals = [s.text.strip() for s in segments]
    working = list(segments)
    if translate:
        working = CaptionTranslator().translate_segments(working, transcript_language)

    wrapped: list[TranscriptSegment] = []
    for seg, orig in zip(working, originals):
        text = wrap_caption_text(seg.text, max_chars, max_lines)
        if not text.strip() and orig:
            text = wrap_caption_text(orig, max_chars, max_lines)
        if not text.strip():
            continue
        wrapped.append(seg.model_copy(update={"text": text}))
    return wrapped


def _format_srt_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def segments_for_clip(
    transcript: FullTranscript,
    start: float,
    end: float,
    pad_sec: float = 0.15,
) -> list[TranscriptSegment]:
    """Segments overlapping the clip window, clamped to [start, end] for valid SRT times."""
    if end <= start:
        return []
    lo = max(0.0, start - pad_sec)
    hi = end + pad_sec
    clipped: list[TranscriptSegment] = []
    for s in transcript.segments:
        if not s.text.strip() or s.end <= lo or s.start >= hi:
            continue
        cs = max(start, s.start)
        ce = min(end, s.end)
        if ce <= cs + 0.05:
            continue
        clipped.append(s.model_copy(update={"start": cs, "end": ce}))
    return clipped


def generate_srt(
    segments: list[TranscriptSegment],
    clip_start: float,
    output_path: str,
) -> str:
    """Generate SRT with timestamps relative to clip start."""
    lines: list[str] = []
    for i, seg in enumerate(segments, 1):
        rel_start = max(0.0, seg.start - clip_start)
        rel_end = max(rel_start + 0.08, seg.end - clip_start)
        lines.append(str(i))
        lines.append(
            f"{_format_srt_time(rel_start)} --> {_format_srt_time(rel_end)}"
        )
        lines.append(seg.text.strip())
        lines.append("")

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    body = "\n".join(lines)
    if body and not body.endswith("\n"):
        body += "\n"
    out.write_text(body, encoding="utf-8")
    return str(out)


def resolve_burn_style_settings(
    font_size: int,
    margin_v: int,
    video_height: int = 1920,
) -> tuple[int, int, int]:
    """
    Pick readable burn-in size for 9:16 Shorts (~2.3% of frame height).
    Treats very small configured values (e.g. 16) as legacy and bumps them up.
    """
    recommended = max(36, min(52, int(video_height * 0.023)))
    effective_fs = font_size if font_size >= 32 else recommended
    effective_fs = max(32, min(56, effective_fs))
    outline = max(2, min(4, round(effective_fs / 13)))
    effective_margin = margin_v
    if effective_margin < 60:
        effective_margin = max(80, min(130, int(video_height * 0.052)))
    return effective_fs, outline, effective_margin


def generate_ass_burn(
    segments: list[TranscriptSegment],
    clip_start: float,
    output_path: str,
    width: int = 1080,
    height: int = 1920,
    font_size: int = 44,
    margin_v: int = 100,
    outline: int = 3,
) -> str:
    """ASS subtitles with explicit bottom-center placement for FFmpeg burn-in."""
    fs, outline_px, margin = resolve_burn_style_settings(font_size, margin_v, height)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,{fs},&H00FFFFFF,&H000000FF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,{outline_px},2,2,48,48,{margin},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []

    def ass_time(sec: float) -> str:
        h = int(sec // 3600)
        m = int((sec % 3600) // 60)
        s = int(sec % 60)
        cs = int(round((sec % 1) * 100))
        if cs >= 100:
            cs = 99
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

    for seg in segments:
        if not seg.text.strip():
            continue
        rel_start = max(0.0, seg.start - clip_start)
        rel_end = max(rel_start + 0.05, seg.end - clip_start)
        text = seg.text.strip().replace("\n", "\\N")
        events.append(
            f"Dialogue: 0,{ass_time(rel_start)},{ass_time(rel_end)},Default,,0,0,0,,{text}"
        )

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return str(out)


def generate_ass_highlight(
    segments: list[TranscriptSegment],
    clip_start: float,
    output_path: str,
) -> str:
    """ASS format with basic word-highlight styling for burned captions."""
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,28,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,2,1,2,40,40,160,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []

    def ass_time(sec: float) -> str:
        h = int(sec // 3600)
        m = int((sec % 3600) // 60)
        s = int(sec % 60)
        cs = int((sec % 1) * 100)
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

    for seg in segments:
        rel_start = max(0.0, seg.start - clip_start)
        rel_end = seg.end - clip_start
        text = seg.text.strip().replace("\n", " ")
        events.append(
            f"Dialogue: 0,{ass_time(rel_start)},{ass_time(rel_end)},Default,,0,0,0,,{text}"
        )

    Path(output_path).write_text(header + "\n".join(events), encoding="utf-8")
    return output_path
