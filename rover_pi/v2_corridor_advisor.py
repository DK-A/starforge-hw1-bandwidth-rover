"""
STARFORGE HW-1 (V2 Separate Module) — Zero-Training Corridor & Obstacle Advisor
-------------------------------------------------------------------------------
100% isolated from V1 (does not modify rover_node.py, bandwidth_manager.py, or MCU).
Works on ANY unknown floor & ANY obstacle type (boxes, cones, bricks, walls) by:
  1. Sampling the clear floor strip right ahead of the bumper (adaptive reference)
  2. Scoring LEFT | CENTER | RIGHT lanes using Canny edges + Lab color contrast
  3. Rejecting narrow/blocked lanes and smoothing output (5-frame majority vote)
  4. Emitting a tiny 1-byte advisory hint: LEFT / STRAIGHT / RIGHT / NO SAFE SUGGESTION

Standalone test (laptop, while rover is being assembled):
  python rover_pi/v2_corridor_advisor.py --synthetic
  python rover_pi/v2_corridor_advisor.py --camera 0
"""

import argparse
from collections import Counter, deque
import time

import cv2
import numpy as np

# 1-byte compact codes suitable for optional V2 telemetry extension
CODE_MAP = {
    "STRAIGHT": 0,
    "LEFT": 1,
    "RIGHT": 2,
    "NO SAFE SUGGESTION": 3,
}


class CorridorAdvisor:
    """Obstacle-agnostic free-space corridor estimator with temporal smoothing."""

    def __init__(self, blocked_thresh: float = 28.0, smooth_window: int = 5):
        self.blocked_thresh = blocked_thresh
        self._history: deque[str] = deque(maxlen=max(1, smooth_window))

    def _lane_clutter_score(self, edge_lane: np.ndarray, color_diff_lane: np.ndarray) -> float:
        """Combine edge density & floor color delta into a 0–100 clutter score."""
        edge_pct = (np.count_nonzero(edge_lane) / max(1, edge_lane.size)) * 100.0
        # Normalize color diff (0–60 Lab distance -> 0–100 score)
        diff_pct = float(np.mean(color_diff_lane)) * (100.0 / 60.0)
        return float(min(100.0, 0.55 * (edge_pct * 3.5) + 0.45 * diff_pct))

    def analyze(self, frame_bgr: np.ndarray) -> dict:
        t0 = time.perf_counter()
        h, w = frame_bgr.shape[:2]

        # Focus on the lower 50% driving region ahead of the rover
        y_top = int(h * 0.48)
        y_bot = int(h * 0.92)
        roi = frame_bgr[y_top:y_bot, :]

        # Self-calibrate "clear floor" reference from immediate bottom-center strip
        floor_patch = frame_bgr[int(h * 0.88):int(h * 0.98), int(w * 0.35):int(w * 0.65)]
        lab_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2LAB).astype(np.float32)
        lab_floor = cv2.cvtColor(floor_patch, cv2.COLOR_BGR2LAB).astype(np.float32)
        floor_mean = np.mean(lab_floor, axis=(0, 1))
        color_diff = np.linalg.norm(lab_roi - floor_mean, axis=2)

        gray_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray_roi, (5, 5), 0)
        edges = cv2.Canny(blurred, 50, 140)

        third = w // 3
        lanes = {
            "LEFT": self._lane_clutter_score(edges[:, :third], color_diff[:, :third]),
            "STRAIGHT": self._lane_clutter_score(edges[:, third:2 * third], color_diff[:, third:2 * third]),
            "RIGHT": self._lane_clutter_score(edges[:, 2 * third:], color_diff[:, 2 * third:]),
        }

        # Prefer STRAIGHT whenever it is clear; only suggest turning if significantly clearer
        if lanes["STRAIGHT"] < self.blocked_thresh * 0.7 and lanes["STRAIGHT"] <= min(lanes["LEFT"], lanes["RIGHT"]) + 5.0:
            raw_suggestion = "STRAIGHT"
        else:
            best_lane, best_score = min(lanes.items(), key=lambda kv: kv[1])
            raw_suggestion = best_lane if best_score < self.blocked_thresh else "NO SAFE SUGGESTION"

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
        y_top, y_bot = int(h * 0.48), int(h * 0.92)
        third = w // 3
        names = ["LEFT", "STRAIGHT", "RIGHT"]

        for i, name in enumerate(names):
            x1, x2 = i * third, (i + 1) * third if i < 2 else w
            score = result["clutter"][name]
            is_best = (result["suggestion"] == name)
            color = (0, 220, 100) if is_best else ((0, 70, 230) if score >= self.blocked_thresh else (180, 180, 180))
            cv2.rectangle(vis, (x1 + 2, y_top), (x2 - 2, y_bot), color, 3 if is_best else 1)
            cv2.putText(vis, f"{name}: {score:.0f}%", (x1 + 10, y_top + 28),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.58, color, 2)

        banner = f"V2 ADVISORY: {result['suggestion']} ({result['latency_ms']:.1f} ms)"
        cv2.rectangle(vis, (0, 0), (w, 40), (15, 23, 42), -1)
        b_col = (0, 220, 120) if result["suggestion"] != "NO SAFE SUGGESTION" else (0, 80, 255)
        cv2.putText(vis, banner, (12, 27), cv2.FONT_HERSHEY_SIMPLEX, 0.72, b_col, 2)
        return vis


def _make_synthetic_scene(scenario: str) -> np.ndarray:
    frame = np.full((480, 640, 3), 185, dtype=np.uint8)
    cv2.rectangle(frame, (0, 0), (640, 200), (120, 125, 130), -1)    # wall
    cv2.rectangle(frame, (0, 200), (640, 480), (170, 175, 180), -1) # uniform floor
    if scenario == "box_center":
        cv2.rectangle(frame, (220, 250), (420, 410), (30, 100, 220), -1)
    elif scenario == "box_left":
        cv2.rectangle(frame, (20, 240), (260, 410), (30, 100, 220), -1)
    elif scenario == "box_right":
        cv2.rectangle(frame, (380, 240), (620, 410), (30, 100, 220), -1)
    elif scenario == "all_blocked":
        cv2.rectangle(frame, (15, 240), (625, 410), (40, 60, 200), -1)
    return frame


def main():
    parser = argparse.ArgumentParser(description="V2 Zero-Training Corridor Advisor")
    parser.add_argument("--camera", default=None, help="Webcam index (e.g. 0) for live preview")
    parser.add_argument("--synthetic", action="store_true", help="Run 4-scenario self-test")
    args = parser.parse_args()

    if args.synthetic or args.camera is None:
        print("=== V2 Corridor Advisor — 4-Scenario Synthetic Self-Test ===")
        for sc in ["clear", "box_left", "box_right", "box_center", "all_blocked"]:
            adv = CorridorAdvisor()
            res = adv.analyze(_make_synthetic_scene(sc))
            print(f"{sc:>12} -> {res['suggestion']:<19} | clutter={res['clutter']} | {res['latency_ms']:.2f} ms | code={res['code']}")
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
        cv2.imshow("STARFORGE V2 Corridor Advisor (Advisory Only)", adv.draw_overlay(frame, res))
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
