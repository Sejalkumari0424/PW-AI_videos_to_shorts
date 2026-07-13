"""PostgreSQL models for persistent job history (optional enhancement)."""

from datetime import datetime
from sqlalchemy import Column, String, Integer, Float, DateTime, Text, JSON
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class JobRecord(Base):
    __tablename__ = "jobs"

    id = Column(String, primary_key=True)
    youtube_url = Column(Text, nullable=False)
    status = Column(String, default="pending")
    progress = Column(Integer, default=0)
    video_title = Column(String, nullable=True)
    clips_json = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ClipRecord(Base):
    __tablename__ = "clips"

    id = Column(String, primary_key=True)
    job_id = Column(String, index=True)
    title = Column(String)
    start_sec = Column(Float)
    end_sec = Column(Float)
    score = Column(Float)
    file_path = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
