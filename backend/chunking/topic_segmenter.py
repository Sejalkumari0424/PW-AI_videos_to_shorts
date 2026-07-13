"""
Transcript-based topic segmentation for clip selection without Gemini.

Splits caption segments at natural topic boundaries (pauses, intro phrases,
topic shifts) so each clip is a complete mini-lesson arc.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from backend.chunking.clip_boundary_refiner import (
    CONTINUATION_START_RE,
    TOPIC_GAP_SEC,
    _ends_sentence,
    _gap_before,
    _sort_segments,
    _starts_mid_thought,
    _topic_intro,
    _topic_shift,
)
from shared.schemas.transcript import TranscriptSegment

logger = logging.getLogger(__name__)

# YouTube Hindi CC advances ~2s per line — only large jumps are real pauses
START_GAP_TOPIC_SEC = 4.0
PAUSE_GAP_SEC = 3.0

HINDI_CONTINUATION_RE = re.compile(
    r"^("
    r"और|तो|फिर|इसीलिए|जैसा कि|जैसे|वही|यही|जो|कि|"
    r"इसका मतलब|मतलब यह"
    r")\b",
    re.IGNORECASE,
)


@dataclass
class TopicBlock:
    start_i: int
    end_i: int
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


def _start_time_gap(segments: list[TranscriptSegment], index: int) -> float:
    """Pause between caption lines (works with overlapping YouTube Hindi CC)."""
    if index <= 0:
        return START_GAP_TOPIC_SEC + 1.0
    return max(0.0, segments[index].start - segments[index - 1].start)


def _is_new_topic_start(segments: list[TranscriptSegment], index: int) -> bool:
    if index <= 0:
        return True
    seg = segments[index]
    text = seg.text.strip()
    if not text:
        return False
    if _topic_shift(seg) or _topic_intro(seg):
        return True
    if _start_time_gap(segments, index) >= START_GAP_TOPIC_SEC:
        return True
    if _gap_before(segments, index) >= PAUSE_GAP_SEC:
        return True
    if HINDI_CONTINUATION_RE.match(text) or CONTINUATION_START_RE.match(text):
        return False
    if _starts_mid_thought(text):
        return False
    return False


def _block_starts_cleanly(segments: list[TranscriptSegment], start_i: int) -> bool:
    text = segments[start_i].text.strip()
    if not text:
        return False
    if CONTINUATION_START_RE.match(text) or HINDI_CONTINUATION_RE.match(text):
        return False
    if _starts_mid_thought(text) and not (_topic_intro(segments[start_i]) or _topic_shift(segments[start_i])):
        return False
    return True


def _find_clean_start(segments: list[TranscriptSegment], start_i: int, end_i: int) -> int:
    i = start_i
    while i < end_i:
        if _block_starts_cleanly(segments, i):
            return i
        i += 1
    return start_i


def _find_topic_end(segments: list[TranscriptSegment], start_i: int, end_i: int) -> int:
    """End at last segment before the next unrelated topic shift inside the block."""
    i = end_i
    while i > start_i:
        if _ends_sentence(segments[i].text):
            if i + 1 <= end_i and _is_new_topic_start(segments, i + 1):
                return i
            if i == end_i:
                return i
        i -= 1
    return end_i


def extract_topic_blocks(
    segments: list[TranscriptSegment],
    *,
    min_duration: float = 30.0,
    max_duration: float = 90.0,
) -> list[TopicBlock]:
    """
    Group transcript segments into topic blocks bounded by pauses and topic shifts.
    """
    if not segments:
        return []

    segs = _sort_segments(segments)
    blocks: list[TopicBlock] = []
    block_start = 0

    for i in range(1, len(segs)):
        if _is_new_topic_start(segs, i):
            end_i = i - 1
            if end_i >= block_start:
                clean_start = _find_clean_start(segs, block_start, end_i)
                clean_end = _find_topic_end(segs, clean_start, end_i)
                start_t = segs[clean_start].start
                end_t = segs[clean_end].end
                dur = end_t - start_t
                if dur >= min_duration * 0.5:
                    blocks.append(
                        TopicBlock(clean_start, clean_end, start_t, end_t)
                    )
            block_start = i

    if block_start < len(segs):
        end_i = len(segs) - 1
        clean_start = _find_clean_start(segs, block_start, end_i)
        clean_end = _find_topic_end(segs, clean_start, end_i)
        start_t = segs[clean_start].start
        end_t = segs[clean_end].end
        if end_t - start_t >= min_duration * 0.5:
            blocks.append(TopicBlock(clean_start, clean_end, start_t, end_t))

    return _split_long_blocks(segs, blocks, min_duration, max_duration)


def _split_long_blocks(
    segments: list[TranscriptSegment],
    blocks: list[TopicBlock],
    min_duration: float,
    max_duration: float,
) -> list[TopicBlock]:
    result: list[TopicBlock] = []
    for block in blocks:
        if block.duration <= max_duration:
            result.append(block)
            continue

        internal_splits = [
            i
            for i in range(block.start_i + 1, block.end_i + 1)
            if _is_new_topic_start(segments, i)
            and segments[i].start - segments[block.start_i].start >= min_duration
        ]

        if internal_splits:
            sub_start = block.start_i
            for split_i in internal_splits + [block.end_i + 1]:
                end_i = split_i - 1
                if end_i >= sub_start:
                    result.extend(
                        _time_split_range(
                            segments, sub_start, end_i, min_duration, max_duration
                        )
                    )
                sub_start = split_i
        else:
            result.extend(
                _time_split_range(
                    segments, block.start_i, block.end_i, min_duration, max_duration
                )
            )

    return result


def _time_split_range(
    segments: list[TranscriptSegment],
    start_i: int,
    end_i: int,
    min_duration: float,
    max_duration: float,
) -> list[TopicBlock]:
    """Split a long range into max_duration chunks at sentence boundaries."""
    out: list[TopicBlock] = []
    i = start_i
    while i <= end_i:
        chunk_start = i
        target_end_time = segments[i].start + max_duration
        j = i
        while j < end_i and segments[j].end < target_end_time:
            j += 1
        while j < end_i and not _ends_sentence(segments[j].text):
            j += 1
        if j > end_i:
            j = end_i
        clean_start = _find_clean_start(segments, chunk_start, j)
        clean_end = _find_topic_end(segments, clean_start, j)
        start_t = segments[clean_start].start
        end_t = segments[clean_end].end
        if end_t - start_t >= min_duration * 0.5:
            out.append(TopicBlock(clean_start, clean_end, start_t, end_t))
        if j >= end_i:
            break
        i = j + 1
    return out


def text_for_block(segments: list[TranscriptSegment], block: TopicBlock) -> str:
    parts = [
        segments[i].text.strip()
        for i in range(block.start_i, block.end_i + 1)
        if segments[i].text.strip()
    ]
    return " ".join(parts)


def title_from_block_text(text: str, max_len: int = 80) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return "Topic clip"
    for sep in ".!?।":
        if sep in text[:200]:
            first = text.split(sep)[0].strip()
            if len(first) >= 12:
                return first[:max_len]
    return text[:max_len]
