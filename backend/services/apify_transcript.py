"""Fetch YouTube transcripts via Apify (automation-lab/youtube-transcript)."""

from __future__ import annotations

import logging
import re
import time
from typing import Any

import httpx

from backend.utils.encoding import sanitize_unicode
from shared.schemas.transcript import FullTranscript, TranscriptSegment

logger = logging.getLogger(__name__)

DEFAULT_ACTOR = "automation-lab/youtube-transcript"
# Apify sync endpoint max wait (seconds); use async run for longer jobs
SYNC_API_TIMEOUT_SEC = 300


class ApifyTranscriptError(Exception):
    pass


def _actor_path(actor_id: str) -> str:
    return actor_id.replace("/", "~")


def _language_attempt_order(preferred: str) -> list[str]:
    order: list[str] = []
    pref = (preferred or "hi").strip().lower()
    if pref:
        order.append(pref)
    for code in ("en", "hi"):
        if code not in order:
            order.append(code)
    return order


def _safe_err(msg: str) -> str:
    return sanitize_unicode(msg, ascii_console=True)


class ApifyTranscriptClient:
    def __init__(
        self,
        api_token: str,
        actor_id: str = DEFAULT_ACTOR,
        language: str = "hi",
        timeout_sec: float = 900.0,
    ):
        if not api_token:
            raise ApifyTranscriptError("APIFY_API_TOKEN is not set in .env")
        self.api_token = api_token
        self.actor_id = actor_id
        self.language = language
        self.timeout_sec = min(float(timeout_sec), 3600.0)

    def _http_timeout(self) -> httpx.Timeout:
        return httpx.Timeout(
            connect=60.0,
            read=self.timeout_sec + 120.0,
            write=60.0,
            pool=60.0,
        )

    def fetch(self, youtube_url: str) -> FullTranscript:
        last_error: Exception | None = None
        for lang in _language_attempt_order(self.language):
            try:
                transcript = self._fetch_language_with_fallback(youtube_url, lang)
                if transcript.segments:
                    logger.info(
                        "Apify OK: %d segments (lang=%s, video_lang=%s)",
                        len(transcript.segments),
                        lang,
                        transcript.language,
                    )
                    return transcript
                last_error = ApifyTranscriptError(
                    _safe_err(f"No caption segments for language={lang}")
                )
            except ApifyTranscriptError as e:
                last_error = e
                logger.warning("Apify lang=%s: %s", lang, _safe_err(str(e)))

        raise last_error or ApifyTranscriptError(
            _safe_err("No Hindi/English captions returned from Apify for this video.")
        )

    def _fetch_language_with_fallback(
        self, youtube_url: str, language: str
    ) -> FullTranscript:
        try:
            return self._fetch_sync(youtube_url, language)
        except ApifyTranscriptError as e:
            err = str(e).lower()
            if "timeout" in err or "60000" in err or "408" in err:
                logger.info(
                    "Apify sync timed out (%s), retrying with async run (up to %ss)",
                    language,
                    int(self.timeout_sec),
                )
                return self._fetch_async(youtube_url, language)
            raise

    def _fetch_sync(self, youtube_url: str, language: str) -> FullTranscript:
        actor = _actor_path(self.actor_id)
        url = f"https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items"
        payload = self._payload(youtube_url, language)
        wait_sec = min(int(self.timeout_sec), SYNC_API_TIMEOUT_SEC)

        logger.info("Apify sync: URL=%s lang=%s payload.urls=%s wait=%ss", youtube_url, language, payload.get("urls"), wait_sec)
        with httpx.Client(timeout=self._http_timeout()) as client:
            resp = client.post(
                url,
                params={
                    "token": self.api_token,
                    "timeout": wait_sec,
                },
                json=payload,
            )
        return self._parse_response(resp, youtube_url)

    def _fetch_async(self, youtube_url: str, language: str) -> FullTranscript:
        actor = _actor_path(self.actor_id)
        start_url = f"https://api.apify.com/v2/acts/{actor}/runs"
        payload = self._payload(youtube_url, language)

        with httpx.Client(timeout=self._http_timeout()) as client:
            resp = client.post(
                start_url,
                params={"token": self.api_token, "timeout": int(self.timeout_sec)},
                json=payload,
            )
            if resp.status_code >= 400:
                raise ApifyTranscriptError(
                    _safe_err(f"Apify async start failed: {resp.text[:300]}")
                )
            data = resp.json()
            run_id = data.get("data", {}).get("id")
            if not run_id:
                raise ApifyTranscriptError("Apify async run: no run id")

            deadline = time.time() + self.timeout_sec
            dataset_id = None
            while time.time() < deadline:
                status_resp = client.get(
                    f"https://api.apify.com/v2/actor-runs/{run_id}",
                    params={"token": self.api_token},
                )
                status_resp.raise_for_status()
                run_data = status_resp.json().get("data", {})
                status = run_data.get("status")
                dataset_id = run_data.get("defaultDatasetId") or dataset_id

                if status == "SUCCEEDED":
                    break
                if status in ("FAILED", "ABORTED", "TIMED-OUT"):
                    raise ApifyTranscriptError(
                        _safe_err(f"Apify run {status}: {run_data.get('statusMessage', '')}")
                    )
                time.sleep(3)
            else:
                raise ApifyTranscriptError(
                    _safe_err(f"Apify async run timed out after {int(self.timeout_sec)}s")
                )

            if not dataset_id:
                raise ApifyTranscriptError("Apify run finished but no dataset id")

            items_resp = client.get(
                f"https://api.apify.com/v2/datasets/{dataset_id}/items",
                params={"token": self.api_token, "format": "json"},
            )
            return self._parse_items_response(items_resp, youtube_url)

    def _payload(self, youtube_url: str, language: str) -> dict:
        # Strip query parameters (e.g., ?si=...) from YouTube URLs
        clean_url = youtube_url.split('?')[0] if '?' in youtube_url else youtube_url
        
        # Extract video ID and reconstruct clean URL
        vid_match = re.search(r'(?:v=|/shorts/|/live/)([A-Za-z0-9_-]{11})', youtube_url)
        if vid_match:
            vid_id = vid_match.group(1)
            clean_url = f"https://www.youtube.com/watch?v={vid_id}"
            logger.debug("Apify: Extracted video ID %s, using URL: %s", vid_id, clean_url)
        
        return {
            "urls": [clean_url],
            "language": language,
            "includeAutoGenerated": True,
            "mergeSegments": False,
        }

    def _parse_response(self, resp: httpx.Response, youtube_url: str) -> FullTranscript:
        if resp.status_code == 401:
            raise ApifyTranscriptError("Invalid Apify API token (401)")
        if resp.status_code == 402:
            raise ApifyTranscriptError("Apify account has no credits (402)")
        if resp.status_code == 408:
            raise ApifyTranscriptError(
                _safe_err("Apify sync HTTP 408 timeout — retrying async")
            )
        if resp.status_code >= 400:
            raise ApifyTranscriptError(
                _safe_err(f"Apify HTTP {resp.status_code}: {resp.text[:400]}")
            )
        items = resp.json()
        return self._parse_items(items, youtube_url)

    def _parse_items_response(
        self, resp: httpx.Response, youtube_url: str
    ) -> FullTranscript:
        if resp.status_code >= 400:
            raise ApifyTranscriptError(_safe_err(f"Apify dataset: {resp.text[:300]}"))
        return self._parse_items(resp.json(), youtube_url)

    def _parse_items(self, items: Any, youtube_url: str) -> FullTranscript:
        if not isinstance(items, list) or not items:
            raise ApifyTranscriptError("Apify returned no dataset items")
        item = items[0]
        if isinstance(item, dict) and item.get("error"):
            raise ApifyTranscriptError(_safe_err(str(item.get("error"))))
        return _parse_apify_item(item, youtube_url)

    def fetch_for_job(self, youtube_url: str, job_id: str) -> FullTranscript:
        transcript = self.fetch(youtube_url)
        return transcript.model_copy(update={"video_id": job_id})


def _parse_apify_item(item: dict[str, Any], youtube_url: str) -> FullTranscript:
    segments_raw = item.get("segments") or []
    segments: list[TranscriptSegment] = []

    for seg in segments_raw:
        if not isinstance(seg, dict):
            continue
        text = sanitize_unicode((seg.get("text") or "").strip())
        if not text:
            continue
        start = float(seg.get("start", 0))
        if "end" in seg and seg["end"] is not None:
            end = float(seg["end"])
        elif "duration" in seg and seg["duration"] is not None:
            end = start + float(seg["duration"])
        else:
            end = start + 2.0
        if end <= start:
            end = start + 0.5
        segments.append(TranscriptSegment(start=start, end=end, text=text))

    available = item.get("availableLanguages") or []
    is_auto = item.get("isAutoGenerated", False)

    if not segments:
        title = _safe_err(str(item.get("videoTitle") or item.get("title") or "unknown"))
        avail_hint = f" Available: {available[:6]}" if available else ""
        raise ApifyTranscriptError(
            _safe_err(
                f"No captions ({title}).{avail_hint} "
                "Enable Hindi auto-CC on YouTube if missing."
            )
        )

    duration = float(
        item.get("durationSeconds") or item.get("duration") or segments[-1].end
    )
    vid = item.get("videoId") or _video_id_from_url(youtube_url) or "unknown"
    selected = item.get("selectedLanguage") or item.get("language") or "hi"
    lang = str(selected)[:20]
    if is_auto:
        lang = f"{lang}(auto)"

    return FullTranscript(
        video_id=str(vid),
        language=lang,
        duration_sec=duration,
        segments=segments,
    )


def _video_id_from_url(url: str) -> str | None:
    for p in (
        r"(?:v=|/shorts/|/live/)([a-zA-Z0-9_-]{11})",  # Regular, shorts, and live streams
        r"youtu\.be/([a-zA-Z0-9_-]{11})",
        r"^([a-zA-Z0-9_-]{11})$",
    ):
        m = re.search(p, url)
        if m:
            return m.group(1)
    return None
