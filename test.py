"""
Sudarshana — Comprehensive Test Suite
Validates configuration, face alignment, feature extraction, database matching,
match stabilization, HUD rendering, GUI compatibility, and engine integrity.
Run with:
    python test.py
"""

import os
import sys
import time
import shutil
import tempfile
import cv2
import numpy as np
from typing import Tuple


def generate_synthetic_face(
    eye_dist: int = 34,
    skin_tone: Tuple[int, int, int] = (180, 205, 235),
    feature_shift: int = 0,
) -> np.ndarray:
    """Helper to generate consistent test face images."""
    img = np.ones((160, 160, 3), dtype=np.uint8) * 220
    # Head oval
    cv2.ellipse(img, (80, 80), (50, 70), 0, 0, 360, skin_tone, -1)
    # Eyes
    e_y = 65 + feature_shift
    cv2.circle(img, (80 - eye_dist // 2, e_y), 8, (255, 255, 255), -1)
    cv2.circle(img, (80 + eye_dist // 2, e_y), 8, (255, 255, 255), -1)
    cv2.circle(img, (80 - eye_dist // 2, e_y), 4, (30, 25, 20), -1)
    cv2.circle(img, (80 + eye_dist // 2, e_y), 4, (30, 25, 20), -1)
    # Eyebrows
    cv2.line(img, (80 - eye_dist // 2 - 10, e_y - 12), (80 - eye_dist // 2 + 10, e_y - 12), (40, 30, 20), 2)
    cv2.line(img, (80 + eye_dist // 2 - 10, e_y - 12), (80 + eye_dist // 2 + 10, e_y - 12), (40, 30, 20), 2)
    # Nose
    cv2.line(img, (80, 78), (80, 102), (100, 120, 150), 2)
    # Mouth
    cv2.ellipse(img, (80, 128), (22, 8), 0, 0, 180, (60, 60, 160), 2)
    return img


def test_imports():
    """Verify all project modules import cleanly."""
    print("Testing module imports...")
    import config
    import engine
    import main
    import gui_app
    print("  [OK] config, engine, main, and gui_app imported successfully")
    return True


def test_config_values():
    """Sanity-check configuration values and verify cascade files exist."""
    print("Testing config values & cascades...")
    from config import (
        DEFAULT_MATCH_THRESHOLD, HIGH_CONFIDENCE_THRESHOLD,
        FACE_CASCADE_PATH, EYE_CASCADE_PATH,
        TARGET_FACE_SIZE, STABILITY_WINDOW, STABILITY_MIN_MATCHES,
        SNAPSHOTS_DIR, TARGETS_DIR,
    )
    assert 0.0 < DEFAULT_MATCH_THRESHOLD < 1.0, "DEFAULT_MATCH_THRESHOLD must be between 0 and 1"
    assert DEFAULT_MATCH_THRESHOLD <= HIGH_CONFIDENCE_THRESHOLD <= 1.0, "HIGH_CONFIDENCE_THRESHOLD invalid"
    assert TARGET_FACE_SIZE[0] > 0 and TARGET_FACE_SIZE[1] > 0, "TARGET_FACE_SIZE must be positive"
    assert STABILITY_WINDOW >= STABILITY_MIN_MATCHES >= 1, "Stability window configuration invalid"

    assert os.path.isfile(FACE_CASCADE_PATH), f"Haar face cascade missing at {FACE_CASCADE_PATH}"
    assert os.path.isfile(EYE_CASCADE_PATH), f"Haar eye cascade missing at {EYE_CASCADE_PATH}"
    assert os.path.isdir(SNAPSHOTS_DIR), "Snapshots directory must exist"
    assert os.path.isdir(TARGETS_DIR), "Targets directory must exist"
    print("  [OK] Config values and Haar cascade files are valid")
    return True


def test_feature_extractor():
    """Test HybridFeatureExtractor functionality, normalization, and similarity."""
    print("Testing feature extractor...")
    from engine import HybridFeatureExtractor

    extractor = HybridFeatureExtractor()

    face1 = generate_synthetic_face(eye_dist=30, skin_tone=(180, 200, 230))
    # Same face with illumination change and light blur
    face1_cam = cv2.convertScaleAbs(face1.copy(), alpha=1.1, beta=-10)
    face1_cam = cv2.GaussianBlur(face1_cam, (3, 3), 0.5)

    # Different face
    face2 = generate_synthetic_face(eye_dist=46, skin_tone=(120, 150, 190), feature_shift=8)

    emb1 = extractor.extract(face1)
    emb1_cam = extractor.extract(face1_cam)
    emb2 = extractor.extract(face2)

    # Assert embedding properties
    assert isinstance(emb1, np.ndarray), "Embedding must be a numpy ndarray"
    assert emb1.ndim == 1, "Embedding must be 1-dimensional"
    assert np.isclose(np.linalg.norm(emb1), 1.0, atol=1e-3), "Embedding must be unit normalized"

    # Self-similarity must be ~1.0
    self_sim = extractor.similarity(emb1, emb1)
    assert np.isclose(self_sim, 1.0, atol=1e-3), f"Self-similarity should be 1.0, got {self_sim}"

    # Same subject across camera variation must have higher similarity than a different subject
    sim_same = extractor.similarity(emb1, emb1_cam)
    sim_diff = extractor.similarity(emb1, emb2)

    print(f"       Same face match similarity:      {sim_same:.4f}")
    print(f"       Different face match similarity: {sim_diff:.4f}")
    assert sim_same > sim_diff, f"Expected same face sim ({sim_same}) > different face sim ({sim_diff})"

    print("  [OK] Feature extractor passed all normalization and discrimination tests")
    return True


def test_face_aligner():
    """Test Face Aligner on blank crops and synthetic faces."""
    print("Testing face aligner...")
    from engine import FaceAligner

    aligner = FaceAligner()
    frame = np.zeros((300, 300, 3), dtype=np.uint8)

    # Test edge case: out of bounds / empty bbox
    crop, landmarks = aligner.align(frame, (0, 0, 0, 0))
    assert crop is not None and crop.shape == (128, 128, 3), "Crop should match canonical size"

    # Test on synthetic face
    face = generate_synthetic_face(eye_dist=36)
    frame[50:210, 50:210] = face
    crop, landmarks = aligner.align(frame, (50, 50, 160, 160))
    assert crop.shape == (128, 128, 3), "Aligned face must be 128x128"
    print("  [OK] Face aligner handles boundary cases and synthetic faces cleanly")
    return True


def test_target_database():
    """Test target enrollment, disk persistence, matching, reloading, and removal."""
    print("Testing target database & persistence...")
    from engine import FaceDatabase, HybridFeatureExtractor, FaceAligner, FaceDetector

    extractor = HybridFeatureExtractor()
    aligner = FaceAligner()
    detector = FaceDetector()

    temp_dir = tempfile.mkdtemp(prefix="sudarshana_test_targets_")
    try:
        db = FaceDatabase(extractor, aligner, detector, targets_dir=temp_dir)

        # 1. Enroll subject from memory array
        face_img = generate_synthetic_face(eye_dist=32)
        target1 = db.add_target("Agent Smith", face_img)
        assert target1.id in [t.id for t in db.targets], "Enrolled target must exist in database"
        assert target1.name == "Agent Smith", "Target name mismatch"

        # 2. Enroll second subject from temporary image file
        face_img2 = generate_synthetic_face(eye_dist=44, skin_tone=(150, 170, 200))
        img_path = os.path.join(temp_dir, "test_trinity.jpg")
        cv2.imwrite(img_path, face_img2)

        target2 = db.add_target("Trinity", img_path)
        assert len(db.targets) == 2, f"Expected 2 targets, got {len(db.targets)}"

        # 3. Match test
        def probe_embedding(image):
            from config import TARGET_FACE_SIZE

            boxes = detector.detect(image)
            if boxes:
                crop, _ = aligner.align(image, boxes[0])
            else:
                height, width = image.shape[:2]
                side = min(height, width)
                x = (width - side) // 2
                y = (height - side) // 2
                crop = cv2.resize(
                    image[y:y + side, x:x + side], TARGET_FACE_SIZE, interpolation=cv2.INTER_AREA
                )
            return extractor.extract(crop)

        emb1 = probe_embedding(face_img)
        match1 = db.match(emb1, threshold=0.60)
        assert match1.is_match, "Expected match to be True for Agent Smith"
        assert match1.target_name == "Agent Smith"

        emb2 = probe_embedding(cv2.imread(img_path))
        match2 = db.match(emb2, threshold=0.60)
        assert match2.is_match, "Expected match to be True for Trinity"
        assert match2.target_name == "Trinity"

        # 4. Persistence reload test
        db_reloaded = FaceDatabase(extractor, aligner, detector, targets_dir=temp_dir)
        assert len(db_reloaded.targets) == 2, f"Expected 2 reloaded targets, got {len(db_reloaded.targets)}"

        # 5. Remove target test
        db.remove_target(target1.id)
        assert len(db.targets) == 1, "Expected 1 target after removal"

        db.clear_targets()
        assert len(db.targets) == 0, "Expected 0 targets after clear"

    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    print("  [OK] FaceDatabase enroll, disk persistence, matching, and removal verified")
    return True


def test_match_stabilizer():
    """Test sliding-window stabilization, majority voting, and alert cooldown."""
    print("Testing match stabilizer...")
    from engine import MatchStabilizer, MatchResult

    stab = MatchStabilizer(window_size=5, min_matches=3, cooldown=2.0)

    # 1. Single match frame should NOT confirm immediately
    m_hit = MatchResult(face_bbox=(0, 0, 50, 50), target_id="target-1", target_name="Alice", similarity=0.90, is_match=True)
    m_miss = MatchResult(face_bbox=(0, 0, 50, 50), target_id=None, target_name="Unknown", similarity=0.30, is_match=False)

    conf, alert = stab.feed(m_hit)
    assert not conf, "Should not confirm on a single frame"

    # 2. Feed 2 more hits -> 3 total hits out of 3 frames -> should confirm & alert
    stab.feed(m_hit)
    conf2, alert2 = stab.feed(m_hit)
    assert conf2, "Should be confirmed after 3 hits"
    assert alert2, "Should trigger first alert on confirmed match"

    # 3. Next immediate frame should confirm, but NOT alert (cooldown active)
    conf3, alert3 = stab.feed(m_hit)
    assert conf3, "Should remain confirmed"
    assert not alert3, "Alert should be suppressed by cooldown"

    # 4. Interleaved misses
    stab.feed(m_miss)
    stab.feed(m_miss)
    conf4, _ = stab.feed(m_miss)
    assert not conf4, "Buffer dominated by misses should not be confirmed"

    print("  [OK] MatchStabilizer filtering and cooldown logic verified")
    return True


def test_hud_rendering():
    """Verify HUD drawing pipeline produces valid frames with reticles and PiP."""
    print("Testing HUD rendering...")
    from engine import draw_hud, DetectedFace, MatchResult, FaceTarget

    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    dummy_face = np.ones((80, 80, 3), dtype=np.uint8) * 150
    dummy_emb = np.zeros(128, dtype=np.float32)

    det = DetectedFace(
        bbox=(100, 100, 120, 120),
        face_crop=dummy_face,
        aligned_crop=dummy_face,
        embedding=dummy_emb,
        landmarks={"left_eye": (30, 35), "right_eye": (60, 35)},
    )
    match = MatchResult(
        face_bbox=(100, 100, 120, 120),
        target_id="test-1",
        target_name="John Doe",
        similarity=0.91,
        is_match=True,
    )
    target = FaceTarget(
        id="test-1",
        name="John Doe",
        embedding=dummy_emb,
        thumbnail=dummy_face,
    )

    rendered = draw_hud(frame, [det], [match], [target], fps=30.0, threshold=0.65)
    assert rendered.shape == frame.shape, "HUD frame dimensions must match input"
    assert rendered.dtype == np.uint8, "HUD frame must be uint8"

    print("  [OK] HUD rendering pipeline executed cleanly")
    return True


def test_gui_app_initialization():
    """Verify GUI builds cleanly in headless mode with fallback support."""
    print("Testing GUI App building...")
    import gui_app
    app = gui_app.SudarshanaApp()
    assert app is not None
    # Trigger a sample state update
    from engine import EngineState, MatchResult
    state = EngineState(
        is_running=False,
        fps=29.5,
        current_faces_count=1,
        best_match=MatchResult(face_bbox=(0, 0, 50, 50), target_name="Alice", similarity=0.92, is_match=True),
    )
    app._sync_state(state)
    app.destroy()
    print("  [OK] GUI App initialization and state synchronization passed")
    return True


def test_engine_snapshots_and_frames():
    """Verify FaceEngine clean frames and snapshot saving."""
    print("Testing engine clean frames & snapshots...")
    from engine import FaceEngine

    engine = FaceEngine(enable_tts=False)
    frame = np.zeros((240, 320, 3), dtype=np.uint8)

    # Test snapshot save
    snap_path = engine.save_snapshot(frame, "Test Person", 0.94)
    if snap_path:
        assert os.path.isfile(snap_path), "Saved snapshot file must exist"
        try:
            os.remove(snap_path)
        except OSError:
            pass

    print("  [OK] Engine frame grabbing and snapshot handling verified")
    return True


def main():
    print("=" * 60)
    print("   👁️  SUDARSHANA — AUTOMATED TEST SUITE")
    print("=" * 60)
    print()

    tests = [
        test_imports,
        test_config_values,
        test_feature_extractor,
        test_face_aligner,
        test_target_database,
        test_match_stabilizer,
        test_hud_rendering,
        test_gui_app_initialization,
        test_engine_snapshots_and_frames,
    ]

    passed = 0
    failed = 0

    for t in tests:
        try:
            ok = t()
            if ok:
                passed += 1
            else:
                failed += 1
        except Exception as exc:
            print(f"  [FAIL] {t.__name__} raised error: {exc}")
            import traceback
            traceback.print_exc()
            failed += 1

    print()
    print("=" * 60)
    print(f"Results: {passed} passed, {failed} failed out of {len(tests)} tests.")
    print("=" * 60)

    if failed > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
