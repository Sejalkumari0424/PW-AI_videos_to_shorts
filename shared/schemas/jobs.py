from enum import Enum
from datetime import datetime
from pydantic import BaseModel, Field


class JobStatus(str, Enum):
    PENDING = "pending"
    DOWNLOADING = "downloading"
    TRANSCRIBING = "transcribing"
    CHUNKING = "chunking"
    ANALYZING = "analyzing"
    MERGING = "merging"
    RENDERING = "rendering"
    COMPLETED = "completed"
    FAILED = "failed"


class ProcessRequest(BaseModel):
    youtube_url: str = Field(..., min_length=10)
    max_clips: int = Field(default=5, ge=1, le=20)
    auto_render: bool = True
    add_captions: bool = True
    face_tracking: bool = True
    content_type: str | None = None


class TranscriptRequest(BaseModel):
    youtube_url: str = Field(..., min_length=10)


class AnalyzeRequest(BaseModel):
    job_id: str
    max_clips: int = Field(default=10, ge=1, le=30)
    content_type: str | None = None


class RenderRequest(BaseModel):
    job_id: str
    clip_indices: list[int] | None = None
    add_captions: bool = True
    face_tracking: bool = True


class JobCreate(BaseModel):
    youtube_url: str
    max_clips: int = 5


class JobResponse(BaseModel):
    job_id: str
    status: JobStatus
    progress: int = Field(default=0, ge=0, le=100)
    message: str = ""
    youtube_url: str = ""
    video_title: str | None = None
    content_type: str = "auto_detected"
    transcript_available: bool = False
    clips_count: int = 0
    rendered_count: int = 0
    error: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
