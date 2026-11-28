from pathlib import Path
from statistics import median, quantiles
from time import perf_counter

import cv2
import numpy as np
import onnxruntime as ort


root = Path(__file__).resolve().parents[1]
cv2.setNumThreads(1)
options = ort.SessionOptions()
options.intra_op_num_threads = 1
session = ort.InferenceSession(
    str(root / "models/scrfd_2.5g.onnx"), options, providers=["CPUExecutionProvider"]
)
input_name = session.get_inputs()[0].name
yunet = cv2.FaceDetectorYN.create(
    str(root / "models/face_detection_yunet_2023mar.onnx"), "", (640, 480), 0.6, 0.3, 6
)
assert len(session.get_outputs()) in (6, 9)
strides = (8, 16, 32)
centers = [
    np.repeat(np.indices((640 // stride, 640 // stride))[::-1]
              .transpose(1, 2, 0).reshape(-1, 2), 2, axis=0) * stride
    for stride in strides
]


def detect_yunet(frame):
    yunet.setInputSize(frame.shape[1::-1])
    return yunet.detect(frame)[1]


def detect_scrfd(frame):
    height, width = frame.shape[:2]
    scale = 640 / max(height, width)
    resized = cv2.resize(frame, (round(width * scale), round(height * scale)))
    canvas = np.zeros((640, 640, 3), dtype=np.uint8)
    canvas[:resized.shape[0], :resized.shape[1]] = resized
    blob = cv2.dnn.blobFromImage(canvas, 1 / 128, mean=(127.5,) * 3, swapRB=True)
    outputs = session.run(None, {input_name: blob})
    boxes, scores = [], []
    for index, (stride, anchors) in enumerate(zip(strides, centers)):
        confidence = outputs[index].reshape(-1)
        distance = outputs[index + 3].reshape(-1, 4) * stride
        keep = confidence >= 0.6
        origin, distance = anchors[keep], distance[keep]
        boxes.extend(np.column_stack((origin - distance[:, :2],
                                      distance[:, :2] + distance[:, 2:])) / scale)
        scores.extend(confidence[keep].tolist())
    indices = cv2.dnn.NMSBoxes(boxes, scores, 0.599999, 0.3)
    return indices[:6]


frames = [cv2.imread(str(path)) for path in sorted((root / "data/snapshots").glob("*.jpg"))]
frames = [frame for frame in frames if frame is not None]
assert frames, "No readable webcam snapshots"
print("Frames and dimensions:", len(frames), sorted({frame.shape[:2] for frame in frames}))
print("SCRFD outputs:", len(session.get_outputs()))
for name, detect in (("YuNet", detect_yunet), ("SCRFD", detect_scrfd)):
    for _ in range(5):
        detect(frames[0])
    times, counts = [], []
    for frame in frames:
        start = perf_counter()
        result = detect(frame)
        times.append((perf_counter() - start) * 1000)
        counts.append(0 if result is None else len(result))
    blank = detect(np.zeros_like(frames[0]))
    print(f"{name}: median {median(times):.1f} ms, p95 {quantiles(times, n=20)[-1]:.1f} ms; "
          f"any detection {sum(count > 0 for count in counts)}/{len(frames)}, "
          f"total boxes {sum(counts)}, blank boxes {0 if blank is None else len(blank)}")
