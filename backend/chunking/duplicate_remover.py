"""Remove duplicate clip candidates from overlapping chunk analysis."""

from __future__ import annotations

import logging

from shared.schemas.clips import ClipCandidate

logger = logging.getLogger(__name__)


def temporal_iou(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    """Intersection-over-union for time intervals."""
    inter_start = max(a_start, b_start)
    inter_end = min(a_end, b_end)
    if inter_end <= inter_start:
        return 0.0
    inter = inter_end - inter_start
    union = (a_end - a_start) + (b_end - b_start) - inter
    return inter / union if union > 0 else 0.0


def remove_duplicates(
    clips: list[ClipCandidate],
    iou_threshold: float = 0.35,
    time_tolerance_sec: float = 3.0,
) -> tuple[list[ClipCandidate], int]:
    """
    Deduplicate clips detected in overlapping chunk windows.
    Keeps higher-scored clip when segments overlap.
    """
    if not clips:
        return [], 0

    sorted_clips = sorted(clips, key=lambda c: c.score, reverse=True)
    kept: list[ClipCandidate] = []
    removed_count = 0

    for candidate in sorted_clips:
        is_duplicate = False
        for existing in kept:
            iou = temporal_iou(
                candidate.start, candidate.end,
                existing.start, existing.end,
            )
            start_close = abs(candidate.start - existing.start) <= time_tolerance_sec
            end_close = abs(candidate.end - existing.end) <= time_tolerance_sec

            if iou >= iou_threshold or (start_close and end_close):
                is_duplicate = True
                removed_count += 1
                break

        if not is_duplicate:
            kept.append(candidate)

    logger.info(
        "Deduplication: %d → %d clips (%d removed)",
        len(clips), len(kept), removed_count,
    )
    return kept, removed_count
