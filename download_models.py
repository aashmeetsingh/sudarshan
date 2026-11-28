"""
Sudarshana — Model Downloader
Downloads MediaPipe Face Landmarker and OpenCV Zoo models for YuNet and SFace:
  1. face_detection_yunet_2023mar.onnx (~335 KB)
  2. face_recognition_sface_2021dec.onnx (~37.4 MB)
  3. face_landmarker.task (~3.6 MB)
Validates file integrity and integrates them into Sudarshana.
"""

import os
import hashlib
import sys
import time
import urllib.request
import ssl

MODELS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
os.makedirs(MODELS_DIR, exist_ok=True)

MODELS = [
    {
        "name": "MediaPipe Face Landmarker",
        "filename": "face_landmarker.task",
        "size_mb": 3.6,
        "sha256": "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff",
        "urls": [
            "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
            "https://huggingface.co/litert-community/MediaPipe-FaceLandmarker/resolve/main/face_landmarker.task",
        ],
    },
    {
        "name": "YuNet Face Detector (2023Mar)",
        "filename": "face_detection_yunet_2023mar.onnx",
        "size_mb": 0.35,
        "urls": [
            "https://raw.githubusercontent.com/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
            "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
            "https://huggingface.co/opencv/opencv_zoo/resolve/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        ],
    },
    {
        "name": "SFace Face Recognizer (2021Dec)",
        "filename": "face_recognition_sface_2021dec.onnx",
        "size_mb": 37.4,
        "urls": [
            "https://raw.githubusercontent.com/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
            "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
            "https://huggingface.co/opencv/opencv_zoo/resolve/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
        ],
    },
]


def matches_hash(path, expected_hash):
    if expected_hash is None:
        return True
    with open(path, "rb") as stream:
        return hashlib.sha256(stream.read()).hexdigest() == expected_hash


def download_file(urls, dest_path, expected_name, size_mb, sha256=None):
    if (os.path.isfile(dest_path) and os.path.getsize(dest_path) > 10000
            and matches_hash(dest_path, sha256)):
        actual_mb = os.path.getsize(dest_path) / (1024 * 1024)
        print(f"  [ALREADY PRESENT] {expected_name} ({actual_mb:.2f} MB)")
        return True

    temp_path = dest_path + ".tmp"
    if os.path.isfile(temp_path):
        try:
            os.remove(temp_path)
        except OSError:
            pass

    # Create unverified SSL context if standard cert verification issues arise on Windows
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SudarshanaModelDownloader/2.0",
    }

    last_error = None
    for url in urls:
        print(f"  Connecting to: {url} ...")
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, context=ctx, timeout=30) as response, open(temp_path, "wb") as out_file:
                total_size = response.length or int(response.headers.get("Content-Length", 0))
                downloaded = 0
                chunk_size = 64 * 1024  # 64 KB chunks
                start_time = time.time()

                while True:
                    chunk = response.read(chunk_size)
                    if not chunk:
                        break
                    out_file.write(chunk)
                    downloaded += len(chunk)

                    if total_size > 0:
                        percent = downloaded / total_size * 100
                        mb_done = downloaded / (1024 * 1024)
                        mb_tot = total_size / (1024 * 1024)
                        elapsed = time.time() - start_time
                        speed = (downloaded / (1024 * 1024)) / max(0.1, elapsed)
                        sys.stdout.write(f"\r    Downloading {mb_done:.1f} MB / {mb_tot:.1f} MB [{percent:.1f}%] @ {speed:.2f} MB/s ")
                    else:
                        mb_done = downloaded / (1024 * 1024)
                        sys.stdout.write(f"\r    Downloaded {mb_done:.1f} MB ")
                    sys.stdout.flush()

                print()

            # Verify downloaded file is not an HTML error page or empty
            file_size = os.path.getsize(temp_path)
            if file_size < 10000:
                with open(temp_path, "r", errors="ignore") as f:
                    content_head = f.read(200)
                if "<html" in content_head.lower() or "not found" in content_head.lower():
                    raise ValueError(f"Downloaded file appears to be an HTML error page ({content_head[:100]}...)")
                raise ValueError(f"Downloaded file too small: {file_size} bytes")

            if not matches_hash(temp_path, sha256):
                raise ValueError("Downloaded model failed SHA-256 verification")

            # Rename temp to destination
            if os.path.isfile(dest_path):
                os.remove(dest_path)
            os.rename(temp_path, dest_path)
            print(f"  [SUCCESS] Saved to: {dest_path} ({file_size / (1024 * 1024):.2f} MB)")
            return True

        except Exception as exc:
            print(f"    Failed from this source: {exc}")
            last_error = exc
            if os.path.isfile(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass

    print(f"  [ERROR] Could not download {expected_name} from any source: {last_error}")
    return False


def verify_models():
    print("\nVerifying models with OpenCV deep learning engine...")
    try:
        import cv2
    except ImportError:
        print("  [WARN] cv2 not installed in this Python environment. Cannot verify.")
        return

    yunet_path = os.path.join(MODELS_DIR, "face_detection_yunet_2023mar.onnx")
    sface_path = os.path.join(MODELS_DIR, "face_recognition_sface_2021dec.onnx")

    if os.path.isfile(yunet_path):
        try:
            detector = cv2.FaceDetectorYN.create(yunet_path, "", (320, 320))
            print("  [OK] YuNet FaceDetectorYN initialized successfully!")
        except Exception as exc:
            print(f"  [FAIL] YuNet initialization failed: {exc}")

    if os.path.isfile(sface_path):
        try:
            recognizer = cv2.FaceRecognizerSF.create(sface_path, "")
            print("  [OK] SFace FaceRecognizerSF initialized successfully!")
        except Exception as exc:
            print(f"  [FAIL] SFace initialization failed: {exc}")


def main():
    print("=" * 65)
    print("   👁️  SUDARSHANA — DEEP LEARNING MODEL INSTALLER")
    print("   Downloading MediaPipe Face Landmarker, YuNet, and SFace")
    print("=" * 65)
    print(f"Target Directory: {MODELS_DIR}\n")

    success_count = 0
    for m in MODELS:
        dest = os.path.join(MODELS_DIR, m["filename"])
        print(f"\n[Model: {m['name']}]")
        ok = download_file(m["urls"], dest, m["name"], m["size_mb"], m.get("sha256"))
        if ok:
            success_count += 1

    print("\n" + "=" * 65)
    print(f"Download complete: {success_count}/{len(MODELS)} models ready.")
    print("=" * 65)

    verify_models()


if __name__ == "__main__":
    main()
