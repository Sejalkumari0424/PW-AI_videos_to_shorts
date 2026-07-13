"""
Transcript Chunk Manager — CORE FEATURE

Splits long transcripts into overlapping, timestamp-preserving chunks
suitable for independent AI analysis without hallucination or context loss.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from backend.chunking.sentence_boundary import find_nearest_sentence_break
from backend.chunking.tokenizer import estimate_tokens
from backend.utils.encoding import sanitize_unicode
from shared.schemas.transcript import FullTranscript, TranscriptChunk, TranscriptSegment

logger = logging.getLogger(__name__)


@dataclass
class ChunkConfig:
    max_tokens: int = 4000
    overlap_tokens: int = 400
    min_chunk_duration_sec: float = 30.0
    max_chunk_duration_sec: float = 600.0


class ChunkManager:
    """
    Intelligent transcript chunking with:
    - Token-budget splitting
    - Overlapping windows for context continuity
    - Sentence-boundary preservation
    - Timestamp mapping to source segments
    """

    def __init__(self, config: ChunkConfig | None = None):
        self.config = config or ChunkConfig()

    def chunk_transcript(self, transcript: FullTranscript) -> list[TranscriptChunk]:
        """Produce ordered, overlapping chunks from a full transcript."""
        segments = transcript.segments
        if not segments:
            logger.warning("Empty transcript for video %s", transcript.video_id)
            return []

        total_tokens = sum(estimate_tokens(s.text) for s in segments)
        transcript.total_tokens = total_tokens

        if total_tokens <= self.config.max_tokens:
            return [self._build_single_chunk(transcript, segments)]

        chunks: list[TranscriptChunk] = []
        chunk_id = 0
        seg_start_idx = 0

        while seg_start_idx < len(segments):
            seg_end_idx = self._find_segment_end(segments, seg_start_idx)
            seg_end_idx = find_nearest_sentence_break(
                segments, seg_end_idx, direction="before"
            )
            if seg_end_idx <= seg_start_idx:
                seg_end_idx = min(seg_start_idx + 1, len(segments) - 1)

            chunk_segments = segments[seg_start_idx : seg_end_idx + 1]
            overlap_prev = self._compute_overlap_seconds(
                chunks, chunk_segments, direction="prev"
            )
            overlap_next = 0.0

            chunk = self._assemble_chunk(
                chunk_id=chunk_id,
                segments=chunk_segments,
                segment_indices=list(range(seg_start_idx, seg_end_idx + 1)),
                overlap_prev_sec=overlap_prev,
                overlap_next_sec=overlap_next,
            )
            chunks.append(chunk)
            chunk_id += 1

            if seg_end_idx >= len(segments) - 1:
                break

            # Advance with overlap: rewind by overlap token budget
            next_start = self._overlap_start_index(
                segments, seg_start_idx, seg_end_idx
            )
            if next_start <= seg_start_idx:
                next_start = seg_end_idx
            seg_start_idx = next_start

        # Set overlap_next on all but last chunk
        for i in range(len(chunks) - 1):
            if i + 1 < len(chunks):
                gap = chunks[i + 1].start_time - chunks[i].end_time
                chunks[i].overlap_next_sec = max(
                    0.0, chunks[i].end_time - chunks[i + 1].start_time + gap
                )
                if chunks[i + 1].start_time < chunks[i].end_time:
                    chunks[i].overlap_next_sec = (
                        chunks[i].end_time - chunks[i + 1].start_time
                    )

        logger.info(
            "Chunked video %s: %d segments → %d chunks (~%d tokens)",
            transcript.video_id,
            len(segments),
            len(chunks),
            total_tokens,
        )
        return chunks

    def _find_segment_end(self, segments: list[TranscriptSegment], start_idx: int) -> int:
        """Find last segment index that fits within token budget."""
        token_sum = 0
        idx = start_idx
        max_duration = self.config.max_chunk_duration_sec

        while idx < len(segments):
            seg = segments[idx]
            seg_tokens = estimate_tokens(seg.text)
            duration = seg.end - segments[start_idx].start

            if token_sum + seg_tokens > self.config.max_tokens:
                break
            if duration > max_duration and idx > start_idx:
                break

            token_sum += seg_tokens
            idx += 1

        return max(start_idx, idx - 1)

    def _overlap_start_index(
        self,
        segments: list[TranscriptSegment],
        chunk_start: int,
        chunk_end: int,
    ) -> int:
        """Walk backward from chunk_end to include overlap_tokens worth of content."""
        target_tokens = self.config.overlap_tokens
        accumulated = 0
        idx = chunk_end

        while idx > chunk_start and accumulated < target_tokens:
            accumulated += estimate_tokens(segments[idx].text)
            idx -= 1

        idx = find_nearest_sentence_boundary_idx(segments, idx)
        return max(chunk_start, idx)

    def _compute_overlap_seconds(
        self,
        existing_chunks: list[TranscriptChunk],
        current_segments: list[TranscriptSegment],
        direction: str,
    ) -> float:
        if not existing_chunks or not current_segments:
            return 0.0
        prev = existing_chunks[-1]
        cur_start = current_segments[0].start
        if cur_start < prev.end_time:
            return prev.end_time - cur_start
        return 0.0

    def _assemble_chunk(
        self,
        chunk_id: int,
        segments: list[TranscriptSegment],
        segment_indices: list[int],
        overlap_prev_sec: float,
        overlap_next_sec: float,
    ) -> TranscriptChunk:
        text = sanitize_unicode(
            " ".join(s.text.strip() for s in segments if s.text.strip())
        )
        start_time = segments[0].start
        end_time = segments[-1].end
        return TranscriptChunk(
            chunk_id=chunk_id,
            start_time=start_time,
            end_time=end_time,
            text=text,
            token_count=estimate_tokens(text),
            segment_indices=segment_indices,
            overlap_prev_sec=overlap_prev_sec,
            overlap_next_sec=overlap_next_sec,
        )

    def _build_single_chunk(
        self,
        transcript: FullTranscript,
        segments: list[TranscriptSegment],
    ) -> TranscriptChunk:
        text = sanitize_unicode(
            " ".join(s.text.strip() for s in segments if s.text.strip())
        )
        return TranscriptChunk(
            chunk_id=0,
            start_time=segments[0].start,
            end_time=segments[-1].end,
            text=text,
            token_count=estimate_tokens(text),
            segment_indices=list(range(len(segments))),
            overlap_prev_sec=0.0,
            overlap_next_sec=0.0,
        )


def find_nearest_sentence_boundary_idx(
    segments: list[TranscriptSegment], idx: int
) -> int:
    return find_nearest_sentence_break(segments, idx, direction="before")
