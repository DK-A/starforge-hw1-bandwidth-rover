"""
Standalone Raspberry Pi 5 ExecuTorch 1.5.1 INT8 Test (Headless — No HDMI Needed!)
Copies into ~/v2_et_test/ without touching your frozen V1 ~/rover_pi/ folder.

Run on Pi 5:
  python3 ~/v2_et_test/run_pi_et_bench.py --runs 30
  python3 ~/v2_et_test/run_pi_et_bench.py --camera 0 --runs 20
"""

import argparse
from pathlib import Path
import time

import numpy as np
import torch
from executorch.runtime import Runtime

LABELS = ["LEFT", "STRAIGHT", "RIGHT"]


def main():
    parser = argparse.ArgumentParser(description="Standalone Pi 5 ExecuTorch INT8 Benchmark")
    parser.add_argument("--model", default=str(Path(__file__).parent / "rover_nav_3cls_int8.pte"))
    parser.add_argument("--runs", type=int, default=30)
    parser.add_argument("--camera", default=None, help="Optional USB camera index (e.g. 0)")
    args = parser.parse_args()

    print(f"[Pi 5 ET] Loading {args.model} ...")
    t_load = time.perf_counter()
    method = Runtime.get().load_program(args.model).load_method("forward")
    print(f"[Pi 5 ET] Loaded in {(time.perf_counter()-t_load)*1000:.1f} ms")

    cap = None
    if args.camera is not None:
        import cv2
        cap = cv2.VideoCapture(int(args.camera), cv2.CAP_V4L2)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    # Warmup
    dummy = torch.randn(1, 3, 256, 256)
    for _ in range(3):
        method.execute([dummy])

    lats = []
    for i in range(args.runs):
        if cap is not None and cap.isOpened():
            import cv2
            ok, frame = cap.read()
            if not ok:
                continue
            rgb = cv2.cvtColor(cv2.resize(frame, (256, 256)), cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
            norm = (rgb - np.array([0.485, 0.456, 0.406], dtype=np.float32)) / np.array([0.229, 0.224, 0.225], dtype=np.float32)
            inp = torch.from_numpy(np.transpose(norm, (2, 0, 1))[np.newaxis, ...].copy())
        else:
            inp = dummy

        t0 = time.perf_counter()
        logits = method.execute([inp])[0].squeeze(0)
        lats.append((time.perf_counter() - t0) * 1000.0)
        if i % 5 == 0 or i == args.runs - 1:
            probs = torch.softmax(logits, dim=0)
            conf, idx = torch.max(probs, dim=0)
            print(f"  Frame {i+1:>2}/{args.runs}: {LABELS[int(idx)]:<8} ({float(conf)*100:4.1f}%) | {lats[-1]:.2f} ms")

    if cap is not None:
        cap.release()

    avg_ms = sum(lats) / len(lats)
    print(f"\n[DONE] Pi 5 ET INT8 Avg: {avg_ms:.2f} ms/frame ({1000.0/avg_ms:.1f} FPS) | Min: {min(lats):.2f} ms | Max: {max(lats):.2f} ms")


if __name__ == "__main__":
    main()
