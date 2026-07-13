"""Tests for transcript-aligned clip boundary refinement."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.chunking.clip_boundary_refiner import refine_clip_boundaries
from backend.processing.captions import segments_for_clip
from shared.schemas.clips import ClipCandidate
from shared.schemas.transcript import FullTranscript, TranscriptSegment


def _seg(start: float, end: float, text: str) -> TranscriptSegment:
    return TranscriptSegment(start=start, end=end, text=text)


def test_refine_expands_mid_sentence_start():
    segments = [
        _seg(0, 4, "Today we study ecosystems."),
        _seg(4, 8, "A food chain links organisms."),
        _seg(8, 12, "Plants make food via photosynthesis."),
        _seg(12, 16, "Animals eat plants or other animals."),
        _seg(16, 20, "That is the basic food chain."),
    ]
    clip = ClipCandidate(title="Food chain", start=5, end=14, score=80, reason="")
    out = refine_clip_boundaries([clip], segments, min_duration=8, max_duration=60)
    assert len(out) == 1
    assert out[0].start <= 4.0
    assert out[0].end >= 16.0


def test_drops_clip_starting_with_continuation_phrase():
    segments = [
        _seg(0, 5, "Today we learn about velocity."),
        _seg(5, 10, "Velocity is speed with direction."),
        _seg(10, 15, "That is the basic definition."),
        _seg(20, 25, "Therefore the formula is v equals d over t."),
        _seg(25, 30, "You can use this in problems."),
        _seg(30, 35, "So that is velocity in one minute."),
    ]
    clip = ClipCandidate(title="Formula", start=21, end=32, score=80, reason="")
    out = refine_clip_boundaries(
        [clip],
        segments,
        min_duration=8,
        max_duration=60,
        max_expand_sec=8.0,
    )
    assert len(out) == 0


def test_expands_back_to_topic_introduction():
    segments = [
        _seg(0, 6, "Next topic is photosynthesis."),
        _seg(6, 12, "Photosynthesis makes food in plants."),
        _seg(12, 18, "Chlorophyll captures sunlight energy."),
        _seg(18, 24, "So plants produce glucose and oxygen."),
        _seg(24, 30, "That is how photosynthesis works."),
    ]
    clip = ClipCandidate(title="Photosynthesis", start=13, end=26, score=85, reason="")
    out = refine_clip_boundaries([clip], segments, min_duration=10, max_duration=60)
    assert len(out) == 1
    assert out[0].start <= 6.0
    assert out[0].end >= 24.0


def test_segments_for_clip_clamps_times():
    transcript = FullTranscript(
        video_id="t",
        duration_sec=120,
        segments=[
            _seg(80, 90, "Earlier topic."),
            _seg(96, 99, "Inside clip only."),
            _seg(110, 120, "Later topic."),
        ],
    )
    segs = segments_for_clip(transcript, 95, 105)
    assert len(segs) == 1
    assert segs[0].start >= 95
    assert segs[0].end <= 105
