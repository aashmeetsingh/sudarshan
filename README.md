# 👁️ Sudarshana — Real-Time Face Recognition & Biometric Target Matching System

**Sudarshana** is a high-performance computer vision system that accepts reference target image(s) of a person and matches them in real time against a live camera feed (webcam, RTSP stream, or video file).

Designed for fast edge performance with **zero mandatory external cloud dependencies**, it features an offline **Multi-Scale Spatial LBPH + HOG + Color Moments** hybrid biometric feature extractor with optional **OpenCV SFace / YuNet ONNX deep learning backends**, temporal match stabilization, automated match snapshots, audio alerts (TTS), and both a **modern Desktop GUI** and a **standalone OpenCV HUD CLI**.

---

## 🌟 Key Features

1. **Target Image Matching**:
   - Provide any photo of a target person via file upload or CLI `--target <path>`.
   - Automatic face detection and facial pose alignment (inter-pupillary eye alignment).
   - Generates persistent normalized biometric embeddings.
   - Live **"Snap from Feed"** button: instantly freeze and enroll a face directly from the webcam!
   - Support for multiple enrolled targets simultaneously.

2. **Real-Time Camera Pipeline**:
   - Multi-face tracking in real time (up to 30+ FPS on standard CPU).
   - Cyberpunk / Sudarshana targeting reticles and corner-bracket bounding boxes.
   - Dynamic color states:
     - 🟢 **Neon Green**: `[MATCH] Target Name (94%)`
     - 🟡 **Amber**: `[SCANNING]`
     - 🔴 **Crimson**: `[UNKNOWN] (32%)`

3. **Temporal Match Stabilization**:
   - Eliminates single-frame false alarms and jitter through a sliding-window voting filter.
   - Confirms an identity only when positive matches persist over multiple frames.

4. **Automated Audit Snapshots & TTS Voice Alerts**:
   - Background non-blocking Text-To-Speech: *"Target identified: [Name]"*.
   - Automatically saves timestamped match snapshots with HUD bounding boxes to `data/snapshots/`.

5. **Dual Interface**:
   - **Modern GUI (`gui_app.py`)**: Two-column dark-mode layout with live camera view, target profile card, real-time similarity meter, sensitivity slider, and chronological detection log.
   - **OpenCV CLI HUD (`main.py`)**: Lightweight, high-tech HUD overlay with picture-in-picture target thumbnail and hotkeys.

---

## 📂 Project Architecture

```
Sudarshana/
├── config.py           # Centralized configuration (thresholds, colors, paths, cascades)
├── engine.py           # Core decoupled engine (detect, align, extract, match, stabilize, TTS)
├── gui_app.py          # Desktop application (CustomTkinter / Tkinter)
├── main.py             # CLI entry point with OpenCV HUD
├── test.py             # Automated unit & integration test suite
├── requirements.txt    # Python dependencies
├── data/
│   ├── targets/        # Enrolled targets (metadata, embeddings, thumbnails)
│   └── snapshots/      # Saved match snapshots
└── models/             # (Optional) Drop SFace / YuNet ONNX models here
```

---

## 🚀 Quick Start

### 1. Requirements

Install dependencies:
```bash
pip install -r requirements.txt
```

*(Core dependencies: `opencv-python`, `numpy`, `Pillow`, `pyttsx3`, `customtkinter`)*

### 2. Run Automated Smoke Tests

Verify system integrity:
```bash
python test.py
```

---

## 🖥️ Usage

### Option A: Modern Desktop GUI

Launch the GUI application:
```bash
python gui_app.py
```

1. Click **"📁 Upload Photo"** to select a reference image of the person you want to identify, or type their name and click **"📸 Snap from Feed"**.
2. Click **"▶ Start Stream"** to begin real-time optical recognition.

To analyze a recording, click **Open Video**, select a file such as an MP4, then click **Start Stream**. The app applies the same detection and matching pipeline, keeps the recording's orientation, and stops when playback finishes. In the CLI, use `python main.py --camera "path/to/recording.mp4"`.

Recorded videos play at their source rate when decoding and display can keep up. Recognition samples up to 10 frames per second in the background and shows its latest result. Enable **Analyze every video frame** (CLI: `--analyze-every-frame`) for per-frame detection boxes and analysis. In that mode, playback can slow down.
3. Adjust the **Sensitivity Slider** (default 65%) to fine-tune matching strictness.
4. View real-time match percentage, audit log, and saved snapshots.

---

### Option B: High-Tech CLI / OpenCV Mode

Run with a target image from the terminal:
```bash
python main.py --target "path/to/person.jpg" --name "Alice"
```

Run with custom camera index or stream:
```bash
# Webcam 0 (default)
python main.py --target "path/to/person.jpg"

# RTSP IP Camera or Video File
python main.py --camera "rtsp://192.168.1.100:554/stream" --target "path/to/person.jpg"
```

#### CLI Keyboard Shortcuts:
| Key | Action |
|---|---|
| `q` or `ESC` | Exit system cleanly |
| `t` | Freeze & enroll current face in camera feed as a new target |
| `s` | Save manual snapshot of the current frame to `data/snapshots/` |
| `+` / `=` | Increase match threshold (+5%) |
| `-` | Decrease match threshold (-5%) |
| `c` | Clear all registered targets |
| `h` | Display help banner in console |

---

## ⚙️ Deep Learning Models & Extensibility

Both official OpenCV Zoo deep learning models are now installed in [models/](models/):
- **`face_detection_yunet_2023mar.onnx`** (227 KB): High-speed, lightweight deep neural network face detector.
- **`face_recognition_sface_2021dec.onnx`** (36.9 MB): High-accuracy deep facial embedding extractor.

### Downloading / Re-installing Models
To re-download or verify the models at any time, run:
```bash
# Python script
python download_models.py

# Or one-click batch launcher
.\download_models.bat
```

The system automatically detects when these ONNX models are present in `models/` and promotes the engine to deep learning recognition mode with Haar cascade as a zero-dependency fallback.

The app prefers MediaPipe Face Mesh via `models/face_landmarker.task`. Run `python download_models.py` to fetch the model and install MediaPipe from `requirements.txt`. YuNet and Haar cascades serve as fallbacks. SFace handles recognition when its model is available.

Tune parameters in [config.py](config.py):
- `DEFAULT_MATCH_THRESHOLD`: Matching sensitivity (default `0.65`).
- `ALERT_COOLDOWN`: Minimum seconds between audio alerts for the same person (default `4.0s`).
- `ALIGN_FACES`: Enables automated eye-based roll rotation alignment (`True`).
- `YUNET_MODEL_PATH`: Path to YuNet ONNX detector.
- `SFACE_MODEL_PATH`: Path to SFace ONNX recognizer.
