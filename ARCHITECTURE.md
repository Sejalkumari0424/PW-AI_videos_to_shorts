# Architecture Overview

> **Runbook:** [HOW_TO_USE.md](./HOW_TO_USE.md) · **Quick run:** [RUN.md](./RUN.md) · **Prompts:** [PROMPTS.md](./PROMPTS.md)

## System diagram

```mermaid
flowchart TB
    subgraph Client
        ST[Streamlit]
        UI[Next.js + Content Type dropdown]
    end

    subgraph API
        FastAPI[FastAPI :8080]
        Categories[GET /api/categories]
    end

    subgraph Queue
        Redis[(Redis jobs)]
        BG[BackgroundTasks]
    end

    subgraph Ingest
        Apify[Apify captions transcript]
        Whisper[faster-whisper fallback]
    end

    subgraph Analysis
        Detector[Auto-detector content category]
        Registry[PromptRegistry category_prompts.json]
        Chunker[ChunkManager]
        Gemini[Gemini category-specific prompt]
        Fallback[Heuristic clips]
        Merger[TranscriptMerger]
        Refiner[clip_boundary_refiner]
    end

    subgraph Download
        YTDLP[yt-dlp + cookies.txt]
    end

    subgraph Render
        Face[Face tracking MediaPipe]
        Cap[Hinglish captions TRANSLATE_PROMPT]
        FFmpeg[FFmpeg 9:16]
    end

    ST --> FastAPI
    UI --> FastAPI
    FastAPI --> Redis
    FastAPI --> BG
    BG --> Apify
    Apify --> Detector
    Detector --> Registry
    Registry --> Gemini
    Whisper -.-> Chunker
    Chunker --> Gemini
    Gemini --> Merger
    Fallback --> Merger
    Merger --> Refiner
    Refiner --> YTDLP
    YTDLP --> Face
    Face --> Cap
    Cap --> FFmpeg
    FFmpeg --> Out[clip_NN.mp4 + SRT]
```

## Pipeline stages

| # | Stage | Module | Output |
|---|--------|--------|--------|
| 1 | Transcript | `apify_transcript.py` / `transcript_service.py` | `transcripts/{id}.json` |
| 2 | Auto-detect | `auto_detector.py` | Content category string |
| 3 | Prompt lookup | `prompt_registry.py` | Category-specific prompt template |
| 4 | Chunk | `chunk_manager.py` | Overlapping text chunks for Gemini |
| 5 | Analyze | `gemini_client.py` | Raw `ClipCandidate` list (approximate times) |
| 6 | Merge | `transcript_merger.py` | Dedupe, rank, collapse series ≤60s |
| 7 | Refine timing | `clip_boundary_refiner.py` | Segment-aligned start/end |
| 8 | Download | `youtube_downloader.py` | `data/storage/downloads/{id}.mp4` |
| 9 | Render | `renderer.py` | `renders/{id}/clip_NN.mp4` |

> Video download is deferred to step 8 (render time) when using Apify. Analysis (steps 1–7) works without downloading the video.

## Multi-prompt system

| Component | File | Purpose |
|-----------|------|---------|
| Category prompts | `backend/ai/prompts/category_prompts.json` | 10 optimised prompt templates |
| Prompt registry | `backend/ai/prompt_registry.py` | Load, validate, serve prompts |
| Auto-detector | `backend/ai/auto_detector.py` | Classify video type via Gemini |
| Pipeline | `backend/ai/pipeline.py` | Resolves category, fetches prompt, tags clips |

### Supported categories

| Key | Content type |
|-----|-------------|
| `motivation` | Speeches, pep talks |
| `storytelling` | Narratives, personal stories |
| `topic_explanation` | Lectures, concept breakdowns (default fallback) |
| `tips_and_tricks` | Actionable advice |
| `qa` | Question and answer sessions |
| `interview` | Guest interviews |
| `podcast` | Conversational discussions |
| `case_study` | Problem-solution analysis |
| `news` | News and current affairs |
| `tutorial` | Step-by-step how-to guides |

## Hinglish caption system

All burned-in captions are converted to natural Hinglish (Roman-script Hindi) regardless of source language.

| Component | File | Role |
|-----------|------|------|
| `TRANSLATE_PROMPT` | `caption_translator.py` | Instructs Gemini to output Hinglish |
| `needs_hinglish_captions()` | `caption_translator.py` | Runs for ALL source languages |
| `_validate_no_devanagari()` | `caption_translator.py` | Post-pass strips any Devanagari that slips through |
| `_fallback_hinglish()` | `caption_translator.py` | Strips Devanagari when Gemini quota is exceeded |

## Gemini prompts

| Prompt | File |
|--------|------|
| Category prompts (10) | `backend/ai/prompts/category_prompts.json` |
| Auto-detect classifier | `backend/ai/auto_detector.py` |
| Hinglish caption | `backend/services/caption_translator.py` |
| Fallback (legacy) | `backend/ai/gemini_client.py` |

Both analysis and caption prompts use `response_mime_type=application/json`. Details: [PROMPTS.md](./PROMPTS.md).

## Clip boundary refiner

**File:** `backend/chunking/clip_boundary_refiner.py`

| Rule | Value / behavior |
|------|------------------|
| Topic gap | Stop expansion if pause > **2.0s** between segments |
| Max expand | **25s** backward for topic introduction |
| Clip gap | **2.0s** minimum between adjacent shorts |
| Sentence ends | `.!?…।` (Hindi danda supported) |
| Mid-thought | Expand forward to complete the sentence |
| Topic shift | Stop before segments starting with `अब`, `next`, `let's`, etc. |
| No-punctuation guard | Stop at topic shift even without sentence-ending punctuation |

## Transcript merger

**File:** `backend/chunking/transcript_merger.py`

1. Filter invalid / too-short clips (`CLIP_MIN_DURATION`)
2. `_collapse_series_fitting_one_short` — one standalone if series span ≤60s
3. `remove_duplicates` (IoU)
4. `normalize_scores` + `rank_clips_globally`
5. `refine_clip_boundaries(transcript.segments)`

## AI analysis layer

| Module | Role |
|--------|------|
| `gemini_client.py` | Prompt, parse JSON, min duration filter, `prompt_template` param |
| `pipeline.py` | Category detection, prompt lookup, chunk analysis, quota → fallback |
| `prompt_registry.py` | Load `category_prompts.json`, serve by key |
| `auto_detector.py` | Gemini classification call, fallback to `topic_explanation` |
| `fallback_clips.py` | 30–58s sliding windows without Gemini |
| `bonus.py` | Hashtag enrichment |

## Render layer

| Module | Role |
|--------|------|
| `face_tracker.py` | MediaPipe 0.10+ Tasks API |
| `continuous_face_crop.py` | Per-frame crop (`FACE_TRACKING_MODE=continuous`) |
| `captions.py` | SRT/ASS; clamp segments to clip window |
| `caption_translator.py` | Hinglish burn-in conversion |
| `subtitle_paths.py` | Temp dir for OneDrive-safe paths |
| `ffmpeg_utils.py` | Cut, scale 9:16, burn subs |
| `renderer.py` | Sequential `clip_{NN}.mp4` |

## YouTube download

Video download is handled by `youtube_downloader.py` using yt-dlp.

| File | Purpose |
|------|---------|
| `cookies.txt` (project root) | YouTube session cookies — required for download |
| `_yt_dlp_command()` | Auto-detects cookies.txt and Node.js runtime |

**One-time setup:** Export `cookies.txt` from Chrome using "Get cookies.txt LOCALLY" extension. See [HOW_TO_USE.md](./HOW_TO_USE.md#youtube-download-setup-required-for-rendering-mp4s).

## Data stores

| Data | Location | Backend |
|------|----------|---------|
| Jobs | Redis | `job_service.py` |
| Transcripts | `data/storage/transcripts/` | JSON |
| Renders | `data/storage/renders/{job_id}/` | MP4, SRT, ASS |
| Face models | `data/models/*.tflite` | `setup.ps1` |

## Configuration (`.env`)

| Variable | Default | Purpose |
|----------|---------|---------|
| `CLIP_MIN_DURATION` | `30` | Min seconds per clip |
| `CLIP_MAX_DURATION` | `60` | Max seconds per clip |
| `CLIP_TARGET_DURATION` | `45` | Target clip length |
| `CHUNK_MAX_TOKENS` | `6000` | Fewer Gemini calls |
| `APIFY_TRANSCRIPT_LANGUAGE` | `hi` | Caption language |
| `FACE_TRACKING_MODE` | `continuous` | `continuous` or `static` |
| `BURN_CAPTIONS` | `true` | Burn subs into video |
| `CAPTION_TRANSLATE_TO_HINGLISH` | `true` | Hinglish on-screen captions |
| `USE_CELERY` | `false` | In-process jobs locally |
| `NEXT_PUBLIC_API_URL` | `http://127.0.0.1:8080` | Frontend → API |

## Tests

| File | Covers |
|------|--------|
| `tests/test_chunking.py` | Chunk overlap, dedupe, merger |
| `tests/test_clip_boundary.py` | Refiner expansion, SRT clamp |

```powershell
$env:PYTHONPATH = (Get-Location).Path
.\.venv\Scripts\pip.exe install pytest
.\.venv\Scripts\python.exe -m pytest tests/ -v
```

## Scaling

- `USE_CELERY=true` + `workers/celery_worker.py`
- Shared `STORAGE_PATH` for multi-worker
- Prefer local disk over OneDrive for `data/storage`
