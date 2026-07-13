"""Job state management backed by Redis."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import redis.asyncio as redis

from backend.config import get_settings
from backend.utils.encoding import sanitize_unicode
from shared.schemas.jobs import JobResponse, JobStatus

logger = logging.getLogger(__name__)


class JobService:
    PREFIX = "job:"
    TTL = 86400 * 7  # 7 days

    def __init__(self):
        settings = get_settings()
        self._redis_url = settings.redis_url

    async def _client(self) -> redis.Redis:
        # Use RESP2 with older Redis servers (e.g. Redis 5) that do not support HELLO.
        return redis.from_url(
            self._redis_url,
            decode_responses=True,
            protocol=2,
            retry_on_timeout=True,
        )

    async def create(self, youtube_url: str, max_clips: int = 5, content_type: str | None = None) -> str:
        job_id = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        data = {
            "job_id": job_id,
            "status": JobStatus.PENDING.value,
            "progress": 0,
            "message": "Job created",
            "youtube_url": youtube_url,
            "max_clips": max_clips,
            "content_type": content_type or "auto_detected",
            "video_title": None,
            "transcript_available": False,
            "clips_count": 0,
            "rendered_count": 0,
            "error": None,
            "created_at": now,
            "updated_at": now,
        }
        client = await self._client()
        await client.setex(
            f"{self.PREFIX}{job_id}",
            self.TTL,
            json.dumps(data, ensure_ascii=False),
        )
        await client.aclose()
        return job_id

    async def update(self, job_id: str, **fields: Any) -> None:
        job = await self.get_raw(job_id)
        if not job:
            return
        for key, value in fields.items():
            if isinstance(value, str):
                fields[key] = sanitize_unicode(value)
        job.update(fields)
        job["updated_at"] = datetime.now(timezone.utc).isoformat()
        client = await self._client()
        await client.setex(
            f"{self.PREFIX}{job_id}",
            self.TTL,
            json.dumps(job, ensure_ascii=False),
        )
        await client.aclose()

    async def get_raw(self, job_id: str) -> dict | None:
        client = await self._client()
        raw = await client.get(f"{self.PREFIX}{job_id}")
        await client.aclose()
        if raw:
            return json.loads(raw)
        return None

    async def get(self, job_id: str) -> JobResponse | None:
        data = await self.get_raw(job_id)
        if not data:
            return None
        return JobResponse(
            job_id=data["job_id"],
            status=JobStatus(data["status"]),
            progress=data.get("progress", 0),
            message=data.get("message", ""),
            youtube_url=data.get("youtube_url", ""),
            video_title=data.get("video_title"),
            content_type=data.get("content_type", "auto_detected"),
            transcript_available=data.get("transcript_available", False),
            clips_count=data.get("clips_count", 0),
            rendered_count=data.get("rendered_count", 0),
            error=data.get("error"),
        )

    async def save_clips(self, job_id: str, clips: list[dict]) -> None:
        client = await self._client()
        await client.setex(
            f"{self.PREFIX}{job_id}:clips",
            self.TTL,
            json.dumps(clips, ensure_ascii=False),
        )
        await client.aclose()

    async def get_clips(self, job_id: str) -> list[dict]:
        client = await self._client()
        raw = await client.get(f"{self.PREFIX}{job_id}:clips")
        await client.aclose()
        return json.loads(raw) if raw else []
