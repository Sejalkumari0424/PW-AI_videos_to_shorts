"""Orchestrates the full YouTube → Shorts pipeline."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from backend.ai.pipeline import AIAnalysisPipeline
from backend.ai.bonus import enrich_clips_with_hashtags
from backend.services.clip_metadata import enrich_clips_with_metadata
from backend.services.text_translator import localize_clip_titles
from backend.config import get_settings
from backend.processing.renderer import VideoRenderer
from backend.services.job_service import JobService
from backend.services.transcript_service import TranscriptService
from backend.services.youtube_downloader import YouTubeDownloader
from backend.utils.encoding import sanitize_unicode
from backend.utils.text import safe_error_message
from shared.schemas.clips import ClipCandidate
from shared.schemas.jobs import JobStatus
from shared.schemas.transcript import FullTranscript

logger = logging.getLogger(__name__)


class PipelineService:
    def __init__(self):
        self.jobs = JobService()
        self.downloader = YouTubeDownloader()
        self.transcript_svc = TranscriptService()
        self.ai = AIAnalysisPipeline()
        self.renderer = VideoRenderer()
        self.settings = get_settings()

    async def run_full_pipeline(
        self,
        job_id: str,
        youtube_url: str,
        max_clips: int = 5,
        auto_render: bool = True,
        add_captions: bool = True,
        face_tracking: bool | None = None,
        content_type: str | None = None,
    ) -> None:
        if face_tracking is None:
            face_tracking = self.settings.face_tracking
        if self.settings.burn_captions:
            add_captions = True
        try:
            use_apify = self.transcript_svc.provider == "apify"
            transcribe_msg = (
                "Fetching Hindi/English captions via Apify (auto-CC supported)..."
                if use_apify
                else "Transcribing with faster-whisper..."
            )

            video_path: str | None = None
            title = "YouTube video"
            transcript: FullTranscript | None = None

            if use_apify:
                # Apify path: try to fetch transcript first, defer video download to render time.
                # This avoids YouTube bot-detection errors during analysis.
                await self.jobs.update(
                    job_id,
                    status=JobStatus.TRANSCRIBING.value,
                    progress=15,
                    message=transcribe_msg,
                )
                try:
                    transcript = await asyncio.to_thread(
                        self.transcript_svc.extract,
                        None,       # no local video file needed for Apify
                        job_id,
                        youtube_url,
                    )
                    # Apify succeeded - derive title from video ID
                    import re as _re
                    vid_match = _re.search(r"(?:v=|/shorts/|/live/)([A-Za-z0-9_-]{11})", youtube_url)
                    if vid_match:
                        title = f"YouTube video {vid_match.group(1)}"
                    await self.jobs.update(
                        job_id,
                        status=JobStatus.CHUNKING.value,
                        progress=30,
                        message="Transcript ready. Chunking...",
                        video_title=title,
                        transcript_available=True,
                    )
                except Exception as e:
                    # Apify failed (e.g., live stream, no captions, etc.) - fall back to Whisper
                    logger.warning(
                        "Apify failed (%s), falling back to whisper transcription...", str(e)
                    )
                    await self.jobs.update(
                        job_id,
                        status=JobStatus.DOWNLOADING.value,
                        progress=12,
                        message="Apify unavailable (live stream?), downloading for local transcription...",
                    )
                    dl = await asyncio.to_thread(
                        self.downloader.download, youtube_url, job_id
                    )
                    video_path = dl["filepath"]
                    title = sanitize_unicode(dl["title"])
                    await self.jobs.update(
                        job_id,
                        status=JobStatus.TRANSCRIBING.value,
                        progress=20,
                        message="Transcribing with faster-whisper (local)...",
                        video_title=title,
                    )
                    transcript = await asyncio.to_thread(
                        self.transcript_svc.extract,
                        video_path,
                        job_id,
                        youtube_url,
                    )
            else:
                # Whisper path: must download video first for local transcription.
                await self.jobs.update(
                    job_id,
                    status=JobStatus.DOWNLOADING.value,
                    progress=10,
                    message="Downloading video...",
                )
                try:
                    dl = await asyncio.to_thread(
                        self.downloader.download, youtube_url, job_id
                    )
                    video_path = dl["filepath"]
                    title = sanitize_unicode(dl["title"])
                except Exception as download_error:
                    # If download fails, try direct transcription from URL
                    logger.warning(
                        "Video download failed (%s), trying direct transcription from URL...",
                        str(download_error),
                    )
                    video_path = None
                    title = "YouTube video"
                
                await self.jobs.update(
                    job_id,
                    status=JobStatus.TRANSCRIBING.value,
                    progress=18,
                    message=transcribe_msg if video_path else "Transcribing from YouTube URL (may take longer)...",
                    video_title=title,
                )
                # Pass video_path or youtube_url to Whisper
                transcript = await asyncio.to_thread(
                    self.transcript_svc.extract,
                    video_path,
                    job_id,
                    youtube_url,
                )

            await self.jobs.update(
                job_id,
                status=JobStatus.CHUNKING.value,
                progress=40,
                message="Chunking transcript...",
                transcript_available=True,
            )

            async def on_progress(done: int, total: int):
                pct = 40 + int((done / max(total, 1)) * 35)
                await self.jobs.update(
                    job_id,
                    status=JobStatus.ANALYZING.value,
                    progress=pct,
                    message=f"AI analyzing chunk {done}/{total}...",
                )

            await self.jobs.update(
                job_id,
                status=JobStatus.ANALYZING.value,
                progress=45,
                message="Running Gemini on transcript chunks...",
            )
            analysis = await self.ai.run(
                transcript,
                max_clips=max_clips,
                on_chunk_progress=on_progress,
                content_type=content_type,
            )
            analysis.clips = localize_clip_titles(analysis.clips, transcript.language)
            analysis.clips = enrich_clips_with_hashtags(analysis.clips)
            display_title = title if not str(title).lower().endswith(".mp4") else None
            analysis.clips = enrich_clips_with_metadata(
                analysis.clips,
                transcript,
                youtube_url,
                video_title=display_title,
            )

            heuristic = any(
                "heuristic" in (c.reason or "").lower()
                or "gemini unavailable" in (c.reason or "").lower()
                for c in analysis.clips
            )
            merge_msg = (
                "Merging heuristic clips (Gemini quota exceeded)..."
                if heuristic
                else "Merging and ranking clips..."
            )
            await self.jobs.update(
                job_id,
                status=JobStatus.MERGING.value,
                progress=78,
                message=merge_msg,
                clips_count=len(analysis.clips),
            )
            clips_data = [c.model_dump() for c in analysis.clips]
            await self.jobs.save_clips(job_id, clips_data)

            if not analysis.clips:
                await self.jobs.update(
                    job_id,
                    status=JobStatus.FAILED.value,
                    progress=100,
                    message="No clips could be generated.",
                    error=(
                        "Gemini API quota exceeded or invalid API key. "
                        "Get a new key at https://aistudio.google.com/apikey "
                        "or enable billing. Heuristic fallback also found no segments."
                    ),
                    clips_count=0,
                )
                return

            if auto_render:
                # If Apify was used, video hasn't been downloaded yet — do it now.
                if video_path is None:
                    await self.jobs.update(
                        job_id,
                        status=JobStatus.RENDERING.value,
                        progress=79,
                        message="Downloading video for rendering...",
                    )
                    try:
                        dl = await asyncio.to_thread(
                            self.downloader.download, youtube_url, job_id
                        )
                        video_path = dl["filepath"]
                    except Exception as dl_err:
                        # Video download failed (bot detection, network, etc.)
                        # Save clips and complete without rendering — user can render later.
                        logger.warning(
                            "Video download failed during render: %s — completing without render",
                            dl_err,
                        )
                        await self.jobs.update(
                            job_id,
                            status=JobStatus.COMPLETED.value,
                            progress=100,
                            message=(
                                f"Found {len(analysis.clips)} clips. "
                                "Video download failed — add cookies.txt to project root and click Render to create MP4s. "
                                "See HOW_TO_USE.md for instructions."
                            ),
                            clips_count=len(analysis.clips),
                        )
                        return

                await self._render_clips(
                    job_id, video_path, analysis.clips, transcript,
                    add_captions, face_tracking, content_type,
                )
            else:
                await self.jobs.update(
                    job_id,
                    status=JobStatus.COMPLETED.value,
                    progress=100,
                    message=(
                        f"Found {len(analysis.clips)} clips. "
                        "Enable auto-render or click Render to create MP4s."
                    ),
                    clips_count=len(analysis.clips),
                )
        except UnicodeEncodeError as e:
            await self.jobs.update(
                job_id,
                status=JobStatus.FAILED.value,
                progress=0,
                message="Encoding error (Windows console)",
                error=(
                    "Unicode console error while processing Hindi/text. "
                    "Restart API with .\\run-api.ps1. "
                    + safe_error_message(e)
                ),
            )
        except Exception as e:
            logger.exception("Pipeline failed for job %s", job_id)
            err = safe_error_message(e)
            if "timeout" in err.lower() or "60000" in err:
                err += (
                    " Apify was slow; app retried or used Whisper. "
                    "Long videos may take several minutes."
                )
            elif "No caption" in err or "No segments" in err:
                err += (
                    " Check Hindi CC on YouTube. .env: APIFY_TRANSCRIPT_LANGUAGE=hi"
                )
            await self.jobs.update(
                job_id,
                status=JobStatus.FAILED.value,
                progress=0,
                message="Pipeline failed",
                error=err,
            )

    async def render_existing_job(
        self,
        job_id: str,
        add_captions: bool = True,
        face_tracking: bool | None = None,
    ) -> int:
        """Render clips for a job that already has transcript + clip metadata."""
        if face_tracking is None:
            face_tracking = self.settings.face_tracking
        if self.settings.burn_captions:
            add_captions = True

        raw = await self.jobs.get_clips(job_id)
        if not raw:
            raise ValueError("No clips found. Run full analysis first.")

        clips = [ClipCandidate(**c) for c in raw]
        transcript = self.transcript_svc.load_transcript(job_id)
        if not transcript:
            raise ValueError("Transcript not found for this job.")

        dl_dir = Path(self.settings.storage_path) / "downloads"
        mp4s = [p for p in dl_dir.glob(f"{job_id}.*") if p.suffix == ".mp4"]
        if not mp4s:
            raise ValueError(f"Video file missing for job {job_id}")

        await self.jobs.update(
            job_id,
            status=JobStatus.RENDERING.value,
            progress=85,
            message="Rendering shorts...",
        )
        rendered = await self._render_clips(
            job_id, str(mp4s[0]), clips, transcript, add_captions, face_tracking
        )
        return len(rendered)

    async def _render_clips(
        self,
        job_id: str,
        video_path: str,
        clips: list[ClipCandidate],
        transcript: FullTranscript,
        add_captions: bool,
        face_tracking: bool,
        content_type: str | None = None,
    ) -> list:
        await self.jobs.update(
            job_id,
            status=JobStatus.RENDERING.value,
            progress=82,
            message=f"Rendering {len(clips)} shorts...",
        )
        rendered = await asyncio.to_thread(
            self.renderer.render_all,
            job_id=job_id,
            video_path=video_path,
            clips=clips,
            transcript=transcript,
            add_captions=add_captions,
            face_tracking=face_tracking,
            content_type=content_type,
        )
        total = len(clips)
        ok = len(rendered)
        if ok < total:
            msg = f"Rendered {ok}/{total} shorts. Some failed (often Hindi filenames on Windows — fixed in latest code; re-run job)."
            err = f"{total - ok} clip(s) failed during FFmpeg render. Check API logs."
            status = JobStatus.COMPLETED.value if ok > 0 else JobStatus.FAILED.value
        else:
            msg = f"Done! {ok} shorts ready to download."
            err = None
            status = JobStatus.COMPLETED.value
        await self.jobs.update(
            job_id,
            status=status,
            progress=100,
            message=msg,
            rendered_count=ok,
            clips_count=total,
            error=err,
        )
        return rendered
