from pydantic import BaseModel, Field


class TranscriptSegment(BaseModel):
    """Single timed segment from Whisper or YouTube captions."""

    start: float = Field(..., ge=0, description="Start time in seconds")
    end: float = Field(..., ge=0, description="End time in seconds")
    text: str = Field(..., min_length=1)


class TranscriptChunk(BaseModel):
    """A chunk of transcript sent to the AI model."""

    chunk_id: int = Field(..., ge=0)
    start_time: float = Field(..., ge=0)
    end_time: float = Field(..., ge=0)
    text: str
    token_count: int = Field(default=0, ge=0)
    segment_indices: list[int] = Field(
        default_factory=list,
        description="Indices into parent segment list for traceability",
    )
    overlap_prev_sec: float = Field(default=0.0, ge=0)
    overlap_next_sec: float = Field(default=0.0, ge=0)


class FullTranscript(BaseModel):
    """Complete transcript for a video."""

    video_id: str
    language: str = "en"
    duration_sec: float = Field(..., ge=0)
    segments: list[TranscriptSegment]
    total_tokens: int = 0
