from pydantic import BaseModel, Field


class ClipCandidate(BaseModel):
    """AI-identified clip before rendering."""

    title: str
    start: float = Field(..., ge=0)
    end: float = Field(..., ge=0)
    score: float = Field(..., ge=0, le=100)
    reason: str = ""
    hook_type: str = ""
    clip_type: str = "standalone"
    series_id: str | None = None
    series_part: int | None = None
    chunk_id: int | None = None
    normalized_score: float | None = None
    hashtags: list[str] = Field(default_factory=list)
    description: str = ""
    source_url: str = ""
    source_timestamp_url: str = ""


class ClipAnalysisResult(BaseModel):
    """Merged result after all chunks analyzed."""

    video_id: str
    clips: list[ClipCandidate]
    chunks_analyzed: int = 0
    duplicates_removed: int = 0


class RenderedClip(BaseModel):
    """Final rendered short."""

    clip_id: str
    title: str
    file_path: str
    srt_path: str | None = None
    thumbnail_path: str | None = None
    duration_sec: float
    start: float
    end: float
