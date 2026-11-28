"""
Sudarshana — Core Face Recognition & Target Matching Engine
Completely decoupled from UI: handles detection, alignment, feature extraction,
database matching, temporal stabilization, TTS alerts, and HUD rendering.
"""

import os
import cv2
import time
import json
import uuid
import queue
import logging
import threading
import numpy as np
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Dict, Any, Union

from config import (
    APP_NAME, APP_SUBTITLE,
    FACE_CASCADE_PATH, FACE_CASCADE_ALT_PATH, EYE_CASCADE_PATH,
    FACE_LANDMARKER_MODEL_PATH, YUNET_MODEL_PATH, SFACE_MODEL_PATH,
    TARGET_FACE_SIZE, DEFAULT_MATCH_THRESHOLD, HIGH_CONFIDENCE_THRESHOLD,
    DETECTION_SCALE_FACTOR, DETECTION_MIN_NEIGHBORS, DETECTION_MIN_SIZE,
    FACE_CROP_PADDING, ALIGN_FACES, MAX_FACES_TO_PROCESS,
    STABILITY_WINDOW, STABILITY_MIN_MATCHES, ALERT_COOLDOWN,
    TARGETS_DIR, SNAPSHOTS_DIR, MAX_SNAPSHOTS_SAVED, SNAPSHOT_COOLDOWN,
    TTS_ENABLED, TTS_RATE, TTS_VOLUME, TTS_LANGUAGE, TTS_BACKEND,
    CAMERA_BUFFER_SIZE, DEFAULT_CAMERA_SOURCE,
)

logger = logging.getLogger(__name__)


# ─── Data Structures ──────────────────────────────────────────────
@dataclass
class FaceTarget:
    """A registered person to search for and match."""
    id: str
    name: str
    embedding: np.ndarray
    thumbnail: np.ndarray  # BGR format
    source_path: Optional[str] = None
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "source_path": self.source_path,
            "created_at": self.created_at,
        }


@dataclass
class DetectedFace:
    """A face detected in an incoming camera frame."""
    bbox: Tuple[int, int, int, int]  # (x, y, w, h)
    face_crop: np.ndarray            # BGR crop
    aligned_crop: np.ndarray        # Aligned & normalized BGR crop
    embedding: np.ndarray            # Extracted feature vector
    landmarks: Optional[Dict[str, Tuple[int, int]]] = None


@dataclass
class MatchResult:
    """Result of matching a detected face against registered targets."""
    face_bbox: Tuple[int, int, int, int]
    target_id: Optional[str] = None
    target_name: str = "Unknown"
    similarity: float = 0.0
    is_match: bool = False
    is_confirmed: bool = False
    timestamp: float = field(default_factory=time.time)


@dataclass
class MatchEvent:
    """Historical audit event when a match occurs."""
    target_name: str
    similarity: float
    timestamp: float
    snapshot_path: Optional[str] = None


@dataclass
class EngineState:
    """Observable state for UI threads."""
    is_running: bool = False
    fps: float = 0.0
    active_targets_count: int = 0
    current_faces_count: int = 0
    best_match: Optional[MatchResult] = None
    recent_matches: List[MatchResult] = field(default_factory=list)
    history: List[MatchEvent] = field(default_factory=list)
    status_message: str = "System idle"
    match_threshold: float = DEFAULT_MATCH_THRESHOLD


# ─── TTS Worker ───────────────────────────────────────────────────
class TTSWorker:
    """
    Background worker thread that serializes text-to-speech audio alerts.
    Discards stale speech requests so audio never lags behind real-time events.
    """

    def __init__(self, language: str = TTS_LANGUAGE, backend: str = TTS_BACKEND):
        self._language = language
        self._backend = backend
        self._queue: queue.Queue = queue.Queue()
        self._engine = None
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True, name="sudarshana-tts")
        self._thread.start()

    def speak(self, text: str) -> None:
        """Enqueue speech, clearing out any unhandled older messages."""
        if not text:
            return
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except queue.Empty:
                break
        self._queue.put(text)

    def shutdown(self) -> None:
        self._running = False
        self._queue.put(None)
        if self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _init_pyttsx3(self):
        try:
            import pyttsx3
            engine = pyttsx3.init()
            engine.setProperty("rate", TTS_RATE)
            engine.setProperty("volume", TTS_VOLUME)
            voices = engine.getProperty("voices")
            if voices:
                for v in voices:
                    if "english" in v.name.lower() or "david" in v.name.lower() or "zira" in v.name.lower():
                        engine.setProperty("voice", v.id)
                        break
            return engine
        except Exception as exc:
            logger.warning("pyttsx3 init failed (%s)", exc)
            return None

    def _run(self) -> None:
        self._engine = self._init_pyttsx3()
        while self._running:
            try:
                text = self._queue.get(timeout=1.0)
            except queue.Empty:
                continue

            if text is None:
                break

            try:
                if self._engine:
                    self._engine.say(text)
                    self._engine.runAndWait()
            except Exception as exc:
                logger.debug("TTS playback error: %s", exc)
            finally:
                self._queue.task_done()


# ─── Face Alignment ───────────────────────────────────────────────
class FaceAligner:
    """
    Normalizes face pose by detecting eye centers and rotating the face
    so the inter-pupillary line is horizontal.
    """

    def __init__(self, eye_cascade_path: str = EYE_CASCADE_PATH):
        self._eye_cascade = cv2.CascadeClassifier(eye_cascade_path)
        if self._eye_cascade.empty():
            logger.warning("Failed to load eye cascade: %s", eye_cascade_path)

    def align(self, frame: np.ndarray, bbox: Tuple[int, int, int, int]) -> Tuple[np.ndarray, Optional[Dict]]:
        """
        Crop and align the face.
        Returns: (aligned_crop_bgr, landmarks_dict)
        """
        x, y, w, h = bbox
        frame_h, frame_w = frame.shape[:2]

        # Add gentle padding
        pad = FACE_CROP_PADDING
        x1 = max(0, x - pad)
        y1 = max(0, y - pad)
        x2 = min(frame_w, x + w + pad)
        y2 = min(frame_h, y + h + pad)

        crop = frame[y1:y2, x1:x2]
        if crop.size == 0:
            crop = frame[y:y+h, x:x+w]
            if crop.size == 0:
                # Fallback blank
                return np.zeros((TARGET_FACE_SIZE[1], TARGET_FACE_SIZE[0], 3), dtype=np.uint8), None

        if not ALIGN_FACES or self._eye_cascade.empty():
            resized = cv2.resize(crop, TARGET_FACE_SIZE, interpolation=cv2.INTER_AREA)
            return resized, None

        # Search for eyes in the top 60% of the face crop
        crop_gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        search_region_h = int(crop.shape[0] * 0.60)
        eye_search_area = crop_gray[:search_region_h, :]

        eyes = self._eye_cascade.detectMultiScale(
            eye_search_area,
            scaleFactor=1.1,
            minNeighbors=3,
            minSize=(int(crop.shape[1] * 0.12), int(crop.shape[0] * 0.12)),
        )

        landmarks = None
        if len(eyes) >= 2:
            # Sort by x coordinate: left eye first, right eye second
            eyes = sorted(eyes, key=lambda e: e[0])
            e1 = eyes[0]
            e2 = eyes[-1]

            # Eye centers
            c1 = (int(e1[0] + e1[2] / 2), int(e1[1] + e1[3] / 2))
            c2 = (int(e2[0] + e2[2] / 2), int(e2[1] + e2[3] / 2))

            # Only align if eyes are separated enough horizontally
            dx = c2[0] - c1[0]
            dy = c2[1] - c1[1]
            if dx > crop.shape[1] * 0.2:
                angle = np.degrees(np.arctan2(dy, dx))
                # Only apply rotation if angle is within reasonable roll (-40 to +40 degrees)
                if abs(angle) < 40:
                    eye_center = (int((c1[0] + c2[0]) / 2), int((c1[1] + c2[1]) / 2))
                    M = cv2.getRotationMatrix2D(eye_center, angle, 1.0)
                    rotated = cv2.warpAffine(
                        crop, M, (crop.shape[1], crop.shape[0]),
                        flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT_101
                    )
                    crop = rotated
                    landmarks = {"left_eye": c1, "right_eye": c2, "angle": angle}

        resized = cv2.resize(crop, TARGET_FACE_SIZE, interpolation=cv2.INTER_AREA)
        return resized, landmarks


# ─── Feature Extractors ───────────────────────────────────────────
class HybridFeatureExtractor:
    """
    High-performance, zero-dependency face feature extractor.
    Combines:
      1. Adaptive illumination normalization (CLAHE).
      2. Multi-cell Spatial Histogram of Oriented Gradients (HOG).
      3. Multi-block Uniform Spatial Local Binary Patterns (LBPH) with eye/nose regional weighting.
      4. Color and luminance distribution moments across vertical face zones.
    Produces a normalized 1D embedding vector for instant cosine / chi-square comparison.
    """

    def __init__(self, target_size: Tuple[int, int] = TARGET_FACE_SIZE):
        self.target_size = target_size
        self._clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
        # HOG descriptor configured for 64x128 input
        self._hog = cv2.HOGDescriptor((64, 128), (16, 16), (8, 8), (8, 8), 9)

        # Precompute regional weights for 8x8 spatial LBP grid (emphasizing eyes and nose)
        self._lbp_grid_r = 8
        self._lbp_grid_c = 8
        self._weights = np.ones((self._lbp_grid_r, self._lbp_grid_c), dtype=np.float32)
        self._weights[2:4, 1:7] = 2.5   # Eye region
        self._weights[4:6, 2:6] = 2.0   # Nose region
        self._weights[6:7, 2:6] = 1.5   # Mouth region

    def extract(self, face_bgr: np.ndarray) -> np.ndarray:
        """Extract a composite normalized embedding vector."""
        if face_bgr is None or face_bgr.size == 0:
            return np.zeros(128, dtype=np.float32)

        # 1. Resize & grayscale
        resized = cv2.resize(face_bgr, self.target_size, interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)

        # 2. Illumination normalization
        norm_gray = self._clahe.apply(gray)

        # 3. HOG features
        hog_input = cv2.resize(norm_gray, (64, 128))
        hog_vec = self._hog.compute(hog_input).flatten().astype(np.float32)
        hog_vec = hog_vec - np.mean(hog_vec)
        hog_norm = np.linalg.norm(hog_vec)
        if hog_norm > 1e-7:
            hog_vec /= hog_norm

        # 4. Spatial LBP features
        h, w = norm_gray.shape
        pad = np.pad(norm_gray, 1, mode="edge")
        center = pad[1:-1, 1:-1]
        lbp = np.zeros_like(norm_gray, dtype=np.uint8)
        shifts = [(-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1)]
        for i, (dy, dx) in enumerate(shifts):
            neighbor = pad[1+dy:1+dy+h, 1+dx:1+dx+w]
            lbp |= ((neighbor >= center).astype(np.uint8) << i)

        dy = h // self._lbp_grid_r
        dx = w // self._lbp_grid_c
        lbp_hists = []
        for r in range(self._lbp_grid_r):
            for c in range(self._lbp_grid_c):
                cell = lbp[r*dy:(r+1)*dy, c*dx:(c+1)*dx]
                hist, _ = np.histogram(cell, bins=16, range=(0, 256), density=True)
                hist = hist.astype(np.float32) * self._weights[r, c]
                lbp_hists.append(hist)
        lbp_vec = np.concatenate(lbp_hists).astype(np.float32)
        lbp_vec = lbp_vec - np.mean(lbp_vec)
        lbp_norm = np.linalg.norm(lbp_vec)
        if lbp_norm > 1e-7:
            lbp_vec /= lbp_norm

        # 5. LAB color & luminance moments (4 vertical zones: forehead, eyes, nose, mouth/chin)
        lab = cv2.cvtColor(resized, cv2.COLOR_BGR2LAB).astype(np.float32)
        zone_h = h // 4
        color_stats = []
        for z in range(4):
            zone = lab[z*zone_h:(z+1)*zone_h, :]
            mean = np.mean(zone, axis=(0, 1)) / 255.0
            std = np.std(zone, axis=(0, 1)) / 255.0
            color_stats.extend(mean)
            color_stats.extend(std)
        color_vec = np.array(color_stats, dtype=np.float32)
        color_vec = color_vec - np.mean(color_vec)
        col_norm = np.linalg.norm(color_vec)
        if col_norm > 1e-7:
            color_vec /= col_norm

        # 6. Global spatial geometry profile
        geom = cv2.resize(norm_gray, (16, 16), interpolation=cv2.INTER_AREA).flatten().astype(np.float32)
        geom = geom - np.mean(geom)
        geom_norm = np.linalg.norm(geom)
        if geom_norm > 1e-7:
            geom /= geom_norm

        # 7. Weighted fusion and final unit normalization
        composite = np.concatenate([
            hog_vec * 0.40,
            lbp_vec * 0.30,
            geom * 0.20,
            color_vec * 0.10,
        ])
        comp_norm = np.linalg.norm(composite)
        if comp_norm > 1e-7:
            composite /= comp_norm

        return composite

    def similarity(self, emb1: np.ndarray, emb2: np.ndarray) -> float:
        """
        Compute calibrated similarity score in range [0.0, 1.0].
        Applies baseline normalization (baseline=0.82) so that:
          - Exact match: 1.0 (100%)
          - Strong match (same person with variations): >= 0.65
          - Different faces / strangers: <= 0.35
        """
        if emb1 is None or emb2 is None or len(emb1) != len(emb2):
            return 0.0

        dot = float(np.dot(emb1, emb2))
        baseline = 0.82
        if dot <= baseline:
            return 0.0
        return min(1.0, (dot - baseline) / (1.0 - baseline))


class SFaceFeatureExtractor:
    """
    OpenCV SFace deep learning face recognizer backend.
    Used when models/face_recognition_sface_2021dec.onnx is provided.
    """

    def __init__(self, model_path: str = SFACE_MODEL_PATH):
        self.model_path = model_path
        self._recognizer = cv2.FaceRecognizerSF.create(model_path, "")
        logger.info("Loaded SFace deep learning face recognition model")

    def extract(self, face_bgr: np.ndarray) -> np.ndarray:
        aligned = cv2.resize(face_bgr, (112, 112))
        feature = self._recognizer.feature(aligned)
        return feature.flatten()

    def similarity(self, emb1: np.ndarray, emb2: np.ndarray) -> float:
        if emb1 is None or emb2 is None:
            return 0.0
        a1 = np.asarray(emb1, dtype=np.float32).flatten()
        a2 = np.asarray(emb2, dtype=np.float32).flatten()
        if a1.shape != a2.shape or a1.size == 0:
            return 0.0
        try:
            score = self._recognizer.match(
                a1.reshape(1, -1), a2.reshape(1, -1), cv2.FaceRecognizerSF_FR_COSINE
            )
            return max(0.0, min(1.0, float(score)))
        except cv2.error as exc:
            logger.debug("SFace match error: %s", exc)
            return 0.0


def create_feature_extractor() -> Union[HybridFeatureExtractor, SFaceFeatureExtractor]:
    """Factory: prefers SFace ONNX if model file exists, otherwise uses HybridFeatureExtractor."""
    if os.path.isfile(SFACE_MODEL_PATH):
        try:
            return SFaceFeatureExtractor(SFACE_MODEL_PATH)
        except Exception as exc:
            logger.warning("Could not initialize SFace (%s) — falling back to Hybrid extractor", exc)

    return HybridFeatureExtractor()


# ─── Face Detector ────────────────────────────────────────────────
class MediaPipeFaceMesh:
    """Derives pixel face boxes from MediaPipe Face Landmarker meshes."""

    def __init__(self, model_path: str):
        import mediapipe as mp

        self._mp = mp
        self._lock = threading.Lock()
        options = mp.tasks.vision.FaceLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=model_path),
            running_mode=mp.tasks.vision.RunningMode.IMAGE,
            num_faces=MAX_FACES_TO_PROCESS,
        )
        self._landmarker = mp.tasks.vision.FaceLandmarker.create_from_options(options)

    def detect(self, frame: np.ndarray) -> List[Tuple[int, int, int, int]]:
        height, width = frame.shape[:2]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        with self._lock:
            faces = self._landmarker.detect(image).face_landmarks

        boxes = []
        for mesh in faces:
            points = np.array([(point.x, point.y) for point in mesh]) * (width, height)
            if not np.isfinite(points).all():
                continue
            left, top = np.floor(points.min(axis=0).clip(0, (width, height))).astype(int)
            right, bottom = np.ceil(points.max(axis=0).clip(0, (width, height))).astype(int)
            if right > left and bottom > top:
                boxes.append((int(left), int(top), int(right - left), int(bottom - top)))
        return boxes


class FaceDetector:
    """
    Detects faces with MediaPipe Face Mesh, with YuNet and Haar cascade fallbacks.
    """

    def __init__(
        self,
        cascade_path: str = FACE_CASCADE_PATH,
        alt_cascade_path: str = FACE_CASCADE_ALT_PATH,
        yunet_path: str = YUNET_MODEL_PATH,
        face_landmarker_path: str = FACE_LANDMARKER_MODEL_PATH,
    ):
        self._cascade = cv2.CascadeClassifier(cascade_path)
        self._alt_cascade = cv2.CascadeClassifier(alt_cascade_path)
        self._yunet = None
        self._face_mesh = None

        if os.path.isfile(face_landmarker_path):
            try:
                self._face_mesh = MediaPipeFaceMesh(face_landmarker_path)
                logger.info("Loaded MediaPipe Face Mesh detector")
            except Exception as exc:
                logger.warning("Could not load MediaPipe Face Mesh (%s); using fallback detection", exc)

        if os.path.isfile(yunet_path):
            try:
                self._yunet = cv2.FaceDetectorYN.create(
                    model=yunet_path,
                    config="",
                    input_size=(640, 480),
                    score_threshold=0.6,
                    nms_threshold=0.3,
                    top_k=MAX_FACES_TO_PROCESS,
                )
                logger.info("Loaded YuNet deep learning face detector")
            except Exception as exc:
                logger.warning("Could not load YuNet (%s) — using Haar cascades", exc)

    def detect(self, frame_bgr: np.ndarray) -> List[Tuple[int, int, int, int]]:
        """
        Detect face bounding boxes: returns list of (x, y, w, h).
        """
        if frame_bgr is None or frame_bgr.size == 0:
            return []

        h, w = frame_bgr.shape[:2]

        if self._face_mesh is not None:
            try:
                return self._face_mesh.detect(frame_bgr)
            except Exception as exc:
                logger.warning("MediaPipe Face Mesh detection failed (%s); using fallback detection", exc)
                self._face_mesh = None

        # Use YuNet if available
        if self._yunet is not None:
            try:
                self._yunet.setInputSize((w, h))
                _, faces = self._yunet.detect(frame_bgr)
                if faces is not None:
                    bboxes = []
                    for f in faces:
                        bx, by, bw, bh = int(f[0]), int(f[1]), int(f[2]), int(f[3])
                        bboxes.append((max(0, bx), max(0, by), max(1, bw), max(1, bh)))
                    return bboxes[:MAX_FACES_TO_PROCESS]
            except Exception as exc:
                logger.debug("YuNet detection error: %s", exc)

        # Fallback to Haar cascade
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        faces = self._cascade.detectMultiScale(
            gray,
            scaleFactor=DETECTION_SCALE_FACTOR,
            minNeighbors=DETECTION_MIN_NEIGHBORS,
            minSize=DETECTION_MIN_SIZE,
            flags=cv2.CASCADE_SCALE_IMAGE,
        )

        if len(faces) == 0 and not self._alt_cascade.empty():
            faces = self._alt_cascade.detectMultiScale(
                gray,
                scaleFactor=1.1,
                minNeighbors=4,
                minSize=DETECTION_MIN_SIZE,
            )

        bboxes = [(int(x), int(y), int(w), int(h)) for (x, y, w, h) in faces]
        # Sort by area (largest face first)
        bboxes = sorted(bboxes, key=lambda b: b[2] * b[3], reverse=True)
        return bboxes[:MAX_FACES_TO_PROCESS]


# ─── Target Database ──────────────────────────────────────────────
class FaceDatabase:
    """
    Manages registered target profiles in memory and persists to disk.
    Allows adding targets via image file or direct camera crop.
    """

    def __init__(
        self,
        extractor: Union[HybridFeatureExtractor, SFaceFeatureExtractor],
        aligner: FaceAligner,
        detector: FaceDetector,
        targets_dir: str = TARGETS_DIR,
    ):
        self._extractor = extractor
        self._aligner = aligner
        self._detector = detector
        self._targets_dir = targets_dir
        self._targets: Dict[str, FaceTarget] = {}
        self._lock = threading.Lock()

        # Load any existing targets from disk
        self.load_from_disk()

    @property
    def targets(self) -> List[FaceTarget]:
        with self._lock:
            return list(self._targets.values())

    def get_target(self, target_id: str) -> Optional[FaceTarget]:
        with self._lock:
            return self._targets.get(target_id)

    def add_target(
        self,
        name: str,
        image_or_path: Union[str, np.ndarray],
    ) -> FaceTarget:
        """
        Enroll a new person.
        Extracts face crop, alignment, embedding, thumbnail, and saves to database.
        """
        source_path = None
        if isinstance(image_or_path, str):
            source_path = image_or_path
            img = cv2.imread(image_or_path)
            if img is None:
                raise ValueError(f"Cannot read image from: {image_or_path}")
        elif isinstance(image_or_path, np.ndarray):
            img = image_or_path.copy()
        else:
            raise TypeError("Expected image file path or numpy ndarray")

        # Detect face in target photo
        bboxes = self._detector.detect(img)
        if bboxes:
            # Pick largest face
            bbox = bboxes[0]
            aligned_crop, _ = self._aligner.align(img, bbox)
            x, y, w, h = bbox
            thumb_crop = img[y:y+h, x:x+w]
        else:
            # If no face detected, treat the entire image (or central crop) as the face
            h, w = img.shape[:2]
            cx, cy = w // 2, h // 2
            side = min(w, h)
            x1 = max(0, cx - side // 2)
            y1 = max(0, cy - side // 2)
            thumb_crop = img[y1:y1+side, x1:x1+side]
            aligned_crop = cv2.resize(thumb_crop, TARGET_FACE_SIZE, interpolation=cv2.INTER_AREA)

        embedding = self._extractor.extract(aligned_crop)
        thumbnail = cv2.resize(thumb_crop, (96, 96), interpolation=cv2.INTER_AREA)

        target_id = str(uuid.uuid4())[:8]
        target = FaceTarget(
            id=target_id,
            name=name.strip() or f"Target-{target_id}",
            embedding=embedding,
            thumbnail=thumbnail,
            source_path=source_path,
            created_at=time.time(),
        )

        with self._lock:
            self._targets[target.id] = target

        # Save to disk
        self._save_target_to_disk(target)
        logger.info("Enrolled new target: %s (ID: %s)", target.name, target.id)
        return target

    def remove_target(self, target_id: str) -> bool:
        with self._lock:
            target = self._targets.pop(target_id, None)

        if target:
            # Clean up disk files
            meta_path = os.path.join(self._targets_dir, f"{target_id}.json")
            thumb_path = os.path.join(self._targets_dir, f"{target_id}_thumb.jpg")
            emb_path = os.path.join(self._targets_dir, f"{target_id}_emb.npy")
            for p in [meta_path, thumb_path, emb_path]:
                if os.path.isfile(p):
                    try:
                        os.remove(p)
                    except OSError:
                        pass
            logger.info("Removed target: %s (%s)", target.name, target_id)
            return True
        return False

    def clear_targets(self) -> None:
        with self._lock:
            ids = list(self._targets.keys())
        for tid in ids:
            self.remove_target(tid)

    def match(self, face_embedding: np.ndarray, threshold: float = DEFAULT_MATCH_THRESHOLD) -> MatchResult:
        """
        Compare a face embedding against all enrolled targets.
        Returns the best match result.
        """
        targets = self.targets
        if not targets:
            return MatchResult(
                face_bbox=(0, 0, 0, 0),
                target_name="No Targets Registered",
                similarity=0.0,
                is_match=False,
            )

        best_target = None
        best_sim = 0.0

        for t in targets:
            sim = self._extractor.similarity(face_embedding, t.embedding)
            if sim > best_sim:
                best_sim = sim
                best_target = t

        is_match = bool(best_target and best_sim >= threshold)

        return MatchResult(
            face_bbox=(0, 0, 0, 0),
            target_id=best_target.id if best_target else None,
            target_name=best_target.name if (best_target and is_match) else "Unknown",
            similarity=best_sim,
            is_match=is_match,
        )

    def _save_target_to_disk(self, target: FaceTarget) -> None:
        try:
            meta_path = os.path.join(self._targets_dir, f"{target.id}.json")
            thumb_path = os.path.join(self._targets_dir, f"{target.id}_thumb.jpg")
            emb_path = os.path.join(self._targets_dir, f"{target.id}_emb.npy")

            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump(target.to_dict(), f, indent=2)

            cv2.imwrite(thumb_path, target.thumbnail)
            np.save(emb_path, target.embedding)
        except Exception as exc:
            logger.error("Failed to persist target %s to disk: %s", target.id, exc)

    def load_from_disk(self) -> int:
        """Load enrolled targets from targets/ directory, migrating embeddings if the extractor changed."""
        if not os.path.isdir(self._targets_dir):
            return 0

        expected_shape = self._extractor.extract(
            np.zeros((TARGET_FACE_SIZE[1], TARGET_FACE_SIZE[0], 3), dtype=np.uint8)
        ).shape

        count = 0
        for fname in os.listdir(self._targets_dir):
            if fname.endswith(".json"):
                target_id = fname[:-5]
                meta_path = os.path.join(self._targets_dir, fname)
                thumb_path = os.path.join(self._targets_dir, f"{target_id}_thumb.jpg")
                emb_path = os.path.join(self._targets_dir, f"{target_id}_emb.npy")

                if os.path.isfile(emb_path) and os.path.isfile(thumb_path):
                    try:
                        with open(meta_path, "r", encoding="utf-8") as f:
                            meta = json.load(f)

                        embedding = np.load(emb_path)
                        thumbnail = cv2.imread(thumb_path)
                        if thumbnail is None:
                            continue

                        name = meta.get("name", "Unknown")
                        source_path = meta.get("source_path")

                        if embedding.shape != expected_shape:
                            re_img = cv2.imread(source_path) if (source_path and os.path.isfile(source_path)) else None
                            if re_img is None:
                                re_img = thumbnail
                            bboxes = self._detector.detect(re_img)
                            if bboxes:
                                aligned_crop, _ = self._aligner.align(re_img, bboxes[0])
                            else:
                                aligned_crop = cv2.resize(re_img, TARGET_FACE_SIZE, interpolation=cv2.INTER_AREA)
                            embedding = self._extractor.extract(aligned_crop)
                            np.save(emb_path, embedding)
                            logger.info("Migrated embedding for target '%s' (%s) to current extractor", name, target_id)

                        target = FaceTarget(
                            id=target_id,
                            name=name,
                            embedding=embedding,
                            thumbnail=thumbnail,
                            source_path=source_path,
                            created_at=meta.get("created_at", time.time()),
                        )
                        with self._lock:
                            self._targets[target_id] = target
                        count += 1
                    except Exception as exc:
                        logger.warning("Error loading target file %s: %s", fname, exc)

        if count > 0:
            logger.info("Loaded %d enrolled targets from disk", count)
        return count


# ─── Match Stabilizer ─────────────────────────────────────────────
class MatchStabilizer:
    """
    Sliding-window temporal filter that prevents jitter and false positives.
    Only declares a confirmed identity when the target match persists for
    STABILITY_MIN_MATCHES out of the last STABILITY_WINDOW frames.
    """

    def __init__(
        self,
        window_size: int = STABILITY_WINDOW,
        min_matches: int = STABILITY_MIN_MATCHES,
        cooldown: float = ALERT_COOLDOWN,
    ):
        self._window_size = window_size
        self._min_matches = min_matches
        self._cooldown = cooldown
        self._buffer: deque = deque(maxlen=window_size)
        self._last_alert_time: Dict[str, float] = {}

    def feed(self, match: MatchResult) -> Tuple[bool, bool]:
        """
        Feed a new frame match.
        Returns: (is_confirmed, should_trigger_alert)
        """
        self._buffer.append(match)

        if len(self._buffer) < self._min_matches:
            return False, False

        # Tally matches in window
        match_counts: Dict[str, int] = {}
        for m in self._buffer:
            if m.is_match and m.target_id:
                match_counts[m.target_id] = match_counts.get(m.target_id, 0) + 1

        if not match_counts:
            return False, False

        winner_id, count = max(match_counts.items(), key=lambda kv: kv[1])
        is_confirmed = (count >= self._min_matches)

        should_alert = False
        if is_confirmed:
            now = time.time()
            last_alert = self._last_alert_time.get(winner_id, 0.0)
            if now - last_alert >= self._cooldown:
                should_alert = True
                self._last_alert_time[winner_id] = now

        return is_confirmed, should_alert

    def reset(self) -> None:
        self._buffer.clear()


# ─── HUD Rendering Helper ─────────────────────────────────────────
def draw_hud(
    frame: np.ndarray,
    detections: List[DetectedFace],
    matches: List[MatchResult],
    active_targets: List[FaceTarget],
    fps: float,
    threshold: float,
) -> np.ndarray:
    """
    Renders high-tech Sudarshana targeting reticles, HUD bars, and badges onto the frame.
    """
    h, w = frame.shape[:2]
    canvas = frame.copy()

    # Semi-transparent top HUD bar
    bar_h = 64
    top_overlay = canvas.copy()
    cv2.rectangle(top_overlay, (0, 0), (w, bar_h), (10, 14, 23), -1)
    cv2.addWeighted(top_overlay, 0.85, canvas, 0.15, 0, canvas)
    cv2.line(canvas, (0, bar_h), (w, bar_h), (31, 43, 66), 1)

    # Title & Subtitle
    cv2.putText(canvas, f"SUDARSHANA // RECOG-SYS", (18, 26),
                cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 229, 255), 2, cv2.LINE_AA)
    cv2.putText(canvas, f"TARGETS: {len(active_targets)} | THRESHOLD: {threshold:.0%}", (18, 49),
                cv2.FONT_HERSHEY_SIMPLEX, 0.42, (136, 153, 170), 1, cv2.LINE_AA)

    # Live FPS & status on the right
    fps_text = f"FPS: {fps:.1f}"
    cv2.putText(canvas, fps_text, (w - 110, 39),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 230, 118), 1, cv2.LINE_AA)

    # Draw Picture-in-Picture (PiP) target thumbnail in top right corner if targets exist
    if active_targets:
        primary_target = active_targets[0]
        thumb = primary_target.thumbnail
        tw, th = 50, 50
        tx = w - tw - 120
        ty = max(0, (bar_h - th) // 2)
        if tx > 250 and ty + th <= h and tx + tw <= w:
            thumb_resized = cv2.resize(thumb, (tw, th))
            canvas[ty:ty+th, tx:tx+tw] = thumb_resized
            cv2.rectangle(canvas, (tx, ty), (tx+tw, ty+th), (0, 229, 255), 1)
            cv2.putText(canvas, "REF", (tx + 2, ty + th - 4),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 229, 255), 1, cv2.LINE_AA)

    # Draw targeting reticles on detected faces
    for det, match in zip(detections, matches):
        x, y, fw, fh = det.bbox

        # Color scheme: Green if match, Crimson if unknown
        if match.is_match:
            box_color = (0, 230, 118)  # Neon Green
            label = f"[MATCH] {match.target_name} ({match.similarity:.0%})"
        else:
            box_color = (102, 51, 255)  # Crimson / Red-Amber
            label = f"[UNKNOWN] ({match.similarity:.0%})"

        # Corner brackets (Cyberpunk / Sudarshana aesthetic)
        c_len = max(12, int(min(fw, fh) * 0.22))
        t = 2

        # Top-left
        cv2.line(canvas, (x, y), (x + c_len, y), box_color, t)
        cv2.line(canvas, (x, y), (x, y + c_len), box_color, t)
        # Top-right
        cv2.line(canvas, (x + fw, y), (x + fw - c_len, y), box_color, t)
        cv2.line(canvas, (x + fw, y), (x + fw, y + c_len), box_color, t)
        # Bottom-left
        cv2.line(canvas, (x, y + fh), (x + c_len, y + fh), box_color, t)
        cv2.line(canvas, (x, y + fh), (x, y + fh - c_len), box_color, t)
        # Bottom-right
        cv2.line(canvas, (x + fw, y + fh), (x + fw - c_len, y + fh), box_color, t)
        cv2.line(canvas, (x + fw, y + fh), (x + fw, y + fh - c_len), box_color, t)

        # Thin bounding box outline
        cv2.rectangle(canvas, (x, y), (x + fw, y + fh), box_color, 1)

        # Text banner
        font_scale = 0.52
        (tw, th), baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, 1)
        tag_y1 = max(0, y - th - 10)
        tag_y2 = y

        # Tag background
        cv2.rectangle(canvas, (x, tag_y1), (x + tw + 12, tag_y2), (18, 24, 38), -1)
        cv2.rectangle(canvas, (x, tag_y1), (x + tw + 12, tag_y2), box_color, 1)
        cv2.putText(canvas, label, (x + 6, tag_y2 - 5),
                    cv2.FONT_HERSHEY_SIMPLEX, font_scale, box_color, 1, cv2.LINE_AA)

        # Draw eye landmarks if detected
        if det.landmarks:
            le = det.landmarks.get("left_eye")
            re = det.landmarks.get("right_eye")
            if le and re:
                cv2.circle(canvas, (x + le[0], y + le[1]), 3, (0, 229, 255), -1)
                cv2.circle(canvas, (x + re[0], y + re[1]), 3, (0, 229, 255), -1)

    # Bottom status bar
    bot_h = 32
    bot_y = h - bot_h
    bot_overlay = canvas.copy()
    cv2.rectangle(bot_overlay, (0, bot_y), (w, h), (10, 14, 23), -1)
    cv2.addWeighted(bot_overlay, 0.85, canvas, 0.15, 0, canvas)
    cv2.line(canvas, (0, bot_y), (w, bot_y), (31, 43, 66), 1)

    status_str = f"STATUS: SEARCHING ({len(detections)} faces detected)" if detections else "STATUS: SCANNING (No face in view)"
    if matches and any(m.is_match for m in matches):
        matched_names = [m.target_name for m in matches if m.is_match]
        status_str = f"STATUS: TARGET LOCKED >>> {', '.join(matched_names)}"

    cv2.putText(canvas, status_str, (18, h - 10),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 229, 255), 1, cv2.LINE_AA)

    return canvas


# ─── Main Face Recognition Engine ─────────────────────────────────
class FaceEngine:
    """
    Coordinates webcam capture, face detection, alignment, recognition,
    temporal stabilization, snapshot recording, and event dispatch.
    """

    def __init__(
        self,
        camera_source: Union[int, str] = DEFAULT_CAMERA_SOURCE,
        match_threshold: float = DEFAULT_MATCH_THRESHOLD,
        enable_tts: bool = TTS_ENABLED,
        analyze_every_frame: bool = False,
    ):
        self._camera_source = camera_source
        self.match_threshold = match_threshold
        self._enable_tts = enable_tts
        self.analyze_every_frame = analyze_every_frame

        # State & Callbacks
        self.state = EngineState(match_threshold=match_threshold)
        self.on_state_change: Optional[callable] = None

        # Core subsystems
        self._detector = FaceDetector()
        self._aligner = FaceAligner()
        self._extractor = create_feature_extractor()
        self._database = FaceDatabase(self._extractor, self._aligner, self._detector)
        self._stabilizer = MatchStabilizer()
        self._tts: Optional[TTSWorker] = None

        # Threading & Capture
        self._cap: Optional[cv2.VideoCapture] = None
        self._video_file = False
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._latest_frame: Optional[np.ndarray] = None
        self._clean_frame: Optional[np.ndarray] = None
        self._last_snapshot_time = 0.0

    @property
    def database(self) -> FaceDatabase:
        return self._database

    def start(self, camera_source: Optional[Union[int, str]] = None) -> None:
        """Start the background video capture & inference loop."""
        if self._running:
            return

        if camera_source is not None:
            self._camera_source = camera_source
        self._video_file = isinstance(self._camera_source, str) and os.path.isfile(self._camera_source)

        self._cap = cv2.VideoCapture(self._camera_source)
        self._cap.set(cv2.CAP_PROP_BUFFERSIZE, CAMERA_BUFFER_SIZE)
        if not self._cap.isOpened():
            self._cap.release()
            raise ConnectionError(f"Cannot open camera source: {self._camera_source}")

        if self._enable_tts:
            self._tts = TTSWorker()

        self._stabilizer = MatchStabilizer()
        self._last_snapshot_time = 0.0
        with self._lock:
            self._latest_frame = None
            self._clean_frame = None
        self.state.fps = 0.0
        self.state.best_match = None
        self.state.current_faces_count = 0
        self.state.recent_matches = []
        self._running = True
        self.state.is_running = True
        self.state.status_message = "Camera active — scanning"
        self._notify()

        self._thread = threading.Thread(target=self._loop, daemon=True, name="sudarshana-engine")
        self._thread.start()
        logger.info("FaceEngine started on camera source: %s", self._camera_source)

    def stop(self) -> None:
        """Cleanly stop camera and background threads."""
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)

        if self._cap and self._cap.isOpened():
            self._cap.release()

        if self._tts:
            self._tts.shutdown()
            self._tts = None

        self.state.is_running = False
        self.state.status_message = "Engine stopped"
        self._notify()
        logger.info("FaceEngine stopped")

    def grab_frame(self) -> Optional[np.ndarray]:
        """Return the latest HUD-rendered frame. Thread-safe for UI rendering."""
        with self._lock:
            if self._latest_frame is not None:
                return self._latest_frame.copy()
            return None

    def grab_clean_frame(self) -> Optional[np.ndarray]:
        """Return the latest raw camera frame without HUD graphics."""
        with self._lock:
            if self._clean_frame is not None:
                return self._clean_frame.copy()
            elif self._latest_frame is not None:
                return self._latest_frame.copy()
            return None

    def add_target(self, name: str, image_or_path: Union[str, np.ndarray]) -> FaceTarget:
        """Register a new target person."""
        target = self._database.add_target(name, image_or_path)
        self.state.active_targets_count = len(self._database.targets)
        if self._tts:
            self._tts.speak(f"Target enrolled: {target.name}")
        self._notify()
        return target

    def enroll_from_current_frame(self, name: str) -> Optional[FaceTarget]:
        """Freeze and enroll the largest face currently in front of the camera (from clean feed)."""
        frame = self.grab_clean_frame()
        if frame is None:
            return None

        bboxes = self._detector.detect(frame)
        if not bboxes:
            logger.warning("No face detected in current frame to enroll")
            return None

        # Crop largest face with generous margin
        x, y, w, h = bboxes[0]
        pad = FACE_CROP_PADDING * 2
        y1 = max(0, y - pad)
        y2 = min(frame.shape[0], y + h + pad)
        x1 = max(0, x - pad)
        x2 = min(frame.shape[1], x + w + pad)
        face_crop = frame[y1:y2, x1:x2]

        return self.add_target(name, face_crop)

    def remove_target(self, target_id: str) -> bool:
        """Remove a target person by ID."""
        ok = self._database.remove_target(target_id)
        self.state.active_targets_count = len(self._database.targets)
        self._notify()
        return ok

    def clear_targets(self) -> None:
        """Clear all enrolled targets."""
        self._database.clear_targets()
        self.state.active_targets_count = 0
        self._notify()

    def save_snapshot(self, frame: np.ndarray, target_name: str, similarity: float) -> Optional[str]:
        """Save a snapshot of a match to snapshots/ directory."""
        if frame is None or frame.size == 0:
            return None
        try:
            now = time.time()
            if now - self._last_snapshot_time < SNAPSHOT_COOLDOWN:
                return None

            clean_name = "".join(c for c in target_name if c.isalnum() or c in ("-", "_"))
            if not clean_name:
                clean_name = "target"
            filename = f"match_{clean_name}_{int(now)}_{int(similarity*100)}pct.jpg"
            filepath = os.path.join(SNAPSHOTS_DIR, filename)

            # Prune older snapshots if directory exceeds max cap
            existing = sorted(
                [os.path.join(SNAPSHOTS_DIR, f) for f in os.listdir(SNAPSHOTS_DIR) if f.endswith(".jpg")],
                key=os.path.getmtime
            )
            while len(existing) >= MAX_SNAPSHOTS_SAVED:
                try:
                    os.remove(existing.pop(0))
                except OSError:
                    break

            cv2.imwrite(filepath, frame)
            self._last_snapshot_time = now
            logger.info("Saved match snapshot: %s", filepath)
            return filepath
        except Exception as exc:
            logger.warning("Failed to save snapshot: %s", exc)
            return None

    # ── Internal Processing Loop ──────────────────────────────────
    def _loop(self) -> None:
        try:
            if self._video_file and not self.analyze_every_frame:
                with ThreadPoolExecutor(max_workers=1, thread_name_prefix="sudarshana-analysis") as worker:
                    self._capture_frames(worker)
            else:
                self._capture_frames()
        except Exception:
            logger.exception("Video processing failed")
            self._finish_capture("Video processing failed")

    def _finish_capture(self, message: str) -> None:
        self._cap.release()
        if self._tts:
            self._tts.shutdown()
            self._tts = None
        self.state.status_message = message
        self.state.is_running = False
        self._running = False
        self._notify()

    def _capture_frames(self, worker: Optional[ThreadPoolExecutor] = None) -> None:
        frame_counter = 0
        fps_start = time.monotonic()
        frame_interval = 0.0
        if self._video_file:
            source_fps = self._cap.get(cv2.CAP_PROP_FPS)
            frame_interval = 1 / (source_fps if 1 <= source_fps <= 240 else 30)

        deadline = time.monotonic()
        next_sample = deadline
        analysis = None
        while self._running:
            frame_start = time.monotonic()
            ret, raw_frame = self._cap.read()
            if not ret or raw_frame is None:
                if self._video_file:
                    if analysis is not None:
                        analysis.result()
                    if self._running:
                        self._finish_capture("Video complete")
                    return
                time.sleep(0.01)
                continue

            frame = raw_frame if self._video_file else cv2.flip(raw_frame, 1)
            frame_counter += 1
            now = time.monotonic()
            if now - fps_start >= 1.0:
                self.state.fps = frame_counter / (now - fps_start)
                frame_counter = 0
                fps_start = now

            if worker is None:
                self._analyze_frame(frame, draw_overlay=True)
            else:
                if frame_start >= next_sample and (analysis is None or analysis.done()):
                    if analysis is not None:
                        analysis.result()
                    analysis = worker.submit(self._analyze_frame, frame)
                    next_sample = frame_start + 0.1
                preview = frame.copy()
                best = self.state.best_match
                if best and best.is_match:
                    status = "Confirmed" if best.is_confirmed else "Possible match"
                    summary = f"{status}: {best.target_name} ({best.similarity:.0%})"
                else:
                    summary = f"Last analysis: {self.state.current_faces_count} face(s)"
                cv2.putText(preview, summary, (12, 26), cv2.FONT_HERSHEY_SIMPLEX,
                            0.55, (0, 255, 255), 2, cv2.LINE_AA)
                with self._lock:
                    self._latest_frame = preview
                    self._clean_frame = frame
                self._notify()

            if worker is not None:
                deadline = max(deadline + frame_interval, now)
            else:
                deadline = frame_start + frame_interval
            remaining = deadline - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)

    def _analyze_frame(self, frame: np.ndarray, *, draw_overlay: bool = False) -> None:
        # 1. Detect faces
        bboxes = self._detector.detect(frame)
        detections: List[DetectedFace] = []
        matches: List[MatchResult] = []

        for bbox in bboxes:
            aligned_crop, landmarks = self._aligner.align(frame, bbox)
            embedding = self._extractor.extract(aligned_crop)

            x, y, w, h = bbox
            face_crop = frame[y:y+h, x:x+w]

            det = DetectedFace(
                bbox=bbox,
                face_crop=face_crop,
                aligned_crop=aligned_crop,
                embedding=embedding,
                landmarks=landmarks,
            )
            detections.append(det)

            # Match against target database
            match = self._database.match(embedding, self.match_threshold)
            match.face_bbox = bbox
            matches.append(match)

        # 2. Pick best match for stabilization & alerts
        best_match: Optional[MatchResult] = None
        if matches:
            best_match = max(matches, key=lambda m: m.similarity)
            is_confirmed, should_alert = self._stabilizer.feed(best_match)
            best_match.is_confirmed = is_confirmed

            if is_confirmed and best_match.is_match:
                # Save audit event
                snap_path = None
                if self._last_snapshot_time == 0 or (time.time() - self._last_snapshot_time >= SNAPSHOT_COOLDOWN):
                    snap_path = self.save_snapshot(frame, best_match.target_name, best_match.similarity)

                event = MatchEvent(
                    target_name=best_match.target_name,
                    similarity=best_match.similarity,
                    timestamp=time.time(),
                    snapshot_path=snap_path,
                )
                self.state.history.append(event)
                # Limit history list
                if len(self.state.history) > 100:
                    self.state.history.pop(0)

                # Trigger TTS announcement
                if should_alert and self._tts:
                    self._tts.speak(f"Target identified: {best_match.target_name}")


        if draw_overlay:
            hud_frame = draw_hud(
                frame, detections, matches, self._database.targets,
                self.state.fps, self.match_threshold,
            )
            with self._lock:
                self._latest_frame = hud_frame
                self._clean_frame = frame.copy()

        self.state.current_faces_count = len(detections)
        self.state.active_targets_count = len(self._database.targets)
        self.state.best_match = best_match
        self.state.recent_matches = matches
        if draw_overlay:
            self._notify()

    def _notify(self) -> None:
        if self.on_state_change:
            try:
                self.on_state_change(self.state)
            except Exception:
                pass
