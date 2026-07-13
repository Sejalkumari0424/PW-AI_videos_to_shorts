"""FastAPI route handlers."""

from __future__ import annotations

import asyncio
import json
import logging
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, HTTPException
import io

from fastapi.responses import FileResponse, StreamingResponse

from backend.ai.pipeline import AIAnalysisPipeline
from backend.config import get_settings
from backend.utils.downloads import build_shorts_zip, safe_filename
from backend.processing.renderer import VideoRenderer
from backend.queues.tasks import (
    run_analyze_sync,
    run_analyze_task,
    run_full_pipeline_sync,
    run_full_pipeline_task,
    run_render_sync,
    run_render_task,
)
from backend.services.job_service import JobService
from backend.services.pipeline_service import PipelineService
from backend.services.transcript_service import TranscriptService
from backend.services.youtube_downloader import YouTubeDownloader
from shared.schemas.jobs import (
    AnalyzeRequest,
    JobResponse,
    JobStatus,
    ProcessRequest,
    RenderRequest,
    TranscriptRequest,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


@lru_cache
def get_jobs() -> JobService:
    return JobService()


@lru_cache
def get_pipeline() -> PipelineService:
    return PipelineService()


@lru_cache
def get_transcript_svc() -> TranscriptService:
    return TranscriptService()


@lru_cache
def get_ai_pipeline() -> AIAnalysisPipeline:
    return AIAnalysisPipeline()


@lru_cache
def get_renderer() -> VideoRenderer:
    return VideoRenderer()


def _enqueue_full_pipeline(
    background_tasks: BackgroundTasks,
    job_id: str,
    req: ProcessRequest,
) -> None:
    """
    Run pipeline in-process by default.
    Celery only when USE_CELERY=true AND a worker is running — otherwise jobs stay stuck on 'pending'.
    """
    settings = get_settings()
    if settings.use_celery:
        try:
            run_full_pipeline_task.delay(
                job_id,
                req.youtube_url,
                req.max_clips,
                req.auto_render,
                req.add_captions,
                req.face_tracking,
            )
            logger.info("Job %s queued on Celery", job_id)
            return
        except Exception as e:
            logger.warning("Celery enqueue failed (%s), using in-process worker", e)

    background_tasks.add_task(
        run_full_pipeline_sync,
        job_id,
        req.youtube_url,
        req.max_clips,
        req.auto_render,
        req.add_captions,
        req.face_tracking,
        getattr(req, 'content_type', None),
    )
    logger.info("Job %s started in-process background task", job_id)


@router.post("/process", response_model=JobResponse)
async def process_video(req: ProcessRequest, background_tasks: BackgroundTasks):
    """Full pipeline: download → transcribe → chunk → analyze → render."""
    jobs = get_jobs()
    job_id = await jobs.create(req.youtube_url, req.max_clips, req.content_type)
    await jobs.update(
        job_id,
        status=JobStatus.PENDING.value,
        progress=1,
        message="Pipeline starting...",
        content_type=req.content_type or "auto_detected",
    )
    _enqueue_full_pipeline(background_tasks, job_id, req)
    job = await jobs.get(job_id)
    if not job:
        raise HTTPException(500, "Failed to create job")
    return job


@router.post("/transcript", response_model=JobResponse)
async def extract_transcript(req: TranscriptRequest, background_tasks: BackgroundTasks):
    """Download video and extract transcript only."""
    jobs = get_jobs()
    transcript_svc = get_transcript_svc()
    job_id = await jobs.create(req.youtube_url)

    settings = get_settings()
    use_apify = settings.transcript_provider.lower() == "apify"

    async def _task():
        try:
            if use_apify:
                await jobs.update(
                    job_id,
                    status=JobStatus.TRANSCRIBING.value,
                    progress=40,
                    message="Fetching transcript from Apify...",
                )
                await asyncio.to_thread(
                    transcript_svc.extract, None, job_id, req.youtube_url
                )
                await jobs.update(
                    job_id,
                    status=JobStatus.DOWNLOADING.value,
                    progress=70,
                    message="Downloading video...",
                )
                dl = await asyncio.to_thread(
                    YouTubeDownloader().download, req.youtube_url, job_id
                )
                video_title = dl["title"]
            else:
                await jobs.update(
                    job_id,
                    status=JobStatus.DOWNLOADING.value,
                    progress=20,
                    message="Downloading...",
                )
                dl = await asyncio.to_thread(
                    YouTubeDownloader().download, req.youtube_url, job_id
                )
                await jobs.update(
                    job_id,
                    status=JobStatus.TRANSCRIBING.value,
                    progress=50,
                    message="Transcribing...",
                )
                await asyncio.to_thread(
                    transcript_svc.extract, dl["filepath"], job_id, req.youtube_url
                )
                video_title = dl["title"]
            await jobs.update(
                job_id,
                status=JobStatus.COMPLETED.value,
                progress=100,
                message="Transcript ready",
                transcript_available=True,
                video_title=video_title,
            )
        except Exception as e:
            await jobs.update(
                job_id,
                status=JobStatus.FAILED.value,
                error=str(e),
            )

    background_tasks.add_task(_task)
    job = await jobs.get(job_id)
    if not job:
        raise HTTPException(500, "Failed to create job")
    return job


@router.post("/analyze", response_model=JobResponse)
async def analyze_transcript(req: AnalyzeRequest, background_tasks: BackgroundTasks):
    """Chunk transcript and run Gemini analysis."""
    jobs = get_jobs()
    job = await jobs.get(req.job_id)
    if not job:
        raise HTTPException(404, "Job not found")

    settings = get_settings()
    if settings.use_celery:
        try:
            run_analyze_task.delay(req.job_id, req.max_clips)
            return await jobs.get(req.job_id)
        except Exception as e:
            logger.warning("Celery analyze failed: %s", e)

    background_tasks.add_task(run_analyze_sync, req.job_id, req.max_clips)
    await jobs.update(
        req.job_id,
        status=JobStatus.ANALYZING.value,
        progress=50,
        message="Analyzing transcript chunks...",
    )
    return await jobs.get(req.job_id)


async def _render_job_background(job_id: str, add_captions: bool, face_tracking: bool):
    pipeline = get_pipeline()
    await pipeline.render_existing_job(job_id, add_captions, face_tracking)


@router.post("/render", response_model=JobResponse)
async def render_clips(req: RenderRequest, background_tasks: BackgroundTasks):
    """Render selected clips to vertical shorts."""
    jobs = get_jobs()
    job = await jobs.get(req.job_id)
    if not job:
        raise HTTPException(404, "Job not found")

    settings = get_settings()
    if settings.use_celery:
        try:
            run_render_task.delay(req.job_id, req.clip_indices)
            return job
        except Exception as e:
            logger.warning("Celery render failed: %s", e)

    background_tasks.add_task(
        _render_job_background,
        req.job_id,
        req.add_captions,
        req.face_tracking,
    )
    await jobs.update(
        req.job_id,
        status=JobStatus.RENDERING.value,
        progress=80,
        message="Rendering shorts...",
    )
    return await jobs.get(req.job_id)


@router.get("/status/{job_id}", response_model=JobResponse)
async def get_status(job_id: str):
    job = await get_jobs().get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@router.get("/clips/{job_id}")
async def get_clips(job_id: str, content_type: str | None = None):
    from backend.utils.path_utils import get_render_path, get_all_clip_paths
    
    jobs = get_jobs()
    job = await jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")

    clips = await jobs.get_clips(job_id)
    settings = get_settings()
    
    # Get render directory using new content-type structure
    render_dir = get_render_path(settings.storage_path, content_type, job_id)

    rendered_files = []
    if render_dir.exists():
        for f in sorted(render_dir.glob("*.mp4")):
            rendered_files.append({
                "filename": f.name,
                "type": "video",
                "path": str(f),
                "download_url": f"/api/clips/{job_id}/download/{f.name}?content_type={content_type or 'auto_detected'}",
            })
        for f in sorted(render_dir.glob("*.srt")):
            rendered_files.append({
                "filename": f.name,
                "type": "subtitle",
                "path": str(f),
                "download_url": f"/api/clips/{job_id}/download-subtitle/{f.name}?content_type={content_type or 'auto_detected'}",
            })

    chunks_preview = []
    transcript = get_transcript_svc().load_transcript(job_id)
    if transcript:
        chunks = get_ai_pipeline().chunk_only(transcript)
        chunks_preview = [
            {
                "chunk_id": c.chunk_id,
                "start_time": c.start_time,
                "end_time": c.end_time,
                "token_count": c.token_count,
                "text_preview": c.text[:200] + "..." if len(c.text) > 200 else c.text,
            }
            for c in chunks
        ]

    has_rendered = any(f["type"] == "video" for f in rendered_files)

    return {
        "job_id": job_id,
        "content_type": content_type or "auto_detected",
        "status": job.status,
        "youtube_url": job.youtube_url,
        "video_title": job.video_title,
        "clips": clips,
        "rendered": rendered_files,
        "chunks": chunks_preview,
        "transcript_available": job.transcript_available,
        "download_all_url": f"/api/clips/{job_id}/download-all?content_type={content_type or 'auto_detected'}" if has_rendered else None,
        "export_clips_url": f"/api/clips/{job_id}/export",
    }


@router.get("/clips/{job_id}/download/{filename}")
async def download_clip(job_id: str, filename: str, content_type: str | None = None):
    from backend.utils.path_utils import get_render_path
    
    settings = get_settings()
    safe = safe_filename(filename)
    render_dir = get_render_path(settings.storage_path, content_type, job_id)
    path = render_dir / safe
    
    if not path.exists() or path.suffix != ".mp4":
        raise HTTPException(404, "File not found")
    return FileResponse(path, media_type="video/mp4", filename=safe)


@router.get("/clips/{job_id}/download-subtitle/{filename}")
async def download_subtitle(job_id: str, filename: str, content_type: str | None = None):
    from backend.utils.path_utils import get_render_path
    
    settings = get_settings()
    safe = safe_filename(filename)
    render_dir = get_render_path(settings.storage_path, content_type, job_id)
    path = render_dir / safe
    
    if not path.exists() or path.suffix != ".srt":
        raise HTTPException(404, "Subtitle file not found")
    return FileResponse(path, media_type="application/x-subrip", filename=safe)


@router.get("/clips/{job_id}/download-all")
async def download_all_shorts(job_id: str, content_type: str | None = None):
    """Download all rendered shorts (and SRT captions) as a single ZIP."""
    from backend.utils.path_utils import get_render_path
    
    jobs = get_jobs()
    job = await jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")

    settings = get_settings()
    render_dir = get_render_path(settings.storage_path, content_type, job_id)
    
    try:
        zip_bytes = build_shorts_zip(render_dir)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e)) from e

    zip_name = f"shorts_{job_id[:8]}.zip"
    return StreamingResponse(
        io.BytesIO(zip_bytes),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{zip_name}"'},
    )


@router.get("/clips/{job_id}/export")
async def export_clips_json(job_id: str):
    """Download AI clip metadata as JSON."""
    jobs = get_jobs()
    job = await jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")

    clips = await jobs.get_clips(job_id)
    payload = json.dumps(
        {
            "job_id": job_id,
            "youtube_url": job.youtube_url,
            "video_title": job.video_title,
            "clips": clips,
        },
        indent=2,
        ensure_ascii=False,
    ).encode("utf-8")

    return StreamingResponse(
        io.BytesIO(payload),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="clips_{job_id[:8]}.json"'
        },
    )


@router.get("/categories")
async def get_categories():
    """Return available content categories for UI dropdowns."""
    try:
        from backend.ai.prompt_registry import get_prompt_registry
        registry = get_prompt_registry()
        return {
            "categories": registry.list_display_options(),
            "default": "auto",
        }
    except Exception as e:
        logger.warning("Could not load categories: %s", e)
        return {
            "categories": [
                {"key": "motivation", "label": "Motivation"},
                {"key": "storytelling", "label": "Storytelling"},
                {"key": "topic_explanation", "label": "Topic Explanation"},
                {"key": "tips_and_tricks", "label": "Tips & Tricks"},
                {"key": "qa", "label": "Q&A"},
                {"key": "interview", "label": "Interview"},
                {"key": "podcast", "label": "Podcast"},
                {"key": "case_study", "label": "Case Study"},
                {"key": "news", "label": "News / Current Affairs"},
                {"key": "tutorial", "label": "Tutorial / How-To"},
            ],
            "default": "auto",
        }
