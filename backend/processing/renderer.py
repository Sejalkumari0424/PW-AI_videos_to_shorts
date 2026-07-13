"""Video rendering — single-pass FFmpeg + parallel clip workers."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from backend.config import get_settings
from backend.processing import captions, ffmpeg_utils
from backend.processing.continuous_face_crop import render_continuous_face_crop
from backend.processing.face_tracker import FaceTracker
from backend.processing.subtitle_paths import cleanup_staged_job, stage_subtitle_for_ffmpeg
from backend.utils.path_utils import get_render_path, normalize_content_type
from shared.schemas.clips import ClipCandidate, RenderedClip
from shared.schemas.transcript import FullTranscript

logger = logging.getLogger(__name__)

# One FFmpeg encode at a time (Windows + shared source file).
_ffmpeg_lock = threading.Lock()


class VideoRenderer:
    def __init__(self):
        settings = get_settings()
        self.storage_path = settings.storage_path
        self.output_dir = Path(settings.storage_path) / "renders"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.settings = settings
        self._face_tracker: FaceTracker | None = None
        self._source_dims: tuple[int, int] | None = None
        self._source_fps: float = 30.0
        self._current_content_type: str | None = None

    def _get_face_tracker(self) -> FaceTracker | None:
        if self._face_tracker is None:
            self._face_tracker = FaceTracker()
        return self._face_tracker

    def render_all(
        self,
        job_id: str,
        video_path: str,
        clips: list[ClipCandidate],
        transcript: FullTranscript,
        add_captions: bool = True,
        face_tracking: bool = True,
        content_type: str | None = None,
    ) -> list[RenderedClip]:
        if not clips:
            return []

        # Normalize and store content type for this render session
        self._current_content_type = normalize_content_type(content_type)
        
        # Create render directory using new content-type structure
        job_dir = get_render_path(self.storage_path, content_type, job_id)
        job_dir.mkdir(parents=True, exist_ok=True)
        
        logger.info(
            "Rendering clips for job %s (content_type=%s) to: %s",
            job_id,
            self._current_content_type,
            job_dir,
        )
        video_path = str(Path(video_path).resolve())

        self._source_dims = ffmpeg_utils.probe_video_dimensions(video_path)
        self._source_fps = ffmpeg_utils.probe_video_fps(video_path)

        use_face = face_tracking and self.settings.face_tracking
        if use_face:
            logger.info(
                "Face tracking ON — per-clip speaker crop (model=%s)",
                self.settings.face_detector_model,
            )
        else:
            logger.info("Face tracking OFF — center crop for 9:16")

        logger.info("Rendering %d clips (sequential FFmpeg)", len(clips))

        rendered: list[RenderedClip] = []
        failures: list[str] = []

        try:
            for index, clip in enumerate(clips):
                try:
                    rendered.append(
                        self._render_one(
                            job_id=job_id,
                            job_dir=job_dir,
                            video_path=video_path,
                            clip=clip,
                            transcript=transcript,
                            index=index,
                            add_captions=add_captions,
                            face_tracking=use_face,
                        )
                    )
                except Exception as e:
                    msg = f"clip {index}: {e}"
                    failures.append(msg)
                    logger.error("Failed to render clip %d: %s", index, e)
                    self._cleanup_failed(job_dir, index)
        finally:
            cleanup_staged_job(job_id)

        rendered.sort(key=lambda r: r.clip_id)
        if failures:
            logger.error(
                "Rendered %d/%d clips. Failures: %s",
                len(rendered),
                len(clips),
                "; ".join(failures[:5]),
            )
        return rendered

    @staticmethod
    def _clip_paths(job_dir: Path, index: int) -> tuple[str, str, str]:
        base = job_dir / f"clip_{index:02d}"
        root = str(base.resolve())
        return root + ".mp4", root + ".srt", root + ".ass"

    @staticmethod
    def _cleanup_failed(job_dir: Path, index: int) -> None:
        mp4, srt, ass = VideoRenderer._clip_paths(job_dir, index)
        for path in (mp4, srt, ass):
            p = Path(path)
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass

    def _render_one(
        self,
        job_id: str,
        job_dir: Path,
        video_path: str,
        clip: ClipCandidate,
        transcript: FullTranscript,
        index: int,
        add_captions: bool,
        face_tracking: bool,
    ) -> RenderedClip:
        mp4_path, srt_path, ass_path = self._clip_paths(job_dir, index)
        staged_sub: str | None = None

        use_captions = add_captions or self.settings.burn_captions
        if use_captions:
            seg = captions.segments_for_clip(transcript, clip.start, clip.end)
            if seg:
                seg = captions.prepare_burn_segments(
                    seg,
                    transcript_language=transcript.language,
                    translate=(
                        self.settings.caption_translate_to_english
                        or getattr(self.settings, "caption_translate_to_hinglish", False)
                    ),
                    max_chars=self.settings.caption_max_chars_per_line,
                    max_lines=self.settings.caption_max_lines,
                )
            if seg:
                burn_fs, burn_outline, burn_margin = captions.resolve_burn_style_settings(
                    self.settings.caption_font_size,
                    self.settings.caption_margin_v,
                    self.settings.output_height,
                )
                captions.generate_srt(seg, clip.start, srt_path)
                captions.generate_ass_burn(
                    seg,
                    clip.start,
                    ass_path,
                    width=self.settings.output_width,
                    height=self.settings.output_height,
                    font_size=burn_fs,
                    margin_v=burn_margin,
                    outline=burn_outline,
                )
                try:
                    burn_src = ass_path if Path(ass_path).stat().st_size >= 8 else srt_path
                    if Path(burn_src).stat().st_size >= 8:
                        staged_sub = stage_subtitle_for_ffmpeg(
                            burn_src, job_id, index
                        )
                        logger.info(
                            "Clip %d: burning %d caption lines",
                            index,
                            len(seg),
                        )
                except (ValueError, OSError) as e:
                    logger.warning(
                        "Clip %d: subtitle staging skipped (%s) — retry without burn-in",
                        index,
                        e,
                    )
                    staged_sub = None
            else:
                logger.warning(
                    "Clip %d: no transcript in %.1f–%.1fs — video without burned captions",
                    index,
                    clip.start,
                    clip.end,
                )

        burn_fs, burn_outline, burn_margin = captions.resolve_burn_style_settings(
            self.settings.caption_font_size,
            self.settings.caption_margin_v,
            self.settings.output_height,
        )
        src_w, src_h = self._source_dims or (1920, 1080)
        kwargs: dict = {
            "source_width": src_w,
            "source_height": src_h,
            "preset": self.settings.ffmpeg_preset,
            "crf": self.settings.ffmpeg_crf,
            "width": self.settings.output_width,
            "height": self.settings.output_height,
            "caption_font_size": burn_fs,
            "caption_margin_v": burn_margin,
            "caption_outline": burn_outline,
            "source_fps": self._source_fps,
        }
        crop_region = None
        if face_tracking:
            try:
                tracker = self._get_face_tracker()
                if tracker is None or tracker.detector is None:
                    logger.warning(
                        "Clip %d: face detector not loaded — center crop",
                        index,
                    )
                else:
                    crop_region = tracker.analyze_segment(
                        video_path,
                        start_sec=clip.start,
                        end_sec=clip.end,
                    )
                    if crop_region is None:
                        logger.warning(
                            "Clip %d: no face detected %.1f–%.1fs — center crop",
                            index,
                            clip.start,
                            clip.end,
                        )
            except Exception as e:
                logger.warning("Face tracking clip %d: %s", index, e)

        if crop_region:
            kwargs["crop_x"] = crop_region.x
            kwargs["crop_y"] = crop_region.y
            kwargs["crop_w"] = crop_region.width
            kwargs["crop_h"] = crop_region.height
            kwargs["crop_x_end"] = crop_region.x_end
            kwargs["crop_y_end"] = crop_region.y_end
            kwargs["clip_duration"] = max(0.1, clip.end - clip.start)
            logger.info(
                "Clip %d: applying face crop %dx%d @ (%d,%d)",
                index,
                crop_region.width,
                crop_region.height,
                crop_region.x,
                crop_region.y,
            )

        with _ffmpeg_lock:
            try:
                if (
                    face_tracking
                    and (self.settings.face_tracking_mode or "").lower() == "continuous"
                ):
                    # Continuous per-frame tracking render, then burn captions if any.
                    tmp_out = str(Path(mp4_path).with_suffix(".tmp.mp4"))
                    result = render_continuous_face_crop(
                        input_path=video_path,
                        output_path=tmp_out,
                        start=clip.start,
                        end=clip.end,
                        width=self.settings.output_width,
                        height=self.settings.output_height,
                        face_tracking=True,
                    )
                    logger.info(
                        "Clip %d: continuous face tracking (detected %d/%d frames)",
                        index,
                        result.detected_frames,
                        result.total_frames,
                    )
                    if staged_sub:
                        ffmpeg_utils.burn_subtitles_only(
                            input_path=tmp_out,
                            output_path=mp4_path,
                            subtitle_path=staged_sub,
                            caption_font_size=burn_fs,
                            caption_margin_v=burn_margin,
                            caption_outline=burn_outline,
                            preset=self.settings.ffmpeg_preset,
                            crf=self.settings.ffmpeg_crf,
                        )
                        try:
                            Path(tmp_out).unlink(missing_ok=True)
                        except OSError:
                            pass
                    else:
                        Path(mp4_path).write_bytes(Path(tmp_out).read_bytes())
                        try:
                            Path(tmp_out).unlink(missing_ok=True)
                        except OSError:
                            pass
                else:
                    ffmpeg_utils.render_short_single_pass(
                        input_path=video_path,
                        output_path=mp4_path,
                        start=clip.start,
                        end=clip.end,
                        srt_path=staged_sub,
                        **kwargs,
                    )
            except RuntimeError as e:
                err = str(e).lower()
                if staged_sub and (
                    "unable to open" in err
                    or "subtitle" in err
                    or "libass" in err
                ):
                    logger.warning(
                        "Clip %d: subtitle burn failed, retrying without burned captions: %s",
                        index,
                        e,
                    )
                    ffmpeg_utils.render_short_single_pass(
                        input_path=video_path,
                        output_path=mp4_path,
                        start=clip.start,
                        end=clip.end,
                        srt_path=None,
                        **kwargs,
                    )
                else:
                    raise

        return RenderedClip(
            clip_id=f"{index:02d}",
            title=clip.title,
            file_path=mp4_path,
            srt_path=srt_path if use_captions else "",
            duration_sec=clip.end - clip.start,
            start=clip.start,
            end=clip.end,
        )
