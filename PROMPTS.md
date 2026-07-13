# AI Prompts & Clip Timing Reference

Edit prompts in `backend/ai/prompts/category_prompts.json`, then **restart the API** (`.\run-api.ps1`) and run a **new** job. Old rendered MP4s are not updated.

| What | File | Name |
|------|------|------|
| Category-specific clip analysis | `backend/ai/prompts/category_prompts.json` | `{category}` key |
| Auto content-type classifier | `backend/ai/gemini_client.py` | `AUTO_DETECT_PROMPT` (built dynamically) |
| Legacy single prompt (fallback) | `backend/ai/gemini_client.py` | `ANALYSIS_PROMPT` |
| English on-screen captions | `backend/services/caption_translator.py` | `TRANSLATE_PROMPT` |
| Cut-point alignment (automatic) | `backend/chunking/clip_boundary_refiner.py` | `refine_clip_boundaries()` |

---

## 1. Multi-Prompt Analysis System (new)

### Overview

The analysis pipeline now selects a prompt based on the **content category** of the video. You can let the system auto-detect the category, or choose it manually in the UI.

**Flow:**

```
URL submitted → content_type resolved (auto-detect OR manual)
             → Prompt_Registry.get_prompt(category)
             → GeminiAnalyzer.analyze_chunk(prompt_template=...)
             → clips tagged with [content_category] in reason field
```

**Prompt file:** `backend/ai/prompts/category_prompts.json`

```json
{
  "motivation":        "...prompt...",
  "storytelling":      "...prompt...",
  "topic_explanation": "...prompt...",
  "tips_and_tricks":   "...prompt...",
  "qa":                "...prompt...",
  "interview":         "...prompt...",
  "podcast":           "...prompt...",
  "case_study":        "...prompt...",
  "news":              "...prompt...",
  "tutorial":          "...prompt..."
}
```

**To add a new category:** append a new key-value pair to `category_prompts.json` and restart the API. No code changes needed.

---

### 1.1 Content Categories

| Key | Display Name | Best For |
|-----|-------------|----------|
| `motivation` | Motivation | Speeches, pep talks, inspiring lectures |
| `storytelling` | Storytelling | Narratives, case stories, personal journeys |
| `topic_explanation` | Topic Explanation | Lectures, concept breakdowns, science/math |
| `tips_and_tricks` | Tips & Tricks | Productivity hacks, life advice, quick guides |
| `qa` | Q&A | Live Q&A sessions, AMA-style videos |
| `interview` | Interview | Guest interviews, podcast guests, expert talks |
| `podcast` | Podcast | Conversational shows, opinion discussions |
| `case_study` | Case Study | Business analysis, problem-solving walkthroughs |
| `news` | News / Current Affairs | News breakdowns, current-events commentary |
| `tutorial` | Tutorial / How-To | Step-by-step guides, coding walkthroughs, demos |

---

### 1.2 Per-Category Prompt Design Goals

#### `motivation`
- Prioritise **emotionally impactful moments** — strong hooks, inspiring quotes, high shareability
- Each clip must have a clear **opening hook** and a **resolution/payoff**
- Reject clips that start or end with no emotional arc

#### `storytelling`
- Select **complete narrative segments** — clear beginning, middle, and end
- Avoid mid-story cuts; preserve context and emotional payoff
- Reject clips that start or end mid-story

#### `topic_explanation`
- Extract **self-contained explanations** — starts with the concept introduction, ends after the complete explanation
- Reject partial explanations that lack either the introduction or the conclusion
- Works for Hindi/Hinglish/English; language-agnostic cues in prompt

#### `tips_and_tricks`
- Prioritise **actionable advice** — one complete tip per clip including problem + solution
- Reject clips that state a tip without context, or a problem without a solution

#### `qa`
- Capture both the **question and its complete answer** in every clip
- Reject clips containing only the question or only the answer

#### `interview`
- Select **self-contained exchanges** — clear interviewer-interviewee context, complete thought from the guest
- Reject clips that begin mid-answer or end before the guest finishes their point

#### `podcast`
- Select conversational clips with a **clear topic, strong opinion or insight**, and a natural ending
- Reject clips that end abruptly mid-sentence or mid-thought

#### `case_study`
- Select clips that present a **problem, its context, and its resolution** or key learning in one clip
- Reject clips with only a problem statement or only a resolution without context

#### `news`
- Cover a **single news item** — headline moment, supporting context, and conclusion
- Reject clips that mix multiple unrelated news items

#### `tutorial`
- Cover **one complete actionable step** from setup through execution
- Reject clips that end before the step is demonstrably complete

---

### 1.3 Auto-Detection

When no `content_type` is supplied, the pipeline:

1. Takes the **first 2 000 tokens** of the transcript
2. Sends a lightweight Gemini call (`AUTO_DETECT_PROMPT`) requesting at most 50 tokens in return
3. The returned category key is used for all subsequent chunk analyses
4. **Fallback:** if detection fails (API error, quota, empty response, unrecognised key) → falls back to `topic_explanation` and logs a warning

The classification prompt is built dynamically from `Prompt_Registry.list_categories()`, so it always reflects whatever categories are in `category_prompts.json`.

---

### 1.4 Manual Selection

Pass `content_type` in the API request:

```json
POST /api/process
{
  "url": "https://youtube.com/watch?v=...",
  "content_type": "tutorial"
}
```

- Valid values: any key in `category_prompts.json`
- Case-insensitive matching
- Invalid value → HTTP 422 with the list of valid categories
- Omitted or `null` → auto-detection runs

---

### 1.5 Prompt Override (Advanced)

Advanced users can edit the prompt for a single job via the UI:

- **Streamlit:** expand "Advanced Settings" → edit the "Edit Prompt (optional)" text area → submit
- **Next.js:** click the "Edit" toggle next to the prompt preview → edit → submit

The edit applies only for that session (in-memory override); the file on disk is unchanged.

---

### 1.6 JSON Fields (Gemini output — same for all categories)

| Field | Purpose |
|-------|---------|
| `start`, `end`, `duration` | Approximate seconds (refined by boundary refiner) |
| `clip_type`, `series_id`, `series_part` | `standalone` (default) vs `series_part` (rare) |
| `concept`, `concept_complete` | What is taught/discussed |
| `completeness_score` | 1–100 → `ClipCandidate.score` |
| `hook`, `keywords`, `hashtags` | Metadata / captions |
| `starts_at_topic_intro` | Whether clip starts at a topic introduction |
| `standalone_watchable` | Whether a new viewer can understand without prior context |

Example:

```json
{
  "clips": [
    {
      "title": "What Is a Food Chain?",
      "start": 120,
      "end": 168,
      "duration": 48,
      "clip_type": "standalone",
      "series_id": null,
      "series_part": null,
      "concept_complete": true,
      "completeness_score": 88,
      "starts_at_topic_intro": true,
      "standalone_watchable": true,
      "hook": "Every ecosystem depends on one simple idea...",
      "hashtags": ["#shorts", "#biology"]
    }
  ]
}
```

Post-processing filters drop clips where:
- `standalone_watchable = false`
- `starts_at_topic_intro = false`
- `concept_complete = false`
- `completeness_score < 70`
- duration < `CLIP_MIN_DURATION`

---

### 1.7 Category Metadata on Results

Each clip's `reason` field is prefixed with the resolved category:

```
[topic_explanation] Concept is self-contained and starts with an introduction
[motivation] Strong hook with emotional payoff
```

The API response for `/api/clips/{job_id}` always includes a top-level `content_category` field (may be `null` for jobs run before this feature was added).

---

## 2. Transcript Boundary Refiner (automatic, not a prompt)

**File:** `backend/chunking/clip_boundary_refiner.py`

Gemini timestamps are approximate. After merge/rank, this module:

1. Finds caption segments overlapping each clip window
2. **Expands start** backward if the clip begins mid-thought (Hindi/English connectors, no sentence end)
3. **Expands end** forward until the thought completes (`.!?…।`) or a topic-shift phrase is detected
4. **Stops** at gaps >2s or topic-shift phrases (`अब`, `next`, `let's`, …)
5. Keeps **≥2s gap** between consecutive clips
6. Trims to `CLIP_MAX_DURATION` at sentence boundaries (closest candidate to preferred ceiling)

**Logs:** `Refined clip 'Title': 120.0–168.0 → 115.2–172.4 (57.2s)`

**Called from:** `TranscriptMerger.merge(..., transcript=transcript)`

**Config:** `CLIP_MIN_DURATION`, `CLIP_MAX_DURATION`, `CLIP_TARGET_DURATION`, `CLIP_BOUNDARY_LOOKBACK_SEC`, `CLIP_SEMANTIC_MAX_DURATION`

---

## 3. English Captions (`TRANSLATE_PROMPT`)

**File:** `backend/services/caption_translator.py`

**When:** `BURN_CAPTIONS=true` and `CAPTION_TRANSLATE_TO_ENGLISH=true`

**Output:**

```json
{ "lines": ["line one", "line two"] }
```

**Fallback:** `deep-translator` if Gemini quota fails.

**Caption timing:** `captions.segments_for_clip()` clamps each segment to `[clip.start, clip.end]` so SRT times stay valid.

---

## 4. Fallback Without Gemini

| Feature | File |
|---------|------|
| Clip windows | `backend/ai/fallback_clips.py` (30–58s targets) |
| Topic segmentation | `backend/chunking/topic_segmenter.py` |
| Hashtags | `backend/ai/bonus.py` |
| Titles / caption text | `backend/services/text_translator.py` |

Fallback clips still pass through **`refine_clip_boundaries`** when a transcript exists.

---

## 5. Configuration Reference

| Variable | Default | Purpose |
|----------|---------|---------|
| `GEMINI_API_KEY` | — | Required for all AI calls |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Model used for analysis and auto-detection |
| `PROMPT_REGISTRY_PATH` | `backend/ai/prompts/category_prompts.json` | Prompt file location |
| `CLIP_MIN_DURATION` | `30` | Minimum clip length in seconds |
| `CLIP_MAX_DURATION` | `60` | Maximum clip length in seconds |
| `CLIP_TARGET_DURATION` | `45` | Target clip length in seconds |
| `GEMINI_REQUEST_DELAY_SEC` | `13` | Delay between Gemini calls (rate limiting) |
| `USE_CELERY` | `false` | Job queue mode |

---

See [ARCHITECTURE.md](./ARCHITECTURE.md) for the full pipeline diagram.
