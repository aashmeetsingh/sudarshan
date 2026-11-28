"""
Sudarshana — Configuration Constants
Centralizes all tunable parameters for detection, recognition, thresholds, and GUI.
"""

import os
import cv2

# ─── Application Identity ──────────────────────────────────────────
APP_NAME = "Sudarshana"
APP_SUBTITLE = "Real-Time Face Recognition & Target Matching"
APP_VERSION = "2.0.0"
WINDOW_TITLE = f"{APP_NAME} — {APP_SUBTITLE}"
WINDOW_MIN_WIDTH = 1150
WINDOW_MIN_HEIGHT = 750

# ─── Directories & Paths ───────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
TARGETS_DIR = os.path.join(DATA_DIR, "targets")
SNAPSHOTS_DIR = os.path.join(DATA_DIR, "snapshots")
MODELS_DIR = os.path.join(BASE_DIR, "models")

# Ensure required directories exist
for _dir in [DATA_DIR, TARGETS_DIR, SNAPSHOTS_DIR, MODELS_DIR]:
    os.makedirs(_dir, exist_ok=True)

# ─── Camera ────────────────────────────────────────────────────────
DEFAULT_CAMERA_SOURCE = 0      # 0 = primary webcam, or RTSP/HTTP URL / video file
CAMERA_WIDTH = 1280
CAMERA_HEIGHT = 720
CAMERA_BUFFER_SIZE = 1
CAMERA_FPS_TARGET = 30

# ─── Face Detection ────────────────────────────────────────────────
# Built-in OpenCV Haar cascades (always available offline)
FACE_CASCADE_PATH = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
FACE_CASCADE_ALT_PATH = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_alt2.xml")
EYE_CASCADE_PATH = os.path.join(cv2.data.haarcascades, "haarcascade_eye.xml")

# Optional deep learning face detector (YuNet ONNX) if downloaded
YUNET_MODEL_PATH = os.path.join(MODELS_DIR, "face_detection_yunet_2023mar.onnx")
FACE_LANDMARKER_MODEL_PATH = os.path.join(MODELS_DIR, "face_landmarker.task")

DETECTION_SCALE_FACTOR = 1.15   # Pyramid scale factor
DETECTION_MIN_NEIGHBORS = 5     # Higher = fewer false positives
DETECTION_MIN_SIZE = (50, 50)   # Minimum face bounding box in pixels
FACE_CROP_PADDING = 20          # Extra pixels around face for alignment & context
ALIGN_FACES = True              # Rotate face so eye line is horizontal

# ─── Face Recognition & Embeddings ─────────────────────────────────
TARGET_FACE_SIZE = (128, 128)   # Canonical normalized face crop size
DEFAULT_MATCH_THRESHOLD = 0.65  # Minimum similarity score (0.0 to 1.0) to declare a match
HIGH_CONFIDENCE_THRESHOLD = 0.78 # Minimum similarity score for high-confidence match
MAX_FACES_TO_PROCESS = 6        # Max faces to extract embeddings for per frame

# Optional deep learning face recognizer (SFace ONNX) if present
SFACE_MODEL_PATH = os.path.join(MODELS_DIR, "face_recognition_sface_2021dec.onnx")

# ─── Temporal Match Stabilization ──────────────────────────────────
STABILITY_WINDOW = 5            # Number of frames in sliding window
STABILITY_MIN_MATCHES = 3       # Minimum matches in window to confirm identity
ALERT_COOLDOWN = 4.0            # Seconds between audio alerts for the same person
TRACKER_IOU_THRESHOLD = 0.35    # IoU threshold for associating face boxes between frames

# ─── Snapshots ────────────────────────────────────────────────────
AUTO_SAVE_SNAPSHOTS = True      # Save image to snapshots/ upon confirmed match
MAX_SNAPSHOTS_SAVED = 100       # Cap on saved snapshots to prevent disk exhaustion
SNAPSHOT_COOLDOWN = 3.0         # Seconds between automatic snapshots

# ─── Text-to-Speech (TTS) ──────────────────────────────────────────
TTS_ENABLED = True
TTS_BACKEND = "pyttsx3"         # "pyttsx3" (offline) or "gtts" (online fallback)
TTS_LANGUAGE = "en"
TTS_RATE = 165                  # Words per minute
TTS_VOLUME = 0.95               # Volume level (0.0 - 1.0)

# ─── High-Tech UI Cyberpunk / Dark Palette ─────────────────────────
COLOR_BG_DARK = "#0a0e17"       # Deep Obsidian
COLOR_BG_CARD = "#121826"       # Deep Slate Blue Card
COLOR_BG_CARD_LIGHT = "#1a2236" # Card highlight / input bg
COLOR_BORDER = "#1f2b42"        # Border outline
COLOR_ACCENT = "#00e5ff"        # Neon Cyan
COLOR_ACCENT_HOVER = "#33ebff"  # Bright Cyan Hover
COLOR_SUCCESS = "#00e676"       # Neon Green (Match)
COLOR_SUCCESS_HOVER = "#2be986" # Green hover
COLOR_WARNING = "#ffb300"       # Neon Amber
COLOR_DANGER = "#ff3366"        # Crimson Red (No match / Unknown)
COLOR_DANGER_HOVER = "#ff4f7a"  # Red hover
COLOR_TEXT_PRIMARY = "#f0f4f8"  # Primary bright text
COLOR_TEXT_SECONDARY = "#8899aa"# Muted slate text
