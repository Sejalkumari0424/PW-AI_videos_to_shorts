"""Tests for topic-aware clip fitting (30–60s retention window)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.chunking.topic_clip_fitter import discover_topic_windows, fit_window
from shared.schemas.clips import ClipCandidate
from shared.schemas.transcript import TranscriptSegment


def _seg(start: float, end: float, text: str) -> TranscriptSegment:
    return TranscriptSegment(start=start, end=end, text=text)


def test_fit_window_respects_max_duration():
    segments = [
        _seg(0, 4, "Today we learn about photosynthesis."),
        _seg(4, 8, "Plants use sunlight to make food."),
        _seg(8, 12, "Chlorophyll captures the light."),
        _seg(12, 16, "This process creates oxygen."),
        _seg(16, 20, "That is photosynthesis basics."),
        _seg(24, 28, "Next we study respiration."),
        _seg(28, 32, "Cells break down glucose."),
    ]
    fitted = fit_window(segments, 5, 18, min_duration=8, max_duration=15, target_duration=12)
    assert fitted is not None
    assert fitted.duration <= 15.5
    assert fitted.start <= 4.0


def test_discover_windows_non_overlapping():
    segments = []
    t = 0.0
    for i in range(40):
        segments.append(_seg(t, t + 2, f"Line {i} about topic {i // 10}."))
        t += 2.2
    windows = discover_topic_windows(segments, min_duration=8, max_duration=15, target_duration=12)
    for i, w in enumerate(windows):
        assert 8 <= w.duration <= 16
        if i > 0:
            assert windows[i - 1].end <= w.start + 2.5


def test_refine_drops_continuation_start():
    from backend.chunking.topic_clip_fitter import refine_clips_to_topics

    segments = [
        _seg(0, 5, "Today we study velocity."),
        _seg(5, 10, "Velocity is speed with direction."),
        _seg(10, 15, "That is the definition."),
        _seg(20, 25, "Therefore the formula is v equals d over t."),
        _seg(25, 30, "Use this in problems."),
    ]
    clip = ClipCandidate(title="Bad", start=21, end=28, score=80, reason="")
    out = refine_clips_to_topics(
        [clip], segments, min_duration=8, max_duration=15, target_duration=12
    )
    assert len(out) == 1
    assert out[0].start <= 5.0
    assert "Therefore" not in segments[0].text
