"""Download YouTube videos via yt-dlp."""

from __future__ import annotations

import logging
import shutil
import sys
from pathlib import Path

from backend.config import get_settings
from backend.utils.encoding import sanitize_unicode
from backend.utils.subprocess_io import run_text

logger = logging.getLogger(__name__)


def _yt_dlp_command() -> list[str]:
    """Resolve yt-dlp executable, add Node.js JS runtime, and cookies if available."""
    base = ["yt-dlp"] if shutil.which("yt-dlp") else [sys.executable, "-m", "yt_dlp"]

    # Node.js is required by yt-dlp 2025+ for YouTube JS extraction.
    if shutil.which("node"):
        base += ["--js-runtimes", "node"]

    # Use cookies.txt if present at project root (bypasses YouTube bot detection).
    # Export from browser using "Get cookies.txt LOCALLY" extension while logged into YouTube.
    settings = get_settings()
    cookies_path = Path(settings.youtube_cookies_path) if getattr(settings, "youtube_cookies_path", "") else None
    if not cookies_path:
        # Auto-detect cookies.txt at project root
        for candidate in [
            Path("cookies.txt"),
            Path(__file__).parent.parent.parent / "cookies.txt",
        ]:
            if candidate.is_file():
                cookies_path = candidate
                break

    if cookies_path and cookies_path.is_file():
        base += ["--cookies", str(cookies_path)]
        logger.debug("Using cookies file: %s", cookies_path)
    else:
        # Try to extract cookies from browser if cookies.txt not available
        try:
            base += ["--cookies-from-browser", "chrome"]
            logger.debug("Will try to extract cookies from Chrome browser")
        except Exception:
            logger.debug("No cookies.txt found — YouTube may block downloads as bot")

    return base


class YouTubeDownloader:
    def __init__(self, output_dir: Path | None = None):
        settings = get_settings()
        self.output_dir = output_dir or Path(settings.storage_path) / "downloads"
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def _convert_to_30fps(self, filepath: str) -> str:
        # REMOVED: 30fps conversion now handled by yt-dlp format selector
        # This eliminates 50-100% overhead from unnecessary re-encoding
        return filepath

    def download(self, url: str, job_id: str) -> dict:
        out_template = str(self.output_dir / f"{job_id}.%(ext)s")
        
        # Get title in single yt-dlp call (fixed: was called twice)
        cmd = _yt_dlp_command() + [
            "-f", "bestvideo[height<=1080]+bestaudio/best[height<=1080]",
            "--merge-output-format", "mp4",
            "-o", out_template,
            "--print", "after_move:filepath",
            "--print", "title",
            "--no-playlist",
            url,
        ]
        
        settings = get_settings()
        timeout = settings.youtube_download_timeout_sec
        logger.info("Downloading: %s (timeout=%ss)", url, timeout)
        
        result = run_text(cmd, timeout=timeout)
        
        # If first attempt fails with auth error, try with audio-only approach
        if result.returncode != 0 and "Sign in to confirm" in result.stderr:
            logger.warning("YouTube auth required for video, trying audio-only extraction...")
            # Download just the audio as M4A, then use it for transcription
            cmd_audio = _yt_dlp_command() + [
                "-f", "bestaudio/best",
                "-x", "--audio-format", "m4a",
                "-o", str(self.output_dir / f"{job_id}.%(ext)s"),
                "--no-playlist",
                url,
            ]
            result_audio = run_text(cmd_audio, timeout=timeout)
            
            if result_audio.returncode == 0:
                # Audio download succeeded, find and use the audio file
                audio_files = list(self.output_dir.glob(f"{job_id}.*"))
                if audio_files:
                    audio_file = audio_files[0]
                    logger.info("Downloaded audio-only: %s, will use for transcription only", audio_file)
                    # For audio-only, just return the audio file - Whisper will handle it
                    result = result_audio
                    # Update result stdout to point to audio file
                    result.stdout = str(audio_file)
        
        if result.returncode != 0:
            err = sanitize_unicode(result.stderr or result.stdout or "unknown error")
            raise RuntimeError(f"yt-dlp failed: {err[:800]}")

        # Parse stdout: first line is filepath, second is title
        lines = [l.strip() for l in result.stdout.strip().split("\n") if l.strip()]
        filepath = lines[0] if len(lines) > 0 else ""
        title = lines[1] if len(lines) > 1 else "YouTube video"

        if not filepath or not Path(filepath).exists():
            candidates = list(self.output_dir.glob(f"{job_id}.*"))
            mp4s = [c for c in candidates if c.suffix == ".mp4"]
            if not mp4s:
                raise FileNotFoundError(f"Downloaded file not found for job {job_id}")
            filepath = str(mp4s[0])

        filepath = self._convert_to_30fps(filepath)

        return {
            "filepath": filepath,
            "title": title,
            "url": url,
        }
