"""Cross-chunk score normalization for fair global ranking."""

from __future__ import annotations

import statistics

from shared.schemas.clips import ClipCandidate


def normalize_scores(
    clips: list[ClipCandidate],
    method: str = "zscore",
) -> list[ClipCandidate]:
    """
    Normalize scores across chunks so a '90' in chunk 1 is comparable to chunk 5.
    Stores result in normalized_score field.
    """
    if not clips:
        return clips

    scores = [c.score for c in clips]
    if len(scores) == 1:
        clips[0].normalized_score = clips[0].score
        return clips

    mean = statistics.mean(scores)
    stdev = statistics.stdev(scores) if len(scores) > 1 else 1.0
    stdev = max(stdev, 1e-6)

    for clip in clips:
        if method == "zscore":
            z = (clip.score - mean) / stdev
            # Map z-score to 0-100 scale centered at original mean
            clip.normalized_score = round(
                min(100.0, max(0.0, mean + z * 15)), 2
            )
        elif method == "minmax":
            mn, mx = min(scores), max(scores)
            span = mx - mn if mx > mn else 1.0
            clip.normalized_score = round(
                ((clip.score - mn) / span) * 100, 2
            )
        else:
            clip.normalized_score = clip.score

    return clips


def rank_clips_globally(
    clips: list[ClipCandidate],
    top_n: int | None = None,
) -> list[ClipCandidate]:
    """Sort by normalized_score (fallback to score) descending."""
    def sort_key(c: ClipCandidate) -> float:
        return c.normalized_score if c.normalized_score is not None else c.score

    ranked = sorted(clips, key=sort_key, reverse=True)
    if top_n is not None:
        return ranked[:top_n]
    return ranked
