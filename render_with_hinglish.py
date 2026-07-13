#!/usr/bin/env python3
"""
Render 10 clips with improved Hinglish captions using existing video and analysis.
"""

import sys
import asyncio
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from backend.services.job_service import JobService
from backend.services.pipeline_service import PipelineService
from backend.config import get_settings
from backend.ai.pipeline import AIAnalysisPipeline
from backend.chunking.chunk_manager import ChunkManager
from backend.services.transcript_service import TranscriptService


async def render_10_clips():
    """
    Use the existing video and run analysis to generate 10 clips with Hinglish captions.
    """
    settings = get_settings()
    jobs = JobService()
    pipeline = PipelineService()
    
    # Create new job for 10 clips
    youtube_url = "https://www.youtube.com/watch?v=WJlrs2p1f20"
    job_id = await jobs.create(youtube_url, max_clips=10)
    print(f"✓ Created job for 10 clips: {job_id}")
    
    # Use existing video  
    video_path = "data/storage/downloads/7be5d92d-55bc-420e-b748-147c77f0dce4.mp4"
    if not Path(video_path).exists():
        print(f"✗ Video file not found: {video_path}")
        sys.exit(1)
    
    print(f"✓ Using existing video: {video_path}")
    
    # Use Apify to get transcript (faster than Whisper on CPU)
    await jobs.update(
        job_id,
        progress=15,
        message="Fetching transcript from Apify...",
        status="transcribing"
    )
    print(f"⏳ Fetching transcript via Apify...")
    
    try:
        transcript_svc = TranscriptService()
        transcript = await asyncio.to_thread(
            transcript_svc.extract,
            None,  # No local file for Apify
            job_id,
            youtube_url,
        )
        print(f"✓ Transcript extracted: {len(transcript.segments)} segments")
        
        # Continue with analysis
        await jobs.update(
            job_id,
            progress=30,
            message="Running AI analysis for 10 clips...",
            transcript_available=True,
            status="analyzing"
        )
        
        # Run full pipeline
        print(f"⏳ Running analysis and rendering...")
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
        
        # Final status
        final_job = await jobs.get(job_id)
        print(f"\n✅ Success!")
        print(f"  Job ID: {final_job.job_id}")
        print(f"  Status: {final_job.status}")
        print(f"  Clips generated: {final_job.clips_count}")
        print(f"  Clips rendered: {final_job.rendered_count}")
        print(f"  Message: {final_job.message}")
        
        if final_job.error:
            print(f"  Error: {final_job.error}")
            
    except Exception as e:
        print(f"✗ Failed: {e}")
        await jobs.update(job_id, status="failed", error=str(e))
        raise


if __name__ == "__main__":
    print("🎬 Rendering 10 clips with Hinglish captions...")
    print()
    asyncio.run(render_10_clips())
