"""Transcripts via Apify (YouTube captions) or faster-whisper fallback."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from backend.config import get_settings
from backend.services.apify_transcript import ApifyTranscriptClient, ApifyTranscriptError
from backend.utils.encoding import sanitize_unicode
from shared.schemas.transcript import FullTranscript, TranscriptSegment

logger = logging.getLogger(__name__)

_model_cache: dict[str, object] = {}


def _get_whisper_model(model_name: str, device: str, compute_type: str):
    from faster_whisper import WhisperModel

    cache_key = f"{model_name}:{device}:{compute_type}"
    if cache_key not in _model_cache:
        logger.info(
            "Loading faster-whisper model=%s device=%s compute_type=%s",
            model_name,
            device,
            compute_type,
        )
        _model_cache[cache_key] = WhisperModel(
            model_name,
            device=device,
            compute_type=compute_type,
        )
    return _model_cache[cache_key]


def cleanup_whisper_models():
    """FIXED: Cleanup model cache on app shutdown to free ~500MB+ memory"""
    global _model_cache
    for key in list(_model_cache.keys()):
        try:
            model = _model_cache[key]
            if hasattr(model, "model") and hasattr(model.model, "module"):
                model.model.module = None
            del _model_cache[key]
            logger.info("Unloaded whisper model: %s", key)
        except Exception as e:
            logger.warning("Error cleaning up model %s: %s", key, e)
    _model_cache.clear()


class TranscriptService:
    def __init__(self):
        settings = get_settings()
        self.settings = settings
        self.provider = (settings.transcript_provider or "whisper").lower()
        self.fallback_whisper = settings.transcript_fallback_whisper

        self.model_name = settings.whisper_model
        self.device = settings.whisper_device
        self.compute_type = settings.whisper_compute_type
        self.beam_size = settings.whisper_beam_size
        self.vad_filter = settings.whisper_vad_filter
        self.storage = Path(settings.storage_path) / "transcripts"
        self.storage.mkdir(parents=True, exist_ok=True)

        self._apify: ApifyTranscriptClient | None = None
        if self.provider == "apify" and settings.apify_api_token:
            self._apify = ApifyTranscriptClient(
                api_token=settings.apify_api_token,
                actor_id=settings.apify_actor_id,
                language=settings.apify_transcript_language,
                timeout_sec=settings.apify_timeout_sec,
            )

    def extract(
        self,
        video_path: str | None,
        video_id: str,
        youtube_url: str | None = None,
    ) -> FullTranscript:
        cache_path = self.storage / f"{video_id}.json"
        if cache_path.exists():
            logger.info("Using cached transcript for %s", video_id)
            return self._load_cached(cache_path, video_id)

        transcript: FullTranscript | None = None
        apify_error: Exception | None = None

        if self.provider == "apify":
            try:
                transcript = self._extract_apify(youtube_url, video_id)
            except Exception as e:
                apify_error = e
                logger.warning(
                    "Apify transcript failed: %s",
                    sanitize_unicode(str(e), ascii_console=True),
                )
                if not self.fallback_whisper:
                    raise

        if transcript is None:
            # Try Whisper with direct YouTube URL if no video file available
            if not video_path and youtube_url:
                logger.info(
                    "No video file provided, trying Whisper with direct YouTube URL"
                )
                transcript = self._extract_whisper(youtube_url, video_id)
            elif not video_path:
                msg = "Video file or URL required for whisper transcription."
                if apify_error:
                    safe = sanitize_unicode(str(apify_error), ascii_console=True)
                    msg = f"{safe}. {msg}"
                raise ValueError(msg)
            else:
                logger.info(
                    "Apify unavailable — falling back to faster-whisper on downloaded MP4 (slow on CPU)"
                )
                transcript = self._extract_whisper(video_path, video_id)

        cache_path.write_text(
            transcript.model_dump_json(indent=2),
            encoding="utf-8",
        )
        return transcript

    def _extract_apify(self, youtube_url: str | None, video_id: str) -> FullTranscript:
        if not youtube_url:
            raise ValueError("youtube_url is required when TRANSCRIPT_PROVIDER=apify")
        if not self._apify:
            raise ApifyTranscriptError(
                "APIFY_API_TOKEN missing — add it to .env (https://console.apify.com/account#/integrations)"
            )
        transcript = self._apify.fetch_for_job(youtube_url, video_id)
        logger.info(
            "Apify transcript %s: %d segments, %.1fs",
            video_id,
            len(transcript.segments),
            transcript.duration_sec,
        )
        return transcript

    def _extract_whisper(self, video_path: str, video_id: str) -> FullTranscript:
        from backend.utils.encoding import patch_console_writes

        patch_console_writes()
        
        # Check if video_path is a YouTube URL
        is_youtube_url = isinstance(video_path, str) and video_path.startswith(("http://", "https://"))
        
        if is_youtube_url:
            logger.info(
                "Transcribing YouTube URL with faster-whisper (streaming audio via ffmpeg)..."
            )
            # Use ffmpeg to pipe audio from YouTube URL directly to Whisper
            import subprocess
            ffmpeg_cmd = [
                "ffmpeg",
                "-hide_banner",
                "-loglevel", "error",
                "-i", video_path,
                "-f", "s16le",
                "-acodec", "pcm_s16le",
                "-ar", "16000",
                "-ac", "1",
                "-"
            ]
            try:
                ffmpeg_proc = subprocess.Popen(
                    ffmpeg_cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                model = _get_whisper_model(self.model_name, self.device, self.compute_type)
                lang = self.settings.whisper_language or "hi"  # Default to Hindi
                if lang in ("auto", "", "none"):
                    lang = None
                
                # Transcribe from ffmpeg pipe
                segments_iter, info = model.transcribe(
                    ffmpeg_proc.stdout,
                    beam_size=self.beam_size,
                    vad_filter=self.vad_filter,
                    word_timestamps=False,
                    language=lang,
                    log_progress=False,
                )
                segments: list[TranscriptSegment] = []
                for seg in segments_iter:
                    text = (seg.text or "").strip()
                    if not text:
                        continue
                    segments.append(
                        TranscriptSegment(
                            start=float(seg.start),
                            end=float(seg.end),
                            text=sanitize_unicode(text),
                        )
                    )
                ffmpeg_proc.wait()
                duration = segments[-1].end if segments else 0.0
                
            except Exception as e:
                logger.error("Failed to transcribe from YouTube URL: %s", e)
                raise ValueError(f"Failed to transcribe YouTube URL: {str(e)}")
        else:
            logger.info(
                "Transcribing %s with faster-whisper (slow on CPU; Hindi audio supported)",
                video_path,
            )
            model = _get_whisper_model(self.model_name, self.device, self.compute_type)
            lang = self.settings.whisper_language or "hi"  # Default to Hindi
            if lang in ("auto", "", "none"):
                lang = None

            segments_iter, info = model.transcribe(
                video_path,
                beam_size=self.beam_size,
                vad_filter=self.vad_filter,
                word_timestamps=False,
                language=lang,
                log_progress=False,
            )

            segments: list[TranscriptSegment] = []
            for seg in segments_iter:
                text = (seg.text or "").strip()
                if not text:
                    continue
                segments.append(
                    TranscriptSegment(
                        start=float(seg.start),
                        end=float(seg.end),
                        text=sanitize_unicode(text),
                    )
                )
            duration = segments[-1].end if segments else 0.0

        transcript = FullTranscript(
            video_id=video_id,
            language=getattr(info, "language", "en") or "en" if not is_youtube_url else "en",
            duration_sec=duration,
            segments=segments,
        )
        logger.info(
            "Transcribed %s: %d segments, %.1fs",
            video_id,
            len(segments),
            duration,
        )
        return transcript

    def _load_cached(self, path: Path, video_id: str) -> FullTranscript:
        data = json.loads(path.read_text(encoding="utf-8"))
        t = FullTranscript(**data)
        if t.video_id != video_id:
            return t.model_copy(update={"video_id": video_id})
        return t

    def load_transcript(self, video_id: str) -> FullTranscript | None:
        path = self.storage / f"{video_id}.json"
        if path.exists():
            return self._load_cached(path, video_id)
        return None
