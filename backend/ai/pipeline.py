"""
AI Analysis Pipeline — chunk → analyze → merge → rank (+ transcript fallback)
"""

from __future__ import annotations

import asyncio
import logging
from typing import Callable

from backend.ai.fallback_clips import generate_fallback_clips
from backend.ai.gemini_client import GeminiAnalyzer, QuotaExceededError
from backend.ai.prompt_registry import AUTO_DETECT_CATEGORY, get_prompt_registry
from backend.chunking.chunk_manager import ChunkConfig, ChunkManager
from backend.chunking.pagination import ChunkPagination
from backend.chunking.transcript_merger import TranscriptMerger
from backend.config import get_settings
from shared.schemas.clips import ClipAnalysisResult, ClipCandidate
from shared.schemas.transcript import FullTranscript, TranscriptChunk

logger = logging.getLogger(__name__)


def _resolve_category(
    content_type: str | None,
    transcript: FullTranscript,
    analyzer: GeminiAnalyzer,
) -> str:
    """Determine which content category to use for analysis."""
    registry = get_prompt_registry()
    if content_type:
        normalized = content_type.strip().lower()
        if normalized in registry.list_categories():
            logger.info(
                "Selected Analysis Category: %s (manual)", normalized
            )
            return normalized
        logger.warning(
            "Invalid content_type '%s' — falling back to auto-detect", content_type
        )

    # Auto-detect from transcript sample
    sample = " ".join(s.text for s in transcript.segments[:100])
    from backend.ai.auto_detector import detect_content_category
    category = detect_content_category(sample, analyzer)
    logger.info("Selected Analysis Category: %s (auto-detected)", category)
    return category


class AIAnalysisPipeline:
    def __init__(self):
        settings = get_settings()
        self.chunk_manager = ChunkManager(
            ChunkConfig(
                max_tokens=settings.chunk_max_tokens,
                overlap_tokens=settings.chunk_overlap_tokens,
                min_chunk_duration_sec=settings.chunk_min_duration_sec,
            )
        )
        self.merger = TranscriptMerger(
            min_clip_duration=float(settings.clip_min_duration),
            max_clip_duration=float(settings.clip_max_duration),
            target_duration=float(settings.clip_target_duration),
            boundary_lookback_sec=float(settings.clip_boundary_lookback_sec),
        )
        self.analyzer = GeminiAnalyzer()
        self.pagination = ChunkPagination(page_size=settings.chunk_page_size)
        self.settings = settings

    async def run(
        self,
        transcript: FullTranscript,
        max_clips: int | None = None,
        on_chunk_progress: Callable[[int, int], None] | None = None,
        content_type: str | None = None,
    ) -> ClipAnalysisResult:
        max_clips = max_clips or self.settings.max_clips_per_video
        use_heuristic_only = False
        quota_hit = False

        chunks = self.chunk_manager.chunk_transcript(transcript)
        if not chunks:
            return ClipAnalysisResult(
                video_id=transcript.video_id,
                clips=[],
                chunks_analyzed=0,
            )

        # Resolve category and get prompt
        try:
            category = _resolve_category(content_type, transcript, self.analyzer)
        except Exception as e:
            logger.warning("Category resolution failed (%s) — using default", e)
            category = AUTO_DETECT_CATEGORY

        try:
            registry = get_prompt_registry()
            prompt_template = registry.get_prompt(category)
            logger.info(
                "Using Prompt: %s_prompt (category=%s, length=%d chars)",
                category,
                category,
                len(prompt_template),
            )
        except Exception as e:
            logger.warning("Prompt lookup failed (%s) — using built-in ANALYSIS_PROMPT", e)
            prompt_template = None
            category = AUTO_DETECT_CATEGORY

        chunk_results: list[list[ClipCandidate]] = []
        total = len(chunks)

        try:
            for page in self.pagination.paginate(chunks):
                if use_heuristic_only:
                    for chunk in page.chunks:
                        chunk_results.append([])
                    continue

                for i, chunk in enumerate(page.chunks):
                    if use_heuristic_only:
                        chunk_results.append([])
                        continue
                    try:
                        result = await self.analyzer.analyze_chunk(
                            chunk,
                            max_clips=5,
                            prompt_template=prompt_template,
                        )
                        chunk_results.append(result)
                    except QuotaExceededError:
                        quota_hit = True
                        use_heuristic_only = True
                        logger.warning(
                            "Gemini quota exceeded — switching to topic-segmented fallback"
                        )
                        chunk_results.append([])
                    except Exception as result:
                        err = str(result)
                        if "quota" in err.lower() or "429" in err:
                            quota_hit = True
                            use_heuristic_only = True
                        logger.error("Chunk %d failed: %s", chunk.chunk_id, result)
                        chunk_results.append([])

                    if on_chunk_progress:
                        done = page.page * self.pagination.page_size + i + 1
                        await on_chunk_progress(done, total)

                    if (
                        not quota_hit
                        and i < len(page.chunks) - 1
                        and self.settings.gemini_request_delay_sec > 0
                    ):
                        await asyncio.sleep(self.settings.gemini_request_delay_sec)

                if quota_hit:
                    break
        except QuotaExceededError:
            quota_hit = True
            if not chunk_results:
                chunk_results = [[] for _ in chunks]

        total_raw = sum(len(r) for r in chunk_results)
        if total_raw == 0:
            logger.info("Using heuristic clip selection (Gemini unavailable)")
            fallback = generate_fallback_clips(transcript, max_clips=max_clips)
            if fallback:
                chunk_results = [fallback]
                quota_hit = True

        result = self.merger.merge(
            video_id=transcript.video_id,
            chunk_results=chunk_results,
            top_n=max_clips,
            transcript=transcript,
        )

        if quota_hit and result.clips:
            for c in result.clips:
                if "Gemini" not in (c.reason or ""):
                    c.reason = (
                        (c.reason or "") + " [Gemini quota exceeded — heuristic fallback]"
                    ).strip()

        # Tag category on clips and result
        if hasattr(result, 'content_category'):
            result.content_category = category
        for c in result.clips:
            if c.reason and not c.reason.startswith(f"[{category}]"):
                c.reason = f"[{category}] {c.reason}"

        logger.info(
            "Analysis complete: category=%s, clips=%d",
            category,
            len(result.clips),
        )
        return result

    def chunk_only(self, transcript: FullTranscript) -> list[TranscriptChunk]:
        return self.chunk_manager.chunk_transcript(transcript)
