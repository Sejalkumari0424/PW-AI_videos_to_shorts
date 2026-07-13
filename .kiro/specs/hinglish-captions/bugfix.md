# Bugfix Requirements Document

## Introduction

The caption pipeline in `backend/services/caption_translator.py` outputs captions in plain English (or allows Devanagari script to pass through) instead of natural Hinglish — Hindi meaning and vocabulary written entirely in Roman/English characters. This affects every generated Short regardless of the source video language, breaking the core audience experience for users expecting Hinglish captions on the platform.

---

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN `TRANSLATE_PROMPT` is used to instruct Gemini, THEN the system produces captions in "natural, clear, high-retention ENGLISH" instead of Hinglish.

1.2 WHEN the source video language is English and no Devanagari characters are detected, THEN the system skips translation entirely via `needs_english_captions()`, leaving captions as-is in plain English.

1.3 WHEN the Gemini translation succeeds but `_finalize_english()` runs as a post-pass, THEN the system re-processes output through `ensure_english_lines()`, converting any Hinglish back into formal English.

1.4 WHEN the Gemini API is unavailable or quota-exceeded, THEN the system falls back to `deep-translator` via `_fallback_translate()`, which produces pure English captions, never Hinglish.

1.5 WHEN translation is skipped or a fallback runs, THEN the system may output captions containing Devanagari characters (Unicode range `\u0900–\u097F`) in the final SRT/ASS file.

1.6 WHEN any caption line is produced, THEN the system performs no validation to confirm that output contains only Roman characters and no Devanagari.

---

### Expected Behavior (Correct)

2.1 WHEN `TRANSLATE_PROMPT` instructs Gemini, THEN the system SHALL request natural Hinglish output — Hindi meaning and vocabulary written exclusively in Roman/English script (e.g., "Aaj se consistency maintain karo").

2.2 WHEN the source video language is English (or any other language), THEN the system SHALL run the Hinglish conversion pass for every caption line without skipping based on language code.

2.3 WHEN Gemini translation completes, THEN the system SHALL NOT run `ensure_english_lines()` as a post-pass; the `_finalize_english()` step SHALL be replaced with a Devanagari-stripping validator that re-queues any line still containing Devanagari for Hinglish conversion.

2.4 WHEN the Gemini API is unavailable or quota-exceeded, THEN the fallback path SHALL also target Hinglish output (Roman-script Hindi), not plain English.

2.5 WHEN any caption line is about to be written to SRT/ASS, THEN the system SHALL validate that the line contains zero Devanagari characters (`\u0900–\u097F`) and reject or re-convert any line that fails this check.

2.6 WHEN a caption line passes Devanagari validation, THEN the system SHALL confirm the line is 3–10 words where possible, preserves emotional tone, and is mobile-readable.

---

### Unchanged Behavior (Regression Prevention)

3.1 WHEN caption timestamps are computed relative to clip start, THEN the system SHALL CONTINUE TO produce correctly offset SRT/ASS timestamps that remain synchronized with the video.

3.2 WHEN `wrap_caption_text()` splits lines for 9:16 burn-in, THEN the system SHALL CONTINUE TO respect the configured `max_chars` and `max_lines` limits.

3.3 WHEN `generate_srt()` or `generate_ass_burn()` writes output files, THEN the system SHALL CONTINUE TO produce valid SRT/ASS format that FFmpeg can consume.

3.4 WHEN the `burn_captions` config flag is `False`, THEN the system SHALL CONTINUE TO skip subtitle generation entirely.

3.5 WHEN `caption_translate_to_english` is `False` and the new Hinglish flag is also disabled, THEN the system SHALL CONTINUE TO pass caption lines through unmodified as the current passthrough behavior.

3.6 WHEN Gemini processes a batch of caption lines, THEN the system SHALL CONTINUE TO return exactly the same number of lines as input, preserving order and segment count.

3.7 WHEN a Gemini batch translation fails with a non-quota exception, THEN the system SHALL CONTINUE TO fall back gracefully without raising an unhandled exception.

---

## Bug Condition

**Bug Condition Function:**
```pascal
FUNCTION isBugCondition(X)
  INPUT: X of type CaptionOutput (a final caption line string)
  OUTPUT: boolean

  // Bug is triggered when output is pure English or contains Devanagari
  RETURN (containsOnlyEnglish(X) AND NOT isHinglish(X))
      OR containsDevanagari(X)  // Unicode \u0900–\u097F
END FUNCTION
```

**Fix Checking Property:**
```pascal
// Property: All final caption lines must be Hinglish (Roman-script Hindi blend)
FOR ALL segment WHERE isBugCondition(segment.text) DO
  result ← translateToHinglish'(segment)
  ASSERT NOT containsDevanagari(result.text)
  ASSERT isHinglish(result.text)   // Hindi vocabulary in Roman characters
  ASSERT wordCount(result.text) BETWEEN 3 AND 10  // mobile-friendly length
END FOR
```

**Preservation Checking Property:**
```pascal
// Property: Timestamps and structure must be preserved across the fix
FOR ALL segment DO
  ASSERT F(segment).start = F'(segment).start
  ASSERT F(segment).end   = F'(segment).end
  ASSERT F'(segment).text is non-empty
END FOR
```
