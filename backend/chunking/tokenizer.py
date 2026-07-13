"""Lightweight token estimation for chunk sizing (no external API dependency)."""

import re

# Approximate chars-per-token for English prose (GPT-style heuristic)
CHARS_PER_TOKEN = 4.0

def estimate_tokens(text: str) -> int:
    """Estimate token count without loading a full tokenizer model."""
    if not text or not text.strip():
        return 0
    words = len(text.split())
    chars = len(text)
    # Blend word-based and char-based estimates
    return max(1, int((words * 1.3 + chars / CHARS_PER_TOKEN) / 2))


def truncate_to_tokens(text: str, max_tokens: int) -> str:
    """Truncate text to approximate max token count."""
    if estimate_tokens(text) <= max_tokens:
        return text
    target_chars = int(max_tokens * CHARS_PER_TOKEN)
    return text[:target_chars].rsplit(" ", 1)[0] + "…"
