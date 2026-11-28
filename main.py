"""
Sudarshana — CLI Entry Point
Real-time Face Recognition & Target Matching in a high-tech OpenCV HUD window.
Can be run with no GUI dependencies.
Usage:
    python main.py --target path/to/person.jpg --name "John Doe"
    python main.py --camera 0
"""

import cv2
import sys
import logging
import argparse
import time
import os
from engine import FaceEngine
from config import (
    DEFAULT_CAMERA_SOURCE,
    DEFAULT_MATCH_THRESHOLD,
    WINDOW_TITLE,
    SNAPSHOTS_DIR,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s │ %(levelname)-7s │ %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("sudarshana-cli")


def print_banner():
    banner = r"""
  ╔══════════════════════════════════════════════════════════════╗
  ║    👁️   G O D ' S   E Y E   //   F A C E   R E C O G         ║
  ║         Real-Time Biometric Target Matching System           ║
  ╠══════════════════════════════════════════════════════════════╣
  ║  [KEYBINDS]                                                  ║
  ║    ESC / q  : Exit System                                    ║
  ║    t        : Capture current camera face as new Target      ║
  ║    s        : Save manual snapshot                           ║
  ║    + / =    : Increase match threshold (+5%)                 ║
  ║    -        : Decrease match threshold (-5%)                 ║
  ║    c        : Clear all registered targets                   ║
  ║    h        : Display this help message                      ║
  ╚══════════════════════════════════════════════════════════════╝
    """
    print(banner)


def main():
    parser = argparse.ArgumentParser(
        description="Sudarshana — Real-time Face Recognition & Target Matching",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--target", type=str, default=None,
        help="Path to reference face image to enroll and match",
    )
    parser.add_argument(
        "--name", type=str, default=None,
        help="Name of the target person (defaults to image file name)",
    )
    parser.add_argument(
        "--camera", type=str, default=str(DEFAULT_CAMERA_SOURCE),
        help="Camera index (e.g. 0, 1) or video stream URL / file path",
    )
    parser.add_argument(
        "--threshold", type=float, default=DEFAULT_MATCH_THRESHOLD,
        help="Matching similarity threshold (0.0 to 1.0)",
    )
    parser.add_argument(
        "--analyze-every-frame", action="store_true",
        help="Analyze every frame of a video file, allowing playback to slow down",
    )
    parser.add_argument(
        "--no-tts", action="store_true",
        help="Disable audio voice alerts (Text-To-Speech)",
    )
    parser.add_argument(
        "--list-targets", action="store_true",
        help="List all enrolled targets in the database and exit",
    )
    parser.add_argument(
        "--clear-targets", action="store_true",
        help="Delete all enrolled targets from database and exit",
    )

    args = parser.parse_args()

    # Resolve camera source (int vs URL string)
    try:
        camera_source = int(args.camera)
    except ValueError:
        camera_source = args.camera

    # Initialize Engine
    engine = FaceEngine(
        camera_source=camera_source,
        match_threshold=args.threshold,
        enable_tts=not args.no_tts,
        analyze_every_frame=args.analyze_every_frame,
    )

    # Handle one-off CLI flags
    if args.list_targets:
        targets = engine.database.targets
        print(f"\n[Enrolled Targets] Total: {len(targets)}")
        for i, t in enumerate(targets, 1):
            print(f"  {i}. {t.name:<20} (ID: {t.id}, enrolled: {time.ctime(t.created_at)})")
        return

    if args.clear_targets:
        count = len(engine.database.targets)
        engine.clear_targets()
        print(f"[OK] Cleared {count} enrolled targets.")
        return

    # Enroll initial target if provided via CLI
    if args.target:
        if not os.path.isfile(args.target):
            logger.error("Target image file not found: %s", args.target)
            sys.exit(1)

        target_name = args.name
        if not target_name:
            # Use filename without extension
            target_name = os.path.splitext(os.path.basename(args.target))[0].replace("_", " ").title()

        try:
            target = engine.add_target(target_name, args.target)
            logger.info("Successfully enrolled target: %s (ID: %s)", target.name, target.id)
        except Exception as exc:
            logger.error("Failed to enroll target image: %s", exc)
            sys.exit(1)

    print_banner()

    # Start camera capture & recognition
    try:
        engine.start()
    except Exception as exc:
        logger.error("Failed to start camera: %s", exc)
        sys.exit(1)

    window_name = WINDOW_TITLE
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(window_name, 1100, 680)

    try:
        while engine.state.is_running:
            frame = engine.grab_frame()
            if frame is not None:
                cv2.imshow(window_name, frame)

            key = cv2.waitKey(1) & 0xFF
            if key in (27, ord("q")):  # ESC or q
                logger.info("Exit command received. Shutting down...")
                break

            elif key == ord("t"):  # Enroll current face from camera
                logger.info("Attempting to capture face from camera...")
                target_name = f"Subject-{int(time.time()) % 10000}"
                enrolled = engine.enroll_from_current_frame(target_name)
                if enrolled:
                    logger.info("Enrolled face from camera as: %s", enrolled.name)
                else:
                    logger.warning("No face detected in frame to enroll.")

            elif key == ord("s"):  # Manual snapshot
                frame = engine.grab_frame()
                if frame is not None:
                    snap_name = f"manual_snap_{int(time.time())}.jpg"
                    snap_path = os.path.join(SNAPSHOTS_DIR, snap_name)
                    cv2.imwrite(snap_path, frame)
                    logger.info("Saved manual snapshot: %s", snap_path)

            elif key in (ord("+"), ord("=")):  # Increase threshold
                engine.match_threshold = min(0.95, round(engine.match_threshold + 0.05, 2))
                engine.state.match_threshold = engine.match_threshold
                logger.info("Threshold increased to: %.0f%%", engine.match_threshold * 100)

            elif key == ord("-"):  # Decrease threshold
                engine.match_threshold = max(0.40, round(engine.match_threshold - 0.05, 2))
                engine.state.match_threshold = engine.match_threshold
                logger.info("Threshold decreased to: %.0f%%", engine.match_threshold * 100)

            elif key == ord("c"):  # Clear targets
                engine.clear_targets()
                logger.info("All registered targets cleared.")

            elif key == ord("h"):  # Help
                print_banner()

    except KeyboardInterrupt:
        logger.info("Interrupted by user.")
    finally:
        engine.stop()
        cv2.destroyAllWindows()
        logger.info("Sudarshana shutdown complete.")


if __name__ == "__main__":
    main()
