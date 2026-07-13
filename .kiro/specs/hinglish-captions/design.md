# Hinglish Captions Bugfix Design

## Overview

The caption translation pipeline in `backend/services/caption_translator.py` was originally built to produce English captions. It needs to be repurposed to produce **Hinglish** — Hindi meaning and vocabulary written exclusively in Roman/English characters (never Devanagari script). Five distinct bugs conspire to prevent this: the LLM prompt targets English output, the skip-logic bypasses conversion for English-source videos, a post-processing pass actively converts Hinglish back to English, the fallback path uses a pure English translator, and there is no final guard to reject Devanagari characters that slip through.

The fix strategy is to redirect every output path — prompt, skip-logic, post-pass, fallback, and output validation — so that all of them converge on Roman-script Hinglish. No timestamp data, line counts, or SRT/ASS structural formatting is altered by this change.

---

## Glossary

- **Bug_Condition (C)**: The condition that triggers the bug — a final caption line that is either pure English (no Hindi vocabulary/flavor) OR contains Devanagari Unicode characters (`\u0900–\u097F`).
- **Property (P)**: The desired behavior for every output caption line — Hindi meaning written exclusively in Roman characters (Hinglish), 3–10 words, mobile-readable, emotionally faithful.
- **Preservation**: All behaviors unrelated to caption text content that must remain unchanged: timestamps, line counts, SRT/ASS format validity, passthrough mode, graceful error handling.
- **`CaptionTranslator`**: The class in `backend/services/caption_translator.py` that orchestrates Gemini-based batch translation with fallback.
- **`needs_english_captions()`**: The current gate function that decides whether to run translation; returns `False` for English-source content — the bug to be renamed and corrected.
- **`needs_hinglish_captions()`**: The replacement gate function that always returns `True` when either `caption_translate_to_english` or the new `caption_translate_to_hinglish` flag is enabled, regardless of source language.
- **`_finalize_english()`**: The current post-pass that calls `ensure_english_lines()`, actively undoing Hinglish output — to be replaced with `_validate_no_devanagari()`.
- **`ensure_english_lines()`**: The Google Translate helper in `text_translator.py` that converts non-English text to English — must NOT be called from the Hinglish path.
- **`_validate_no_devanagari()`**: The replacement post-pass that strips/re-converts any line still containing Devanagari characters.
- **`_fallback_hinglish()`**: The replacement fallback (replacing `_fallback_translate`) that uses a Hinglish-targeted Gemini prompt or lightweight romanization instead of Google Translate.
- **`TRANSLATE_PROMPT`**: The LLM prompt string that currently instructs Gemini to produce English; must be rewritten to request Hinglish.
- **`caption_translate_to_hinglish`**: New boolean config flag in `Settings` (default `False`) that explicitly enables Hinglish output mode.
- **Devanagari range**: Unicode codepoints `\u0900–\u097F` — any character in this range in a final caption line is a bug.

---

## Bug Details

### Bug Condition

The bug manifests when any of five code paths produces a final caption line that is either plain English (no Hindi vocabulary) or contains Devanagari characters. The five root sites are: the prompt, the skip-gate, the post-pass, the fallback, and the absent output validator.

**Formal Specification:**
```
FUNCTION isBugCondition(line)
  INPUT: line of type string (a final caption line before SRT/ASS write)
  OUTPUT: boolean

  RETURN containsDevanagari(line)           // \u0900-\u097F present
      OR (isPlainEnglish(line)              // only ASCII/Latin, no Hindi vocabulary blend
          AND NOT isHinglish(line))         // no detectable Roman-Hindi mixing
END FUNCTION

FUNCTION containsDevanagari(line)
  RETURN bool(re.search(r'[\u0900-\u097F]', line))
END FUNCTION
```

### Examples

| Input | Buggy output (current) | Expected output (Hinglish) |
|---|---|---|
| `"bhai ye bahut dangerous hai"` | `"This is seriously dangerous"` (pure English) | `"Yaar ye bahut dangerous hai"` |
| `"aaj se consistency maintain karo"` | `"Start maintaining consistency from today"` | `"Aaj se consistency maintain karo"` |
| `"यह बहुत important है"` (Devanagari) | `"यह बहुत important है"` (Devanagari leaks through) | `"Yeh bahut important hai"` |
| `"you need to focus"` (English source) | `"you need to focus"` (skipped entirely, not Hinglish-ified) | `"Focus karna padega"` |
| Gemini quota exceeded on any batch | `"Start maintaining consistency"` (deep-translator → English) | `"Consistency maintain karo shuru se"` |

---

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- `generate_srt()` and `generate_ass_burn()` must continue to emit correctly formatted SRT/ASS files that FFmpeg can consume without error.
- Timestamp values (`seg.start`, `seg.end`) on every `TranscriptSegment` must not be modified by any translation or validation step.
- The batch input/output count invariant must hold: if N segments enter a batch, exactly N segments exit.
- When `burn_captions` is `False`, subtitle generation is skipped entirely — this is untouched.
- When both `caption_translate_to_english` and `caption_translate_to_hinglish` are `False`, caption lines pass through unmodified.
- When a Gemini batch fails with a non-quota exception, the system must fall back gracefully without raising an unhandled exception.
- `wrap_caption_text()` line-wrapping logic and `max_chars` / `max_lines` limits are unchanged.

**Scope:**
All behaviors that are not about the _content_ of caption text (what language, what script) are outside the scope of this fix. Timestamps, file formats, config flags for disabling captions, error handling flows, and the `captions.py` helpers are all preserved as-is.

---

## Hypothesized Root Cause

Based on direct code inspection, the root causes are confirmed (not hypothetical):

1. **Wrong prompt target (`TRANSLATE_PROMPT`)**: The prompt string explicitly says "HIGH-RETENTION ENGLISH captions" and all style examples show pure English outputs. Gemini faithfully follows this instruction and produces English.

2. **Skip-gate excludes English-source videos (`needs_english_captions`)**: The function short-circuits to `return False` when `lang.startswith("en")` and no Devanagari is present. English-source videos — which still need Hinglish-ification — are never processed.

3. **Post-pass undoes Hinglish (`_finalize_english` → `ensure_english_lines`)**: Even when Gemini does produce Hinglish, `_finalize_english` runs `ensure_english_lines()` on every output line. `ensure_english_lines` calls Google Translate with `target="en"`, converting all Hinglish back to formal English.

4. **Fallback produces English (`_fallback_translate` → `ensure_english_lines`)**: When Gemini is unavailable (quota exceeded or missing API key), `_fallback_translate` calls `ensure_english_lines` directly, producing pure Google-translated English.

5. **No output validation**: There is no check anywhere in the pipeline that examines the final caption text before it is written to disk. Devanagari characters from partially-processed segments can reach the SRT/ASS file undetected.

---

## Correctness Properties

Property 1: Bug Condition - Hinglish Output for All Caption Lines

_For any_ caption segment processed through `CaptionTranslator.translate_segments()` when `needs_hinglish_captions()` returns `True`, the fixed function SHALL produce output text that contains zero Devanagari characters (`\u0900–\u097F`), consists of Roman-script characters only, carries Hindi vocabulary or phrasing (isHinglish returns True), and is between 3 and 10 words where the input is not exceptionally short or long.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6**

Property 2: Preservation - Timestamps and Structure Unchanged

_For any_ caption segment where the bug condition does NOT hold (line is already valid Hinglish Roman-script), the fixed function SHALL produce a segment with identical `.start` and `.end` values as the original segment, a non-empty `.text` value, and shall not alter the count of segments in any batch (input N → output N).

**Validates: Requirements 3.1, 3.3, 3.6**

Property 3: Preservation - Passthrough When Translation Disabled

_For any_ input where both `caption_translate_to_english` and `caption_translate_to_hinglish` are `False`, the fixed `translate_segments()` SHALL return the original segment list unmodified — same text, same timestamps, same order.

**Validates: Requirements 3.4, 3.5**

---

## Fix Implementation

### Changes Required

**File**: `backend/services/caption_translator.py`

#### Change 1 — Rewrite `TRANSLATE_PROMPT`

Replace all references to "ENGLISH" output, English style examples, and English instructions with Hinglish-targeted equivalents. The prompt must:
- Explicitly define Hinglish as "Hindi meaning and vocabulary written in Roman characters only"
- Prohibit Devanagari output (`never use Devanagari script`)
- Provide Hinglish style examples (not English ones)
- Keep all structural rules (line count, JSON format, word length) intact

**Specific Changes**:
- Replace `"HIGH-RETENTION English captions"` → `"natural Hinglish captions (Roman-script Hindi)"`
- Replace English style examples with Hinglish equivalents (e.g., `"yaar ye bahut dangerous hai"`)
- Add explicit rule: `"NEVER output Devanagari characters. All output must be Roman script."`
- Add Hinglish definition block to the prompt preamble

#### Change 2 — Replace `needs_english_captions()` with `needs_hinglish_captions()`

```python
def needs_hinglish_captions(segments: list[TranscriptSegment], language: str = "") -> bool:
    settings = get_settings()
    # Enable if either the old flag or the new dedicated flag is on
    if not settings.caption_translate_to_english and not getattr(settings, 'caption_translate_to_hinglish', False):
        return False
    # Always run for every source language — no English skip
    return True
```

Update the call site in `translate_segments()` to use `needs_hinglish_captions`.

#### Change 3 — Replace `_finalize_english()` with `_validate_no_devanagari()`

Remove the call to `ensure_english_lines`. Replace with a Devanagari-stripping validator:

```python
def _validate_no_devanagari(
    self, segments: list[TranscriptSegment], language: str
) -> list[TranscriptSegment]:
    """Strip Devanagari from any line that still contains it; re-romanize via fallback."""
    needs_reconv = [i for i, s in enumerate(segments) if _has_devanagari(s.text)]
    if not needs_reconv:
        return segments
    logger.warning("%d segment(s) still contain Devanagari after translation — re-converting", len(needs_reconv))
    subset = [segments[i] for i in needs_reconv]
    reconverted = self._fallback_hinglish(subset, language)
    out = list(segments)
    for i, seg in zip(needs_reconv, reconverted):
        out[i] = seg
    return out
```

Update `translate_segments()` to call `_validate_no_devanagari` instead of `_finalize_english`.

#### Change 4 — Replace `_fallback_translate()` with `_fallback_hinglish()`

Remove the `ensure_english_lines` call. Replace with a lightweight Hinglish-targeted approach:

```python
def _fallback_hinglish(
    self, batch: list[TranscriptSegment], language: str
) -> list[TranscriptSegment]:
    """Fallback when Gemini is unavailable: strip Devanagari via simple romanization."""
    result: list[TranscriptSegment] = []
    for seg in batch:
        text = seg.text
        if _has_devanagari(text):
            # Last-resort: strip Devanagari characters, keep Roman words
            text = re.sub(r'[\u0900-\u097F]+', '', text).strip()
            text = ' '.join(text.split())  # normalize whitespace
        result.append(seg.model_copy(update={"text": text or seg.text}))
    return result
```

If a Gemini key is present but quota-exceeded, optionally retry with a condensed single-line Hinglish prompt for each line rather than calling `ensure_english_lines`.

#### Change 5 — Remove import of `ensure_english_lines`

Delete the line:
```python
from backend.services.text_translator import ensure_english_lines
```

This import is no longer used in `caption_translator.py` after the above changes.

**File**: `backend/config.py`

#### Change 6 — Add `caption_translate_to_hinglish` flag

```python
caption_translate_to_hinglish: bool = False
```

Add this alongside `caption_translate_to_english` in the `Settings` class. This gives operators an explicit control to enable Hinglish mode independently of the legacy English flag.

---

## Testing Strategy

### Validation Approach

Testing follows a two-phase approach: first run exploratory tests against the **unfixed** code to confirm each bug manifests as described, then run fix-checking and preservation-checking tests against the **fixed** code to confirm all properties hold.

### Exploratory Bug Condition Checking

**Goal**: Surface counterexamples that demonstrate all five bugs on unfixed code. Confirm root cause analysis. If a test passes unexpectedly on unfixed code, the root cause at that site needs re-investigation.

**Test Plan**: Create `TranscriptSegment` inputs covering each bug site and assert the buggy output. Run on the current (unfixed) `caption_translator.py`.

**Test Cases**:

1. **Prompt produces English** (Bug 1): Mock `GeminiAnalyzer._generate_sync` to return actual Gemini output when called with `TRANSLATE_PROMPT`. Assert that for input `"bhai ye bahut dangerous hai"`, the returned text is English (`"This is seriously dangerous"`) — confirming the prompt is wrong. (Fails after fix.)

2. **English-source video is skipped** (Bug 2): Call `needs_english_captions(segments, language="en")` with non-Devanagari segments. Assert it returns `False` — confirming the skip bug. (The replacement `needs_hinglish_captions` returns `True` for the same input.)

3. **Post-pass undoes Hinglish** (Bug 3): Construct segments with text `"Yaar ye bahut dangerous hai"` (valid Hinglish). Call `_finalize_english(segments, "hi")`. Assert the output is English, not Hinglish — confirming `ensure_english_lines` reverts the output.

4. **Fallback produces English** (Bug 4): Call `_fallback_translate(segments, "hi")` with Hinglish input. Assert the output is converted to formal English via Google Translate — confirming the fallback is wrong.

5. **Devanagari passes through** (Bug 5): Construct a segment with text `"यह important है"`. Pass it through the full `translate_segments()` flow with Gemini mocked to return the same Devanagari text unchanged. Assert the output still contains Devanagari — confirming no validation guard exists.

**Expected Counterexamples**:
- Bugs 1–4: Output text is English or formal translation, never Hinglish.
- Bug 5: Devanagari characters survive to the final output.

---

### Fix Checking

**Goal**: Verify that for all inputs where the bug condition holds, the fixed function produces valid Hinglish output.

**Pseudocode:**
```
FOR ALL segment WHERE isBugCondition(segment.text) DO
  result := translate_segments_fixed([segment], language)
  ASSERT NOT containsDevanagari(result[0].text)
  ASSERT result[0].text != ""
  ASSERT wordCount(result[0].text) BETWEEN 1 AND 15   // generous upper bound
END FOR
```

---

### Preservation Checking

**Goal**: Verify that timestamps, line counts, and passthrough behavior are unchanged by the fix.

**Pseudocode:**
```
FOR ALL segment DO
  original_start  := segment.start
  original_end    := segment.end
  result          := translate_segments_fixed([segment], language)
  ASSERT result[0].start == original_start
  ASSERT result[0].end   == original_end
  ASSERT len(result) == 1                 // count preserved

FOR ALL batch OF n segments DO
  results := translate_segments_fixed(batch, language)
  ASSERT len(results) == n
```

**Testing Approach**: Property-based testing is recommended for preservation checking because it generates many random segment batches and timestamp values, ensuring the count and timestamp invariants hold across all shapes of input.

**Test Cases**:
1. **Timestamp Preservation**: Generate random `(start, end)` pairs with valid Hinglish/Hindi text. Assert `result[i].start == input[i].start` and `result[i].end == input[i].end` for all i.
2. **Batch Count Preservation**: Generate batches of 1–50 segments (including edge cases at `_BATCH_SIZE` = 25 boundary). Assert `len(output) == len(input)`.
3. **Passthrough Preservation**: With both `caption_translate_to_english=False` and `caption_translate_to_hinglish=False`, assert `translate_segments()` returns the original list unchanged.

---

### Unit Tests

- Test `needs_hinglish_captions()` returns `True` for English-source, Hindi-source, and mixed-script inputs when the hinglish flag is enabled.
- Test `needs_hinglish_captions()` returns `False` when both translation flags are disabled.
- Test `_validate_no_devanagari()` strips or re-converts every segment that contains Devanagari, and passes through clean Roman-script segments untouched.
- Test `_fallback_hinglish()` strips Devanagari and normalizes whitespace; preserves original text when no Devanagari is present.
- Test `_translate_batch()` with a mocked `_generate_sync` returning mismatched line count — verify padding/truncation keeps output length equal to input.

### Property-Based Tests

- **Property 1 (Fix Check)**: Generate random strings containing Devanagari or English-only text. Assert that after `translate_segments()` with Gemini mocked to return Hinglish, no output line contains Devanagari.
- **Property 2 (Timestamp Preservation)**: Generate random `TranscriptSegment` lists with arbitrary float timestamps. Assert `result[i].start == input[i].start` and `result[i].end == input[i].end` for all i.
- **Property 3 (Batch Count)**: Generate batches of N segments (N drawn from 1–60). Assert `len(output) == N` regardless of Gemini mock behavior.
- **Property 4 (Passthrough)**: With flags disabled, assert output is identical to input for any segment list.

### Integration Tests

- Test the full `prepare_burn_segments()` → `generate_srt()` pipeline with a Hindi-source transcript. Assert the output `.srt` file contains no Devanagari characters and is parseable.
- Test with an English-source transcript (language=`"en"`). Assert Hinglish conversion runs (no skip) and output is Roman-script.
- Test with Gemini quota exceeded (mock `QuotaExceededError`). Assert fallback produces Roman-script output without crashing.
- Test with `caption_translate_to_hinglish=False` and `caption_translate_to_english=False`. Assert the generated SRT content equals the original segment text verbatim.
