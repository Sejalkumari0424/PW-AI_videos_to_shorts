"""Face tracking and smart crop using MediaPipe + OpenCV."""

from __future__ import annotations

import logging
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from backend.config import get_settings

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_MODEL_DIR = _PROJECT_ROOT / "data" / "models"

_MODELS = {
    "short": (
        "blaze_face_short_range.tflite",
        "https://storage.googleapis.com/mediapipe-models/face_detector/"
        "blaze_face_short_range/float16/1/blaze_face_short_range.tflite",
    ),
    "full": (
        "blaze_face_full_range.tflite",
        "https://storage.googleapis.com/mediapipe-models/face_detector/"
        "blaze_face_full_range/float16/1/blaze_face_full_range.tflite",
    ),
}


@dataclass
class FaceCropRegion:
    x: int
    y: int
    width: int
    height: int
    confidence: float
    # Optional end position for smooth pan across the clip (pixels in source video)
    x_end: int | None = None
    y_end: int | None = None


def ensure_face_models() -> list[str]:
    """Download BlazeFace models; return paths ready to use."""
    _MODEL_DIR.mkdir(parents=True, exist_ok=True)
    paths: list[str] = []
    for _key, (filename, url) in _MODELS.items():
        dest = _MODEL_DIR / filename
        if not dest.is_file() or dest.stat().st_size < 10_000:
            logger.info("Downloading face model %s", filename)
            urllib.request.urlretrieve(url, dest)
        paths.append(str(dest.resolve()))
    return paths


def _ensure_face_model(which: str = "full") -> str:
    key = which if which in _MODELS else "full"
    filename, url = _MODELS[key]
    dest = _MODEL_DIR / filename
    _MODEL_DIR.mkdir(parents=True, exist_ok=True)
    if not dest.is_file() or dest.stat().st_size < 10_000:
        logger.info("Downloading MediaPipe face model to %s", dest)
        urllib.request.urlretrieve(url, dest)
    return str(dest.resolve())


class _LegacySolutionsDetector:
    """MediaPipe < 0.10: mp.solutions.face_detection."""

    def __init__(self) -> None:
        import mediapipe as mp

        mp_face = mp.solutions.face_detection
        self._detector = mp_face.FaceDetection(
            model_selection=1, min_detection_confidence=0.4
        )

    def find_faces(
        self, rgb: np.ndarray, frame_w: int, frame_h: int
    ) -> list[tuple[float, float, float]]:
        results = self._detector.process(rgb)
        if not results.detections:
            return []
        out: list[tuple[float, float, float]] = []
        for det in results.detections:
            bbox = det.location_data.relative_bounding_box
            cx = (bbox.xmin + bbox.width / 2) * frame_w
            cy = (bbox.ymin + bbox.height / 2) * frame_h
            conf = det.score[0] if det.score else 0.5
            out.append((cx, cy, conf))
        return out

    def close(self) -> None:
        self._detector.close()


class _TasksFaceDetector:
    """MediaPipe >= 0.10: mp.tasks.vision.FaceDetector."""

    def __init__(self, model_path: str, min_confidence: float = 0.4) -> None:
        import mediapipe as mp
        from mediapipe.tasks.python import vision
        from mediapipe.tasks.python.core import base_options as base_options_module

        options = vision.FaceDetectorOptions(
            base_options=base_options_module.BaseOptions(
                model_asset_path=model_path
            ),
            running_mode=vision.RunningMode.IMAGE,
            min_detection_confidence=min_confidence,
        )
        self._mp = mp
        self._label = Path(model_path).stem
        self._detector = vision.FaceDetector.create_from_options(options)

    def find_faces(
        self, rgb: np.ndarray, frame_w: int, frame_h: int
    ) -> list[tuple[float, float, float]]:
        if rgb.ndim != 3:
            return []
        # MediaPipe requires contiguous uint8 RGB
        if rgb.dtype != np.uint8:
            rgb = rgb.astype(np.uint8)
        if not rgb.flags["C_CONTIGUOUS"]:
            rgb = np.ascontiguousarray(rgb)

        mp_img = self._mp.Image(
            image_format=self._mp.ImageFormat.SRGB, data=rgb
        )
        result = self._detector.detect(mp_img)
        if not result.detections:
            return []
        out: list[tuple[float, float, float]] = []
        for det in result.detections:
            b = det.bounding_box
            cx = b.origin_x + b.width / 2
            cy = b.origin_y + b.height / 2
            conf = det.categories[0].score if det.categories else 0.5
            out.append((cx, cy, conf))
        return out

    def close(self) -> None:
        self._detector.close()


class _OpenCvFaceDetector:
    """Fallback when MediaPipe finds no face (classroom / small faces)."""

    def __init__(self) -> None:
        path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        self._cascade = cv2.CascadeClassifier(path)

    def find_faces(
        self, rgb: np.ndarray, frame_w: int, frame_h: int
    ) -> list[tuple[float, float, float]]:
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        faces = self._cascade.detectMultiScale(
            gray, scaleFactor=1.08, minNeighbors=4, minSize=(40, 40)
        )
        out: list[tuple[float, float, float]] = []
        for x, y, w, h in faces:
            cx = x + w / 2
            cy = y + h / 2
            area = w * h
            conf = min(0.85, 0.35 + area / (frame_w * frame_h) * 4)
            out.append((cx, cy, conf))
        return out

    def close(self) -> None:
        pass


class _MultiDetector:
    """Try full-range MediaPipe, then short-range, then OpenCV."""

    def __init__(self) -> None:
        settings = get_settings()
        mode = (getattr(settings, "face_detector_model", None) or "full").lower()
        self._detectors: list = []
        self._opencv = _OpenCvFaceDetector()

        if hasattr(__import__("mediapipe"), "solutions"):
            self._detectors.append(_LegacySolutionsDetector())
            return

        try:
            if mode in ("full", "both", "auto"):
                self._detectors.append(
                    _TasksFaceDetector(_ensure_face_model("full"), 0.35)
                )
            if mode in ("short", "both"):
                self._detectors.append(
                    _TasksFaceDetector(_ensure_face_model("short"), 0.4)
                )
            if not self._detectors:
                self._detectors.append(
                    _TasksFaceDetector(_ensure_face_model("full"), 0.35)
                )
        except Exception as e:
            logger.warning("MediaPipe face detectors failed to load: %s", e)

    def find_faces(
        self, rgb: np.ndarray, frame_w: int, frame_h: int
    ) -> list[tuple[float, float, float]]:
        best: list[tuple[float, float, float]] = []
        for det in self._detectors:
            found = det.find_faces(rgb, frame_w, frame_h)
            if found and (not best or max(f[2] for f in found) > max(f[2] for f in best)):
                best = found
        if best:
            return best
        return self._opencv.find_faces(rgb, frame_w, frame_h)

    def close(self) -> None:
        for det in self._detectors:
            det.close()
        self._opencv.close()


def _create_detector() -> _MultiDetector | _LegacySolutionsDetector | None:
    try:
        import mediapipe as mp  # noqa: F401

        detector = _MultiDetector()
        logger.info(
            "Face tracking ready (MediaPipe 0.10+ multi-model + OpenCV fallback)"
        )
        return detector
    except Exception as e:
        logger.warning("Could not init face detection: %s", e)
        return None


def _crop_from_centers(
    centers_x: list[float],
    centers_y: list[float],
    confidences: list[float],
    frame_w: int,
    frame_h: int,
    zoom: float = 1.0,
    vertical_anchor: float = 0.35,
) -> FaceCropRegion | None:
    if not centers_x:
        return None
    avg_x = sum(centers_x) / len(centers_x)
    avg_conf = sum(confidences) / len(confidences)

    # Mild zoom cap — >1.15 feels too tight on 1080p sources
    zoom = max(1.0, min(1.15, zoom))
    landscape = frame_w > frame_h

    crop_h = max(120, int(frame_h / zoom))
    crop_w = max(90, int(crop_h * 9 / 16))
    crop_w = min(crop_w, frame_w)
    crop_h = min(crop_h, frame_h)

    def _x_from_face(cx: float) -> int:
        x = int(cx - crop_w / 2)
        return max(0, min(x, frame_w - crop_w))

    # Landscape YouTube: full-height vertical slice, only shift left/right
    if landscape:
        crop_x = _x_from_face(avg_x)
        crop_y = 0
    else:
        avg_y = sum(centers_y) / len(centers_y)
        anchor = max(0.25, min(0.5, vertical_anchor))
        crop_x = _x_from_face(avg_x)
        crop_y = max(0, min(int(avg_y - crop_h * anchor), frame_h - crop_h))

    x_end: int | None = None
    y_end: int | None = None
    if len(centers_x) >= 3:
        q = max(1, len(centers_x) // 4)
        start_x = sum(centers_x[:q]) / q
        end_x = sum(centers_x[-q:]) / q
        sx = _x_from_face(start_x)
        ex = _x_from_face(end_x)
        if abs(ex - sx) >= 50:
            x_end = ex

    return FaceCropRegion(
        x=crop_x,
        y=crop_y,
        width=crop_w,
        height=crop_h,
        confidence=avg_conf,
        x_end=x_end,
        y_end=y_end,
    )


def _read_frame_at(cap: cv2.VideoCapture, time_sec: float) -> tuple[bool, np.ndarray | None]:
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, time_sec * 1000.0))
    return cap.read()


class FaceTracker:
    """Detect faces and compute optimal crop center for vertical shorts."""

    def __init__(self):
        self.detector = _create_detector()

    def analyze_video(
        self,
        video_path: str,
        sample_every_n_frames: int = 15,
        max_samples: int = 40,
    ) -> FaceCropRegion | None:
        return self.analyze_segment(
            video_path,
            start_sec=0.0,
            end_sec=None,
            sample_every_n_frames=sample_every_n_frames,
            max_samples=max_samples,
        )

    def analyze_segment(
        self,
        video_path: str,
        start_sec: float = 0.0,
        end_sec: float | None = None,
        sample_every_n_frames: int = 12,
        max_samples: int = 25,
    ) -> FaceCropRegion | None:
        """
        Sample frames inside [start_sec, end_sec] and center 9:16 crop on the speaker.
        Per-clip analysis works much better than scanning only from t=0.
        """
        if self.detector is None:
            logger.warning(
                "Face tracking unavailable — using center crop for 9:16"
            )
            return None

        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            logger.warning("Cannot open video for face tracking: %s", video_path)
            return None

        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        frame_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        frame_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

        start_frame = max(0, int(start_sec * fps))
        if end_sec is not None:
            end_frame = min(total_frames, int(end_sec * fps))
        else:
            end_frame = total_frames

        if end_frame <= start_frame:
            cap.release()
            return None

        duration = max(0.5, (end_sec if end_sec is not None else total_frames / fps) - start_sec)
        sample_times = [
            start_sec + duration * f
            for f in (0.0, 0.15, 0.35, 0.5, 0.65, 0.85, 1.0)
        ]

        centers_x: list[float] = []
        centers_y: list[float] = []
        confidences: list[float] = []

        for t in sample_times:
            ret, frame = _read_frame_at(cap, t)
            if not ret or frame is None:
                continue
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            faces = self.detector.find_faces(rgb, frame_w, frame_h)
            if faces:
                cx, cy, conf = max(faces, key=lambda f: f[2])
                centers_x.append(cx)
                centers_y.append(cy)
                confidences.append(conf)

        cap.release()

        settings = get_settings()
        region = _crop_from_centers(
            centers_x,
            centers_y,
            confidences,
            frame_w,
            frame_h,
            zoom=settings.face_crop_zoom,
            vertical_anchor=settings.face_vertical_anchor,
        )
        if region is None:
            logger.warning(
                "No faces in %.1fs–%.1fs of %s — center crop",
                start_sec,
                end_sec if end_sec is not None else -1,
                Path(video_path).name,
            )
            return None

        center_x = (frame_w - region.width) // 2
        pan = ""
        if region.x_end is not None:
            pan = f" pan x {region.x}->{region.x_end}"
        logger.info(
            "Face crop @ %.1f–%.1fs: %dx%d @ (%d,%d)%s zoom=%.2f shift_x=%+d (center=%d) "
            "samples=%d conf=%.2f",
            start_sec,
            end_sec if end_sec is not None else start_sec,
            region.width,
            region.height,
            region.x,
            region.y,
            pan,
            settings.face_crop_zoom,
            region.x - center_x,
            center_x,
            len(centers_x),
            region.confidence,
        )
        return region

    def close(self) -> None:
        if self.detector is not None:
            self.detector.close()
            self.detector = None

    def __del__(self):
        self.close()
