"""Auto-detect content category from transcript sample."""

from __future__ import annotations

import logging

from backend.ai.prompt_registry import AUTO_DETECT_CATEGORY, get_prompt_registry
from backend.utils.encoding import sanitize_unicode

logger = logging.getLogger(__name__)

_MAX_SAMPLE_TOKENS = 2000  # ~8000 chars
_MAX_RESPONSE_TOKENS = 50

AUTO_DETECT_PROMPT_TEMPLATE = """Classify this video transcript into exactly ONE of these content categories:

{categories}

Transcript sample:
{transcript}

Return ONLY the category key (e.g. "motivation" or "topic_explanation"). No explanation, no punctuation, just the key."""


def detect_content_category(transcript_text: str, analyzer) -> str:
    """
    Use Gemini to classify the transcript into a content category.
    Falls back to AUTO_DETECT_CATEGORY on any failure.
    """
    registry = get_prompt_registry()
    categories = "\n".join(
        f"- {k}: {registry.get_display_name(k)}" for k in registry.list_categories()
    )
    sample = sanitize_unicode(transcript_text[:8000])  # ~2000 tokens
    prompt = AUTO_DETECT_PROMPT_TEMPLATE.format(
        categories=categories, transcript=sample
    )
    try:
        raw = analyzer._generate_sync(prompt)
        detected = raw.strip().strip('"').strip("'").lower().replace(" ", "_")
        valid = registry.list_categories()
        if detected in valid:
            logger.info("Auto-detected content category: '%s'", detected)
            return detected
        # Try partial match
        for cat in valid:
            if cat in detected or detected in cat:
                logger.info(
                    "Auto-detected content category (partial match): '%s' -> '%s'",
                    detected,
                    cat,
                )
                return cat
        logger.warning(
            "Auto-detect returned unrecognised category '%s' — falling back to '%s'",
            detected,
            AUTO_DETECT_CATEGORY,
        )
        return AUTO_DETECT_CATEGORY
    except Exception as e:
        logger.warning(
            "Auto-detect failed (%s) — falling back to '%s'",
            sanitize_unicode(str(e), ascii_console=True)[:200],
            AUTO_DETECT_CATEGORY,
        )
        return AUTO_DETECT_CATEGORY
