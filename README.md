# YouTube Shorts Generator

AI pipeline that turns long **YouTube videos** into vertical YouTube Shorts. It automatically selects **complete, self-contained clips** (30–60s), aligns cut points to **real caption timing**, and renders **9:16 MP4s** with **Hinglish burned captions** and **continuous face tracking**. Supports **Hindi, Hinglish, and English** source videos.

| Doc | Purpose |
|-----|---------|
| **[HOW_TO_USE.md](./HOW_TO_USE.md)** | Setup, usage, troubleshooting (beginners) |
| **[RUN.md](./RUN.md)** | Quick Windows commands |
| **[ARCHITECTURE.md](./ARCHITECTURE.md)** | Modules, data flow, boundary refiner |
| **[PROMPTS.md](./PROMPTS.md)** | All AI prompts and configuration |

## Architecture

```
YouTube URL
    → Transcript via Apify (no video download needed for analysis)
    → Chunking (overlap + sentence boundaries)
    → Content category detection (auto or manual — motivation, tutorial, qa, etc.)
    → Gemini analysis using category-specific prompt
    → Merge: dedupe, rank, collapse unnecessary series parts
    → clip_boundary_refiner: snap to caption segments, complete thoughts, stop before next topic
    → Video download (only at render time)
    → Render: 9:16 + face tracking + Hinglish captions (clamped SRT/ASS)
    → clip_00.mp4, clip_00.srt, … + ZIP / JSON export
```

## What's new

| Feature | Description |
|---------|-------------|
| **Multi-Prompt System** | 10 category-specific prompts — motivation, storytelling, topic_explanation, tips_and_tricks, qa, interview, podcast, case_study, news, tutorial |
| **Auto-detect** | Gemini classifies video content type automatically before analysis |
| **Manual category** | Choose content type from UI dropdown for better results |
| **Hinglish captions** | All burned-in captions converted to Roman-script Hindi regardless of source language |
| **Deferred download** | Video only downloads at render time — analysis works without cookies |
| **Content category badge** | Each clip shows which category was used for analysis |

## Clip quality (built-in)

| Stage | What it does |
|-------|----------------|
| **Auto-detect** | Classifies video as motivation / tutorial / qa / etc. |
| **Category prompt** | Uses optimised extraction rules for that content type |
| **Series collapse** | Merges Part 1/2 into one clip if total span ≤60s |
| **Boundary refiner** | Snaps to Apify/Whisper segments; expands incomplete thoughts; stops at topic shifts |
| **Hinglish captions** | Converts all captions to Roman-script Hindi via Gemini |

## Prompts

| Prompt | File | Purpose |
|--------|------|---------|
| 10 category prompts | `backend/ai/prompts/category_prompts.json` | Main clip selection |
| Auto-detect prompt | `backend/ai/auto_detector.py` | Classify video type |
| Hinglish caption prompt | `backend/services/caption_translator.py` | Convert captions |
| Fallback prompt | `backend/ai/gemini_client.py` | Used if JSON registry fails |

See **[PROMPTS.md](./PROMPTS.md)** for full details.

## Project structure

```
frontend/              Next.js 14 dashboard (Content Type dropdown, category badge)
backend/
  ai/                  gemini_client, pipeline, prompt_registry, auto_detector, fallback_clips
  chunking/            chunk_manager, transcript_merger, clip_boundary_refiner, topic_clip_fitter
  services/            transcript, caption_translator (Hinglish), pipeline_service, youtube_downloader
  processing/          ffmpeg, face_tracker, continuous_face_crop, captions, renderer
  queues/              Celery tasks (optional)
workers/               celery_worker.py (USE_CELERY=true)
shared/schemas/        Pydantic models
data/models/           MediaPipe face models (setup.ps1)
tests/                 test_chunking.py, test_clip_boundary.py
run-api.ps1            FastAPI :8080
run.ps1                Streamlit :8501
setup.ps1              venv + deps + face models
cookies.txt            YouTube session cookies (required for video download)
```

## Quick start (Windows)

```powershell
cd "path\to\YouTube_VS_PRJ"
.\setup.ps1
copy .env.example .env
```

Edit `.env` (minimum):

```env
GEMINI_API_KEY=your-gemini-api-key
APIFY_API_TOKEN=your-apify-api-token
APIFY_TRANSCRIPT_LANGUAGE=hi
CLIP_MIN_DURATION=30
CLIP_MAX_DURATION=60
FACE_TRACKING=true
FACE_TRACKING_MODE=continuous
BURN_CAPTIONS=true
CAPTION_TRANSLATE_TO_HINGLISH=true
NEXT_PUBLIC_API_URL=http://127.0.0.1:8080
USE_CELERY=false
```

**Redis:** `redis-cli ping` → `PONG`
**FFmpeg:** `ffmpeg -version`
**Cookies:** See [HOW_TO_USE.md — YouTube Download Setup](./HOW_TO_USE.md#youtube-download-setup-required-for-rendering-mp4s)

Keys: [Gemini](https://aistudio.google.com/apikey) · [Apify](https://console.apify.com/account#/integrations)

### Streamlit (one terminal)

```powershell
.\run.ps1
```

→ http://localhost:8501

### Next.js + API (two terminals)

```powershell
.\run-api.ps1
# other terminal:
cd frontend && npm run dev
```

→ http://localhost:3000 (API docs: http://127.0.0.1:8080/docs)

## Content categories

Select in the UI dropdown or pass `content_type` in the API:

| Key | Best for |
|-----|---------|
| `motivation` | Speeches, pep talks, inspiring lectures |
| `storytelling` | Narratives, personal journeys |
| `topic_explanation` | Lectures, concept breakdowns (default) |
| `tips_and_tricks` | Productivity hacks, quick guides |
| `qa` | Q&A sessions, AMA-style videos |
| `interview` | Guest interviews, expert talks |
| `podcast` | Conversational shows, opinion discussions |
| `case_study` | Business analysis, problem-solving |
| `news` | News breakdowns, current-events commentary |
| `tutorial` | Step-by-step guides, demos |

## API endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/process` | Full pipeline (accepts `content_type`) |
| POST | `/api/transcript` | Transcript only |
| POST | `/api/analyze` | Chunk + analyze |
| POST | `/api/render` | Render clips |
| GET | `/api/categories` | List available content categories |
| GET | `/api/status/{id}` | Job status |
| GET | `/api/clips/{id}` | Clips + download URLs |
| GET | `/api/clips/{id}/download-all` | ZIP |
| GET | `/api/clips/{id}/download/{filename}` | Single MP4 |
| GET | `/api/clips/{id}/download-subtitle/{filename}` | SRT |
| GET | `/api/clips/{id}/export` | JSON metadata |
| GET | `/health` | Health check |

## Hinglish captions

All burned-in captions are converted to natural Hinglish (Hindi written in Roman characters) regardless of source language.

| Setting | Value |
|---------|-------|
| `CAPTION_TRANSLATE_TO_HINGLISH` | `true` (default) |
| `BURN_CAPTIONS` | `true` |
| Output example | "Agar aap roz mehnat karenge to safalta zaroor milegi" |

## Tests

```powershell
$env:PYTHONPATH = (Get-Location).Path
.\.venv\Scripts\pip.exe install pytest
.\.venv\Scripts\python.exe -m pytest tests/ -v
```

## Dependencies

`backend/requirements.txt` — FastAPI, Gemini, MediaPipe, OpenCV, Streamlit, Redis, Celery, yt-dlp, faster-whisper. Installed via `.\setup.ps1` or `pip install -r requirements.txt`.
