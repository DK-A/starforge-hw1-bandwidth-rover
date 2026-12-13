"""
STARFORGE HW-1 (V2 Separate Module) — OpenCV Close-Obstacle Segment Detector
-----------------------------------------------------------------------------
Detects close objects directly ahead using OpenCV contour + edge + adaptive Lab
foreground segmentation across 3 driving segments: LEFT | STRAIGHT | RIGHT.

Weights LOWER (closer to the rover) pixels 2x higher than distant pixels so a
close object immediately triggers a clear avoidance suggestion:
  - Center blocked, Left clear   -> LEFT
  - Center blocked, Right clear  -> RIGHT
  - Center clear                 -> STRAIGHT
  - All 3 segments blocked       -> NO SAFE SUGGESTION

Standalone test:
  python rover_pi/v2_corridor_advisor.py --synthetic
  python rover_pi/v2_corridor_advisor.py --camera 0
"""

import argparse
from collections import Counter, deque
import time

import cv2
import numpy as np

CODE_MAP = {
    "STRAIGHT": 0,
    "LEFT": 1,
    "RIGHT": 2,
    "NO SAFE SUGGESTION": 3,
}


class CorridorAdvisor:
    """OpenCV close-obstacle detector with 3-segment safe-path guidance."""

    def __init__(self, blocked_thresh: float = 22.0, smooth_window: int = 3):
        self.blocked_thresh = blocked_thresh
        self._history: deque[str] = deque(maxlen=max(1, smooth_window))

    def _segment_score(self, obs_mask: np.ndarray, edge_mask: np.ndarray, weights: np.ndarray) -> float:
        """Proximity-weighted obstacle occupancy score (0–100%). Closer = higher weight."""
        w_sum = float(np.sum(weights)) + 1e-6
        obs_pct = (float(np.sum((obs_mask > 0) * weights)) / w_sum) * 100.0
        edge_pct = (float(np.sum((edge_mask > 0) * weights)) / w_sum) * 100.0
        return float(min(100.0, 0.70 * obs_pct + 0.30 * (edge_pct * 4.5)))

    def analyze(self, frame_bgr: np.ndarray) -> dict:
        t0 = time.perf_counter()
        h, w = frame_bgr.shape[:2]

        # Driving zone ahead of rover (ignore ceiling / upper wall)
        y_top = int(h * 0.42)
        y_bot = int(h * 0.94)
        roi = frame_bgr[y_top:y_bot, :]
        rh, rw = roi.shape[:2]

        # 1. Foreground object mask via Lab distance from immediate bottom floor strip
        #    (keeps moderate L weight so neutral grey/brown/black/white boxes still register!)
        floor_strip = frame_bgr[int(h * 0.90):int(h * 0.99), int(w * 0.30):int(w * 0.70)]
        lab_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2LAB).astype(np.float32)
        lab_floor = cv2.cvtColor(floor_strip, cv2.COLOR_BGR2LAB).astype(np.float32)
        floor_med = np.median(lab_floor, axis=(0, 1))
        d = lab_roi - floor_med
        dist = np.sqrt((0.60 * d[:, :, 0]) ** 2 + d[:, :, 1] ** 2 + d[:, :, 2] ** 2)

        # Binary obstacle mask + morphological cleanup (removes speckle/grout noise)
        obs_mask = (dist > 22.0).astype(np.uint8) * 255
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
        obs_mask = cv2.morphologyEx(obs_mask, cv2.MORPH_OPEN, kernel)
        obs_mask = cv2.morphologyEx(obs_mask, cv2.MORPH_CLOSE, kernel)

        # Keep only substantial contours (real objects, not dust/lines)
        clean_mask = np.zeros_like(obs_mask)
        contours, _ = cv2.findContours(obs_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        min_area = (rh * rw) * 0.012
        for cnt in contours:
            if cv2.contourArea(cnt) >= min_area:
                cv2.drawContours(clean_mask, [cnt], -1, 255, thickness=-1)

        # 2. Structural edge map (catches objects with similar color to the floor)
        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blurred, 55, 150)

        # 3. Vertical proximity weights: top (far) = 0.5, bottom (very close) = 2.0
        y_weights = np.linspace(0.5, 2.0, rh, dtype=np.float32)[:, None]

        # 4. Score 3 segments: LEFT | STRAIGHT | RIGHT
        t1, t2 = rw // 3, (2 * rw) // 3
        lanes = {
            "LEFT": self._segment_score(clean_mask[:, :t1], edges[:, :t1], y_weights),
            "STRAIGHT": self._segment_score(clean_mask[:, t1:t2], edges[:, t1:t2], y_weights),
            "RIGHT": self._segment_score(clean_mask[:, t2:], edges[:, t2:], y_weights),
        }

        # Clear decision rule:
        # - If center is open (< thresh), drive STRAIGHT
        # - If center is blocked, pick the clearer open side (LEFT or RIGHT)
        # - If all 3 segments exceed thresh, refuse to guess (NO SAFE SUGGESTION)
        if lanes["STRAIGHT"] < self.blocked_thresh:
            raw_suggestion = "STRAIGHT"
        else:
            side_best, side_score = min([("LEFT", lanes["LEFT"]), ("RIGHT", lanes["RIGHT"])], key=lambda kv: kv[1])
            raw_suggestion = side_best if side_score < self.blocked_thresh else "NO SAFE SUGGESTION"

        self._history.append(raw_suggestion)
        smoothed = Counter(self._history).most_common(1)[0][0]
        latency_ms = (time.perf_counter() - t0) * 1000.0

        return {
            "suggestion": smoothed,
            "code": CODE_MAP[smoothed],
            "raw": raw_suggestion,
            "clutter": {k: round(v, 1) for k, v in lanes.items()},
            "latency_ms": round(latency_ms, 2),
        }

    def draw_overlay(self, frame_bgr: np.ndarray, result: dict) -> np.ndarray:
        vis = frame_bgr.copy()
        h, w = vis.shape[:2]
        y_top, y_bot = int(h * 0.42), int(h * 0.94)
        t1, t2 = w // 3, (2 * w) // 3
        bounds = [("LEFT", 0, t1), ("STRAIGHT", t1, t2), ("RIGHT", t2, w)]

        for name, x1, x2 in bounds:
            score = result["clutter"][name]
            is_best = (result["suggestion"] == name)
            blocked = score >= self.blocked_thresh
            color = (0, 220, 100) if is_best else ((0, 60, 240) if blocked else (200, 200, 200))
            cv2.rectangle(vis, (x1 + 2, y_top), (x2 - 2, y_bot), color, 3 if is_best else 1)
            cv2.putText(vis, f"{name}: {score:.0f}%{' [BLK]' if blocked else ''}",
                        (x1 + 8, y_top + 26), cv2.FONT_HERSHEY_SIMPLEX, 0.52, color, 2)

        cv2.rectangle(vis, (0, 0), (w, 42), (15, 23, 42), -1)
        b_col = (0, 220, 120) if result["suggestion"] != "NO SAFE SUGGESTION" else (0, 80, 255)
        cv2.putText(vis, f"SAFE PATH: {result['suggestion']} ({result['latency_ms']:.1f} ms)",
                    (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.72, b_col, 2)
        return vis


def _make_synthetic_scene(scenario: str) -> np.ndarray:
    frame = np.full((480, 640, 3), 185, dtype=np.uint8)
    cv2.rectangle(frame, (0, 0), (640, 190), (120, 125, 130), -1)
    cv2.rectangle(frame, (0, 190), (640, 480), (170, 175, 180), -1)
    if scenario == "box_center":
        cv2.rectangle(frame, (220, 250), (420, 420), (60, 90, 130), -1)  # neutral box
    elif scenario == "box_left":
        cv2.rectangle(frame, (20, 240), (240, 420), (50, 80, 120), -1)
    elif scenario == "box_right":
        cv2.rectangle(frame, (400, 240), (620, 420), (50, 80, 120), -1)
    elif scenario == "center_and_left":
        cv2.rectangle(frame, (10, 240), (410, 420), (50, 80, 120), -1)
    elif scenario == "all_blocked":
        cv2.rectangle(frame, (10, 240), (630, 420), (50, 80, 120), -1)
    return frame


def main():
    parser = argparse.ArgumentParser(description="V2 OpenCV Close-Obstacle Segment Detector")
    parser.add_argument("--camera", default=None)
    parser.add_argument("--synthetic", action="store_true")
    args = parser.parse_args()

    if args.synthetic or args.camera is None:
        print("=== V2 OpenCV Close-Obstacle Detector — 6-Scenario Self-Test ===")
        for sc in ["clear", "box_left", "box_right", "box_center", "center_and_left", "all_blocked"]:
            adv = CorridorAdvisor()
            res = adv.analyze(_make_synthetic_scene(sc))
            print(f"{sc:>16} -> {res['suggestion']:<19} | clutter={res['clutter']} | {res['latency_ms']:.2f} ms")
        return

    src = int(args.camera) if args.camera.isdigit() else args.camera
    cap = cv2.VideoCapture(src)
    adv = CorridorAdvisor()
    print("[V2] Press 'q' to quit preview.")
    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break
        res = adv.analyze(frame)
        cv2.imshow("STARFORGE V2 OpenCV Close-Obstacle Detector", adv.draw_overlay(frame, res))
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
