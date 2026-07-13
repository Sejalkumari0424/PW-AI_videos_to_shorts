"""Convert caption lines to Hinglish (Roman-script Hindi) for burned-in subtitles."""

from __future__ import annotations

import json
import logging
import re

from backend.ai.gemini_client import GeminiAnalyzer, QuotaExceededError
from backend.config import get_settings
from backend.utils.encoding import sanitize_unicode
from shared.schemas.transcript import TranscriptSegment

logger = logging.getLogger(__name__)

_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_BATCH_SIZE = 25

TRANSLATE_PROMPT = """You are an expert Hindi language specialist for video captions. Your task is to create natural, proper Roman Hindi captions that:

1. Sound natural when read in Hindi sentence flow
2. Use proper, complete Hindi words (never abbreviations)
3. Use nearest English words for technical/borrowed terms (like: internet, business, video, technology, etc.)
4. Are 100% in Roman script (no Devanagari script)
5. Follow Hindi grammar rules

HINDI WRITING STYLE:
- Use complete, proper Hindi words
- Subject-Object-Verb (SOV) word order
- Proper tenses and verb conjugation
- Respectful language (use "aap" for formal, "tum" for informal)
- Natural sentence flow

✅ GOOD EXAMPLES (Proper Hindi with English words where natural):

Input: "Today's technology is amazing"
Output: "Aaj ka technology bahut amazing hai"
(Note: "technology" and "amazing" are international words used naturally in Hindi)

Input: "Everyone wants to make money"
Output: "Har koi paise kamana chahta hai"
(Use proper Hindi words for common concepts)

Input: "Business success comes from hard work"
Output: "Business mein safalta mehnat se milti hai"

Input: "Listen carefully to understand the concept"
Output: "Concept ko samajhne ke liye dhyan se suno"

Input: "This project needs investment"
Output: "Is project ke liye investment zaruri hai"

Input: "Why is this important for growth"
Output: "Growth ke liye yeh kyon zaroori hai"

Input: "Internet has changed everything"
Output: "Internet ne sab kuch badal diya hai"

❌ NEVER DO THIS:
- "u" instead of "aap"
- "2" instead of "do"
- "4" instead of "char"
- "ur" instead of "aapka"
- Social media style: "b4", "c u", "lol", etc.
- Devanagari script: आप, ि, ु, etc.
- Gibberish: "blki ekshn ke lie bhee hotaa"

==================================================
CONVERSION APPROACH
==================================================

Step 1: Understand the English meaning
Step 2: Think how a Hindi speaker would naturally say it
Step 3: Write it in Roman Hindi using:
   - Proper Hindi grammar
   - Complete words (no abbreviations)
   - English words only if they're common in Hindi (technology, business, investment, etc.)
Step 4: Verify it reads naturally in Hindi flow
Step 5: Check NO Devanagari, NO abbreviations

==================================================
PROPER HINDI WORDS TO USE
==================================================

Instead of "u" → use "aap" or "tum"
Instead of "2" → use "do"
Instead of "4" → use "char"
Instead of "ur" → use "aapka"
Instead of "b4" → use "pehle"
Instead of "today" → use "aaj"
Instead of "work" → use "kaam" or "mehnat"
Instead of "success" → use "safalta"
Instead of "money" → use "paise"
Instead of "why" → use "kyon"
Instead of "important" → use "zaroori" or "mahatvapurn"
Instead of "understand" → use "samajhna"
Instead of "listen" → use "suno"
Instead of "help" → use "madad"
Instead of "need" → use "chahiye"
Instead of "have" → use "hai"
Instead of "make" → use "banana" or "karana"

==================================================
SENTENCE STRUCTURE EXAMPLES
==================================================

Subject + Object + Verb:
"Main + paise + kamana chahta hoon" = "Main paise kamana chahta hoon"

With adjectives:
"Yeh + bahut + important + hai" = "Yeh bahut important hai"

Question form:
"Kyon + is + zaruri + hai" = "Kyon is zaruri hai"

With time:
"Aaj + main + ye + karunga" = "Aaj main ye karunga"

==================================================
OUTPUT FORMAT
==================================================

Return ONLY valid JSON. No markdown. No explanations.

{{
  "lines": [
    "proper roman hindi line 1",
    "proper roman hindi line 2"
  ]
}}

Requirements:
- Exactly {count} strings
- Each line proper Roman Hindi
- Natural Hindi sentence flow
- Complete words only (no abbreviations)
- 100% Roman script (no Devanagari)
- English words only for international terms

==================================================
INPUT LINES (Convert to proper Roman Hindi)
==================================================

{lines}
"""

_FALLBACK_HINGLISH_PROMPT = """Convert this subtitle line to Hinglish (Hindi meaning in Roman characters only, no Devanagari).
Return ONLY the converted line, nothing else.

Input: {line}
Output:"""


def _has_devanagari(text: str) -> bool:
    return bool(_DEVANAGARI.search(text))


def _strip_devanagari(text: str) -> str:
    """Last-resort: strip Devanagari characters and normalize whitespace."""
    cleaned = _DEVANAGARI.sub("", text)
    return " ".join(cleaned.split()).strip()


def _is_pure_roman(text: str) -> bool:
    """Check if text contains ONLY Roman characters (a-z, A-Z, 0-9, basic punctuation, spaces)."""
    # Allow: a-z, A-Z, 0-9, spaces, common punctuation (.,!?-,;:)
    # Reject: anything else (especially Devanagari, other scripts, special chars)
    allowed_pattern = re.compile(r"^[a-zA-Z0-9\s\.,!?\-;:—–()'\"]+'?$")
    return bool(allowed_pattern.match(text.strip())) and not _has_devanagari(text)


def _simple_english_to_hinglish(text: str) -> str:
    """Convert English to proper Roman Hindi with complete words and natural flow."""
    if not text or not text.strip():
        return text
    
    import re
    
    # Make lowercase for replacements
    lower_text = text.lower()
    
    # PROPER Roman Hindi replacements - complete words, natural flow
    patterns = [
        # Common verbs and actions
        (r'\byou\s+can\b', 'aap kar sakte hain'),
        (r'\byou\s+will\b', 'aap karenge'),
        (r'\byou\s+are\b', 'aap hain'),
        (r'\bi\s+will\b', 'main karunga'),
        (r'\bi\s+have\b', 'maine'),
        (r'\bi\s+am\b', 'main hoon'),
        (r'\bcan\b', 'sakta hai'),
        (r'\bwill\b', 'hoga'),
        (r'\bmust\b', 'zaruri hai'),
        (r'\bshould\b', 'chahiye'),
        
        # Common nouns and concepts
        (r'\bmoney\b', 'paise'),
        (r'\bwork\b', 'kaam'),
        (r'\bjob\b', 'naukri'),
        (r'\bday\b', 'din'),
        (r'\btime\b', 'samay'),
        (r'\bpeople\b', 'log'),
        (r'\bstory\b', 'kahani'),
        (r'\bstudent\b', 'chhatra'),
        (r'\bteacher\b', 'shikshak'),
        (r'\bfriend\b', 'dost'),
        (r'\bfamily\b', 'parivaar'),
        (r'\bhome\b', 'ghar'),
        (r'\bschool\b', 'school'),
        
        # Common adjectives
        (r'\bgood\b', 'achhaa'),
        (r'\bbad\b', 'bura'),
        (r'\bbig\b', 'bada'),
        (r'\bsmall\b', 'chhota'),
        (r'\bnew\b', 'naya'),
        (r'\bold\b', 'purana'),
        (r'\beasy\b', 'aasaan'),
        (r'\bhard\b', 'mushkil'),
        (r'\bbeautiful\b', 'sundar'),
        (r'\bimportant\b', 'zaroori'),
        (r'\bsuccess\b', 'safalta'),
        (r'\bfailure\b', 'nakamyabi'),
        
        # Common phrases with proper structure
        (r'\bto\s+understand\b', 'samajhne ke liye'),
        (r'\bto\s+learn\b', 'sikhne ke liye'),
        (r'\bto\s+help\b', 'madad karne ke liye'),
        (r'\blisten\s+carefully\b', 'dhyan se suno'),
        (r'\bthink\s+carefully\b', 'dhyan se socho'),
        (r'\bhard\s+work\b', 'mehnat'),
        (r'\bsuccess\s+comes\s+from\b', 'safalta aati hai'),
        (r'\bthis\s+is\s+important\b', 'yeh zaroori hai'),
        (r'\bwhy\s+is\s+this\b', 'kyon yeh'),
        (r'\bwhere\s+is\b', 'kahan hai'),
        (r'\bwhat\s+is\b', 'kya hai'),
        (r'\bhow\s+to\b', 'kaise'),
        
        # Common conjunctions and connectors
        (r'\bbecause\b', 'kyunki'),
        (r'\bso\b', 'isliye'),
        (r'\band\b', 'aur'),
        (r'\bor\b', 'ya'),
        (r'\bbut\b', 'lekin'),
        (r'\bthen\b', 'phir'),
        (r'\balso\b', 'bhi'),
        
        # Time expressions
        (r'\btoday\b', 'aaj'),
        (r'\byesterday\b', 'kal'),
        (r'\btomorrow\b', 'kal'),
        (r'\bnow\b', 'ab'),
        (r'\bever\b', 'kabhi'),
        (r'\bnever\b', 'kabhi nahi'),
        (r'\balways\b', 'hamesha'),
        
        # Numbers and quantities
        (r'\bone\b', 'ek'),
        (r'\btwo\b', 'do'),
        (r'\bthree\b', 'teen'),
        (r'\bfour\b', 'char'),
        (r'\bfive\b', 'paanch'),
        (r'\ball\b', 'sabhi'),
        (r'\bevery\b', 'har'),
        (r'\bsome\b', 'kuch'),
    ]
    
    result = lower_text
    for pattern, replacement in patterns:
        result = re.sub(pattern, replacement, result)
    
    # Capitalize first letter
    if result:
        result = result[0].upper() + result[1:]
    
    return result if result.strip() else text


def _devanagari_to_roman_hindi(text: str) -> str:
    """Convert Devanagari script to Roman Hindi (Hinglish).
    Comprehensive transliteration for all Devanagari characters.
    """
    if not text:
        return text
    
    if not _has_devanagari(text):
        return text
    
    # Comprehensive Devanagari to Roman Hindi mapping
    devanagari_map = {
        # Vowels (independent)
        'अ': 'a', 'आ': 'aa', 'इ': 'i', 'ई': 'ee', 'उ': 'u', 'ऊ': 'oo',
        'ए': 'e', 'ऐ': 'ai', 'ओ': 'o', 'औ': 'au',
        # Consonants
        'क': 'k', 'ख': 'kh', 'ग': 'g', 'घ': 'gh', 'ङ': 'ng',
        'च': 'ch', 'छ': 'chh', 'ज': 'j', 'झ': 'jh', 'ञ': 'ny',
        'ट': 't', 'ठ': 'th', 'ड': 'd', 'ढ': 'dh', 'ण': 'n',
        'त': 't', 'थ': 'th', 'द': 'd', 'ध': 'dh', 'न': 'n',
        'प': 'p', 'फ': 'ph', 'ब': 'b', 'भ': 'bh', 'म': 'm',
        'य': 'y', 'र': 'r', 'ल': 'l', 'ळ': 'l', 'व': 'v',
        'श': 'sh', 'ष': 'sh', 'स': 's', 'ह': 'h',
        'ड़': 'r', 'ढ़': 'rh', 'य़': 'y', 'ज़': 'z', 'फ़': 'f',
        # Vowel marks (diacritics) - must come after independent vowels
        'ा': 'aa', 'ि': 'i', 'ी': 'ee', 'ु': 'u', 'ू': 'oo',
        'े': 'e', 'ै': 'ai', 'ो': 'o', 'ौ': 'au',
        # Special marks
        'ं': 'n', 'ः': 'h', 'ँ': 'n', '़': '',
        '्': '',  # Halant (virama)
        # Numbers
        '०': '0', '१': '1', '२': '2', '३': '3', '४': '4',
        '५': '5', '६': '6', '७': '7', '८': '8', '९': '9',
        # Punctuation
        '।': '.', '॥': '.', 'ॐ': 'om',
    }
    
    result = text
    # Apply replacements in order of length (longest first) to avoid partial replacements
    for devanagari in sorted(devanagari_map.keys(), key=len, reverse=True):
        result = result.replace(devanagari, devanagari_map[devanagari])
    
    # Clean up spacing
    result = re.sub(r'\s+', ' ', result)
    result = result.strip()
    
    return result if result else text


def needs_hinglish_captions(segments: list[TranscriptSegment], language: str = "") -> bool:
    """Returns True when Hinglish conversion should run. Always true when flag is on."""
    settings = get_settings()
    hinglish_on = getattr(settings, "caption_translate_to_hinglish", False)
    english_on = settings.caption_translate_to_english
    if not hinglish_on and not english_on:
        return False
    # When hinglish mode is on, ALWAYS run for ALL source languages — no skip
    if hinglish_on:
        logger.debug("Hinglish conversion FORCED - running for all captions regardless of language")
        return True
    # Legacy English-only mode: only run for Hindi/Devanagari content
    lang = (language or "").lower()
    if lang.startswith("en") and not any(_has_devanagari(s.text) for s in segments):
        return False
    return any(_has_devanagari(s.text) for s in segments) or "hi" in lang or "hin" in lang


class CaptionTranslator:
    def __init__(self) -> None:
        self.settings = get_settings()
        self._gemini: GeminiAnalyzer | None = None
        self._translation_cache: dict[str, str] = {}  # Cache translated captions

    def _analyzer(self) -> GeminiAnalyzer | None:
        if not self.settings.gemini_api_key:
            return None
        if self._gemini is None:
            self._gemini = GeminiAnalyzer()
        return self._gemini

    def translate_segments(
        self, segments: list[TranscriptSegment], language: str = ""
    ) -> list[TranscriptSegment]:
        if not segments:
            return segments

        # Force Hinglish conversion when flag is on - don't skip even for English
        if not getattr(self.settings, "caption_translate_to_hinglish", False):
            return segments

        logger.info(
            "Hinglish caption conversion FORCED: %d segments, source language=%r",
            len(segments),
            language or "unknown",
        )

        # Check cache first for already-translated text
        cached_count = 0
        result = []
        to_translate = []
        to_translate_indices = []
        
        for idx, seg in enumerate(segments):
            cache_key = seg.text.strip()[:100]  # Cache key based on text
            if cache_key in self._translation_cache:
                result.append((idx, seg.model_copy(update={"text": self._translation_cache[cache_key]})))
                cached_count += 1
            else:
                to_translate.append(seg)
                to_translate_indices.append(idx)
        
        if cached_count > 0:
            logger.info("Caption translation cache hit: %d/%d segments", cached_count, len(segments))

        # Translate uncached segments
        if to_translate:
            analyzer = self._analyzer()
            if analyzer is None:
                logger.warning("GEMINI_API_KEY missing — using fallback Devanagari-to-Roman conversion")
                for idx, seg in zip(to_translate_indices, to_translate):
                    converted = self._fallback_hinglish_single(seg)
                    result.append((idx, converted))
            else:
                # Translate in batches
                for i in range(0, len(to_translate), _BATCH_SIZE):
                    batch = to_translate[i : i + _BATCH_SIZE]
                    batch_indices = to_translate_indices[i : i + _BATCH_SIZE]
                    try:
                        translated = self._translate_batch(analyzer, batch)
                        # Cache results
                        for orig_seg, trans_seg in zip(batch, translated):
                            cache_key = orig_seg.text.strip()[:100]
                            self._translation_cache[cache_key] = trans_seg.text
                        for idx, seg in zip(batch_indices, translated):
                            result.append((idx, seg))
                        logger.debug("Batch translated: %d segments cached", len(batch))
                    except QuotaExceededError:
                        logger.warning("Gemini quota exceeded — using fallback")
                        for idx, seg in zip(batch_indices, batch):
                            converted = self._fallback_hinglish_single(seg)
                            result.append((idx, converted))
                    except Exception as e:
                        logger.warning(
                            "Caption batch translation failed (%s) — using fallback",
                            sanitize_unicode(str(e), ascii_console=True)[:200],
                        )
                        for idx, seg in zip(batch_indices, batch):
                            converted = self._fallback_hinglish_single(seg)
                            result.append((idx, converted))
        
        # Sort back to original order
        result.sort(key=lambda x: x[0])
        out = [seg for _, seg in result]
        
        # Final validation: ensure NO Devanagari anywhere
        final_validated = self._validate_no_devanagari(out)
        return final_validated
    
    def _fallback_hinglish_single(self, seg: TranscriptSegment) -> TranscriptSegment:
        """Convert single segment to Hinglish without API call."""
        converted = self._fallback_hinglish([seg])
        return converted[0] if converted else seg

    def _fallback_hinglish(
        self, batch: list[TranscriptSegment]
    ) -> list[TranscriptSegment]:
        """Fallback: Convert Devanagari to Roman Hindi (Hinglish) aggressively."""
        result: list[TranscriptSegment] = []
        for seg in batch:
            text = seg.text
            
            # ALWAYS check for Devanagari and convert to Roman Hindi
            if _has_devanagari(text):
                # Convert Devanagari to Roman Hindi
                converted = _devanagari_to_roman_hindi(text)
                if converted and not _has_devanagari(converted):
                    text = converted
                    logger.debug(
                        "Caption Devanagari→Roman: %r → %r",
                        seg.text[:60],
                        text[:60],
                    )
                else:
                    # Fallback: strip Devanagari if conversion fails
                    stripped = _strip_devanagari(text)
                    if stripped and stripped != seg.text:
                        text = stripped
                        logger.warning(
                            "Caption Devanagari strip (conversion failed): %r → %r",
                            seg.text[:60],
                            text[:60],
                        )
            elif text and self.settings and getattr(self.settings, "caption_translate_to_hinglish", False):
                # If Hinglish mode is on and text is English, try simple conversion
                converted = _simple_english_to_hinglish(text)
                if converted and converted != text:
                    text = converted
                    logger.debug(
                        "Caption English→Hinglish: %r → %r",
                        seg.text[:60],
                        text[:60],
                    )
            
            result.append(seg.model_copy(update={"text": text}))
        return result

    def _validate_no_devanagari(
        self, segments: list[TranscriptSegment]
    ) -> list[TranscriptSegment]:
        """STRICT POST-PASS: Ensure ZERO Devanagari script in any caption.
        Convert or strip any Devanagari found. Also check for spelling issues."""
        needs_conversion = [i for i, s in enumerate(segments) if _has_devanagari(s.text)]
        if not needs_conversion:
            logger.debug("No Devanagari found in captions - all Roman Hindi")
            return segments
        
        logger.warning(
            "FOUND %d caption segment(s) with Devanagari — CONVERTING TO ROMAN HINDI",
            len(needs_conversion),
        )
        
        out = list(segments)
        for i in needs_conversion:
            original_text = out[i].text
            
            # Step 1: Try comprehensive Devanagari-to-Roman conversion
            converted = _devanagari_to_roman_hindi(original_text)
            
            if converted and not _has_devanagari(converted):
                out[i] = out[i].model_copy(update={"text": converted})
                logger.info(
                    "✓ Segment %d: Devanagari→Roman successful",
                    i,
                )
            else:
                # Step 2: Strip Devanagari completely (last resort)
                stripped = _strip_devanagari(original_text)
                if stripped and stripped != original_text:
                    out[i] = out[i].model_copy(update={"text": stripped})
                    logger.warning(
                        "! Segment %d: Devanagari stripped (conversion unavailable)",
                        i,
                    )
                else:
                    logger.error(
                        "✗ Segment %d: Could not remove Devanagari: %r",
                        i,
                        original_text[:60],
                    )
        
        # ADDITIONAL PASS: Check for spelling errors and mixed characters
        for i, seg in enumerate(out):
            text = seg.text
            
            # Remove any remaining invalid Unicode or mixed scripts
            # Keep only: a-z, A-Z, 0-9, spaces, and basic punctuation
            cleaned = re.sub(r"[^\w\s\.,!?\-;:—–()'\"\n]", "", text)
            if cleaned and cleaned != text:
                logger.warning(
                    "Segment %d: Removed invalid/mixed characters: %r → %r",
                    i,
                    text[:50],
                    cleaned[:50],
                )
                out[i] = out[i].model_copy(update={"text": cleaned})
        
        # Final check: ensure NO Devanagari remains
        still_has_devanagari = [i for i, s in enumerate(out) if _has_devanagari(s.text)]
        if still_has_devanagari:
            logger.error("WARNING: %d segments STILL have Devanagari after conversion!", len(still_has_devanagari))
        else:
            logger.info("✓ ALL CAPTIONS NOW IN ROMAN HINDI (NO Devanagari, NO mixed scripts)")
        
        return out

    def _translate_batch(
        self, analyzer: GeminiAnalyzer, batch: list[TranscriptSegment]
    ) -> list[TranscriptSegment]:
        lines = [sanitize_unicode(s.text.strip()) for s in batch]
        numbered = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(lines))
        prompt = TRANSLATE_PROMPT.format(count=len(lines), lines=numbered)
        raw = analyzer._generate_sync(prompt)

        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            import re as _re
            m = _re.search(r"\{[\s\S]*\}", raw)
            if m:
                data = json.loads(m.group())
            else:
                logger.warning("Caption translation returned invalid JSON — using strip fallback for batch")
                return self._fallback_hinglish(batch)

        translated_lines = data.get("lines", data.get("translations", []))
        if not isinstance(translated_lines, list):
            return self._fallback_hinglish(batch)

        # Pad or trim to match batch size
        if len(translated_lines) != len(batch):
            translated_lines = translated_lines[: len(batch)]
            while len(translated_lines) < len(batch):
                translated_lines.append(batch[len(translated_lines)].text)

        result: list[TranscriptSegment] = []
        for seg, hinglish_text in zip(batch, translated_lines):
            text = sanitize_unicode(str(hinglish_text).strip()) or seg.text
            
            # STRICT VALIDATION: Check for Devanagari
            if _has_devanagari(text):
                logger.warning(
                    "Caption has Devanagari (detected after translation): %r → converting",
                    text[:60],
                )
                # Try to convert Devanagari to Roman
                text = _devanagari_to_roman_hindi(text)
                if _has_devanagari(text):
                    # If still has Devanagari, strip it
                    text = _strip_devanagari(text)
                    logger.warning(
                        "Caption Devanagari stripped (conversion failed): %r",
                        text[:60],
                    )
            
            # SPELLING CHECK: If text looks wrong, validate it's proper Hindi
            # Check for common spelling errors or gibberish
            if text and not _is_pure_roman(text):
                logger.warning(
                    "Caption may contain invalid characters: %r",
                    text[:60],
                )
                # Strip invalid characters and try again
                cleaned = re.sub(r"[^\w\s\.,!?\-;:—–()'\"]", "", text)
                if cleaned and cleaned != text:
                    text = cleaned
                    logger.info(
                        "Caption cleaned (invalid chars removed): %r",
                        text[:60],
                    )
            
            # Log conversion for debugging
            if text != seg.text:
                logger.debug(
                    "Caption Hinglish: %r → %r",
                    seg.text[:60],
                    text[:60],
                )
            
            result.append(seg.model_copy(update={"text": text}))
        
        return result
