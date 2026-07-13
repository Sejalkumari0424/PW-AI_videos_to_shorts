# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Common Commands

### Setup
```powershell
.\setup.ps1               # Create venv, install deps, download face models
copy .env.example .env    # Then edit GEMINI_API_KEY and APIFY_API_TOKEN
redis-cli ping            # Must return PONG
ffmpeg -version           # Must be installed
```

### Run
```powershell
.\run.ps1                 # Streamlit UI (localhost:8501)

# Or with Next.js frontend:
.\run-api.ps1             # FastAPI (localhost:8080)
cd frontend && npm run dev  # Next.js (localhost:3000)
```

### Test
```powershell
$env:PYTHONPATH = (Get-Location).Path
.\.venv\Scripts\python.exe -m pytest tests/ -v
```

### Frontend (Next.js)
```bash
cd frontend
npm run dev      # Development server
npm run build    # Production build
npm run lint     # ESLint
```

## Architecture Overview

YouTube Shorts Generator is a dual-interface pipeline (Streamlit UI + Next.js dashboard) that turns long YouTube videos into 9:16 vertical shorts.

### Core Pipeline Flow
```
YouTube URL
  → Transcript (Apify captions / faster-whisper)
  → Auto-detect content category (motivation, tutorial, qa, etc.)
  → Chunk transcript → Gemini analysis (category-specific prompt)
  → Merge & deduplicate clips
  → Refine boundaries to caption segments
  → Download video (deferred until render time)
  → Render: 9:16 crop + face tracking + Hinglish captions
  → Output: clip_NN.mp4 + SRT files
```

### Backend Modules
- **backend/ai/** — Gemini analysis: `pipeline.py`, `gemini_client.py`, `prompt_registry.py`, `auto_detector.py`, `fallback_clips.py`
- **backend/chunking/** — Transcript chunking: `chunk_manager.py`, `clip_boundary_refiner.py`, `transcript_merger.py`
- **backend/processing/** — Video rendering: `renderer.py`, `face_tracker.py`, `continuous_face_crop.py`, `captions.py`, `ffmpeg_utils.py`
- **backend/services/** — Services: `pipeline_service.py`, `transcript_service.py`, `job_service.py`, `youtube_downloader.py`
- **backend/api/** — FastAPI routes in `routes.py`, Celery tasks in `queues/tasks.py`

### Key Schemas (shared/schemas/)
- `clips.py` — `ClipCandidate`, `ClipAnalysisResult`
- `transcript.py` — `FullTranscript`, `TranscriptSegment`, `TranscriptChunk`
- `jobs.py` — `JobResponse`, `JobStatus`, `ProcessRequest`, `AnalyzeRequest`, `RenderRequest`

## Configuration

Environment variables in `.env`:
- `GEMINI_API_KEY` — Required for AI clip detection (heuristic fallback if quota exceeded)
- `APIFY_API_TOKEN` — Required for caption extraction
- `CLIP_MIN_DURATION=30`, `CLIP_MAX_DURATION=60` — Short duration bounds
- `FACE_TRACKING_MODE=continuous` — Per-frame tracking or static crop
- `CAPTION_TRANSLATE_TO_HINGLISH=true` — Burn Roman-script Hindi captions
- `USE_CELERY=false` — In-process jobs (set true only when Celery worker is running)

## Content Categories

The auto-detector or manual dropdown selects from: `motivation`, `storytelling`, `topic_explanation`, `tips_and_tricks`, `qa`, `interview`, `podcast`, `case_study`, `news`, `tutorial`

Category prompts are in `backend/ai/prompts/category_prompts.json`.

## Testing

Tests use pytest with real transcript data:
- `tests/test_chunking.py` — Chunk overlap and merging
- `tests/test_clip_boundary.py` — Boundary refiner expansion and SRT clamping
- `tests/test_topic_segmenter.py` — Topic segmentation
- `tests/test_topic_clip_fitter.py` — Clip fitting logic

Run with: `.\.venv\Scripts\python.exe -m pytest tests/ -v`