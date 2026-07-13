# Requirements Document

## Introduction

The YouTube Shorts Generator currently uses a single, hard-coded Gemini analysis prompt
(`ANALYSIS_PROMPT` in `backend/ai/gemini_client.py`) that is applied to every video regardless
of content type. This one-size-fits-all approach leads to inconsistent clip selection because
a motivation speech, a Q&A session, and a tutorial each require fundamentally different
extraction strategies.

This feature replaces that single prompt with a **modular prompt registry** that supports
10 content categories. The system can automatically classify the video and select the
appropriate prompt, or the user can manually choose the category before analysis starts.
Both the Next.js 14 frontend and the Streamlit UI will expose a content-type selector.
The architecture must allow adding new categories without touching core analysis logic.

---

## Glossary

- **Prompt_Registry**: The component that stores, loads, and retrieves prompts keyed by
  content category. Backed by a JSON/YAML file or database record.
- **Content_Category**: One of the 10 supported video content types (e.g., `motivation`,
  `storytelling`, `tutorial`). Represented as a lowercase snake-case string.
- **Auto_Detector**: The component that analyses a short sample of the video transcript and
  returns the most likely `Content_Category`.
- **Analysis_Mode**: Either `auto` (Auto_Detector selects the prompt) or `manual` (user
  selects the category).
- **GeminiAnalyzer**: The existing class in `backend/ai/gemini_client.py` that calls the
  Gemini API with a prompt and returns `ClipCandidate` objects.
- **AIAnalysisPipeline**: The existing orchestrator in `backend/ai/pipeline.py` that calls
  `GeminiAnalyzer` per transcript chunk.
- **ProcessRequest**: The existing Pydantic schema in `shared/schemas/jobs.py` that
  represents a full-pipeline job request from the API layer.
- **ClipCandidate**: The existing Pydantic model in `shared/schemas/clips.py` that
  represents a single candidate clip returned by the AI analysis.
- **Streamlit_UI**: The Streamlit-based interface in `streamlit_app.py`.
- **Next.js_UI**: The Next.js 14 frontend in `frontend/src/`.

---

## Requirements

### Requirement 1: Prompt Registry

**User Story:** As a developer, I want all category prompts stored in a single configurable
file, so that I can update or add prompts without modifying core analysis logic.

#### Acceptance Criteria

1. THE Prompt_Registry SHALL store prompts for all 10 content categories: `motivation`,
   `storytelling`, `topic_explanation`, `tips_and_tricks`, `qa`, `interview`, `podcast`,
   `case_study`, `news`, and `tutorial`.
2. THE Prompt_Registry SHALL load prompts from a JSON or YAML file located at
   `backend/ai/prompts/category_prompts.json` (or `.yaml`); the file path SHALL be
   configurable via the `PROMPT_REGISTRY_PATH` environment variable, falling back to
   the default path when the variable is absent.
3. WHEN a developer adds a new key-value entry to the prompt file and the service is
   restarted, THE Prompt_Registry SHALL make the new category available for selection
   without any changes to `GeminiAnalyzer` or `AIAnalysisPipeline` source code.
4. WHEN the prompt file is missing or unreadable at application start, THE Prompt_Registry
   SHALL raise a `FileNotFoundError` whose message includes the absolute path that was
   attempted.
5. WHEN an unknown `Content_Category` key is requested via `get_prompt()`, THE
   Prompt_Registry SHALL raise a `KeyError` whose message includes both the requested
   key and the sorted list of valid keys, e.g.:
   `"Unknown category 'foo'. Valid categories: ['case_study', 'interview', ...]"`.
6. THE Prompt_Registry SHALL expose a `list_categories() -> list[str]` method that
   returns the sorted list of category key strings read from the prompt file, without
   returning the prompt text itself.

---

### Requirement 2: Per-Category Prompt Content

**User Story:** As a content creator, I want each content category to have an optimised
extraction strategy, so that the clips selected match the format and goals of each video type.

#### Acceptance Criteria

1. WHEN the `Content_Category` is `motivation`, THE Prompt_Registry SHALL return a prompt
   that instructs `GeminiAnalyzer` to prioritise emotionally impactful moments, inspiring
   quotes, strong hooks, and high shareability; the prompt SHALL explicitly instruct
   rejection of clips that lack an opening hook or a resolution/payoff signal.
2. WHEN the `Content_Category` is `storytelling`, THE Prompt_Registry SHALL return a prompt
   that instructs `GeminiAnalyzer` to select complete narrative segments with a clear
   beginning, middle, and end; the prompt SHALL explicitly instruct rejection of clips
   that start or end mid-story.
3. WHEN the `Content_Category` is `topic_explanation`, THE Prompt_Registry SHALL return a
   prompt that instructs `GeminiAnalyzer` to select self-contained explanations that start
   with a concept introduction and end after the complete explanation; the prompt SHALL
   explicitly instruct rejection of partial explanations that lack either the introduction
   or the conclusion.
4. WHEN the `Content_Category` is `tips_and_tricks`, THE Prompt_Registry SHALL return a
   prompt that instructs `GeminiAnalyzer` to select clips containing actionable advice with
   a complete problem-and-solution arc; the prompt SHALL explicitly instruct rejection of
   clips that state a tip without context or a clip that states a problem without a solution.
5. WHEN the `Content_Category` is `qa`, THE Prompt_Registry SHALL return a prompt that
   instructs `GeminiAnalyzer` to capture both the question and its complete answer in every
   clip; the prompt SHALL explicitly instruct rejection of clips that contain only the
   question or only the answer.
6. WHEN the `Content_Category` is `interview`, THE Prompt_Registry SHALL return a prompt
   that instructs `GeminiAnalyzer` to select self-contained exchanges with clear
   interviewer-interviewee context and a complete thought from the guest; the prompt SHALL
   explicitly instruct rejection of clips that begin mid-answer or end before the guest
   completes their point.
7. WHEN the `Content_Category` is `podcast`, THE Prompt_Registry SHALL return a prompt
   that instructs `GeminiAnalyzer` to select conversational clips with a clear topic, a
   strong opinion or insight, and a natural conversational ending; the prompt SHALL
   explicitly instruct rejection of clips that end abruptly mid-sentence or mid-thought.
8. WHEN the `Content_Category` is `case_study`, THE Prompt_Registry SHALL return a prompt
   that instructs `GeminiAnalyzer` to select clips that present a problem, its context,
   and its resolution or key learning within a single clip; the prompt SHALL explicitly
   instruct rejection of clips that contain only a problem statement or only a resolution
   without context.
9. WHEN the `Content_Category` is `news`, THE Prompt_Registry SHALL return a prompt that
   instructs `GeminiAnalyzer` to select clips covering a single news item with a clear
   headline moment, supporting context, and conclusion; the prompt SHALL explicitly instruct
   rejection of clips that mix multiple unrelated news items.
10. WHEN the `Content_Category` is `tutorial`, THE Prompt_Registry SHALL return a prompt
    that instructs `GeminiAnalyzer` to select clips that cover one complete, actionable step
    from setup through execution; the prompt SHALL explicitly instruct rejection of clips
    that end before the step is demonstrably complete.
11. THE Prompt_Registry SHALL support Hindi, Hinglish, and English content; each stored
    prompt SHALL contain no language-specific keywords (e.g., no hard-coded English phrases
    that would be meaningless for Hindi transcripts) and SHALL include an explicit
    multi-language instruction (e.g., "Apply this strategy regardless of whether the
    transcript is in Hindi, Hinglish, or English.").
12. WHEN `Prompt_Registry.get_prompt(category)` returns a value, that value SHALL be a
    non-empty string; IF the stored prompt for a category is blank or whitespace-only, THE
    Prompt_Registry SHALL raise a `ValueError` identifying the affected category.

---

### Requirement 3: Auto-Detection of Content Category

**User Story:** As a user, I want the system to automatically classify the video content
type, so that I do not need to manually select a category for every video.

#### Acceptance Criteria

1. THE Auto_Detector SHALL accept a plain-text transcript sample taken from the first
   2 000 tokens of the transcript and return exactly one `Content_Category` string; IF the
   model returns an empty or null value, THE Auto_Detector SHALL treat that as a failed
   classification and apply the same fallback as a call failure (see criterion 4).
2. WHEN the `Analysis_Mode` is `auto`, THE AIAnalysisPipeline SHALL call `Auto_Detector`
   before the first chunk analysis and use the returned `Content_Category` for all
   subsequent chunk analyses within that job.
3. WHEN the `Auto_Detector` returns a `Content_Category` not present in
   `Prompt_Registry.list_categories()`, THE AIAnalysisPipeline SHALL fall back to the
   `topic_explanation` category and log a warning that includes the unrecognised value.
4. WHEN the `Auto_Detector` call fails for any reason — including Gemini API errors,
   network timeouts, quota exhaustion, or unexpected response formats — THE
   AIAnalysisPipeline SHALL fall back to `topic_explanation` and log a warning that
   includes the error type and message.
5. THE Auto_Detector SHALL be implemented as a separate Gemini call that uses a
   classification-only prompt (distinct from all per-chunk analysis prompts) and returns
   a single category string with no additional JSON fields; the call SHALL request a
   response of no more than 50 tokens.

---

### Requirement 4: Manual Content Category Selection

**User Story:** As a user, I want to manually specify the content category before analysis
starts, so that I can override auto-detection when I know the video type better than the model.

#### Acceptance Criteria

1. THE ProcessRequest schema SHALL include an optional `content_type` field of type
   `str | None` with a default value of `None`.
2. THE AnalyzeRequest schema SHALL include an optional `content_type` field of type
   `str | None` with a default value of `None`.
3. WHEN `content_type` is provided in `ProcessRequest` or `AnalyzeRequest` and its
   lowercased value matches a key in `Prompt_Registry.list_categories()`, THE
   APIServer SHALL pass the resolved category to `AIAnalysisPipeline.run()` so that
   all chunk analyses use that category without calling `Auto_Detector`.
4. WHEN `content_type` is provided but its lowercased value does not match any key in
   `Prompt_Registry.list_categories()`, THE APIServer SHALL return HTTP 422 with a
   response body that includes both the invalid value received and the sorted list of
   valid categories.
5. IF `content_type` is `None` or absent from the request, THE AIAnalysisPipeline SHALL
   default to `Analysis_Mode` `auto` and call `Auto_Detector` at job start.

---

### Requirement 5: GeminiAnalyzer Integration

**User Story:** As a developer, I want `GeminiAnalyzer` to accept a resolved prompt instead
of using the hard-coded constant, so that the multi-prompt system can slot in without
restructuring the analysis pipeline.

#### Acceptance Criteria

1. THE GeminiAnalyzer SHALL accept an optional `prompt_template: str | None = None`
   parameter in `analyze_chunk()`; WHEN `prompt_template` is provided, `analyze_chunk()`
   SHALL substitute the chunk metadata placeholders (e.g., `{chunk_id}`, `{start_time}`,
   `{transcript_text}`) into the caller-supplied template and then apply all existing
   post-processing behaviours unchanged — including `standalone_watchable` filtering,
   `starts_at_topic_intro` filtering, `concept_complete` filtering, score threshold
   (≥ 70), and JSON extraction.
2. WHEN `prompt_template` is `None`, THE GeminiAnalyzer SHALL use the module-level
   `ANALYSIS_PROMPT` constant as the template; IF formatting or executing that constant
   raises an exception, THE GeminiAnalyzer SHALL log the error and re-raise the exception
   so the calling code can apply its own fallback.
3. WHEN `AIAnalysisPipeline.run()` is called with a resolved `Content_Category`, THE
   AIAnalysisPipeline SHALL call `Prompt_Registry.get_prompt(category)` once at job start
   and pass the result as `prompt_template` to every `GeminiAnalyzer.analyze_chunk()`
   invocation within that job; IF `get_prompt()` raises, the pipeline SHALL fall back to
   `prompt_template=None` (i.e., the default `ANALYSIS_PROMPT`).
4. THE `analyze_chunk()` method signature change SHALL be fully backward-compatible: any
   existing call site that invokes `analyze_chunk()` without the `prompt_template`
   argument SHALL continue to work without modification.

---

### Requirement 6: Content Category Metadata on Clip Results

**User Story:** As a user, I want to see which content category was used to analyse a video,
so that I can verify the correct strategy was applied and understand the clip selection.

#### Acceptance Criteria

1. THE ClipAnalysisResult schema SHALL include a `content_category` field of type
   `str | None` with a default value of `None`.
2. WHEN `AIAnalysisPipeline.run()` completes, THE AIAnalysisPipeline SHALL assign the
   `Content_Category` string that was used for analysis to
   `ClipAnalysisResult.content_category` before returning the result; the assignment
   SHALL use the category key actually used (i.e., the auto-detected or manually supplied
   value, after fallback resolution).
3. WHEN the `/api/clips/{job_id}` endpoint is called, THE APIServer SHALL include a
   `"content_category"` key in the JSON response payload alongside the clip list; the key
   SHALL be present even when its value is `null`.
4. WHEN `content_category` is not `None`, THE AIAnalysisPipeline SHALL prefix each
   `ClipCandidate.reason` string with `[{content_category}] ` (bracket, category key,
   bracket, space) before returning the result, so the category label is visible in clip
   cards without a schema change to `ClipCandidate`.

---

### Requirement 7: Prompt Preview and Edit for Advanced Users

**User Story:** As an advanced user, I want to view and optionally edit the prompt for any
content category before running analysis, so that I can fine-tune the extraction strategy
for unusual video content.

#### Acceptance Criteria

1. THE Prompt_Registry SHALL expose a `get_prompt(category: str) -> str` method that
   returns the non-empty raw prompt template for a given category; WHEN the category is
   unknown, it SHALL raise `KeyError` (same as Requirement 1, criterion 5).
2. THE Prompt_Registry SHALL expose an `override_prompt(category: str, prompt: str) -> None`
   method that replaces the in-memory prompt for the current process lifetime without
   modifying the prompt file on disk; WHEN called with a non-empty `prompt`, the
   subsequent `get_prompt(category)` call SHALL return the overridden value.
3. WHEN `override_prompt()` is called with a category not in `list_categories()`, THE
   Prompt_Registry SHALL raise a `KeyError` identifying the invalid category.
4. WHEN `override_prompt()` is called with a blank or whitespace-only `prompt` string,
   THE Prompt_Registry SHALL raise a `ValueError` and leave the existing in-memory prompt
   unchanged.
5. WHERE the Streamlit_UI advanced settings expander is visible, THE Streamlit_UI SHALL
   display a `st.text_area` pre-filled with `Prompt_Registry.get_prompt(selected_category)`
   and labelled "Edit Prompt (optional)"; WHEN the user modifies the text and submits the
   job, THE Streamlit_UI SHALL call `override_prompt()` with the edited text before
   dispatching the analysis request.
6. WHERE the Next.js_UI prompt-edit panel is rendered, THE Next.js_UI SHALL display the
   prompt template for the selected category in a read-only `<pre>` or `<code>` block;
   WHEN the user activates the "Edit" toggle, THE Next.js_UI SHALL replace the read-only
   block with a `<textarea>` pre-filled with the same prompt text, and the edited value
   SHALL be included in the POST body as `custom_prompt` when the form is submitted.

---

### Requirement 8: Streamlit UI — Content Type Selector

**User Story:** As a Streamlit user, I want a content-type dropdown in the analysis form,
so that I can choose `Auto-detect` or a specific category before running the pipeline.

#### Acceptance Criteria

1. THE Streamlit_UI SHALL display a `st.selectbox` labelled "Content Type" whose options
   are "Auto-detect" followed by the 10 category display names (title-cased with
   underscores replaced by spaces, e.g., `topic_explanation` → "Topic Explanation")
   in alphabetical order; the display names SHALL be derived at runtime from
   `Prompt_Registry.list_categories()`.
2. WHEN the user selects "Auto-detect", THE Streamlit_UI SHALL submit the analysis
   request with `content_type=None`.
3. WHEN the user selects a specific display name, THE Streamlit_UI SHALL convert it back
   to the snake_case key (reverse of the title-case transformation in criterion 1) and
   submit the analysis request with that key as `content_type`.
4. WHEN the analysis completes and the response includes a non-null `content_category`,
   THE Streamlit_UI SHALL display a labelled badge (e.g., `st.success` or `st.info`)
   above the clip list showing the resolved category display name.
5. IF `content_category` in the response is `null`, THE Streamlit_UI SHALL NOT render a
   category badge.
6. WHERE the "Process Video" tab is rendered, THE Streamlit_UI SHALL include the Content
   Type selector described in criteria 1–3.
7. WHERE a standalone "Analyze" tab is rendered, THE Streamlit_UI SHALL include the same
   Content Type selector.

---

### Requirement 9: Next.js UI — Content Type Selector

**User Story:** As a Next.js frontend user, I want a content-type dropdown in the video
submission form, so that I can specify the content category alongside other job options.

#### Acceptance Criteria

1. THE Next.js_UI SHALL display a `<select>` control whose options are "Auto-detect"
   followed by the 10 category display names in alphabetical order (title-cased with
   underscores replaced by spaces); the option list SHALL be fetched from a
   `/api/categories` endpoint or derived from the same source as the Streamlit UI so
   both UIs stay in sync.
2. WHEN the page loads, THE Next.js_UI SHALL pre-select "Auto-detect" as the default
   value of the content-type selector.
3. WHEN the user submits the form with "Auto-detect" selected, THE Next.js_UI SHALL
   send a POST request to `/api/process` with `content_type` set to `null` or omitted
   from the request body; both forms are acceptable.
4. WHEN the user submits the form with a specific category selected, THE Next.js_UI SHALL
   send a POST request to `/api/process` with the `content_type` field in the request
   body set to the corresponding snake_case `Content_Category` key.
5. WHEN the `/api/clips/{job_id}` response includes a non-null `content_category`, THE
   Next.js_UI SHALL render a visible badge element on each clip card displaying the
   `content_category` string value (e.g., "topic_explanation").
6. THE Next.js_UI content-type `<select>` control SHALL be accessible: it SHALL have an
   associated `<label>` element whose `for` attribute matches the `id` attribute of the
   `<select>`, and the label text SHALL be visible (not hidden via CSS).

---

### Requirement 10: Scalable Registry Architecture

**User Story:** As a developer, I want the registry to follow an open/closed design, so that
I can add new categories in the future by editing only the prompt file, with zero changes to
analysis, routing, or UI logic code.

#### Acceptance Criteria

1. THE Prompt_Registry SHALL derive the list of supported categories exclusively from the
   keys present in the prompt file; no Python source file in the project SHALL contain a
   hard-coded list or enum of category names.
2. WHEN a new category key-value pair is appended to the prompt file and the service is
   restarted, THE Streamlit_UI dropdown and THE Next.js_UI dropdown SHALL each include
   the new category as a selectable option without any change to application source code.
3. WHEN the service starts, THE Auto_Detector classification prompt SHALL be assembled
   dynamically using the category keys returned by `Prompt_Registry.list_categories()`
   at that moment, so the classifier always reflects the current set of categories.
4. WHEN `AIAnalysisPipeline` or `APIServer` receives a request, THE system SHALL validate
   the `content_type` field dynamically against the list returned by
   `Prompt_Registry.list_categories()` at request time.
5. IF `content_type` in the request is not `None` and is not found in
   `Prompt_Registry.list_categories()`, THE APIServer SHALL return an error response that
   identifies the invalid value and lists the currently valid categories.
