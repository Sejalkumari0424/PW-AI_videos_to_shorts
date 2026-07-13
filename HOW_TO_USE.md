# How to Use — YouTube Shorts Generator (Beginner Proof)

Step-by-step guide for **Windows**. Related: [README.md](./README.md) · [RUN.md](./RUN.md) · [ARCHITECTURE.md](./ARCHITECTURE.md) · [PROMPTS.md](./PROMPTS.md)

**New here?** Start with **[Quick start (new users — follow in order)](#quick-start-new-users--follow-in-order)** — six steps from zero to a running app.

---

## What this app does

Paste a YouTube link → download → captions (Hindi/English) → **Gemini picks complete teaching moments** → **timing aligned to real captions** → vertical Shorts with:

- **One topic per clip** (30–60s, full explanation, not mid-lecture fragments)
- **English burned captions** (optional)
- **Face tracking** (speaker-following 9:16 crop)

Download `clip_00.mp4`, `clip_01.mp4`, … or a ZIP.

---

## Requirements checklist

Before setup, open **PowerShell** in the project folder and confirm each tool works:

| Tool | Check command | Expected result |
|------|---------------|-----------------|
| Python 3.11+ | `python --version` | `Python 3.11.x` or newer |
| Redis | `redis-cli ping` | `PONG` |
| FFmpeg | `ffmpeg -version` | Version line (not “not recognized”) |
| Node.js (Next.js only) | `npm -v` | e.g. `10.x` or `22.x` |

**API keys** (required for best results):

- [Apify](https://console.apify.com/account#/integrations) — YouTube captions
- [Gemini](https://aistudio.google.com/apikey) — clip analysis + best caption translation

Without Gemini quota: heuristic clips + `deep-translator` captions (lower quality).

> **Tip:** Prefer a local folder (not OneDrive) for stable FFmpeg, e.g. `C:\dev\YouTube_VS_PRJ`.

---

## Quick start (new users — follow in order)

Use this checklist the **first time** you set up the project:

### Step 1 — Open the project folder

```powershell
cd "C:\path\to\YouTube_VS_PRJ"
```

Replace the path with wherever you extracted or cloned the project.

### Step 2 — Allow PowerShell scripts (Windows only, one time)

If you see *“cannot be loaded… not digitally signed”* when running `.\setup.ps1` or `.\run-api.ps1`, run **one** of these:

```powershell
# Option A — recommended (current user only)
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

```powershell
# Option B — unblock only these scripts (no policy change)
Unblock-File .\setup.ps1
Unblock-File .\run-api.ps1
Unblock-File .\run.ps1
```

**Alternative:** skip PowerShell scripts entirely and use the CMD launcher for the API:

```powershell
.\run-api.cmd
```

### Step 3 — One-time setup (creates virtual environment)

```powershell
.\setup.ps1
```

This takes a few minutes. It will:

- Create `.venv` with **your** installed Python (3.11+)
- Install all packages from `requirements.txt`
- Download face-tracking models into `data\models\`
- Copy `.env.example` → `.env` if `.env` is missing

If setup fails with *“did not find executable at C:\Python313\…”* (or any other missing Python path), the old virtual environment is broken — see [Fix a broken `.venv`](#fix-a-broken-venv) below, then run `.\setup.ps1` again.

### Step 4 — Add your API keys

```powershell
copy .env.example .env
notepad .env
```

Paste your **Apify** and **Gemini** keys (see [Configure `.env`](#configure-env) below).

### Step 5 — Start Redis

```powershell
redis-cli ping
```

Must print `PONG`. If not, start Redis (Redis Desktop, Windows service, or Docker — see [Start Redis](#start-redis)).

### Step 6 — Run the app

Pick **one** option:

| Option | Command | Opens |
|--------|---------|--------|
| **Easiest** (one terminal) | `.\run.ps1` | http://localhost:8501 (Streamlit) |
| **Full UI** (two terminals) | Terminal 1: `.\run-api.ps1` · Terminal 2: `cd frontend` then `npm install` then `npm run dev` | http://localhost:3000 + API docs at http://127.0.0.1:8080/docs |

Paste a YouTube URL and click **Generate Shorts**.

---

## One-time setup (details)

Same as Step 3 above — run once per machine (or again after a broken `.venv`):

```powershell
cd "C:\path\to\YouTube_VS_PRJ"
.\setup.ps1
copy .env.example .env
```

Edit `.env` with your keys before running the app.

---

## Fix a broken `.venv`

You may see this if the project was copied from another PC or Python was uninstalled:

```
did not find executable at 'C:\Python313\python.exe': The system cannot find the path specified.
```

**Fix (takes a few minutes):**

```powershell
cd "C:\path\to\YouTube_VS_PRJ"

# Remove the old virtual environment
Remove-Item -Recurse -Force .venv

# Recreate with Python 3.11 on this machine
py -3.11 -m venv .venv

# Install dependencies again
.\setup.ps1
```

Or simply delete `.venv` and run `.\setup.ps1` — `run-api.ps1` and `run.ps1` also detect a broken venv and rebuild it automatically.

Verify it works:

```powershell
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -c "import backend.main; print('OK')"
```

You should see your local Python version (e.g. `Python 3.11.9`) and `OK`.

---

## Configure `.env`

After `copy .env.example .env`, open `.env` in Notepad and set at least:

```env
APIFY_API_TOKEN=YOUR_TOKEN
GEMINI_API_KEY=YOUR_KEY
NEXT_PUBLIC_API_URL=http://127.0.0.1:8080
```

Recommended for lectures (Hindi/Hinglish):

```env
APIFY_TRANSCRIPT_LANGUAGE=hi
WHISPER_LANGUAGE=hi
CLIP_MIN_DURATION=30
CLIP_MAX_DURATION=60
BURN_CAPTIONS=true
CAPTION_TRANSLATE_TO_ENGLISH=true
FACE_TRACKING=true
FACE_TRACKING_MODE=continuous
USE_CELERY=false
```

| Variable | Why |
|----------|-----|
| `CLIP_MIN_DURATION=30` | Avoids tiny context-less clips |
| `CLIP_MAX_DURATION=60` | YouTube Shorts limit |
| `FACE_SMOOTHING=0.85` | Less wobbly crop (optional) |

---

## Start Redis

```powershell
redis-cli ping
```

Must print `PONG`. Docker option: `docker run -d -p 6379:6379 redis`

---

## Run the app

> **First time?** Follow [Quick start (new users — follow in order)](#quick-start-new-users--follow-in-order) above.

### Option A — Streamlit (easiest — no npm)

```powershell
.\run.ps1
```

→ http://localhost:8501 — paste URL, enable captions + face tracking, **Generate Shorts**

If PowerShell blocks the script, use `Unblock-File .\run.ps1` or see Step 2 in Quick start.

### Option B — Next.js + API (full dashboard)

**Terminal 1 — API:**

```powershell
.\run-api.ps1
```

→ http://127.0.0.1:8080/docs

If PowerShell blocks the script, run `.\run-api.cmd` instead (same result).

**Terminal 2 — frontend:**

```powershell
cd frontend
npm install
npm run dev
```

→ http://localhost:3000

Always use `.\run-api.ps1` or `.\run-api.cmd` on Windows (UTF-8 safe for Hindi logs). Do **not** run raw `uvicorn --reload` — it can break Hindi/UTF-8 output.

---

## Output files

```
data/storage/
├── downloads/{job_id}.mp4
├── transcripts/{job_id}.json
└── renders/{job_id}/
    ├── clip_00.mp4
    ├── clip_00.srt
    ├── clip_00.ass
    └── ...
```

---

## How clip timing works (why cuts should feel natural)

1. **Gemini** suggests topic + rough `start`/`end` (educational prompt).
2. **Merger** dedupes, ranks, merges unnecessary Part 1/2 if ≤60s together.
3. **Boundary refiner** snaps to Apify/Whisper segments:
   - Won't start mid-sentence if captions allow fixing it
   - Extends to finish the thought
   - Stops before long pauses / next topic
4. **Renderer** cuts video at refined times; captions clamped to the clip window.

After a job, API logs may show:

```
Refined clip 'Food Chain Basics': 120.0–168.0 → 115.2–172.4 (57.2s)
```

---

## Download shorts

- UI: per-clip MP4, ZIP, JSON
- API: `GET /api/clips/{id}/download-all`

```powershell
curl -O -J "http://127.0.0.1:8080/api/clips/JOB_ID/download-all"
```

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| PowerShell: *“cannot be loaded… not digitally signed”* | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` or `Unblock-File .\run-api.ps1` — or use `.\run-api.cmd` |
| *“did not find executable at C:\Python313\…”* | Broken `.venv` — see [Fix a broken `.venv`](#fix-a-broken-venv); then `.\setup.ps1` |
| `No module named uvicorn` / `streamlit` | Run `.\setup.ps1` or `pip install -r requirements.txt` inside `.venv` |
| Failed to fetch (UI) | Start `.\run-api.ps1` or `.\run-api.cmd`; check `NEXT_PUBLIC_API_URL=http://127.0.0.1:8080` |
| Redis error | `redis-cli ping` must return `PONG`; set `REDIS_URL=redis://localhost:6379/0` in `.env` |
| Clip starts mid-topic | Restart API; **new job** (refiner runs on new runs only) |
| Clip includes next topic | Same — new job; check logs for `Refined clip` |
| Captions wrong / negative times | Fixed in latest code — re-render with new job |
| Captions still Hindi | Fix Gemini key; fallback translator is weaker |
| Only 2 of 5 clips | Check API logs for render errors; restart API |
| Face not moving | Normal if speaker centered; check `continuous face tracking` in logs |
| Port 8080 in use | `.\run-api.ps1` stops old Python; or `$env:API_PORT=8000; .\run-api.ps1` |
| Stuck Queued | Set `USE_CELERY=false` in `.env`; restart API |
| Slow or failed renders | Move project off OneDrive to a local path like `C:\dev\YouTube_VS_PRJ` |

---

## Edit AI behavior

| Goal | Location |
|------|----------|
| Which topics / series | `backend/ai/gemini_client.py` → `ANALYSIS_PROMPT` |
| Schema & scoring | [PROMPTS.md](./PROMPTS.md) |
| Caption wording | `backend/services/caption_translator.py` → `TRANSLATE_PROMPT` |
| Timing rules (code) | `backend/chunking/clip_boundary_refiner.py` |

Restart `.\run-api.ps1` and run a **new** job after changes.

---

## Update dependencies

```powershell
.\.venv\Scripts\pip.exe install -r requirements.txt
```

Or `.\setup.ps1`.

---

## Run tests

```powershell
$env:PYTHONPATH = (Get-Location).Path
.\.venv\Scripts\pip.exe install pytest
.\.venv\Scripts\python.exe -m pytest tests/ -v
```

---

## YouTube Download Setup (Required for rendering MP4s)

YouTube requires a logged-in session to allow video downloads. You need to export your browser cookies once. **Every person running this project must do this on their own machine using their own YouTube account.**

> Do NOT share your `cookies.txt` with others — it contains your YouTube session and sharing it could get your account flagged.

### One-time setup (2 minutes)

**Step 1** — Make sure you are logged in to YouTube in Chrome.

**Step 2** — Install the extension:
→ [Get cookies.txt LOCALLY](https://chromewebstore.google.com/detail/get-cookiestxt-locally/cclelndahbckbenkjhflpdbgdldlbecc)

**Step 3** — Go to **youtube.com** in Chrome, click the extension icon (puzzle piece → "Get cookies.txt LOCALLY") → click **Export**.

**Step 4** — A file will download. Rename it to exactly `cookies.txt` if it has a different name.

**Step 5** — Move it to the project root (same folder as your `.env`):
```
YouTube_VS_PRJ (6)\cookies.txt
```

**Step 6** — Restart the API:
```powershell
.\run-api.ps1
```

The app detects `cookies.txt` automatically. No other config change needed.

### When does the cookie expire?

The cookie stays valid as long as you remain logged in to YouTube in Chrome. If you log out or clear browser cookies, repeat the export (Step 3–5 only, 30 seconds).

### Why is this needed?

YouTube changed their policy in 2025 to block automated downloads from IP addresses without a valid logged-in session. This is a YouTube-side restriction — not a bug in the app.

