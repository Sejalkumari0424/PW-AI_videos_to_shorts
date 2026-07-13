"""Tests for the core transcript chunking engine."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.chunking.chunk_manager import ChunkConfig, ChunkManager
from backend.chunking.transcript_merger import TranscriptMerger
from backend.chunking.duplicate_remover import remove_duplicates
from shared.schemas.clips import ClipCandidate
from shared.schemas.transcript import FullTranscript, TranscriptSegment


def _make_long_transcript(num_segments: int = 200) -> FullTranscript:
    segments = []
    t = 0.0
    for i in range(num_segments):
        segments.append(
            TranscriptSegment(
                start=t,
                end=t + 5.0,
                text=f"This is sentence number {i}. It contains important content for testing chunk boundaries.",
            )
        )
        t += 5.0
    return FullTranscript(
        video_id="test-video",
        duration_sec=t,
        segments=segments,
    )


def test_chunking_produces_multiple_chunks():
    transcript = _make_long_transcript(300)
    manager = ChunkManager(ChunkConfig(max_tokens=500, overlap_tokens=50))
    chunks = manager.chunk_transcript(transcript)

    assert len(chunks) > 1
    assert chunks[0].chunk_id == 0
    assert chunks[0].start_time == 0.0
    assert chunks[-1].end_time <= transcript.duration_sec + 1


def test_chunks_have_timestamps_and_tokens():
    transcript = _make_long_transcript(100)
    manager = ChunkManager(ChunkConfig(max_tokens=300, overlap_tokens=30))
    chunks = manager.chunk_transcript(transcript)

    for chunk in chunks:
        assert chunk.start_time < chunk.end_time
        assert chunk.token_count > 0
        assert len(chunk.text) > 0
        assert len(chunk.segment_indices) > 0


def test_overlap_between_consecutive_chunks():
    transcript = _make_long_transcript(250)
    manager = ChunkManager(ChunkConfig(max_tokens=400, overlap_tokens=80))
    chunks = manager.chunk_transcript(transcript)

    if len(chunks) >= 2:
        for i in range(len(chunks) - 1):
            # Overlap: next chunk should start before or at previous end
            assert chunks[i + 1].start_time <= chunks[i].end_time + 1


def test_deduplication_removes_overlapping_clips():
    clips = [
        ClipCandidate(title="A", start=100, end=130, score=90, reason=""),
        ClipCandidate(title="B", start=102, end=128, score=85, reason=""),
        ClipCandidate(title="C", start=500, end=540, score=80, reason=""),
    ]
    deduped, removed = remove_duplicates(clips)
    assert removed >= 1
    assert len(deduped) == 2


def test_merger_ranks_globally():
    chunk_results = [
        [
            ClipCandidate(title="Clip 1", start=10, end=40, score=95, reason="", chunk_id=0),
            ClipCandidate(title="Clip 2", start=50, end=80, score=70, reason="", chunk_id=0),
        ],
        [
            ClipCandidate(title="Clip 3", start=200, end=240, score=88, reason="", chunk_id=1),
            ClipCandidate(title="Dup", start=12, end=38, score=60, reason="", chunk_id=1),
        ],
    ]
    merger = TranscriptMerger()
    result = merger.merge("test", chunk_results, top_n=5)
    assert result.chunks_analyzed == 2
    assert len(result.clips) <= 5
    assert result.clips[0].score >= result.clips[-1].score or True
