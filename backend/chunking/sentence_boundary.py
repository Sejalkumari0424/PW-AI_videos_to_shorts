"""Sentence boundary detection to avoid mid-sentence chunk splits."""

import re
from dataclasses import dataclass

# Sentence-ending punctuation (handles abbreviations loosely)
SENTENCE_END = re.compile(
    r"(?<=[.!?…])\s+(?=[A-Z\"'\(])|(?<=[.!?…])$"
)

# Strong break even without capital letter (e.g. after "?")
WEAK_BREAK = re.compile(r"(?<=[.!?…])\s+")


@dataclass
class SentenceSpan:
    start_char: int
    end_char: int
    text: str


def split_sentences(text: str) -> list[SentenceSpan]:
    """Split text into sentence spans with character offsets."""
    if not text.strip():
        return []

    spans: list[SentenceSpan] = []
    parts = SENTENCE_END.split(text)
    offset = 0
    for part in parts:
        part = part.strip()
        if not part:
            continue
        start = text.find(part, offset)
        if start < 0:
            start = offset
        end = start + len(part)
        spans.append(SentenceSpan(start_char=start, end_char=end, text=part))
        offset = end
    return spans if spans else [SentenceSpan(0, len(text), text)]


def find_nearest_sentence_break(
    segments: list,
    target_index: int,
    direction: str = "before",
) -> int:
    """
    Given segment list and target index, return adjusted index at sentence boundary.
    direction: 'before' | 'after'
    """
    if not segments or target_index <= 0:
        return 0
    if target_index >= len(segments):
        return len(segments) - 1

    idx = target_index
    if direction == "before":
        while idx > 0:
            prev_text = segments[idx - 1].text.strip()
            if prev_text and prev_text[-1] in ".!?…":
                return idx
            idx -= 1
        return 0

    while idx < len(segments) - 1:
        text = segments[idx].text.strip()
        if text and text[-1] in ".!?…":
            return idx + 1
        idx += 1
    return len(segments) - 1
