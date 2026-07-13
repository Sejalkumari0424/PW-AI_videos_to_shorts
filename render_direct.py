#!/usr/bin/env python3
"""
Direct rendering of clips using existing video file with Roman Hindi captions.
"""

import sys
import asyncio
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from backend.services.job_service import JobService
from backend.config import get_settings
from backend.processing.renderer import VideoRenderer
import json


async def render_clips_direct(job_id: str):
    """
    Render clips for an existing job using the local video file.
    """
    settings = get_settings()
    jobs = JobService()
    renderer = VideoRenderer()
    
    # Get the job and clips
    job = await jobs.get(job_id)
    clips_data = await jobs.get_clips(job_id)
    
    print(f"✓ Job: {job_id}")
    print(f"  Clips to render: {len(clips_data)}")
    
    if not clips_data:
        print("✗ No clips found")
        return
    
    # Load transcript
    transcript_path = Path(f"data/storage/transcripts/{job_id}.json")
    if not transcript_path.exists():
        print(f"✗ Transcript not found: {transcript_path}")
        return
    
    from shared.schemas.transcript import FullTranscript
    transcript_data = json.loads(transcript_path.read_text(encoding='utf-8'))
    transcript = FullTranscript(**transcript_data)
    print(f"✓ Transcript loaded: {len(transcript.segments)} segments")
    
    # Use existing video
    video_path = "data/storage/downloads/7be5d92d-55bc-420e-b748-147c77f0dce4.mp4"
    if not Path(video_path).exists():
        print(f"✗ Video not found: {video_path}")
        return
    
    print(f"✓ Video: {video_path}")
    
    # Convert clip dicts to ClipCandidate objects
    from shared.schemas.clips import ClipCandidate
    clips = [ClipCandidate(**clip_data) for clip_data in clips_data]
    
    # Render
    print(f"\n⏳ Rendering {len(clips)} clips with Roman Hindi captions...")
    await jobs.update(
        job_id,
        status="rendering",
        progress=80,
        message=f"Rendering {len(clips)} shorts with Roman Hindi captions...",
    )
    
    try:
        rendered = await asyncio.to_thread(
            renderer.render_all,
            job_id,
            video_path,
            clips,
            transcript,
            add_captions=True,
            face_tracking=settings.face_tracking,
        )
        
        print(f"✓ Rendered: {len(rendered)} clips")
        
        await jobs.update(
            job_id,
            status="completed",
            progress=100,
            message=f"✓ Rendered {len(rendered)} YouTube Shorts with Roman Hindi captions!",
            rendered_count=len(rendered),
        )
        
        print(f"\n✅ SUCCESS!")
        print(f"  Rendered clips: {len(rendered)}")
        print(f"  Output folder: data/storage/renders/{job_id}/")
        
        # List files
        render_dir = Path(f"data/storage/renders/{job_id}")
        mp4_files = sorted(render_dir.glob("*.mp4"))
        print(f"  Video files: {len(mp4_files)}")
        for mp4 in mp4_files:
            size_mb = mp4.stat().st_size / (1024*1024)
            print(f"    ✓ {mp4.name} ({size_mb:.1f} MB)")
        
    except Exception as e:
        print(f"✗ Render failed: {e}")
        await jobs.update(
            job_id,
            status="failed",
            error=str(e),
        )
        raise


if __name__ == "__main__":
    job_id = sys.argv[1] if len(sys.argv) > 1 else "8aa32f7a-e490-450c-a4df-c6a527095534"
    print("🎬 Direct rendering with Roman Hindi captions...")
    print()
    asyncio.run(render_clips_direct(job_id))
