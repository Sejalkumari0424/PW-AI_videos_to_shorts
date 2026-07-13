# Implementation Plan

## Overview

Fixes the Hinglish captions bug in `backend/services/caption_translator.py` and `backend/config.py`. The workflow follows the exploratory bugfix methodology: write exploration and preservation tests on unfixed code first, then apply all six targeted changes, then verify both test suites pass.

## Tasks

- [ ] 1. Write bug condition exploration test
  - **Property 1: Bug Condition** - Hinglish Output Not Produced by Current Pipeline
  - **CRITICAL**: This test MUST FAIL on unfixed code — failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior — it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples demonstrating all five bug sites on the current (unfixed) `caption_translator.py`
  - **Scoped PBT Approach**: Scope the property to the concrete failing cases from the design:
    - English-source input (e.g. `"you need to focus"`) — `needs_english_captions()` returns `False`, skips translation
    - Hinglish input surviving `_finalize_english()` — assert that `_finalize_english(segments_with_hinglish, "hi")` converts output to formal English instead of preserving Hinglish
    - Devanagari input (e.g. `"यह important है"`) — assert Devanagari characters survive to the output (no validation guard)
    - Fallback path — mock `GeminiAnalyzer` absent; assert `_fallback_translate()` produces English via `ensure_english_lines`, not Hinglish
  - Test that `isBugCondition(output.text)` is `True` for every output line — i.e., `containsDevanagari(line) OR (isPlainEnglish(line) AND NOT isHinglish(line))` — when the pipeline runs with unfixed code
  - Run test on UNFIXED code — **EXPECTED OUTCOME**: Test FAILS (this is correct — it proves the bug exists)
  - Document all counterexamples found (e.g. `"you need to focus"` passes through unmodified; `"Yaar ye bahut dangerous hai"` becomes `"This is seriously dangerous"`; `"यह important है"` retains Devanagari)
  - Mark task complete when test is written, run, and failure with counterexamples is documented
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6_

- [ ] 2. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - Timestamps, Batch Count, and Passthrough Unchanged
  - **IMPORTANT**: Follow observation-first methodology — run UNFIXED code with non-buggy inputs and record actual outputs before writing assertions
  - Observe: `translate_segments([seg], "hi")` does not modify `seg.start` or `seg.end` for any segment
  - Observe: passing a batch of N segments always returns exactly N segments
  - Observe: with `caption_translate_to_english=False`, `translate_segments()` returns the original list unchanged
  - Write property-based tests using `hypothesis` (or equivalent) covering:
    - **Timestamp invariant**: for all `TranscriptSegment` inputs with random float `start`/`end` values, `result[i].start == input[i].start` and `result[i].end == input[i].end` for every i
    - **Batch count invariant**: for batches of N segments (N drawn from 1–60, including the `_BATCH_SIZE=25` boundary), `len(output) == N` regardless of Gemini mock behavior
    - **Passthrough invariant**: with both `caption_translate_to_english=False` and `caption_translate_to_hinglish=False`, output segment list is identical to input (same text, same timestamps, same order)
  - Non-bug-condition cases: inputs satisfying `NOT isBugCondition(segment.text)` — i.e., already valid Hinglish Roman-script with no Devanagari
  - Run tests on UNFIXED code — **EXPECTED OUTCOME**: Tests PASS (this confirms the baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7_

- [ ] 3. Fix: Redirect all caption output paths to Hinglish

  - [ ] 3.1 Add `caption_translate_to_hinglish` flag to `backend/config.py`
    - Add `caption_translate_to_hinglish: bool = False` alongside `caption_translate_to_english` in the `Settings` class
    - This gives operators an explicit control to enable Hinglish mode independently of the legacy English flag
    - _Bug_Condition: isBugCondition(line) — any final caption line that is plain English or contains Devanagari_
    - _Expected_Behavior: `needs_hinglish_captions()` checks `settings.caption_translate_to_hinglish` in addition to `caption_translate_to_english`_
    - _Preservation: `caption_translate_to_english=False` and `caption_translate_to_hinglish=False` together keep the passthrough path intact (Requirement 3.5)_
    - _Requirements: 2.2, 3.5_

  - [ ] 3.2 Rewrite `TRANSLATE_PROMPT` to target Hinglish output
    - Replace `"HIGH-RETENTION English captions"` → `"natural Hinglish captions (Roman-script Hindi)"`
    - Replace all English style examples with Hinglish equivalents (e.g., `"Yaar ye bahut dangerous hai"`, `"Aaj se consistency maintain karo"`)
    - Add explicit rule: `"NEVER output Devanagari characters. All output must be Roman script."`
    - Add a Hinglish definition block to the prompt preamble: "Hinglish = Hindi meaning and vocabulary written exclusively in Roman/English characters"
    - Keep all structural rules unchanged (line count, JSON format, word-length guidance)
    - _Bug_Condition: isBugCondition(line) — Gemini follows old prompt and produces plain English_
    - _Expected_Behavior: Gemini returns `"Yaar ye bahut dangerous hai"` for input `"bhai ye bahut dangerous hai"`_
    - _Requirements: 2.1_

  - [ ] 3.3 Replace `needs_english_captions()` with `needs_hinglish_captions()`
    - Add new function `needs_hinglish_captions(segments, language="")` that returns `True` when either `caption_translate_to_english` or `caption_translate_to_hinglish` is enabled, regardless of source language code (no `lang.startswith("en")` short-circuit)
    - Update the call site in `translate_segments()` to call `needs_hinglish_captions` instead of `needs_english_captions`
    - Keep `needs_english_captions` intact (do not delete) if it is referenced elsewhere; otherwise remove it
    - _Bug_Condition: isBugCondition(line) — English-source videos skip translation entirely (`needs_english_captions` returns `False` for `lang="en"`)_
    - _Expected_Behavior: `needs_hinglish_captions(segments, "en")` returns `True` when hinglish flag is enabled_
    - _Preservation: `needs_hinglish_captions` returns `False` when both flags are disabled (Requirement 3.5)_
    - _Requirements: 2.2, 3.5_

  - [ ] 3.4 Replace `_finalize_english()` with `_validate_no_devanagari()`
    - Remove the `_finalize_english` method (which calls `ensure_english_lines` and actively undoes Hinglish)
    - Add `_validate_no_devanagari(segments, language)` that detects segments still containing Devanagari (`_has_devanagari(s.text)`) and re-converts them via `_fallback_hinglish`; passes clean Roman-script segments through unchanged
    - Update `translate_segments()` to call `_validate_no_devanagari` instead of `_finalize_english`
    - _Bug_Condition: isBugCondition(line) — `_finalize_english` converts valid Hinglish back to formal English via `ensure_english_lines`_
    - _Expected_Behavior: segments with Roman-script Hinglish pass through `_validate_no_devanagari` unmodified; Devanagari segments are re-romanized_
    - _Preservation: `_validate_no_devanagari` must not alter `seg.start` or `seg.end` on any segment (Requirement 3.1)_
    - _Requirements: 2.3, 2.5, 3.1_

  - [ ] 3.5 Replace `_fallback_translate()` with `_fallback_hinglish()`
    - Remove the `_fallback_translate` method (which calls `ensure_english_lines` and produces pure English)
    - Add `_fallback_hinglish(batch, language)` that iterates segments, strips any Devanagari characters via `re.sub(r'[\u0900-\u097F]+', '', text)`, normalizes whitespace, and falls back to the original `seg.text` only if the result is empty
    - Update all call sites in `translate_segments()` (Gemini-absent path, `QuotaExceededError` path, generic exception path) to call `_fallback_hinglish`
    - _Bug_Condition: isBugCondition(line) — `_fallback_translate` calls `ensure_english_lines` and produces Google-translated English when Gemini is unavailable_
    - _Expected_Behavior: `_fallback_hinglish` returns Roman-script text with Devanagari stripped; preserves existing Roman words_
    - _Preservation: fallback must not raise an unhandled exception (Requirement 3.7)_
    - _Requirements: 2.4, 3.7_

  - [ ] 3.6 Remove `ensure_english_lines` import
    - Delete `from backend.services.text_translator import ensure_english_lines` from `caption_translator.py`
    - Verify no remaining reference to `ensure_english_lines` exists in the file after the above changes
    - _Bug_Condition: isBugCondition(line) — `ensure_english_lines` is the mechanism that converts Hinglish/Hindi back to English in both `_finalize_english` and `_fallback_translate`_
    - _Requirements: 2.3, 2.4_

  - [ ] 3.7 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Hinglish Output for All Caption Lines
    - **IMPORTANT**: Re-run the SAME test from task 1 — do NOT write a new test
    - The test from task 1 encodes the expected behavior: `NOT isBugCondition(output.text)` for every output line
    - **EXPECTED OUTCOME**: Test PASSES (confirms all five bug sites are fixed — prompt, skip-gate, post-pass, fallback, no-validation)
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_

  - [ ] 3.8 Verify preservation tests still pass
    - **Property 2: Preservation** - Timestamps, Batch Count, and Passthrough Unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 2 — do NOT write new tests
    - Run timestamp invariant, batch count invariant, and passthrough invariant property tests from step 2
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions in timestamp accuracy, SRT/ASS validity, or passthrough mode)
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7_

- [ ] 4. Checkpoint — Ensure all tests pass
  - Run the full test suite (`pytest backend/tests/ -v` or equivalent)
  - Confirm Property 1 (Bug Condition) and Property 2 (Preservation) tests both pass
  - Confirm unit tests for `needs_hinglish_captions`, `_validate_no_devanagari`, and `_fallback_hinglish` pass
  - Confirm no import errors (ensure `ensure_english_lines` import is removed and no remaining reference exists)
  - Ask the user if any questions arise before marking this task complete

## Task Dependency Graph

```json
{
  "waves": [
    {
      "wave": 1,
      "tasks": ["1", "2"],
      "description": "Exploration and preservation tests on unfixed code — no dependencies, run first"
    },
    {
      "wave": 2,
      "tasks": ["3.1", "3.2", "3.5"],
      "description": "Independent implementation changes — config flag, prompt rewrite, fallback replacement"
    },
    {
      "wave": 3,
      "tasks": ["3.3"],
      "description": "Replace needs_english_captions — depends on 3.1 (Settings flag must exist)"
    },
    {
      "wave": 4,
      "tasks": ["3.4"],
      "description": "Replace _finalize_english — depends on 3.5 (_fallback_hinglish must exist)"
    },
    {
      "wave": 5,
      "tasks": ["3.6"],
      "description": "Remove ensure_english_lines import — safe only after 3.4 and 3.5 are done"
    },
    {
      "wave": 6,
      "tasks": ["3.7", "3.8"],
      "description": "Verify both property test suites pass after all implementation changes"
    },
    {
      "wave": 7,
      "tasks": ["4"],
      "description": "Final checkpoint — all tests pass"
    }
  ]
}
```

## Notes

- Property-based tests should use `hypothesis` (already a project dependency if pytest is present; add if missing).
- Preservation tests (task 2) must be run on **unfixed** code first to establish the baseline — they are expected to pass before any changes are made.
- Bug condition exploration tests (task 1) must be run on **unfixed** code and are **expected to fail** — this confirms the bugs are real.
- The `needs_english_captions` function can be left in place (just unused) to avoid breaking any external callers; remove it only if a grep confirms it is not referenced elsewhere.
- `_fallback_hinglish` strips Devanagari as a last resort — it does not produce high-quality Hinglish. For quota-exceeded scenarios with a Gemini key present, a future improvement could retry with a condensed per-line prompt.
