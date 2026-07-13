"""Clip descriptions and links back to the source YouTube video."""

from __future__ import annotations

import logging
import re
from urllib.parse import parse_qs, urlparse, urlunparse

from backend.services.text_translator import translate_text
from shared.schemas.clips import ClipCandidate
from shared.schemas.transcript import FullTranscript, TranscriptSegment

logger = logging.getLogger(__name__)


def extract_youtube_video_id(url: str) -> str | None:
    if not url:
        return None
    url = url.strip()
    if "youtu.be/" in url:
        return url.split("youtu.be/")[-1].split("?")[0].split("&")[0]
    parsed = urlparse(url)
    if parsed.hostname and "youtube.com" in parsed.hostname:
        qs = parse_qs(parsed.query)
        if "v" in qs and qs["v"]:
            return qs["v"][0]
    return None


def build_source_timestamp_url(youtube_url: str, start_sec: float) -> str:
    """YouTube watch URL that opens at the clip's start time."""
    video_id = extract_youtube_video_id(youtube_url)
    if not video_id:
        return youtube_url
    t = max(0, int(start_sec))
    return f"https://www.youtube.com/watch?v={video_id}&t={t}s"


def build_source_url(youtube_url: str) -> str:
    video_id = extract_youtube_video_id(youtube_url)
    if video_id:
        return f"https://www.youtube.com/watch?v={video_id}"
    return youtube_url


def _segments_in_clip(
    segments: list[TranscriptSegment], start: float, end: float
) -> list[TranscriptSegment]:
    return [s for s in segments if s.end > start and s.start < end]


def _summarize_clip_text(text: str, max_chars: int = 300) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return ""
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    last_space = cut.rfind(" ")
    if last_space > max_chars // 2:
        cut = cut[:last_space]
    return cut.rstrip(".,; ") + "…"


def description_for_clip(
    clip: ClipCandidate,
    transcript: FullTranscript,
    *,
    video_title: str | None = None,
) -> str:
    """Short English description of what the clip teaches (from transcript text)."""
    segs = _segments_in_clip(transcript.segments, clip.start, clip.end)
    if not segs:
        return clip.reason or clip.title

    body = " ".join(s.text.strip() for s in segs if s.text.strip())
    summary = _summarize_clip_text(body, max_chars=280)
    if transcript.language:
        summary = translate_text(summary, transcript.language)

    prefix = f"In this clip"
    if video_title and not video_title.endswith(".mp4"):
        short_title = video_title[:60] + ("…" if len(video_title) > 60 else "")
        prefix = f"From «{short_title}»"

    if clip.title and clip.title not in summary[:40]:
        return f"{prefix}: {clip.title}. {summary}"
    return f"{prefix}: {summary}"


def enrich_clips_with_metadata(
    clips: list[ClipCandidate],
    transcript: FullTranscript,
    youtube_url: str,
    video_title: str | None = None,
) -> list[ClipCandidate]:
    """Attach description + source video links to each clip."""
    source = build_source_url(youtube_url)
    enriched: list[ClipCandidate] = []

    for clip in clips:
        desc = clip.description or description_for_clip(
            clip, transcript, video_title=video_title
        )
        ts_url = build_source_timestamp_url(youtube_url, clip.start)
        enriched.append(
            clip.model_copy(
                update={
                    "description": desc[:500],
                    "source_url": source,
                    "source_timestamp_url": ts_url,
                }
            )
        )
    return enriched
