"""
YouTube Shorts Generator — Streamlit UI (no npm required).

Run from project root:
  streamlit run streamlit_app.py
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import threading
import time
import traceback
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import backend  # noqa: F401 — UTF-8 before other backend imports

from backend.config import get_settings
from backend.utils.encoding import install_root_logging, sanitize_unicode
from backend.services.job_service import JobService
from backend.services.pipeline_service import PipelineService
from shared.schemas.jobs import JobStatus

install_root_logging("INFO")
logger = logging.getLogger(__name__)

st.set_page_config(
    page_title="YouTube Shorts Generator",
    page_icon="✂️",
    layout="wide",
)

st.title("✂️ YouTube Shorts Generator")
st.caption("Paste a URL · AI finds viral moments · Renders 9:16 shorts")

settings = get_settings()
Path(settings.storage_path).mkdir(parents=True, exist_ok=True)

if not settings.gemini_api_key:
    st.error("GEMINI_API_KEY is missing in `.env`. AI clip detection will not work.")

if settings.transcript_provider.lower() == "apify" and not settings.apify_api_token:
    st.error(
        "APIFY_API_TOKEN is missing in `.env`. "
        "Get one at https://console.apify.com/account#/integrations "
        "or set TRANSCRIPT_PROVIDER=whisper"
    )

youtube_url = st.text_input("YouTube URL", placeholder="https://www.youtube.com/watch?v=...")
col1, col2, col3 = st.columns(3)
with col1:
    max_clips = st.number_input("Max clips", min_value=1, max_value=15, value=3)
with col2:
    auto_render = st.checkbox("Auto-render shorts", value=True)
with col3:
    add_captions = st.checkbox("Burn captions (original language)", value=True)
face_tracking = st.checkbox("Face tracking crop", value=True)

if "job_id" not in st.session_state:
    st.session_state.job_id = None
if "pipeline_error" not in st.session_state:
    st.session_state.pipeline_error = None


def run_async(coro):
    loop = asyncio.new_event_loop()
    try:
        asyncio.set_event_loop(loop)
        return loop.run_until_complete(coro)
    finally:
        loop.close()


async def run_pipeline(
    job_id: str,
    url: str,
    max_clips: int,
    auto_render: bool,
    captions: bool,
    face_track: bool,
):
    pipeline = PipelineService()
    await pipeline.run_full_pipeline(
        job_id=job_id,
        youtube_url=url,
        max_clips=max_clips,
        auto_render=auto_render,
        add_captions=captions,
        face_tracking=face_track,
    )


if st.button("Generate Shorts", type="primary", disabled=not youtube_url.strip()):
    st.session_state.pipeline_error = None
    jobs = JobService()
    job_id = run_async(jobs.create(youtube_url.strip(), int(max_clips)))
    st.session_state.job_id = job_id

    progress = st.progress(0, text="Starting...")
    status_box = st.empty()
    err_holder: list[str] = []

    def worker():
        try:
            run_async(
                run_pipeline(
                    job_id,
                    youtube_url.strip(),
                    int(max_clips),
                    auto_render,
                    add_captions,
                    face_tracking,
                )
            )
        except Exception as e:
            err_holder.append(
                sanitize_unicode(f"{e}\n{traceback.format_exc()}")[:2000]
            )
            logger.exception("Pipeline worker failed")

    t = threading.Thread(target=worker, daemon=False)
    t.start()

    while t.is_alive():
        job = run_async(jobs.get(job_id))
        if job:
            progress.progress(
                max(0.01, job.progress / 100),
                text=f"{job.status.value}: {job.message}",
            )
            status_box.info(f"**{job.status.value}** — {job.message}")
        time.sleep(1.5)

    t.join()
    job = run_async(jobs.get(job_id))

    if err_holder:
        st.session_state.pipeline_error = err_holder[0]
        st.error(err_holder[0][:800])

    if job:
        if job.status == JobStatus.COMPLETED:
            progress.progress(1.0, text="Done!")
            if job.rendered_count > 0:
                st.success(f"✅ {job.message}")
            elif job.clips_count > 0:
                st.warning(
                    f"Found {job.clips_count} clips but no MP4s yet. "
                    "Click **Render clips now** below."
                )
            else:
                st.warning(job.message)
        elif job.status == JobStatus.FAILED:
            st.error(job.error or job.message or "Pipeline failed")
        else:
            st.warning(f"Stopped at: {job.status.value} — {job.message}")

job_id = st.session_state.job_id
if job_id:
    st.divider()
    jobs = JobService()
    job = run_async(jobs.get(job_id))

    if job:
        st.subheader("Job status")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Status", job.status.value)
        c2.metric("Progress", f"{job.progress}%")
        c3.metric("Clips found", job.clips_count)
        c4.metric("Rendered", job.rendered_count)
        st.caption(job.message)
        if job.error:
            st.error(job.error)

    clips = run_async(jobs.get_clips(job_id))

    if clips and job and job.rendered_count == 0:
        if st.button("🎬 Render clips now", type="primary"):
            with st.spinner("Rendering shorts with FFmpeg..."):
                try:
                    n = run_async(
                        PipelineService().render_existing_job(
                            job_id, add_captions=add_captions
                        )
                    )
                    st.success(f"Rendered {n} shorts!")
                    st.rerun()
                except Exception as e:
                    st.error(str(e))

    if clips:
        st.subheader(f"AI clips ({len(clips)})")
        for i, c in enumerate(clips):
            with st.expander(f"{c.get('title', 'Clip')} — score {c.get('score', 0)}"):
                if c.get("description"):
                    st.markdown(c.get("description"))
                st.write(c.get("reason", ""))
                st.code(f"{c.get('start')}s → {c.get('end')}s")
                if c.get("source_timestamp_url"):
                    st.markdown(f"[▶ Watch in full video]({c.get('source_timestamp_url')})")

        st.download_button(
            "Export clip list (JSON)",
            data=json.dumps({"job_id": job_id, "clips": clips}, indent=2),
            file_name=f"clips_{job_id[:8]}.json",
            mime="application/json",
        )

    render_dir = Path(settings.storage_path) / "renders" / job_id
    if render_dir.exists():
        mp4s = sorted(render_dir.glob("*.mp4"))
        srts = sorted(render_dir.glob("*.srt"))

        if mp4s:
            st.subheader("Download shorts")
            import io
            import zipfile

            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                for p in mp4s:
                    zf.write(p, arcname=p.name)
                for s in srts:
                    zf.write(s, arcname=s.name)
            zip_buffer.seek(0)
            st.download_button(
                f"⬇️ Download all as ZIP ({len(mp4s)} videos)",
                data=zip_buffer.getvalue(),
                file_name=f"shorts_{job_id[:8]}.zip",
                mime="application/zip",
                type="primary",
            )

            for p in mp4s:
                st.video(str(p))
                st.download_button(
                    f"Download {p.name}",
                    data=p.read_bytes(),
                    file_name=p.name,
                    mime="video/mp4",
                    key=f"dl_{p.name}",
                )

with st.expander("Troubleshooting"):
    provider = settings.transcript_provider
    st.markdown(
        f"""
        - **Setup**: run `.\setup.ps1` once, then `.\run.ps1`
        - **Redis**: `redis-cli ping` → `PONG`
        - **FFmpeg**: `ffmpeg -version` must work
        - **Transcript**: `{provider}` (Apify = fast captions; whisper = local, slow on CPU)
        - **GEMINI_API_KEY** in `.env` (AI clips; heuristic fallback if quota exceeded)
        - **API mode**: `.\run-api.ps1` then `cd frontend && npm run dev`
        """
    )
