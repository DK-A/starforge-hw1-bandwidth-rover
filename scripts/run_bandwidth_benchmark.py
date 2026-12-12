"""
Run automated 3-stage loopback bandwidth benchmark (250 / 150 / 80 kbps)
against the actual TrafficBudgetScheduler + JPEG encoder pipeline.
"""

import csv
import os
import sys
import time
import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "rover_pi"))
from bandwidth_manager import TrafficBudgetScheduler

CAPS = [250.0, 150.0, 80.0]
DURATION_PER_CAP_SEC = 5.0


def run_stage(cap_kbps: float):
    sched = TrafficBudgetScheduler(cap_kbps=cap_kbps)
    # Realistic low-entropy indoor floor + obstacle scene (not pure random noise)
    base_frame = np.full((480, 640, 3), 185, dtype=np.uint8)
    cv2.rectangle(base_frame, (0, 0), (640, 180), (120, 125, 130), -1)     # wall
    cv2.rectangle(base_frame, (0, 180), (640, 480), (165, 170, 175), -1)   # floor
    cv2.rectangle(base_frame, (120, 210), (220, 340), (30, 110, 230), -1)  # obstacle 1
    cv2.rectangle(base_frame, (390, 230), (500, 360), (40, 170, 70), -1)   # obstacle 2
    cv2.putText(base_frame, "COURSE VIEW", (215, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (240, 240, 240), 2)

    t0 = time.monotonic()
    last_cmd = 0.0
    last_tlm = 0.0
    sent_frames = 0
    rates = []
    exceeded_samples = 0

    while (time.monotonic() - t0) < DURATION_PER_CAP_SEC:
        now = time.monotonic()
        profile = sched.adapt()

        # Simulate 10 Hz 4B UDP command + heartbeat
        if now - last_cmd >= 0.1:
            sched.record_packet(4, category="command")
            last_cmd = now

        # Simulate adaptive JPEG encode + hard frame-drop guard
        resized = cv2.resize(base_frame, (profile.width, profile.height))
        if profile.grayscale:
            resized = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
        ok, enc = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), profile.jpeg_quality])
        if ok:
            payload_len = 12 + len(enc.tobytes())  # 12B VID: header + JPEG
            if sched.can_send_video_frame(payload_len):
                sched.record_packet(payload_len, category="video")
                sent_frames += 1

        if now - last_tlm >= (1.0 / profile.telemetry_hz):
            sched.record_packet(140, category="telemetry")
            last_tlm = now

        usage = sched.get_usage()
        rates.append(usage["total_kbps"])
        if usage["exceeded"]:
            exceeded_samples += 1

        time.sleep(1.0 / max(1, profile.fps))

    avg_kbps = round(sum(rates) / len(rates), 2)
    peak_kbps = round(max(rates), 2)
    fps_actual = round(sent_frames / DURATION_PER_CAP_SEC, 2)
    final_profile = sched.current_profile
    return {
        "cap_kbps": cap_kbps,
        "avg_kbps": avg_kbps,
        "peak_kbps": peak_kbps,
        "exceeded_samples": exceeded_samples,
        "sent_fps": fps_actual,
        "dropped_frames": sched.dropped_frames,
        "final_tier": final_profile.name,
        "final_res": f"{final_profile.width}x{final_profile.height}",
        "final_q": final_profile.jpeg_quality,
    }


def main():
    results = [run_stage(c) for c in CAPS]
    os.makedirs("assets", exist_ok=True)
    out_csv = "assets/loopback_benchmark_results.csv"
    with open(out_csv, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)

    print("=== STARFORGE HW-1 Loopback Benchmark (Actual Scheduler + OpenCV JPEG) ===")
    for r in results:
        print(
            f"Cap {r['cap_kbps']:>5.0f} kbps | Avg {r['avg_kbps']:>6.2f} | Peak {r['peak_kbps']:>6.2f} "
            f"| Exceeded {r['exceeded_samples']:>2} | FPS {r['sent_fps']:>4.1f} | Dropped {r['dropped_frames']:>2} "
            f"| Final {r['final_tier']} ({r['final_res']} Q{r['final_q']})"
        )
    print(f"Saved results to {out_csv}")


if __name__ == "__main__":
    main()
