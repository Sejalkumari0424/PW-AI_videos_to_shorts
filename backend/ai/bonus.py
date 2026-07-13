"""Bonus features: hashtags, titles, thumbnails, social upload stubs."""

from __future__ import annotations

import logging

from shared.schemas.clips import ClipCandidate

logger = logging.getLogger(__name__)


def generate_hashtags(clip: ClipCandidate, max_tags: int = 8) -> list[str]:
    """Rule-based hashtag generation from hook type and title."""
    base = ["#shorts", "#viral", "#fyp"]
    hook_tags = {
        "emotional": ["#emotional", "#storytime"],
        "funny": ["#funny", "#comedy"],
        "educational": ["#learnontiktok", "#education"],
        "controversial": ["#hot take", "#debate"],
        "storytelling": ["#story", "#plot twist"],
        "hook": ["#mustwatch", "#waitforit"],
    }
    tags = base + hook_tags.get(clip.hook_type, ["#trending"])
    words = [w.lower() for w in clip.title.split() if len(w) > 4][:3]
    tags.extend(f"#{w}" for w in words)
    return list(dict.fromkeys(tags))[:max_tags]


def enrich_clips_with_hashtags(clips: list[ClipCandidate]) -> list[ClipCandidate]:
    for clip in clips:
        if not clip.hashtags:
            clip.hashtags = generate_hashtags(clip)
    return clips


# Stubs for future integrations
def upload_youtube_shorts(file_path: str, metadata: dict) -> str:
    raise NotImplementedError("YouTube upload requires OAuth setup")


def upload_instagram_reels(file_path: str, metadata: dict) -> str:
    raise NotImplementedError("Instagram upload requires Meta API setup")


def trigger_n8n_webhook(webhook_url: str, payload: dict) -> None:
    import httpx
    httpx.post(webhook_url, json=payload, timeout=30)
