from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    api_host: str = "0.0.0.0"
    api_port: int = 8080
    debug: bool = False
    secret_key: str = "dev-secret"

    database_url: str = "postgresql+asyncpg://shorts:shorts@localhost:5432/shorts_db"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    # Set true only when a Celery worker is running (celery -A workers.celery_worker worker)
    use_celery: bool = False

    gemini_api_key: str = ""
    gemini_api_keys: str = ""  # Comma-separated list of API keys for rotation
    gemini_model: str = "gemini-2.5-flash"
    # Free tier ~5 RPM — delay between chunk requests to avoid instant quota burn
    gemini_request_delay_sec: float = 13.0
    gemini_max_retries: int = 3

    chunk_max_tokens: int = 6000
    chunk_overlap_tokens: int = 200
    chunk_min_duration_sec: float = 30.0
    chunk_page_size: int = 8

    storage_path: str = "./data/storage"
    max_clips_per_video: int = 10
    # Minimum clip duration in seconds. Lowered to 1 to allow short, independent clips.
    clip_min_duration: int = 30
    clip_max_duration: int = 60
    # Ideal clip length for viewer retention (seconds)
    clip_target_duration: float = 45.0
    # Max seconds to look backward for topic introduction
    clip_boundary_lookback_sec: float = 25.0

    # Transcript: apify (fast, YouTube captions) | whisper (local speech-to-text)
    transcript_provider: str = "apify"
    transcript_fallback_whisper: bool = True
    apify_api_token: str = ""
    apify_actor_id: str = "automation-lab/youtube-transcript"
    apify_transcript_language: str = "hi"
    whisper_language: str = "hi"
    apify_timeout_sec: float = 900.0

    youtube_download_timeout_sec: int = 3600

    whisper_model: str = "base"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_beam_size: int = 1
    whisper_vad_filter: bool = True

    render_parallel_workers: int = 4
    ffmpeg_preset: str = "fast"
    ffmpeg_crf: int = 20

    output_width: int = 1080
    output_height: int = 1920

    face_tracking: bool = True
    # full = classroom / distant speaker (recommended); short = close-up; both = try both
    face_detector_model: str = "full"
    # Face tracking behavior:
    # - static: fast per-clip reframing (FFmpeg crop)
    # - continuous: per-frame tracking + smoothing (OpenCV) with optional subtitle burn-in
    face_tracking_mode: str = "continuous"
    # 1.0 = standard 9:16 strip (no extra zoom). 1.1 = slight zoom only.
    face_crop_zoom: float = 1.0
    face_vertical_anchor: float = 0.35
    face_detect_every_n_frames: int = 2
    # Smoothing factor for crop center (0 = no smoothing, 0.9 = very smooth)
    face_smoothing: float = 0.75
    face_min_confidence: float = 0.35
    caption_font_size: int = 44
    caption_margin_v: int = 100
    caption_max_chars_per_line: int = 30
    caption_max_lines: int = 2
    caption_translate_to_english: bool = False
    caption_translate_to_hinglish: bool = True
    # Master switch: burned-in subtitles on rendered MP4s
    burn_captions: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
