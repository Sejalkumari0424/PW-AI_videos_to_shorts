"""Celery background tasks for async pipeline processing."""

from __future__ import annotations

import asyncio
import logging

import backend  # noqa: F401 — UTF-8 on worker startup

from backend.queues.celery_app import celery_app
from backend.services.pipeline_service import PipelineService
from backend.services.job_service import JobService
from backend.services.transcript_service import TranscriptService
from backend.services.youtube_downloader import YouTubeDownloader
from backend.ai.pipeline import AIAnalysisPipeline
from backend.processing.renderer import VideoRenderer
from shared.schemas.jobs import JobStatus
from shared.schemas.clips import ClipCandidate

logger = logging.getLogger(__name__)


def _run_async(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@celery_app.task(bind=True, max_retries=3)
def run_full_pipeline_task(
    self,
    job_id: str,
    youtube_url: str,
    max_clips: int = 5,
    auto_render: bool = True,
    add_captions: bool = True,
    face_tracking: bool = True,
):
    pipeline = PipelineService()
    _run_async(
        pipeline.run_full_pipeline(
            job_id, youtube_url, max_clips, auto_render, add_captions, face_tracking
        )
    )


async def _analyze_impl(job_id: str, max_clips: int) -> None:
    jobs = JobService()
    transcript_svc = TranscriptService()
    ai = AIAnalysisPipeline()

    transcript = transcript_svc.load_transcript(job_id)
    if not transcript:
        await jobs.update(
            job_id,
            status=JobStatus.FAILED.value,
            error="Transcript not found. Run /api/transcript first.",
        )
        return

    await jobs.update(
        job_id,
        status=JobStatus.ANALYZING.value,
        progress=50,
        message="Analyzing chunks...",
    )
    result = await ai.run(transcript, max_clips=max_clips)
    await jobs.save_clips(job_id, [c.model_dump() for c in result.clips])
    await jobs.update(
        job_id,
        status=JobStatus.COMPLETED.value,
        progress=100,
        message=f"Found {len(result.clips)} clips",
        clips_count=len(result.clips),
    )


async def _render_impl(job_id: str, clip_indices: list[int] | None) -> None:
    from pathlib import Path

    from backend.config import get_settings

    jobs = JobService()
    transcript_svc = TranscriptService()
    renderer = VideoRenderer()

    raw_clips = await jobs.get_clips(job_id)
    if not raw_clips:
        await jobs.update(job_id, status=JobStatus.FAILED.value, error="No clips to render")
        return

    clips = [ClipCandidate(**c) for c in raw_clips]
    if clip_indices is not None:
        clips = [clips[i] for i in clip_indices if i < len(clips)]

    transcript = transcript_svc.load_transcript(job_id)
    if not transcript:
        await jobs.update(job_id, status=JobStatus.FAILED.value, error="Transcript missing")
        return

    dl_dir = Path(get_settings().storage_path) / "downloads"
    mp4s = [v for v in dl_dir.glob(f"{job_id}.*") if v.suffix == ".mp4"]
    if not mp4s:
        await jobs.update(job_id, status=JobStatus.FAILED.value, error="Video file missing")
        return

    await jobs.update(job_id, status=JobStatus.RENDERING.value, progress=80, message="Rendering...")
    settings = get_settings()
    rendered = renderer.render_all(
        job_id=job_id,
        video_path=str(mp4s[0]),
        clips=clips,
        transcript=transcript,
        face_tracking=settings.face_tracking,
    )
    await jobs.update(
        job_id,
        status=JobStatus.COMPLETED.value,
        progress=100,
        message=f"Rendered {len(rendered)} shorts",
        rendered_count=len(rendered),
    )


@celery_app.task(bind=True, max_retries=3)
def run_analyze_task(self, job_id: str, max_clips: int = 10):
    _run_async(_analyze_impl(job_id, max_clips))


@celery_app.task(bind=True, max_retries=3)
def run_render_task(self, job_id: str, clip_indices: list[int] | None = None):
    _run_async(_render_impl(job_id, clip_indices))


def run_analyze_sync(job_id: str, max_clips: int = 10) -> None:
    _run_async(_analyze_impl(job_id, max_clips))


def run_render_sync(job_id: str, clip_indices: list[int] | None = None) -> None:
    _run_async(_render_impl(job_id, clip_indices))


def run_full_pipeline_sync(
    job_id: str,
    youtube_url: str,
    max_clips: int = 5,
    auto_render: bool = True,
    add_captions: bool = True,
    face_tracking: bool = True,
    content_type: str | None = None,
) -> None:
    """Run pipeline without Celery (for FastAPI BackgroundTasks fallback)."""
    pipeline = PipelineService()
    _run_async(
        pipeline.run_full_pipeline(
            job_id, youtube_url, max_clips, auto_render, add_captions, face_tracking,
            content_type=content_type,
        )
    )
