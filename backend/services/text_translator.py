"""Translate user-facing text to English (Google Translate fallback when Gemini fails)."""

from __future__ import annotations

import logging
import re

from backend.config import get_settings
from backend.utils.encoding import sanitize_unicode
from shared.schemas.clips import ClipCandidate

logger = logging.getLogger(__name__)

_DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def contains_non_english(text: str) -> bool:
    return bool(_DEVANAGARI.search(text))


def should_translate(lines: list[str], language: str = "") -> bool:
    settings = get_settings()
    if not settings.caption_translate_to_english:
        return False
    lang = (language or "").lower()
    if lang.startswith("hi") or lang.startswith("hin"):
        return True
    return any(contains_non_english(line) for line in lines)


def _lang_code(language: str) -> str:
    lang = (language or "").lower().strip()
    if lang.startswith("hi") or lang.startswith("hin"):
        return "hi"
    if lang.startswith("en"):
        return "en"
    return "auto"


def translate_lines(lines: list[str], language: str = "") -> list[str]:
    """Return English lines, preserving order and count."""
    if not lines:
        return lines

    settings = get_settings()
    if not settings.caption_translate_to_english:
        return lines

    if not should_translate(lines, language):
        return lines

    try:
        from deep_translator import GoogleTranslator

        src = _lang_code(language)
        translator = GoogleTranslator(source=src, target="en")
        cleaned = [sanitize_unicode(line.strip()) for line in lines]

        try:
            translated = translator.translate_batch(cleaned)
        except (AttributeError, TypeError):
            translated = [translator.translate(line) for line in cleaned]

        out: list[str] = []
        for original, text in zip(lines, translated):
            en = sanitize_unicode(str(text).strip()) if text else ""
            out.append(en or original)
        return out
    except Exception as e:
        logger.warning(
            "English translation fallback failed: %s",
            sanitize_unicode(str(e), ascii_console=True)[:200],
        )
        return lines


def ensure_english_lines(lines: list[str], language: str = "") -> list[str]:
    """Ensure lines are English, using Google Translate when needed."""
    if not lines:
        return lines
    out = list(lines)
    if should_translate(out, language):
        out = translate_lines(out, language)
    pending_idx = [i for i, line in enumerate(out) if contains_non_english(line)]
    if pending_idx:
        translated = translate_lines([out[i] for i in pending_idx], language)
        for idx, text in zip(pending_idx, translated):
            if text.strip():
                out[idx] = text
    return out


def translate_text(text: str, language: str = "") -> str:
    if not text.strip() or not should_translate([text], language):
        return text
    result = translate_lines([text], language)
    return result[0] if result else text


def localize_clip_titles(
    clips: list[ClipCandidate], language: str = ""
) -> list[ClipCandidate]:
    if not clips:
        return clips
    titles = [clip.title for clip in clips]
    if not should_translate(titles, language):
        return clips
    english_titles = translate_lines(titles, language)
    localized: list[ClipCandidate] = []
    for clip, title in zip(clips, english_titles):
        localized.append(clip.model_copy(update={"title": title[:80]}))
    return localized
