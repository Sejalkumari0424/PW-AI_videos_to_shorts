"""
Transcript Merger — stitches per-chunk AI results into a unified clip list.

Pipeline: collect → dedupe → normalize → rank → context stitch
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict

from backend.chunking.topic_clip_fitter import refine_clips_to_topics
from backend.chunking.duplicate_remover import remove_duplicates
from backend.chunking.score_normalizer import normalize_scores, rank_clips_globally
from shared.schemas.clips import ClipAnalysisResult, ClipCandidate
from shared.schemas.transcript import FullTranscript

logger = logging.getLogger(__name__)


class TranscriptMerger:
    """Merge clip candidates from independent chunk analyses."""

    def __init__(
        self,
        iou_threshold: float = 0.35,
        min_clip_duration: float = 15.0,
        max_clip_duration: float = 60.0,
        target_duration: float = 45.0,
        boundary_lookback_sec: float = 25.0,
    ):
        self.iou_threshold = iou_threshold
        self.min_clip_duration = min_clip_duration
        self.max_clip_duration = max_clip_duration
        self.target_duration = target_duration
        self.boundary_lookback_sec = boundary_lookback_sec

    def merge(
        self,
        video_id: str,
        chunk_results: list[list[ClipCandidate]],
        top_n: int = 10,
        transcript: FullTranscript | None = None,
    ) -> ClipAnalysisResult:
        all_clips: list[ClipCandidate] = []
        for chunk_clips in chunk_results:
            all_clips.extend(chunk_clips)

        logger.info(
            "Merging %d raw candidates from %d chunks for %s",
            len(all_clips), len(chunk_results), video_id,
        )

        filtered = self._filter_duration(all_clips)
        collapsed = self._collapse_series_fitting_one_short(filtered)
        deduped, removed = remove_duplicates(collapsed, iou_threshold=self.iou_threshold)
        normalized = normalize_scores(deduped)
        ranked = rank_clips_globally(normalized, top_n=top_n)
        if transcript and transcript.segments:
            final = refine_clips_to_topics(
                ranked,
                transcript.segments,
                min_duration=self.min_clip_duration,
                max_duration=self.max_clip_duration,
                target_duration=self.target_duration,
                max_lookback_sec=self.boundary_lookback_sec,
                video_duration=transcript.duration_sec,
            )
        else:
            final = ranked

        return ClipAnalysisResult(
            video_id=video_id,
            clips=final,
            chunks_analyzed=len(chunk_results),
            duplicates_removed=removed,
        )

    def _filter_duration(self, clips: list[ClipCandidate]) -> list[ClipCandidate]:
        result = []
        for c in clips:
            if c.end <= c.start:
                logger.warning(
                    "Skipping invalid clip window %.1f–%.1fs (end before start)",
                    c.start,
                    c.end,
                )
                continue
            duration = c.end - c.start
            if duration < self.min_clip_duration:
                continue
            result.append(c)
        return result

    @staticmethod
    def _strip_part_suffix(title: str) -> str:
        return re.sub(r"\s*[—–-]\s*Part\s+\d+\s*$", "", title, flags=re.IGNORECASE).strip()

    def _collapse_series_fitting_one_short(
        self, clips: list[ClipCandidate]
    ) -> list[ClipCandidate]:
        """
        If all parts of a series_id fit within max_clip_duration, merge into one
        standalone clip (one complete topic, no unnecessary Part 1 / Part 2).
        """
        groups: dict[str, list[ClipCandidate]] = defaultdict(list)
        others: list[ClipCandidate] = []

        for clip in clips:
            is_series = clip.clip_type == "series_part" or clip.hook_type == "series_part"
            if is_series and clip.series_id:
                groups[clip.series_id].append(clip)
            else:
                others.append(clip)

        merged: list[ClipCandidate] = list(others)
        for series_id, parts in groups.items():
            parts.sort(key=lambda p: (p.series_part or 0, p.start))
            span_start = min(p.start for p in parts)
            span_end = max(p.end for p in parts)
            span = span_end - span_start

            if len(parts) == 1 or span <= self.max_clip_duration:
                end = min(span_start + self.max_clip_duration, span_end)
                best = max(parts, key=lambda p: p.score)
                title = self._strip_part_suffix(best.title) or best.title
                merged.append(
                    best.model_copy(
                        update={
                            "title": title[:80],
                            "start": round(span_start, 2),
                            "end": round(end, 2),
                            "clip_type": "standalone",
                            "hook_type": "standalone",
                            "series_id": None,
                            "series_part": None,
                        }
                    )
                )
                logger.info(
                    "Merged series %s (%d parts, %.1fs) into one standalone clip",
                    series_id,
                    len(parts),
                    end - span_start,
                )
            else:
                merged.extend(parts)

        merged.sort(key=lambda c: c.start)
        return merged
