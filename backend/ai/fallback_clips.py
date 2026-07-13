"""
Topic-aware clip selection when Gemini is unavailable (quota, API errors).

Uses topic_clip_fitter — strict 30–60s windows at real topic boundaries.
"""

from __future__ import annotations

import logging

from backend.chunking.topic_clip_fitter import discover_topic_windows
from backend.chunking.topic_segmenter import text_for_block, title_from_block_text
from backend.config import get_settings
from backend.services.text_translator import translate_text
from shared.schemas.clips import ClipCandidate
from shared.schemas.transcript import FullTranscript, TranscriptSegment

logger = logging.getLogger(__name__)


def _block_score(text: str, duration: float, target: float) -> float:
    words = len(text.split())
    if duration <= 0:
        return 0.0
    # Prefer clips near target duration (retention sweet spot)
    length_penalty = abs(duration - target) * 0.8
    return words + 30.0 - length_penalty


def generate_fallback_clips(
    transcript: FullTranscript,
    max_clips: int = 5,
) -> list[ClipCandidate]:
    """
    Pick complete topic windows from timed segments without Gemini.
    """
    settings = get_settings()
    segments = transcript.segments
    if not segments:
        return []

    min_clip = float(settings.clip_min_duration)
    max_clip = float(settings.clip_max_duration)
    target = float(settings.clip_target_duration)

    windows = discover_topic_windows(
        segments,
        min_duration=min_clip,
        max_duration=max_clip,
        target_duration=target,
    )
    if not windows:
        logger.warning("No topic windows found in transcript")
        return []

    segs_sorted = sorted(segments, key=lambda s: (s.start, s.end))
    candidates: list[tuple[float, ClipCandidate]] = []

    for win in windows:
        from backend.chunking.topic_segmenter import TopicBlock

        block = TopicBlock(win.start_i, win.end_i, win.start, win.end)
        text = text_for_block(segs_sorted, block)
        if not text.strip():
            continue
        dur = win.duration
        if dur < min_clip or dur > max_clip + 0.5:
            continue
        title = translate_text(title_from_block_text(text), transcript.language)
        score = min(90.0, 50.0 + _block_score(text, dur, target))
        candidates.append(
            (
                score,
                ClipCandidate(
                    title=title[:80],
                    start=round(win.start, 2),
                    end=round(win.end, 2),
                    score=score,
                    reason="Topic-fitted from transcript (Gemini unavailable)",
                    hook_type="educational",
                    clip_type="standalone",
                ),
            )
        )

    candidates.sort(key=lambda x: x[0], reverse=True)

    selected: list[ClipCandidate] = []
    for _score, clip in candidates:
        if len(selected) >= max_clips:
            break
        overlap = any(
            not (clip.end <= s.start + 2 or clip.start >= s.end - 2)
            for s in selected
        )
        if overlap:
            continue
        selected.append(clip)

    selected.sort(key=lambda c: c.start)

    logger.info(
        "Topic fitter: %d windows → %d clips (%.0f–%.0fs target)",
        len(windows),
        len(selected),
        min_clip,
        max_clip,
    )
    return selected
