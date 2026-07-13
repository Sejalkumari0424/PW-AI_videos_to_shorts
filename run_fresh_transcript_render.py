#!/usr/bin/env python3
"""
Re-transcribe existing video file and render 10 clips with Hinglish captions.
"""

import sys
import asyncio
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from backend.services.pipeline_service import PipelineService
from backend.services.job_service import JobService
from backend.services.transcript_service import TranscriptService
from backend.config import get_settings


async def run_fresh_transcription_and_render():
    """
    1. Transcribe the existing video file
    2. Run analysis pipeline
    3. Render 10 clips with Hinglish captions
    """
    settings = get_settings()
    jobs = JobService()
    pipeline = PipelineService()
    transcript_svc = TranscriptService()
    
    # Create new job
    youtube_url = "https://www.youtube.com/watch?v=WJlrs2p1f20"
    job_id = await jobs.create(youtube_url, max_clips=10)
    print(f"✓ Created job: {job_id}")
    
    # Use existing video file
    video_path = "data/storage/downloads/7be5d92d-55bc-420e-b748-147c77f0dce4.mp4"
    if not Path(video_path).exists():
        print(f"✗ Video file not found: {video_path}")
        sys.exit(1)
    
    print(f"✓ Using video: {video_path}")
    
    # Fresh transcription from video file
    await jobs.update(
        job_id,
        progress=15,
        message="Transcribing video with Whisper (fresh transcription)...",
        status="transcribing"
    )
    print(f"⏳ Transcribing {video_path}...")
    
    try:
        transcript = await asyncio.to_thread(
            transcript_svc.extract,
            video_path,
            job_id,
            youtube_url,
        )
        print(f"✓ Transcript extracted: {len(transcript.segments)} segments")
        
        await jobs.update(
            job_id,
            progress=30,
            message="Transcript ready. Starting analysis...",
            transcript_available=True,
            status="analyzing"
        )
        
        # Run full pipeline with rendering
        print(f"⏳ Running analysis and rendering pipeline...")
        await pipeline.run_full_pipeline(
            job_id=job_id,
            youtube_url=youtube_url,
            max_clips=10,
            auto_render=True,
            add_captions=True,
            face_tracking=settings.face_tracking,
            content_type=None,
        )
        
        print(f"✓ Pipeline completed!")
        
        # Get final status
        final_job = await jobs.get(job_id)
        print(f"\n✅ Final Job Status:")
        print(f"  Job ID: {final_job.job_id}")
        print(f"  Status: {final_job.status}")
        print(f"  Progress: {final_job.progress}%")
        print(f"  Clips: {final_job.clips_count}")
        print(f"  Rendered: {final_job.rendered_count}")
        print(f"  Message: {final_job.message}")
        
        if final_job.error:
            print(f"  Error: {final_job.error}")
            
    except Exception as e:
        print(f"✗ Pipeline failed: {e}")
        await jobs.update(job_id, status="failed", error=str(e))
        raise


if __name__ == "__main__":
    print("🎬 Starting fresh transcription and rendering...")
    print()
    asyncio.run(run_fresh_transcription_and_render())
