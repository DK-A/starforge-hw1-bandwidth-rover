"""
Live Laptop Webcam Test for STARFORGE V2 ExecuTorch INT8 Model (rover_nav_3cls_int8.pte)
Run with .venv_et:
  .\\.venv_et\\Scripts\\python.exe scripts/test_v2_executorch_cam.py --camera 0
Press 'q' to quit.
"""

import argparse
from collections import Counter, deque
import time

import cv2
import numpy as np
import torch
from executorch.runtime import Runtime

LABELS = ["LEFT", "STRAIGHT", "RIGHT"]


def preprocess(frame_bgr: np.ndarray, img_size: int = 256) -> torch.Tensor:
    rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
    resized = cv2.resize(rgb, (img_size, img_size))
    arr = resized.astype(np.float32) / 255.0
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
    norm = (arr - mean) / std
    return torch.from_numpy(np.transpose(norm, (2, 0, 1))[np.newaxis, ...].copy())


def main():
    parser = argparse.ArgumentParser(description="Live ExecuTorch INT8 webcam test")
    parser.add_argument("--model", default="models/rover_nav_3cls_int8.pte")
    parser.add_argument("--camera", default="0")
    parser.add_argument("--img-size", type=int, default=256)
    parser.add_argument("--min-conf", type=float, default=0.55)
    args = parser.parse_args()

    print(f"[ET] Loading {args.model} ...")
    program = Runtime.get().load_program(args.model)
    method = program.load_method("forward")
    print("[ET] Model loaded! Press 'q' to quit.")

    src = int(args.camera) if args.camera.isdigit() else args.camera
    cap = cv2.VideoCapture(src)
    if not cap.isOpened():
        raise SystemExit(f"Could not open camera: {src}")

    history = deque(maxlen=5)
    while True:
        ret, frame = cap.read()
        if not ret:
            continue

        t0 = time.perf_counter()
        inp = preprocess(frame, args.img_size)
        logits = method.execute([inp])[0].squeeze(0)
        probs = torch.softmax(logits, dim=0).numpy()
        lat_ms = (time.perf_counter() - t0) * 1000.0

        idx = int(np.argmax(probs))
        conf = float(probs[idx])
        raw = LABELS[idx] if conf >= args.min_conf else "NO SAFE SUGGESTION"
        history.append(raw)
        suggestion = Counter(history).most_common(1)[0][0]

        vis = frame.copy()
        h, w = vis.shape[:2]
        cv2.rectangle(vis, (0, 0), (w, 46), (15, 23, 42), -1)
        color = (0, 220, 120) if suggestion != "NO SAFE SUGGESTION" else (0, 80, 255)
        arrow = "< " if suggestion == "LEFT" else ("> " if suggestion == "RIGHT" else ("^ " if suggestion == "STRAIGHT" else "! "))
        cv2.putText(vis, f"{arrow}{suggestion} ({conf*100:.0f}%)  |  ET INT8: {lat_ms:.1f} ms",
                    (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.72, color, 2)

        # Compact L / S / R probability bars at bottom
        for i, name in enumerate(LABELS):
            p = float(probs[i])
            y = h - 75 + i * 24
            cv2.putText(vis, f"{name[:1]}: {p*100:4.0f}%", (12, y + 14),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.52, (255, 255, 255), 1)
            cv2.rectangle(vis, (95, y + 2), (295, y + 16), (40, 50, 65), -1)
            bcol = (0, 220, 120) if i == idx and conf >= args.min_conf else (220, 160, 60)
            cv2.rectangle(vis, (95, y + 2), (95 + int(200 * p), y + 16), bcol, -1)

        cv2.imshow("STARFORGE V2 — ExecuTorch INT8 Live Test (Q=Quit)", vis)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
