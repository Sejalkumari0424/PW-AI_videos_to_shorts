"""
Gemini API client — sync calls in thread pool (avoids 'Event loop is closed' in workers).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import warnings

warnings.filterwarnings("ignore", category=FutureWarning)

import google.generativeai as genai  # noqa: E402

from backend.config import get_settings
from backend.utils.encoding import sanitize_unicode
from backend.ai.gemini_timestamp_logger import get_gemini_logger
from shared.schemas.clips import ClipCandidate
from shared.schemas.transcript import TranscriptChunk

logger = logging.getLogger(__name__)
gemini_logger = get_gemini_logger()

# Models that work with google-generativeai SDK (v1beta)
FALLBACK_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.0-flash-lite",
    "gemini-2.0-flash",
    "gemini-1.5-flash-002",
    "gemini-1.5-flash-8b-001",
]

ANALYSIS_PROMPT = """You are an expert educational video editor. Identify clips that work as
SELF-CONTAINED MINI-LESSONS — not random excerpts from the middle of a lecture.

Each clip must cover exactly ONE primary topic or concept from introduction through a natural
conclusion. A viewer who has NOT seen the rest of the video must fully understand that topic.

PRIORITY ORDER (most important first):

1) TOPIC INTRODUCTION — WHERE THE CLIP MUST START
   - Start where the speaker INTRODUCES or BEGINS explaining the topic — not mid-explanation.
   - Good start signals: "Today we will learn...", "Let us understand...", "The concept of...",
     "What is X?", "First, let me explain...", "अब हम समझेंगे...", "आइए देखते हैं..."
   - Extend start BACKWARD if needed to include the introduction sentence.
   - NEVER start with continuation-only phrases unless earlier context is inside the clip:
     "as I said before", "continuing from", "so remember", "therefore", "thus", "this formula",
     "that equation", "which we discussed", "like I mentioned", "going back to", "इसीलिए",
     "जैसा कि मैंने कहा", "तो अब इसका मतलब"

2) SEMANTIC COMPLETENESS — WHAT THE CLIP MUST CONTAIN
   Each standalone clip should include (when present in the transcript):
   a) Topic introduction / framing
   b) Core explanation (definition, steps, reasoning)
   c) Example or key insight (if the speaker gives one)
   d) Natural conclusion, summary, or transition ("so that's...", "in summary...", "अब समझ गए")

3) ONE TOPIC ONLY
   - One primary concept per clip. Related sub-points are OK if needed to understand the main idea.
   - Stop BEFORE the speaker moves to an unrelated topic.
   - Do NOT merge two separate topics into one clip.

4) LENGTH — SEMANTICS OVER DURATION
   - Target {min_clip_duration}–{max_clip_duration} seconds when possible.
   - A slightly LONGER clip is better than a shorter clip missing context.
   - If a complete mini-lesson needs more time, extend the end — do not cut mid-explanation.
   - Skip the clip entirely rather than output a fragment.

5) REJECT BAD STARTS
   Do NOT output a clip if you cannot include the topic introduction within the chunk window.
   Set standalone_watchable=false and omit from output, OR expand start/end to fix it.

CHUNK METADATA
- chunk_id: {chunk_id}
- chunk_start: {start_time} seconds
- chunk_end: {end_time} seconds

TRANSCRIPT
{transcript}

OUTPUT — return ONLY valid JSON:
{{
  "clips": [
    {{
      "title": "English title — the one concept taught",
      "start": <seconds, number>,
      "end": <seconds, number>,
      "duration": <end - start>,
      "clip_type": "standalone" | "series_part",
      "series_id": null | "string",
      "series_part": null | 1,
      "concept": "one-sentence description of the single topic",
      "concept_complete": true,
      "has_introduction": true,
      "has_conclusion": true,
      "starts_at_topic_intro": true,
      "standalone_watchable": true,
      "completeness_score": 1-100,
      "hook": "opening line a viewer hears",
      "keywords": ["keyword1"],
      "suggested_caption": "short caption",
      "hashtags": ["#shorts"]
    }}
  ]
}}

SCORING:
- completeness_score: 90+ = full mini-lesson (intro + body + close); below 70 = reject
- standalone_watchable: false if a new viewer would be confused without prior video context
- starts_at_topic_intro: false if clip begins mid-explanation without introduction

STRICT RULES:
- start and end MUST be within [{start_time}, {end_time}]
- NEVER start mid-sentence or mid-word
- Prefer fewer high-quality standalone clips over many partial excerpts
- Maximum {max_clips} clips from this chunk
- Return {{"clips": []}} if no complete mini-lesson exists in this chunk

"""

def _is_quota_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "429" in msg or "quota" in msg or "rate" in msg or "resource_exhausted" in msg


def _retry_delay_from_error(exc: Exception, default: float = 15.0) -> float:
    match = re.search(r"retry in ([\d.]+)s", str(exc), re.IGNORECASE)
    if match:
        return float(match.group(1)) + 1.0
    return default


def _parse_timestamp(value: object, default: float = 0.0) -> float:
    """Parse seconds from float/int or HH:MM:SS / MM:SS strings."""
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return default
    try:
        return float(text)
    except ValueError:
        pass
    parts = text.split(":")
    try:
        if len(parts) == 3:
            h, m, s = parts
            return int(h) * 3600 + int(m) * 60 + float(s)
        if len(parts) == 2:
            m, s = parts
            return int(m) * 60 + float(s)
    except ValueError:
        pass
    return default


def _clip_items_from_response(data: dict) -> list[dict]:
    """Accept both legacy and new Gemini JSON keys."""
    items = data.get("clips") or data.get("viral_clips") or []
    return items if isinstance(items, list) else []


def _build_reason(item: dict) -> str:
    parts: list[str] = []
    concept = item.get("concept")
    if concept:
        parts.append(f"Concept: {concept}")
    clip_type = item.get("clip_type")
    if clip_type:
        parts.append(f"Type: {clip_type}")
    series_id = item.get("series_id")
    series_part = item.get("series_part")
    if series_id and series_part:
        total = item.get("series_total_estimated")
        suffix = f"/{total}" if total else ""
        parts.append(f"Series: {series_id} part {series_part}{suffix}")
    if item.get("concept_complete") is False:
        parts.append("Concept incomplete (series)")
    prereq = item.get("prerequisite_concept")
    if prereq:
        parts.append(f"Prerequisite: {prereq}")
    hook = item.get("hook")
    if hook:
        parts.append(f"Hook: {hook}")
    reason = item.get("reason")
    if reason:
        parts.append(str(reason))
    why = item.get("why_it_will_work")
    if why:
        if isinstance(why, list):
            parts.extend(str(w) for w in why)
        else:
            parts.append(str(why))
    emotion = item.get("emotion")
    if emotion:
        parts.append(f"Emotion: {emotion}")
    caption = item.get("suggested_caption")
    if caption:
        parts.append(f"Caption: {caption}")
    keywords = item.get("keywords")
    if isinstance(keywords, list) and keywords:
        parts.append("Keywords: " + ", ".join(str(k) for k in keywords[:6]))
    return sanitize_unicode(" | ".join(parts))[:500]


def _normalize_clip_metadata(item: dict, duration: float) -> tuple[str, str | None, int | None]:
    """Resolve clip_type; downgrade unnecessary series splits that fit in one short."""
    clip_type = str(item.get("clip_type") or "standalone").strip().lower()
    series_id = item.get("series_id")
    series_part = item.get("series_part")
    total = item.get("series_total_estimated")

    if clip_type not in ("standalone", "series_part"):
        clip_type = "standalone"

    if clip_type == "series_part":
        if not series_id or series_part is None:
            clip_type = "standalone"
        elif total == 1:
            clip_type = "standalone"
        elif duration <= 60.0 and total is not None and int(total) <= 1:
            clip_type = "standalone"

    if clip_type == "standalone":
        return "standalone", None, None

    sid = str(series_id).strip() if series_id else None
    part = int(series_part) if series_part is not None else None
    return "series_part", sid, part


def _parse_hashtags(item: dict) -> list[str]:
    tags = item.get("hashtags") or item.get("suggested_hashtags") or []
    if not isinstance(tags, list):
        return []
    out: list[str] = []
    for tag in tags:
        t = str(tag).strip()
        if not t:
            continue
        if not t.startswith("#"):
            t = f"#{t.lstrip('#')}"
        out.append(t)
    return list(dict.fromkeys(out))[:12]


class GeminiAnalyzer:
    def __init__(self):
        from backend.ai.api_key_manager import get_api_key_manager
        
        settings = get_settings()
        self.settings = settings
        
        # Initialize API key manager if multiple keys are provided
        if settings.gemini_api_keys:
            self.key_manager = get_api_key_manager(settings.gemini_api_keys)
            current_key = self.key_manager.get_current_key()
            genai.configure(api_key=current_key)
            logger.info("Initialized with multi-key rotation system")
        elif settings.gemini_api_key:
            self.key_manager = None
            genai.configure(api_key=settings.gemini_api_key)
        else:
            self.key_manager = None
            logger.error("GEMINI_API_KEY or GEMINI_API_KEYS is not set")

        primary = settings.gemini_model or "gemini-2.5-flash"
        self.model_names = [primary] + [m for m in FALLBACK_MODELS if m != primary]
    
    def _switch_to_next_api_key(self):
        """Switch to next API key if available."""
        if not self.key_manager:
            return False
        
        if self.key_manager.mark_quota_exceeded():
            current_key = self.key_manager.get_current_key()
            genai.configure(api_key=current_key)
            logger.info(f"Switched to new API key. Status: {self.key_manager.get_status()}")
            return True
        else:
            logger.error("All API keys exhausted!")
            return False

    def _generate_sync(self, prompt: str) -> str:
        settings_key = self.settings.gemini_api_key or (self.settings.gemini_api_keys.split(',')[0] if self.settings.gemini_api_keys else '')
        if not settings_key:
            raise ValueError("GEMINI_API_KEY or GEMINI_API_KEYS is missing in .env")

        last_error: Exception | None = None
        overall_start = time.time()
        
        for model_name in self.model_names:
            model_start = time.time()
            gemini_logger.info(
                "Gemini request start model=%s prompt_len=%d",
                model_name,
                len(prompt),
            )
            max_retries = max(1, self.settings.gemini_max_retries)
            model_error: Exception | None = None
            for attempt in range(max_retries):
                try:
                    model = genai.GenerativeModel(
                        model_name,
                        generation_config=genai.GenerationConfig(
                            temperature=0.3,
                            response_mime_type="application/json",
                        ),
                    )
                    response = model.generate_content(prompt)
                    if not response or not response.text:
                        raise ValueError(f"Empty response from {model_name}")
                    elapsed = time.time() - model_start
                    gemini_logger.info(
                        "Gemini request success model=%s duration=%.2fs",
                        model_name,
                        elapsed,
                    )
                    logger.info("Gemini OK: %s", model_name)
                    return response.text.strip()
                except Exception as e:
                    model_error = e
                    last_error = e
                    
                    # Check if quota error
                    is_quota = _is_quota_error(e)
                    
                    if is_quota:
                        # Try to switch to next API key if available
                        if self.key_manager and attempt == max_retries - 1:
                            if self._switch_to_next_api_key():
                                # Retry with new key (don't increment attempt)
                                continue
                        
                        # Standard quota handling with retry delay
                        if attempt < max_retries - 1:
                            delay = _retry_delay_from_error(e)
                            logger.warning(
                                "Gemini %s quota/rate limit (attempt %d/%d), retry in %.0fs",
                                model_name,
                                attempt + 1,
                                max_retries,
                                delay,
                            )
                            time.sleep(delay)
                            continue
                    
                    break

            if model_error is not None:
                elapsed = time.time() - model_start
                gemini_logger.warning(
                    "Gemini request failed model=%s duration=%.2fs error=%s",
                    model_name,
                    elapsed,
                    sanitize_unicode(str(model_error), ascii_console=True)[:500],
                )
                logger.warning(
                    "Gemini %s failed: %s",
                    model_name,
                    sanitize_unicode(str(model_error), ascii_console=True)[:200],
                )
                if _is_quota_error(model_error):
                    raise QuotaExceededError(str(model_error)) from model_error
                time.sleep(0.5)
        
        total_elapsed = time.time() - overall_start
        gemini_logger.error(
            "Gemini all models failed after %.2fs error=%s",
            total_elapsed,
            sanitize_unicode(str(last_error), ascii_console=True)[:200],
        )
        raise RuntimeError(f"All Gemini models failed: {last_error}") from last_error

    async def analyze_chunk(
        self,
        chunk: TranscriptChunk,
        max_clips: int = 5,
        prompt_template: str | None = None,
    ) -> list[ClipCandidate]:
        settings = self.settings
        min_clip = int(settings.clip_min_duration)
        max_clip = int(settings.clip_max_duration)
        template = prompt_template if prompt_template is not None else ANALYSIS_PROMPT
        prompt = template.format(
            chunk_id=chunk.chunk_id,
            start_time=chunk.start_time,
            end_time=chunk.end_time,
            transcript=sanitize_unicode(chunk.text[:12000]),
            max_clips=max_clips,
            min_clip_duration=min_clip,
            max_clip_duration=max_clip,
        )
        try:
            raw = await asyncio.to_thread(self._generate_sync, prompt)
        except QuotaExceededError:
            raise
        except Exception as e:
            if _is_quota_error(e):
                raise QuotaExceededError(str(e)) from e
            raise

        data = self._parse_json(raw)
        clips: list[ClipCandidate] = []
        for item in _clip_items_from_response(data):
            if not isinstance(item, dict):
                continue
            start = _parse_timestamp(
                item.get("start", item.get("start_time")),
                chunk.start_time,
            )
            end = _parse_timestamp(
                item.get("end", item.get("end_time")),
                chunk.end_time,
            )
            # Allow variable-duration clips; ensure start/end are inside the chunk and sane.
            start = max(chunk.start_time, min(start, chunk.end_time))
            end = min(max(start, end), chunk.end_time)
            duration = end - start
            if duration <= 0:
                logger.debug(
                    "Skipping invalid/zero-length clip: start=%.2f end=%.2f title=%s",
                    start,
                    end,
                    item.get("title", "?"),
                )
                continue

            clip_type_raw = str(item.get("clip_type") or "standalone").strip().lower()
            if clip_type_raw == "standalone":
                if item.get("standalone_watchable") is False:
                    logger.info(
                        "Skipping clip %r — not standalone-watchable per Gemini",
                        item.get("title", "?"),
                    )
                    continue
                if item.get("starts_at_topic_intro") is False:
                    logger.info(
                        "Skipping clip %r — does not start at topic introduction",
                        item.get("title", "?"),
                    )
                    continue
                if item.get("concept_complete") is False:
                    logger.info(
                        "Skipping incomplete standalone clip %r",
                        item.get("title", "?"),
                    )
                    continue

            score = float(
                item.get(
                    "completeness_score",
                    item.get("score", item.get("virality_score", 50)),
                )
            )
            if score < 70 and clip_type_raw == "standalone":
                logger.info(
                    "Skipping low completeness clip %r (score=%.0f)",
                    item.get("title", "?"),
                    score,
                )
                continue

            clip_type, series_id, series_part = _normalize_clip_metadata(item, duration)
            hook_type = str(item.get("hook_type", clip_type))[:40]
            desc = str(
                item.get("suggested_caption")
                or item.get("concept")
                or item.get("hook")
                or ""
            ).strip()[:500]
            clips.append(
                ClipCandidate(
                    title=str(item.get("title", "Untitled"))[:80],
                    start=round(start, 2),
                    end=round(end, 2),
                    score=min(100.0, max(0.0, score)),
                    reason=_build_reason(item),
                    hook_type=hook_type,
                    clip_type=clip_type,
                    series_id=series_id,
                    series_part=series_part,
                    chunk_id=chunk.chunk_id,
                    hashtags=_parse_hashtags(item),
                    description=desc,
                )
            )
        logger.info("Chunk %d: %d clips", chunk.chunk_id, len(clips))
        return clips

    def _parse_json(self, raw: str) -> dict:
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            match = re.search(r"\{[\s\S]*\}", raw)
            if match:
                return json.loads(match.group())
            raise ValueError(f"Invalid JSON: {raw[:200]}")


class QuotaExceededError(Exception):
    """Raised when Gemini free tier / billing quota is exhausted."""
