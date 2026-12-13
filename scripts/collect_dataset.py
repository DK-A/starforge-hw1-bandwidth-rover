"""
Fast 4-Class Rover Dataset Collector (Works on Laptop Webcam or Pi Camera)
--------------------------------------------------------------------------
Creates data/course/{0_left,1_straight,2_right,3_blocked}/ and saves frames
while you hold/press a key:
  1 or A -> 0_left      (Center/Right blocked, LEFT clear)
  2 or W -> 1_straight  (Center clear / empty floor hard-negatives)
  3 or D -> 2_right     (Center/Left blocked, RIGHT clear)
  4 or S -> 3_blocked   (Wall / obstacle < 35-40 cm ahead)
  M      -> Toggle auto-mirroring (saves flipped 0_left <-> 2_right too!)
  Q      -> Quit

Usage:
  python scripts/collect_dataset.py --camera 0
"""

import argparse
from pathlib import Path
import time
import cv2

CLASSES = {
    "0_left":     [ord("1"), ord("a")],
    "1_straight": [ord("2"), ord("w")],
    "2_right":    [ord("3"), ord("d")],
    "3_blocked":  [ord("4"), ord("s")],
}


def main():
    parser = argparse.ArgumentParser(description="STARFORGE 4-Class Dataset Collector")
    parser.add_argument("--camera", default="0", help="Camera index or video path")
    parser.add_argument("--out", default="data/course", help="Output dataset root directory")
    parser.add_argument("--cooldown", type=float, default=0.18, help="Min seconds between saves")
    args = parser.parse_args()

    root = Path(args.out)
    counts = {}
    for cls in CLASSES:
        (root / cls).mkdir(parents=True, exist_ok=True)
        counts[cls] = len(list((root / cls).glob("*.jpg")))

    src = int(args.camera) if args.camera.isdigit() else args.camera
    cap = cv2.VideoCapture(src)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    if not cap.isOpened():
        raise SystemExit(f"Could not open camera: {src}")

    mirror_lr = True
    last_save = 0.0
    print("[COLLECT] Keys: 1/A=LEFT | 2/W=STRAIGHT | 3/D=RIGHT | 4/S=BLOCKED | M=mirror L/R | Q=quit")

    while True:
        ret, frame = cap.read()
        if not ret:
            continue

        vis = frame.copy()
        cv2.rectangle(vis, (0, 0), (640, 38), (15, 23, 42), -1)
        hud = f"L:{counts['0_left']}  S:{counts['1_straight']}  R:{counts['2_right']}  BLK:{counts['3_blocked']}  | Mirror:{'ON' if mirror_lr else 'OFF'}"
        cv2.putText(vis, hud, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        cv2.imshow("STARFORGE Dataset Collector (Q=Quit)", vis)

        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            break
        if key == ord("m"):
            mirror_lr = not mirror_lr
            continue

        now = time.monotonic()
        if now - last_save < args.cooldown:
            continue

        for cls, keys in CLASSES.items():
            if key in keys:
                ts = int(time.time() * 1000)
                cv2.imwrite(str(root / cls / f"{cls}_{ts}.jpg"), frame)
                counts[cls] += 1
                if mirror_lr and cls == "0_left":
                    cv2.imwrite(str(root / "2_right" / f"2_right_flip_{ts}.jpg"), cv2.flip(frame, 1))
                    counts["2_right"] += 1
                elif mirror_lr and cls == "2_right":
                    cv2.imwrite(str(root / "0_left" / f"0_left_flip_{ts}.jpg"), cv2.flip(frame, 1))
                    counts["0_left"] += 1
                last_save = now
                break

    cap.release()
    cv2.destroyAllWindows()
    print(f"[DONE] Saved dataset in {root}: {counts}")


if __name__ == "__main__":
    main()
