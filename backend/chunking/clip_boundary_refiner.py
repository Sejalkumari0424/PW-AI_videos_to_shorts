"""
Align AI clip windows to real transcript segment boundaries.

Gemini start/end times are approximate; this module snaps, expands, and trims
clips so each short is a self-contained mini-lesson — not a mid-lecture excerpt.
"""

from __future__ import annotations

import logging
import re
from typing import Sequence

from shared.schemas.clips import ClipCandidate
from shared.schemas.transcript import TranscriptSegment

logger = logging.getLogger(__name__)

# Pause between speaker beats / topic shifts (seconds)
TOPIC_GAP_SEC = 2.0
# Min space between two rendered clips
MIN_GAP_BETWEEN_CLIPS_SEC = 2.0

SENTENCE_END = ".!?…।"

TOPIC_SHIFT_RE = re.compile(
    r"^("
    r"now|next|so|today|okay|ok|alright|let'?s|chapter|topic|unit|lesson|part|"
    r"first|second|third|what is|how does|why does|we will|i will|let us|"
    r"another|the next|moving on|remember|listen|important|"
    r"अब|तो|अगला|अगले|अगला स्टेप|अगले स्टेप|चलो|चलते|चलिए|देखो|तो अब|ठीक है|पार्ट|यूनिट|चैप्टर|आइए|समझते|पढ़ेंगे|"
    r"दूसरी|तीसरी|पहली|सुनो|ध्यान|याद रख|समझो|बताता|बताती|चलिए|देखिए|"
    r"एक बात|महत्वपूर्ण|ध्यान दो"
    r")\b",
    re.IGNORECASE,
)

TOPIC_INTRO_RE = re.compile(
    r"^("
    r"today|let'?s (?:learn|understand|see|start|talk)|we (?:will|are going to)|"
    r"what is|what are|how (?:does|do|to)|why (?:does|do)|the concept of|"
    r"introduction to|in this (?:part|section)|first[, ]|to begin|"
    r"आज|आइए|समझते हैं|पढ़ेंगे|क्या है|क्या होता|चलिए"
    r")\b",
    re.IGNORECASE,
)

MID_THOUGHT_RE = re.compile(
    r"^("
    r"and|but|because|so|or|which|that|this|then|also|however|therefore|thus|hence|"
    r"और|लेकिन|क्योंकि|जो|कि|तथा|फिर|इसलिए"
    r")\b",
    re.IGNORECASE,
)

# Phrases that assume prior context — clip must expand backward or be dropped
CONTINUATION_START_RE = re.compile(
    r"^("
    r"as i (?:said|mentioned|told|explained)|"
    r"like i (?:said|mentioned)|"
    r"continuing (?:from|where)|"
    r"so (?:as|remember|now)|"
    r"therefore|thus|hence|"
    r"this formula|that formula|this equation|that equation|"
    r"which (?:we|i) (?:saw|discussed|learned|derived)|"
    r"as we (?:saw|discussed|said)|going back to|"
    r"इसीलिए|जैसा कि|जैसे मैंने|और इसीलिए|तो इसीलिए|जैसा मैंने"
    r")\b",
    re.IGNORECASE,
)

CONCLUSION_RE = re.compile(
    r"("
    r"so that'?s|in summary|to summarize|that'?s why|this is why|"
    r"hope you understood|got it\??|clear\??|"
    r"तो यही|समझ गए|यही है|इतना ही"
    r")\b",
    re.IGNORECASE,
)


def _sort_segments(segments: Sequence[TranscriptSegment]) -> list[TranscriptSegment]:
    return sorted(segments, key=lambda s: (s.start, s.end))


def _ends_sentence(text: str) -> bool:
    """Check if text ends with a sentence boundary."""
    if not text or not text.strip():
        return False
    
    t = text.strip()
    
    # Check for explicit sentence endings
    if t[-1] in SENTENCE_END:
        return True
    
    # Check for common Hindi/English sentence enders
    lower_t = t.lower()
    
    # Check for common end phrases in Hindi
    sentence_end_phrases = [
        'hain', 'ho', 'hai', 'hoge', 'honge', 'honga',
        'aati hai', 'ati hain',
        'raha hai', 'rahe hain', 'rahi hai', 'rahe ho',
        'sakta hai', 'sakti hai', 'sakte hain',
        'karta hai', 'karti hai', 'karte hain',
        'gaya', 'gayi', 'gaye', 'gayin',
        'diya', 'di', 'diye', 'diyen',
    ]
    
    # Check if ends with any of these phrases
    for phrase in sentence_end_phrases:
        if lower_t.endswith(phrase):
            return True
    
    # Check for natural pauses (multiple spaces, newlines)
    if '\n' in t or '  ' in t:
        return True
    
    return False


def _starts_mid_thought(text: str) -> bool:
    t = text.strip()
    if not t:
        return True
    if CONTINUATION_START_RE.match(t):
        return True
    if MID_THOUGHT_RE.match(t):
        return True
    if t[0].islower() and t[0].isascii():
        return True
    return False


def _topic_shift(seg: TranscriptSegment) -> bool:
    return bool(TOPIC_SHIFT_RE.match(seg.text.strip()))


def _topic_intro(seg: TranscriptSegment) -> bool:
    return bool(TOPIC_INTRO_RE.match(seg.text.strip()))


def _gap_before(segments: list[TranscriptSegment], index: int) -> float:
    if index <= 0:
        return TOPIC_GAP_SEC + 1.0
    return max(0.0, segments[index].start - segments[index - 1].end)


def _gap_after(segments: list[TranscriptSegment], index: int) -> float:
    if index >= len(segments) - 1:
        return TOPIC_GAP_SEC + 1.0
    return max(0.0, segments[index + 1].start - segments[index].end)


def _first_overlap_index(segments: list[TranscriptSegment], t: float) -> int:
    lo, hi = 0, len(segments)
    while lo < hi:
        mid = (lo + hi) // 2
        if segments[mid].end <= t:
            lo = mid + 1
        else:
            hi = mid
    return min(lo, len(segments) - 1)


def _last_overlap_index(segments: list[TranscriptSegment], t: float) -> int:
    lo, hi = 0, len(segments)
    while lo < hi:
        mid = (lo + hi) // 2
        if segments[mid].start < t:
            lo = mid + 1
        else:
            hi = mid
    return max(0, lo - 1)


def _indices_for_window(
    segments: list[TranscriptSegment],
    start: float,
    end: float,
) -> tuple[int, int] | None:
    if not segments or end <= start:
        return None
    first = _first_overlap_index(segments, start)
    last = _last_overlap_index(segments, end)
    if first > last:
        mid = _first_overlap_index(segments, (start + end) / 2)
        return mid, mid
    return first, last


def _find_topic_intro_index(
    segments: list[TranscriptSegment],
    start_i: int,
    earliest: float,
    max_expand: float,
) -> int:
    """
    Walk backward to the segment where the topic is introduced.
    Prefer topic-intro phrases; stop at long pauses or prior topic shifts.
    """
    i = start_i
    best = start_i
    anchor_time = segments[start_i].start

    if _topic_intro(segments[i]) or _topic_shift(segments[i]):
        return i

    while i > 0:
        if anchor_time - segments[i - 1].start > max_expand:
            break
        if segments[i - 1].start < earliest:
            break
        if _gap_before(segments, i) > TOPIC_GAP_SEC:
            break
        i -= 1
        if _topic_intro(segments[i]) or _topic_shift(segments[i]):
            best = i
            break
        if not _starts_mid_thought(segments[i].text) and not CONTINUATION_START_RE.match(
            segments[i].text.strip()
        ):
            best = i

    return best


def _expand_start(
    segments: list[TranscriptSegment],
    start_i: int,
    earliest: float,
    prev_clip_end: float | None,
    max_expand: float,
) -> int:
    """Expand start backwards to find a natural beginning (topic intro or sentence start)."""
    i = start_i
    floor = max(0.0, earliest)
    anchor = segments[start_i].start

    # First pass: walk backward while we have context
    while i > 0:
        if anchor - segments[i - 1].start > max_expand:
            break
        if prev_clip_end is not None and segments[i - 1].end <= prev_clip_end + MIN_GAP_BETWEEN_CLIPS_SEC:
            break
        if segments[i - 1].start < floor:
            break
        
        # Strong stopping points
        if _gap_before(segments, i) > TOPIC_GAP_SEC:
            if _topic_intro(segments[i]) or not _starts_mid_thought(segments[i].text):
                break
        
        if _topic_shift(segments[i]) and not _starts_mid_thought(segments[i].text):
            break
        
        # Continue only if next segment is part of ongoing thought
        need_prev = _starts_mid_thought(segments[i].text) or not _ends_sentence(
            segments[i - 1].text
        )
        if not need_prev:
            break
        i -= 1

    # Second pass: if we have a topic intro marker, reach back to it
    if _starts_mid_thought(segments[i].text):
        intro_i = _find_topic_intro_index(segments, i, floor, max_expand)
        if intro_i < i:
            i = intro_i

    return i


def _expand_end(
    segments: list[TranscriptSegment],
    end_i: int,
    latest: float,
    next_clip_start: float | None,
    max_expand: float,
    semantic_max_end: float,
) -> int:
    """Expand end to include complete thoughts, stopping at natural boundaries.
    CRITICAL: Always end at a complete sentence or topic boundary."""
    i = end_i
    ceiling = min(latest, semantic_max_end)
    anchor = segments[end_i].end

    # Phase 1: Expand while we can find more content
    extended_i = i
    while i < len(segments) - 1:
        if segments[i].end - anchor > max_expand + 60:
            break
        if next_clip_start is not None and segments[i + 1].start >= next_clip_start - MIN_GAP_BETWEEN_CLIPS_SEC:
            break
        if segments[i + 1].start > ceiling:
            break
        
        # Preferred stopping: Complete sentence + natural boundary
        if _gap_after(segments, i) > TOPIC_GAP_SEC and _ends_sentence(segments[i].text):
            extended_i = i
            break
        if _topic_shift(segments[i + 1]) and _ends_sentence(segments[i].text):
            extended_i = i
            break
        if _ends_sentence(segments[i].text) and CONCLUSION_RE.search(segments[i].text):
            extended_i = i
            break
        if _ends_sentence(segments[i].text) and not _starts_mid_thought(segments[i + 1].text):
            extended_i = i
            break
        
        i += 1
    
    # Phase 2: CRITICAL - Back up to ensure we end at a complete sentence
    # If we're still extending, keep looking for a sentence boundary
    i = extended_i
    
    # Extend only if next segment completes current thought
    while i < len(segments) - 1:
        if segments[i + 1].start > ceiling:
            break
        if _topic_shift(segments[i + 1]):
            break
        if _ends_sentence(segments[i].text):
            break
        i += 1
    
    # Phase 3: Final safety - if no sentence ending found, at least ensure topic boundary
    if not _ends_sentence(segments[i].text) and i < len(segments) - 1:
        # Back up to last sentence ending before current position
        search_i = i
        while search_i > end_i and not _ends_sentence(segments[search_i].text):
            search_i -= 1
        if _ends_sentence(segments[search_i].text) and search_i > end_i:
            i = search_i

    return i


def _trim_end_to_max(
    segments: list[TranscriptSegment],
    start_i: int,
    end_i: int,
    preferred_max_end: float,
    semantic_max_end: float,
) -> int:
    """STRICT: Trim only at sentence boundaries. Never cut mid-sentence."""
    i = end_i
    hard_end = semantic_max_end

    # Step 1: If exceeding hard limit, back up to last sentence ending
    while i > start_i and segments[i].end > hard_end:
        if _ends_sentence(segments[i].text):
            return i
        i -= 1
    
    # Safety check - if we went too far back, move forward but stay at sentence boundary
    if i == start_i and segments[i].end > hard_end:
        while i < end_i and segments[i].end > hard_end:
            i += 1
        i = max(start_i, i - 1)
        return i
    
    if i == start_i:
        return start_i

    # Step 2: If within acceptable range but above preferred, find sentence boundary
    if segments[i].end > preferred_max_end:
        # Back up to find last sentence ending below preferred max
        search_i = i
        while search_i > start_i and segments[search_i].end > preferred_max_end:
            if _ends_sentence(segments[search_i].text):
                return search_i
            search_i -= 1
        
        # If found a sentence boundary below preferred, use it
        if search_i > start_i and _ends_sentence(segments[search_i].text):
            return search_i
    
    # Step 3: Final fallback - return best position
    return max(start_i, i)


def _clip_start_is_valid(segments: list[TranscriptSegment], start_i: int) -> bool:
    text = segments[start_i].text.strip()
    if not text:
        return False
    if CONTINUATION_START_RE.match(text):
        return False
    if _starts_mid_thought(text) and not _topic_intro(segments[start_i]):
        return False
    return True


def _clip_end_is_valid(segments: list[TranscriptSegment], end_i: int) -> bool:
    return _ends_sentence(segments[end_i].text)


def refine_clip_boundaries(
    clips: list[ClipCandidate],
    segments: Sequence[TranscriptSegment],
    *,
    min_duration: float = 30.0,
    max_duration: float = 45.0,  # target upper bound per user request
    semantic_max_duration: float | None = None,
    max_expand_sec: float = 30.0,  # tighter expansion per user request
    video_duration: float | None = None,
) -> list[ClipCandidate]:
    """
    Snap each clip to transcript segment edges and enforce mini-lesson completeness.
    """
    if not clips or not segments:
        return clips

    semantic_max = semantic_max_duration if semantic_max_duration is not None else max(
        max_duration, max_duration + 30.0
    )

    segs = _sort_segments(segments)
    if video_duration is None:
        video_duration = segs[-1].end if segs else 0.0

    ordered = sorted(clips, key=lambda c: c.start)
    refined: list[ClipCandidate] = []
    prev_end: float | None = None

    for idx, clip in enumerate(ordered):
        next_start = ordered[idx + 1].start if idx + 1 < len(ordered) else None
        latest = (
            next_start - MIN_GAP_BETWEEN_CLIPS_SEC
            if next_start is not None
            else video_duration
        )
        search_earliest = segs[0].start
        clip_earliest = (
            prev_end + MIN_GAP_BETWEEN_CLIPS_SEC
            if prev_end is not None
            else search_earliest
        )

        window = _indices_for_window(segs, clip.start, clip.end)
        if window is None:
            logger.warning(
                "No transcript overlap for clip %r (%.1f–%.1f)", clip.title, clip.start, clip.end
            )
            continue

        start_i, end_i = window
        start_i = _expand_start(segs, start_i, search_earliest, prev_end, max_expand_sec)

        intro_i = _find_topic_intro_index(segs, start_i, search_earliest, max_expand_sec)
        if intro_i < start_i and (
            _topic_intro(segs[intro_i]) or _topic_shift(segs[intro_i])
        ):
            start_i = intro_i

        end_i = _expand_end(
            segs,
            end_i,
            latest,
            next_start,
            max_expand_sec,
            segs[start_i].start + semantic_max,
        )

        if not _clip_start_is_valid(segs, start_i):
            intro_i = _find_topic_intro_index(segs, start_i, search_earliest, max_expand_sec)
            if _clip_start_is_valid(segs, intro_i):
                start_i = intro_i
            else:
                logger.info(
                    "Dropping clip %r — cannot reach topic introduction (starts: %r)",
                    clip.title,
                    segs[start_i].text[:60],
                )
                continue

        new_start = segs[start_i].start
        new_end = segs[end_i].end

        if new_end - new_start > max_duration:
            end_i = _trim_end_to_max(
                segs,
                start_i,
                end_i,
                new_start + max_duration,
                new_start + semantic_max,
            )
            new_end = segs[end_i].end

        if new_end - new_start < min_duration and end_i < len(segs) - 1:
            end_i = _expand_end(
                segs,
                end_i,
                min(new_start + semantic_max, latest),
                next_start,
                max_expand_sec,
                new_start + semantic_max,
            )
            new_end = min(segs[end_i].end, new_start + semantic_max)

        new_start = max(clip_earliest, new_start)
        new_end = min(latest, new_end)

        # Ensure clip ends at a sentence boundary (user preference)
        if not _ends_sentence(segs[end_i].text):
            # Try extending forward within max_duration to reach a sentence end
            i = end_i
            while i < len(segs) - 1 and segs[i].end - new_start <= max_duration:
                i += 1
                if _ends_sentence(segs[i].text) and segs[i].end - new_start <= max_duration:
                    end_i = i
                    new_end = segs[i].end
                    break
            # If still not a sentence end, backtrack to previous sentence end within max_duration
            if not _ends_sentence(segs[end_i].text):
                i = end_i
                while i > start_i:
                    if _ends_sentence(segs[i].text) and segs[i].end - new_start <= max_duration:
                        end_i = i
                        new_end = segs[i].end
                        break
                    i -= 1

        if not _clip_end_is_valid(segs, end_i) and end_i < len(segs) - 1:
            for j in range(end_i + 1, min(end_i + 4, len(segs))):
                if segs[j].start > new_start + semantic_max:
                    break
                if _topic_shift(segs[j]):
                    break
                end_i = j
                new_end = segs[j].end
                if _ends_sentence(segs[j].text):
                    break

        if new_end - new_start < min_duration:
            logger.debug(
                "Dropping clip %r after refine (%.1fs < min %.1fs)",
                clip.title,
                new_end - new_start,
                min_duration,
            )
            continue

        if prev_end is not None and new_start < prev_end + MIN_GAP_BETWEEN_CLIPS_SEC:
            new_start = prev_end + MIN_GAP_BETWEEN_CLIPS_SEC
        if new_end <= new_start:
            continue

        if not _clip_start_is_valid(segs, start_i):
            logger.info(
                "Dropping clip %r — start still references prior context",
                clip.title,
            )
            continue

        updated = clip.model_copy(
            update={
                "start": round(new_start, 2),
                "end": round(new_end, 2),
            }
        )
        refined.append(updated)
        prev_end = updated.end
        logger.info(
            "Refined clip %r: %.1f–%.1f → %.1f–%.1f (%.1fs)",
            clip.title,
            clip.start,
            clip.end,
            updated.start,
            updated.end,
            updated.end - updated.start,
        )

    return refined
