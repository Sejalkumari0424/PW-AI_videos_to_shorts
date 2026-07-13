# Implementation Plan

## Overview

Fix six discrete clip-ending precision defects across `backend/chunking/clip_boundary_refiner.py` and `backend/chunking/topic_clip_fitter.py`. The workflow follows the exploratory bugfix methodology: write exploration tests on unfixed code first to confirm each bug, lock down preservation tests to guard regressions, then apply surgical fixes and verify both test sets pass.

## Task Dependency Graph

```json
{
  "waves": [
    { "wave": 1, "tasks": ["1"] },
    { "wave": 2, "tasks": ["2"] },
    { "wave": 3, "tasks": ["3.1", "3.2", "3.3", "3.4", "3.5", "3.6"] },
    { "wave": 4, "tasks": ["3.7", "3.8"] },
    { "wave": 5, "tasks": ["4"] }
  ]
}
```

## Tasks

- [ ] 1. Write bug condition exploration test
  - **Property 1: Bug Condition** - Clip End Crosses Topic Boundary
  - **CRITICAL**: This test MUST FAIL on unfixed code — failure confirms the bugs exist
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior — it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate each of the six bugs on unfixed code
  - **Scoped PBT Approach**: For each deterministic sub-case, scope the property to the concrete failing scenario

  - Sub-case A — Min-duration boundary crossing (Bug 1):
    - Build segments S1–S5 covering 0–28 s (all ending with "समझे?"), then S6 at 29 s matching TOPIC_SHIFT_RE
    - Call `_find_topic_end_index(segs, 0, min_duration=30, max_duration=60)` on unfixed code
    - Assert returned index >= topic-shift index (expected FAIL — boundary crossed)

  - Sub-case B — No-punctuation topic-shift bypass (Bug 2/3):
    - Build 5 segments ending without `।`, followed by a segment matching TOPIC_SHIFT_RE
    - Call `_expand_end(segs, end_i=4, ...)` on unfixed code
    - Assert `end_i` advanced past the topic-shift segment (expected FAIL)

  - Sub-case C — `_gap_after` vs `_start_time_gap` divergence (Bug 4):
    - Build two overlapping segments: S20.start=100.0, S20.end=102.5; S21.start=101.8, S21.end=104.0
    - `_gap_after(segs, 0)` returns 0.0 (< 1.2); `_start_time_gap(segs, 1)` returns 1.8 (≥ 1.2)
    - Call `_is_utterance_end(segs, 0)` on unfixed code; assert returns False (expected FAIL — genuine utterance end missed)

  - Sub-case D — Blank-line masking of topic shift (Bug 5):
    - Build: S30 = "यही है हमारा जवाब।" at 35 s; S31 = "" (blank); S32 = TOPIC_SHIFT_RE phrase
    - Call `_should_stop_after_segment(segs, end_i=0, start_time=0, min_duration=30)` on unfixed code
    - Assert returns False (expected FAIL — topic shift not detected through blank line)

  - Sub-case E — `_trim_end_to_max` past preferred_max_end (Bug 6):
    - Build segments with sentence boundaries at 64 s, 68 s; preferred_max_end = 62 s, semantic_max_end = 90 s
    - Call `_trim_end_to_max(segs, start_i, end_i, preferred_max_end=62, semantic_max_end=90)` on unfixed code
    - Assert returned segment `.end > preferred_max_end` (expected FAIL — returns 64 s > 62 s)

  - Sub-case F — `end_i` on topic-shift segment (Bug 6b):
    - Arrange segments so `_find_topic_end_index` selects a segment whose text matches TOPIC_SHIFT_RE
    - Assert `_topic_shift(segs[returned_index])` is True on unfixed code (expected FAIL)

  - Run all sub-cases on unfixed code; expect FAILURE on each — failure proves each bug exists
  - Document counterexamples found (e.g. "Bug 1: end_i=6, topic-shift at index 5")
  - Mark task complete when tests are written, run, and each failure is documented
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6_

- [ ] 2. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - Non-Buggy Inputs Produce Identical End Boundaries
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for inputs where `isBugCondition` is False

  - Observation A — English punctuated segments:
    - Observe: `_expand_end` on segments ending with `.` or `?` returns index I_orig
    - Write PBT: for all segment lists where every segment ends with ASCII sentence-ending punctuation and `_gap_after` / `_start_time_gap` agree, fixed `_expand_end` returns same index as original
    - Verify PASSES on unfixed code

  - Observation B — Gap-based stop preserved (Requirement 3.1):
    - Observe: `_expand_end` stops at last sentence-ending segment before a TOPIC_GAP_SEC gap
    - Write PBT: for all segment lists with a gap > TOPIC_GAP_SEC after a punctuated segment, fixed function returns same index as original
    - Verify PASSES on unfixed code

  - Observation C — Conclusion phrase stop preserved (Requirement 3.2):
    - Observe: `_should_stop_after_segment` returns True on CONCLUSION_RE/TOPIC_END_RE match when min_duration met
    - Write PBT: for all segment lists with a conclusion-phrase segment above min_duration, fixed function returns same True result
    - Verify PASSES on unfixed code

  - Observation D — Start time immutability (Requirement 3.3):
    - Observe: `start_t` is unchanged after `_find_topic_end_index` and `_expand_end` calls
    - Write PBT: for 1000 random segment lists, `start_t` before == `start_t` after end-boundary adjustment
    - Verify PASSES on unfixed code

  - Observation E — Duration contract (Requirement 3.4):
    - Observe: all clips from `refine_clips_to_topics` satisfy 30 s ≤ duration ≤ 60.5 s
    - Write PBT: for randomly generated ClipCandidate inputs, all returned clips are within contract
    - Verify PASSES on unfixed code

  - Observation F — Non-overlap (Requirement 3.6):
    - Observe: `discover_topic_windows` clips never overlap and maintain MIN_GAP_BETWEEN_CLIPS_SEC
    - Write PBT: for random segment lists, consecutive clips have gap ≥ MIN_GAP_BETWEEN_CLIPS_SEC
    - Verify PASSES on unfixed code

  - Run all property tests on unfixed code; all should PASS (confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7_

- [ ] 3. Fix clip ending precision bugs

  - [ ] 3.1 Fix Bug 1 — Remove unconditional min-duration skip for topic-boundary candidates (`topic_clip_fitter.py`)
    - In `_find_topic_end_index`, replace the bare `if dur < min_duration: continue` with a guarded version
    - When `dur < min_duration` but `_should_stop_after_segment` fires (next segment is a topic shift), return `j` immediately instead of continuing
    - This prevents the loop from pulling in next-topic content solely to pad duration
    - _Bug_Condition: isBugCondition where clip_duration < min_duration AND _topic_shift(next_segment)_
    - _Expected_Behavior: end_i lands on last segment before the topic-shift, clip accepted even if below min_duration_
    - _Preservation: Inputs already exceeding min_duration before topic shift are unaffected_
    - _Requirements: 1.1, 2.1_

  - [ ] 3.2 Fix Bug 2/3 — Remove punctuation dependency for topic-shift guard in `_expand_end` (`clip_boundary_refiner.py`)
    - Change the current nested guard `if _topic_shift(segments[i+1]): if _ends_sentence(segments[i].text): break` to an unconditional `break` when a topic shift is detected
    - Add the same unconditional `break` in the trailing incomplete-sentence extension loop (second `while` in `_expand_end`)
    - This stops the end from crossing into the next topic regardless of Hindi CC punctuation
    - _Bug_Condition: isBugCondition where next_segment is topic-shift AND NOT _ends_sentence(segment.text)_
    - _Expected_Behavior: loop breaks at the no-punctuation segment; end_i does not advance to or past the topic-shift segment_
    - _Preservation: English punctuated segments trigger the same break path as before_
    - _Requirements: 1.2, 1.3, 2.2_

  - [ ] 3.3 Fix Bug 4 — Replace `_gap_after` with `_start_time_gap` in `_is_utterance_end` (`topic_clip_fitter.py`)
    - Remove the `if _gap_after(segments, index) >= 1.2: return True` line
    - Keep the existing `if _start_time_gap(segments, index + 1) >= 3.0: return True` line
    - This eliminates the divergence between the two gap measurements on overlapping Hindi CC segments
    - _Bug_Condition: isBugCondition where _gap_after returns 0 (overlapping CC) but _start_time_gap shows real pause_
    - _Expected_Behavior: _is_utterance_end uses start-time delta consistently; overlapping CC lines classified correctly_
    - _Preservation: Non-overlapping segments where _gap_after == _start_time_gap behave identically_
    - _Requirements: 1.4, 2.3_

  - [ ] 3.4 Fix Bug 5 — Multi-step look-ahead in `_should_stop_after_segment` (`topic_clip_fitter.py`)
    - After the existing `segments[end_i + 1]` checks, add a skip-blank look-ahead loop
    - Scan `range(end_i + 2, min(end_i + 4, len(segments)))`: skip blank/filler lines, return True if a topic-shift or topic-intro phrase is found, break on first non-blank non-shift segment
    - _Bug_Condition: isBugCondition where blank segment sits between candidate end and topic-shift phrase_
    - _Expected_Behavior: _should_stop_after_segment returns True when topic shift is two steps ahead separated by blank lines_
    - _Preservation: Immediate (one-step) topic-shift detection is unchanged; conclusion-phrase and gap-based stops unaffected_
    - _Requirements: 1.5, 2.4_

  - [ ] 3.5 Fix Bug 6 — Closest-candidate selection in `_trim_end_to_max` (`clip_boundary_refiner.py`)
    - Rewrite the backward walk to collect ALL sentence-boundary candidates with `.end <= semantic_max_end`
    - From those candidates: prefer the one with `.end <= preferred_max_end` closest to `preferred_max_end`; if none exist, return the candidate whose `.end` is closest to `preferred_max_end` without exceeding `semantic_max_end`
    - If no sentence-boundary candidates exist at all, fall back to walking backward to first segment within semantic ceiling
    - _Bug_Condition: isBugCondition where all sentence boundaries exceed preferred_max_end_
    - _Expected_Behavior: returns index whose .end is closest to preferred_max_end within semantic_max_end_
    - _Preservation: Clips with sentence boundaries at or before preferred_max_end return the same result as before_
    - _Requirements: 1.6, 2.5_

  - [ ] 3.6 Fix Bug 6b — Walk back if `end_i` is a topic-shift segment (`topic_clip_fitter.py`)
    - At the end of `_find_topic_end_index`, before any `return`, add a post-selection guard
    - While the chosen index points to a segment where `_topic_shift` or `_topic_intro` is True AND index > start_i, decrement by one
    - Return the adjusted index
    - _Bug_Condition: isBugCondition where _find_topic_end_index returns index whose text matches TOPIC_SHIFT_RE_
    - _Expected_Behavior: returned end_i never points to a topic-shift segment; clip excludes first line of next topic_
    - _Preservation: Indices that do not land on topic-shift segments are returned unchanged_
    - _Requirements: 2.6_

  - [ ] 3.7 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Clip End Crosses Topic Boundary
    - **IMPORTANT**: Re-run the SAME test from task 1 — do NOT write a new test
    - The test from task 1 encodes the expected behavior; when it passes the fix is confirmed
    - Re-run all six sub-cases (A through F) against the fixed code
    - **EXPECTED OUTCOME**: All sub-cases PASS (confirms each of the six bugs is fixed)
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_

  - [ ] 3.8 Verify preservation tests still pass
    - **Property 2: Preservation** - Non-Buggy Inputs Produce Identical End Boundaries
    - **IMPORTANT**: Re-run the SAME tests from task 2 — do NOT write new tests
    - Run all preservation property tests (Observations A through F) against the fixed code
    - **EXPECTED OUTCOME**: All property tests PASS (confirms no regressions)
    - Confirm gap-based stops, conclusion-phrase stops, start-time immutability, duration contract, and non-overlap are all intact

- [ ] 4. Checkpoint — Ensure all tests pass
  - Run the full test suite; confirm zero failures
  - Verify Bug Condition exploration test (task 1) passes on fixed code
  - Verify Preservation property tests (task 2) pass on fixed code
  - Spot-check with a real Hindi CC transcript: run `refine_clip_boundaries` and `discover_topic_windows`; assert no clip ends on a TOPIC_SHIFT_RE segment and all clips satisfy 30 s ≤ duration ≤ 60.5 s
  - Ask the user if any questions arise before closing the spec

## Notes

- All exploration tests (task 1) are expected to FAIL on unfixed code — that failure is the confirmation the bug exists. Do not fix the test or the code when it fails; just document the counterexample and mark the task complete.
- All preservation tests (task 2) are expected to PASS on unfixed code — they lock down existing correct behaviour before any code changes.
- The six fix sub-tasks (3.1–3.6) are independent of each other and can be applied in any order, but should all be complete before re-running the test suites in 3.7–3.8.
- The fix in 3.3 (Bug 4) removes a line of code — verify the `_gap_after` import is still needed elsewhere before removing the call site.
- Use `pytest` with `hypothesis` (or `pytest-quickcheck`) for the property-based tests in tasks 1 and 2.
