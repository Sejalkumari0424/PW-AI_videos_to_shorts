"""
Single source of truth for clip start/end timing.

Goals:
- Start at topic introduction (not mid-sentence)
- End when the speaker finishes that topic (before the next one)
- Keep clips 30–60s for viewer retention (target ~45s)
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from backend.chunking.clip_boundary_refiner import (
    CONCLUSION_RE,
    CONTINUATION_START_RE,
    TOPIC_GAP_SEC,
    _ends_sentence,
    _gap_after,
    _gap_before,
    _sort_segments,
    _starts_mid_thought,
    _topic_intro,
    _topic_shift,
)
from shared.schemas.clips import ClipCandidate
from shared.schemas.transcript import TranscriptSegment

logger = logging.getLogger(__name__)

# YouTube Hindi CC: ~2s per line; 4s+ start jump = real pause
START_GAP_PAUSE_SEC = 4.0

WEAK_START_RE = re.compile(
    r"^("
    r"first of all|it happens|ok\.??|okay|yes|no|so|well|"
    r"right|now|yeah|hmm|see|look"
    r")\b",
    re.IGNORECASE,
)

HINDI_CONTINUATION_RE = re.compile(
    r"^("
    r"और|तो|फिर|इसीलिए|जैसा कि|जैसे|वही|यही|जो|कि|"
    r"इसका मतलब|मतलब यह"
    r")\b",
    re.IGNORECASE,
)

TOPIC_END_RE = re.compile(
    r"("
    r"so that'?s|that'?s all|in summary|to summarize|got it|clear\??|"
    r"hope you understood|this is why|that'?s why|"
    r"तो यही|समझ गए|यही है|इतना ही|समझ में आया|ठीक है\??|"
    r"बस इतना|याद रख|ध्यान रख"
    r")\b",
    re.IGNORECASE,
)


@dataclass
class FittedWindow:
    start_i: int
    end_i: int
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


def _start_time_gap(segments: list[TranscriptSegment], index: int) -> float:
    if index <= 0:
        return START_GAP_PAUSE_SEC + 1.0
    return max(0.0, segments[index].start - segments[index - 1].start)


def _is_topic_boundary(segments: list[TranscriptSegment], index: int) -> bool:
    if index <= 0:
        return True
    seg = segments[index]
    text = seg.text.strip()
    if not text:
        return False
    if _topic_shift(seg) or _topic_intro(seg):
        return True
    if _start_time_gap(segments, index) >= START_GAP_PAUSE_SEC:
        return True
    if _gap_before(segments, index) >= TOPIC_GAP_SEC + 0.5:
        return True
    return False


def _is_utterance_end(segments: list[TranscriptSegment], index: int) -> bool:
    """Hindi auto-CC rarely has । — treat pauses between lines as utterance ends."""
    text = segments[index].text.strip()
    if not text:
        return False
    if _ends_sentence(text):
        return True
    if index >= len(segments) - 1:
        return True
    if _gap_after(segments, index) >= 1.2:
        return True
    if _start_time_gap(segments, index + 1) >= 3.0:
        return True
    return False


def _valid_clip_start(segments: list[TranscriptSegment], index: int) -> bool:
    text = segments[index].text.strip()
    if not text:
        return False
    if CONTINUATION_START_RE.match(text) or HINDI_CONTINUATION_RE.match(text):
        return False
    if WEAK_START_RE.match(text) and not (
        _topic_intro(segments[index]) or _topic_shift(segments[index])
    ):
        return False
    if _starts_mid_thought(text) and not (_topic_intro(segments[index]) or _topic_shift(segments[index])):
        return False
    return True


def _find_intro_start(
    segments: list[TranscriptSegment],
    from_i: int,
    earliest_i: int,
    max_lookback_sec: float,
) -> int:
    anchor = segments[from_i].start
    if _valid_clip_start(segments, from_i) and (
        _topic_intro(segments[from_i]) or _topic_shift(segments[from_i])
    ):
        return from_i

    best = from_i
    i = from_i
    while i > earliest_i:
        if anchor - segments[i - 1].start > max_lookback_sec:
            break
        i -= 1
        if _topic_intro(segments[i]) or _topic_shift(segments[i]):
            return i
        if _valid_clip_start(segments, i):
            best = i
        if _gap_before(segments, i) > TOPIC_GAP_SEC:
            break

    return best if _valid_clip_start(segments, best) else from_i


def _should_stop_after_segment(
    segments: list[TranscriptSegment],
    end_i: int,
    start_time: float,
    min_duration: float,
) -> bool:
    dur = segments[end_i].end - start_time
    if dur < min_duration:
        return False
    if not _is_utterance_end(segments, end_i):
        return False

    text = segments[end_i].text
    if TOPIC_END_RE.search(text) or CONCLUSION_RE.search(text):
        return True

    if end_i >= len(segments) - 1:
        return True

    nxt = segments[end_i + 1]
    if _topic_shift(nxt) or _topic_intro(nxt):
        return True
    if _gap_after(segments, end_i) >= TOPIC_GAP_SEC:
        return True
    if _start_time_gap(segments, end_i + 1) >= START_GAP_PAUSE_SEC:
        return True

    return False


def _find_topic_end_index(
    segments: list[TranscriptSegment],
    start_i: int,
    min_duration: float,
    max_duration: float,
    hard_end_i: int | None = None,
    target_duration: float = 45.0,
) -> int:
    """
    Scan forward from start_i; stop at the best topic boundary within max_duration.
    """
    start_time = segments[start_i].start
    limit_i = hard_end_i if hard_end_i is not None else len(segments) - 1
    candidates: list[int] = []

    for j in range(start_i, min(limit_i, len(segments) - 1) + 1):
        dur = segments[j].end - start_time
        if dur > max_duration:
            break
        if dur < min_duration:
            continue
        if not _is_utterance_end(segments, j):
            continue
        candidates.append(j)
        if _should_stop_after_segment(segments, j, start_time, min_duration):
            return j

    if not candidates:
        for j in range(start_i, min(limit_i, len(segments) - 1) + 1):
            dur = segments[j].end - start_time
            if min_duration <= dur <= max_duration:
                return j
        return min(limit_i, start_i)

    return min(
        candidates,
        key=lambda j: abs(segments[j].end - start_time - target_duration),
    )


def fit_window(
    segments: list[TranscriptSegment],
    approx_start: float,
    approx_end: float,
    *,
    min_duration: float = 30.0,
    max_duration: float = 60.0,
    target_duration: float = 45.0,
    max_lookback_sec: float = 25.0,
) -> FittedWindow | None:
    """Fit one clip window to topic boundaries within duration limits."""
    segs = _sort_segments(segments)
    if not segs:
        return None

    # Map approximate times to segment indices
    start_i = 0
    end_i = len(segs) - 1
    for i, s in enumerate(segs):
        if s.end > approx_start:
            start_i = i
            break
    for i in range(len(segs) - 1, -1, -1):
        if segs[i].start < approx_end:
            end_i = i
            break

    start_i = _find_intro_start(segs, start_i, 0, max_lookback_sec)
    if not _valid_clip_start(segs, start_i):
        return None

    end_i = _find_topic_end_index(
        segs, start_i, min_duration, max_duration, hard_end_i=end_i
    )

    start_t = segs[start_i].start
    end_t = segs[end_i].end
    dur = end_t - start_t

    if dur < min_duration:
        return None
    if dur > max_duration + 0.5:
        # Hard trim at last sentence before max
        end_i = _find_topic_end_index(segs, start_i, min_duration, max_duration)
        end_t = segs[end_i].end
        dur = end_t - start_t

    if dur > max_duration + 0.5 or dur < min_duration:
        return None

    return FittedWindow(start_i, end_i, start_t, end_t)


def discover_topic_windows(
    segments: list[TranscriptSegment],
    *,
    min_duration: float = 30.0,
    max_duration: float = 60.0,
    target_duration: float = 45.0,
) -> list[FittedWindow]:
    """
    Walk transcript topic boundaries and emit 30–60s windows.
    Splits long spans at sub-topic points near target_duration.
    """
    segs = _sort_segments(segments)
    if not segs:
        return []

    boundaries = [i for i in range(len(segs)) if _is_topic_boundary(segs, i)]
    if not boundaries:
        boundaries = [0]

    windows: list[FittedWindow] = []
    last_end_time = -1.0

    for b_idx, b_start in enumerate(boundaries):
        b_end = (
            boundaries[b_idx + 1] - 1
            if b_idx + 1 < len(boundaries)
            else len(segs) - 1
        )
        if b_end <= b_start:
            continue

        start_i = _find_intro_start(segs, b_start, b_start, max_lookback_sec=20.0)
        if not _valid_clip_start(segs, start_i):
            continue
        if segs[start_i].start < last_end_time + 2.0:
            start_i = _first_index_after(segs, last_end_time + 2.0, b_end)
            if start_i is None or not _valid_clip_start(segs, start_i):
                continue

        cursor = start_i
        while cursor <= b_end:
            start_t = segs[cursor].start
            end_i = _find_topic_end_index(
                segs, cursor, min_duration, max_duration, hard_end_i=b_end
            )

            # Prefer end near target_duration (retention) when topic allows
            for j in range(cursor, min(b_end, len(segs) - 1) + 1):
                d = segs[j].end - start_t
                if d > max_duration:
                    break
                if d >= min_duration and _is_utterance_end(segs, j):
                    end_i = j
                    if d >= target_duration and _should_stop_after_segment(
                        segs, j, start_t, min_duration
                    ):
                        break
                    if d >= target_duration + 8:
                        break

            w = FittedWindow(cursor, end_i, segs[cursor].start, segs[end_i].end)
            if w.duration < min_duration or w.duration > max_duration + 0.5:
                break
            if w.start >= last_end_time + 1.5:
                windows.append(w)
                last_end_time = w.end

            if end_i >= b_end:
                break
            cursor = end_i + 1
            while cursor <= b_end and not _valid_clip_start(segs, cursor):
                cursor += 1

    return windows


def _first_index_after(
    segments: list[TranscriptSegment], t: float, max_i: int
) -> int | None:
    for i, s in enumerate(segments):
        if i > max_i:
            return None
        if s.start >= t:
            return i
    return None


def refine_clips_to_topics(
    clips: list[ClipCandidate],
    segments: list[TranscriptSegment],
    *,
    min_duration: float = 30.0,
    max_duration: float = 60.0,
    target_duration: float = 45.0,
    max_lookback_sec: float = 25.0,
    video_duration: float | None = None,
) -> list[ClipCandidate]:
    """Refine AI/heuristic clips to proper topic boundaries (strict 30–60s)."""
    if not clips or not segments:
        return clips

    segs = _sort_segments(segments)
    ordered = sorted(clips, key=lambda c: c.start)
    refined: list[ClipCandidate] = []
    prev_end: float | None = None

    for clip in ordered:
        earliest = (prev_end or 0.0) + 2.0
        fitted = fit_window(
            segs,
            max(clip.start, earliest),
            clip.end,
            min_duration=min_duration,
            max_duration=max_duration,
            target_duration=target_duration,
            max_lookback_sec=max_lookback_sec,
        )
        if fitted is None:
            logger.info("Dropping clip %r — could not fit topic window", clip.title)
            continue

        new_start = max(earliest, fitted.start)
        new_end = fitted.end
        if new_end - new_start < min_duration:
            continue
        if new_end - new_start > max_duration + 0.5:
            continue

        updated = clip.model_copy(
            update={"start": round(new_start, 2), "end": round(new_end, 2)}
        )
        refined.append(updated)
        prev_end = updated.end
        logger.info(
            "Fitted clip %r: %.1f–%.1f → %.1f–%.1f (%.1fs)",
            clip.title,
            clip.start,
            clip.end,
            updated.start,
            updated.end,
            updated.end - updated.start,
        )

    return refined
