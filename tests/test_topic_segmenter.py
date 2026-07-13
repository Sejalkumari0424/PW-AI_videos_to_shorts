"""Tests for transcript topic segmentation."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.chunking.topic_segmenter import extract_topic_blocks, title_from_block_text
from shared.schemas.transcript import TranscriptSegment


def _seg(start: float, end: float, text: str) -> TranscriptSegment:
    return TranscriptSegment(start=start, end=end, text=text)


def test_topic_blocks_start_at_intro_not_mid_sentence():
    segments = [
        _seg(0, 8, "आज हम क्लास 11th का मेंटल माइंडसेट समझेंगे।"),
        _seg(8, 16, "क्वेश्चंस करते टाइम आप कंफ्यूज हो जाते हो।"),
        _seg(16, 24, "ये लगाऊं या ना लगाऊं सोचते हो।"),
        _seg(30, 38, "अब अगला टॉपिक रिवीजन की बात करते हैं।"),
        _seg(38, 46, "लॉन्ग नोट्स नहीं खोल पाते उस टाइम पर।"),
        _seg(46, 54, "शॉर्ट नोट्स जरूरी होते हैं।"),
    ]
    blocks = extract_topic_blocks(segments, min_duration=10, max_duration=90)
    assert len(blocks) >= 2
    assert blocks[0].start <= 0.5
    assert blocks[1].start <= 31.0


def test_title_from_first_sentence():
    t = title_from_block_text("What is photosynthesis. Plants use sunlight.")
    assert "photosynthesis" in t.lower()
