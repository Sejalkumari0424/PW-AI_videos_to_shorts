#!/usr/bin/env python3
"""
Run full pipeline from pre-existing transcript and video files.
Skips Apify/Whisper transcription and YouTube download.
Usage: python run_full_pipeline_local.py WJlrs2p1f20 path/to/video.mp4
"""

import sys
import asyncio
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from backend.services.pipeline_service import PipelineService
from backend.services.job_service import JobService
from backend.config import get_settings


async def run_pipeline_with_existing_files(video_id: str, video_path: str, max_clips: int = 5):
    """
    Run the full pipeline using pre-existing video and transcript files.
    
    Args:
        video_id: YouTube video ID (used as job_id)
        video_path: Path to downloaded MP4 file
        max_clips: Maximum number of clips to generate
    """
    settings = get_settings()
    jobs = JobService()
    pipeline = PipelineService()
    
    # Create job (it auto-generates job_id)
    youtube_url = f"https://www.youtube.com/watch?v={video_id}"
    job_id = await jobs.create(youtube_url, max_clips=max_clips)
    print(f"✓ Created job: {job_id}")
    
    # Update job to skip transcript step (already have it)
    await jobs.update(
        job_id,
        progress=20,
        message="Skipping transcription (using pre-loaded file)..."
    )
    print(f"✓ Using pre-loaded transcript: data/storage/transcripts/{video_id}.json")
    
    # Run pipeline with video already available
    try:
        print(f"✓ Starting analysis pipeline...")
        await pipeline.run_full_pipeline(
            job_id=job_id,
            youtube_url=youtube_url,
            max_clips=max_clips,
            auto_render=True,
            add_captions=True,
            face_tracking=settings.face_tracking,
            content_type=None,
        )
        print(f"✓ Pipeline completed!")
        
        # Get final job status
        final_job = await jobs.get(job_id)
        print(f"\nJob Status:")
        print(f"  ID: {final_job.get('job_id')}")
        print(f"  Status: {final_job.get('status')}")
        print(f"  Progress: {final_job.get('progress')}%")
        print(f"  Message: {final_job.get('message')}")
        if final_job.get('error'):
            print(f"  Error: {final_job.get('error')}")
        
    except Exception as e:
        print(f"✗ Pipeline failed: {e}")
        await jobs.update(job_id, status="failed", error=str(e))
        raise


if __name__ == "__main__":
    video_id = sys.argv[1] if len(sys.argv) > 1 else "WJlrs2p1f20"
    
    # Find video file
    downloads_dir = Path("data/storage/downloads")
    video_files = list(downloads_dir.glob("*.mp4"))
    
    if not video_files:
        print(f"✗ No MP4 files found in {downloads_dir}")
        sys.exit(1)
    
    video_path = str(video_files[-1])  # Use most recent
    max_clips = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    
    transcript_path = Path("data/storage/transcripts") / f"{video_id}.json"
    if not transcript_path.exists():
        print(f"✗ Transcript file not found: {transcript_path}")
        sys.exit(1)
    
    print(f"📹 Running full pipeline:")
    print(f"  Video ID: {video_id}")
    print(f"  Video path: {video_path}")
    print(f"  Transcript: {transcript_path}")
    print(f"  Max clips: {max_clips}")
    print()
    
    asyncio.run(run_pipeline_with_existing_files(video_id, video_path, max_clips))
