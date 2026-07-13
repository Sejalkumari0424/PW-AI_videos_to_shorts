# How to Run — YouTube Shorts Generator

Quick **Windows** reference. Full details: [HOW_TO_USE.md](./HOW_TO_USE.md)

---

## Prerequisites

| Tool | Check |
|------|--------|
| Python 3.11+ | `python --version` |
| Redis | `redis-cli ping` → `PONG` |
| FFmpeg | `ffmpeg -version` |
| Node.js (optional) | `npm -v` |
| cookies.txt | See [HOW_TO_USE.md](./HOW_TO_USE.md#youtube-download-setup-required-for-rendering-mp4s) |

---

## First time setup

```powershell
cd "path\to\YouTube_VS_PRJ"
.\setup.ps1
copy .env.example .env
```

Edit `.env` (minimum required):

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

Then export `cookies.txt` from Chrome and place it in the project root. See [HOW_TO_USE.md](./HOW_TO_USE.md#youtube-download-setup-required-for-rendering-mp4s).

---

## Streamlit (one terminal)

```powershell
.\run.ps1
```

→ http://localhost:8501

---

## Next.js + API (two terminals)

```powershell
# Terminal 1
.\run-api.ps1
```

```powershell
# Terminal 2
cd frontend
npm run dev
```

→ http://localhost:3000 · API docs: http://127.0.0.1:8080/docs

---

## Windows rules

| Do | Don't |
|----|--------|
| `.\setup.ps1` to install deps | Skip venv / face models |
| `.\run-api.ps1` to start API | `uvicorn --reload` (encoding errors on Hindi) |
| `cd frontend && npm run dev` | Run `npm run dev` from project root |
| Local disk (e.g. `C:\dev\`) | Heavy FFmpeg use on OneDrive |

---

## After code updates

```powershell
.\run-api.ps1
```

Run a **new** YouTube job — old `clip_*.mp4` files keep old timings.

---

## Common errors

| Error | Fix |
|-------|-----|
| `yt-dlp failed: Sign in to confirm` | Add `cookies.txt` to project root — see [HOW_TO_USE.md](./HOW_TO_USE.md#youtube-download-setup-required-for-rendering-mp4s) |
| `No module named uvicorn` | `.\setup.ps1` or `pip install -r requirements.txt` |
| Port 8080 in use | `.\run-api.ps1` (auto-kills old API) |
| `Failed to fetch` | Start API; check `NEXT_PUBLIC_API_URL` in `.env` |
| Redis connection failed | Start Redis: `.\Redis-x64-5.0.14.1\redis-server.exe` |
| Captions in Hindi script | Set `CAPTION_TRANSLATE_TO_HINGLISH=true` in `.env`, restart API |
| Clips feel cut wrong | Run a new job; check `Refined clip` in API logs |
| Gemini 429 quota | Get a new API key at https://aistudio.google.com/apikey |
| Job stuck on Queued | Set `USE_CELERY=false` in `.env` |

---

## Scripts

| Script | Purpose |
|--------|---------|
| `setup.ps1` | venv + requirements + face models |
| `run.ps1` | Streamlit :8501 |
| `run-api.ps1` | FastAPI :8080 |
| `run-api.cmd` | CMD alternative to run-api.ps1 |
| `run_server.py` | Uvicorn entry point |

---

## Docs

| File | Content |
|------|---------|
| [PROMPTS.md](./PROMPTS.md) | All AI prompts, category system, Hinglish captions |
| [ARCHITECTURE.md](./ARCHITECTURE.md) | Pipeline diagram, modules |
| [README.md](./README.md) | Overview, API list, quick start |
| [HOW_TO_USE.md](./HOW_TO_USE.md) | Step-by-step setup, troubleshooting |

---

## Tests

```powershell
$env:PYTHONPATH = (Get-Location).Path
.\.venv\Scripts\pip.exe install pytest
.\.venv\Scripts\python.exe -m pytest tests/ -v
```
