"""Continuous face tracking crop (per-frame) for Shorts-style framing."""

from __future__ import annotations

import logging
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from backend.config import get_settings
from backend.processing.face_tracker import FaceTracker
from backend.processing.ffmpeg_utils import run_ffmpeg

logger = logging.getLogger(__name__)


@dataclass
class ContinuousCropResult:
    temp_video_path: str
    detected_frames: int
    total_frames: int


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def render_continuous_face_crop(
    *,
    input_path: str,
    output_path: str,
    start: float,
    end: float,
    width: int = 1080,
    height: int = 1920,
    face_tracking: bool = True,
) -> ContinuousCropResult:
    """
    Render a vertical clip by cropping each frame based on face position.
    - Uses MediaPipe/OpenCV detection via FaceTracker.detector.find_faces
    - Applies exponential smoothing for stable motion
    - Muxes audio from the original source clip
    """
    settings = get_settings()
    src = str(Path(input_path).resolve())
    out = str(Path(output_path).resolve())
    duration = max(0.1, float(end) - float(start))

    cap = cv2.VideoCapture(src)
    if not cap.isOpened():
        cap.release()  # FIXED: Release handle even on error
        raise RuntimeError(f"Cannot open video: {src}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frame_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    frame_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    # Seek to start (time-based is more reliable on long videos)
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, start * 1000.0))

    # Crop window: for landscape YouTube sources, use full height 9:16 slice.
    zoom = _clamp(float(settings.face_crop_zoom), 1.0, 1.1)
    landscape = frame_w >= frame_h
    if landscape:
        crop_h = frame_h
        crop_w = int(frame_h * 9 / 16 / zoom)
        crop_w = int(_clamp(crop_w, 90, frame_w))
        crop_y = 0
    else:
        crop_h = int(frame_h / zoom)
        crop_w = int(crop_h * 9 / 16)
        crop_w = int(_clamp(crop_w, 90, frame_w))
        crop_h = int(_clamp(crop_h, 120, frame_h))
        crop_y = 0

    # Writer to temp file (no audio)
    tmp_dir = Path(tempfile.gettempdir()) / "ysg_face_track"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_video = str((tmp_dir / f"tmp_{os.getpid()}_{Path(out).stem}.mp4").resolve())

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(tmp_video, fourcc, float(fps), (width, height))
    if not writer.isOpened():
        cap.release()
        raise RuntimeError("Could not open VideoWriter (mp4v).")

    tracker = FaceTracker() if face_tracking else None
    alpha = _clamp(float(settings.face_smoothing), 0.0, 0.95)
    detect_every = max(1, int(settings.face_detect_every_n_frames))
    min_conf = float(settings.face_min_confidence)

    # Start centered
    x_center = (frame_w - crop_w) / 2
    detected_frames = 0
    total_frames = 0
    max_frames = int(duration * fps) + 2

    for i in range(max_frames):
        ret, frame = cap.read()
        if not ret or frame is None:
            break

        # Stop based on time
        t_ms = cap.get(cv2.CAP_PROP_POS_MSEC)
        if t_ms and (t_ms / 1000.0) > end:
            break

        total_frames += 1

        if tracker and tracker.detector and (i % detect_every == 0):
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            faces = tracker.detector.find_faces(rgb, frame_w, frame_h)
            if faces:
                cx, cy, conf = max(faces, key=lambda f: f[2])
                if conf >= min_conf:
                    target_x = cx - crop_w / 2
                    target_x = _clamp(target_x, 0, frame_w - crop_w)
                    x_center = (alpha * x_center) + ((1 - alpha) * target_x)
                    detected_frames += 1

        crop_x = int(_clamp(x_center, 0, frame_w - crop_w))
        cropped = frame[crop_y : crop_y + crop_h, crop_x : crop_x + crop_w]
        if cropped.size == 0:
            continue

        resized = cv2.resize(cropped, (width, height), interpolation=cv2.INTER_AREA)
        writer.write(resized)

    cap.release()
    writer.release()

    # Mux audio
    tmp_audio = str((tmp_dir / f"tmp_{os.getpid()}_{Path(out).stem}.m4a").resolve())
    try:
        run_ffmpeg(
            [
                "-ss",
                str(start),
                "-i",
                src,
                "-t",
                str(duration),
                "-vn",
                "-acodec",
                "aac",
                "-b:a",
                "192k",
                tmp_audio,
            ],
            timeout=900,
        )
        run_ffmpeg(
            [
                "-i",
                tmp_video,
                "-i",
                tmp_audio,
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-shortest",
                out,
            ],
            timeout=900,
        )
    except Exception as e:
        logger.warning("Audio mux failed, keeping silent video: %s", e)
        # fallback: just move tmp_video to out
        Path(out).write_bytes(Path(tmp_video).read_bytes())
    finally:
        # FIXED: Clean up temp files to prevent disk bloat
        for tmp_file in [tmp_video, tmp_audio]:
            try:
                p = Path(tmp_file)
                if p.exists():
                    p.unlink()
            except OSError as e:
                logger.warning("Could not clean up temp file %s: %s", tmp_file, e)

    return ContinuousCropResult(
        temp_video_path=tmp_video,
        detected_frames=detected_frames,
        total_frames=total_frames,
    )

