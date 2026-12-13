"""
STARFORGE HW-1 | Raspberry Pi Edge Rover Node
--------------------------------------------
Includes full 3-hop live hardware telemetry:
  - Laptop -> Pi (UDP :9000): 4B binary command + embedded heartbeat + seq
  - Pi -> ESP32-S3 (USB/UART 20 Hz): exact transmitted command ("M,L,R" / "S")
  - ESP32-S3 -> Pi (USB/UART 5 Hz): parsed STAT line (applied L/R PWM, failsafe, RPWM/LPWM pins)
"""

import argparse
import json
import os
import socket
import struct
import subprocess
import threading
import time

import cv2
import numpy as np

from bandwidth_manager import TrafficBudgetScheduler

CMD_STRUCT = struct.Struct("<bbBB")       # left_pct, right_pct, flags, seq
VID_HDR_STRUCT = struct.Struct("<4sII")   # b"VID:", frame_id, tx_ms_u32


def read_pi_health() -> dict:
    """Lightweight Pi 5 health/power telemetry (zero overhead)."""
    temp_c = 0.0
    ram_pct = 0.0
    load_1m = 0.0
    throttled = "0x0"
    try:
        if os.path.exists("/sys/class/thermal/thermal_zone0/temp"):
            with open("/sys/class/thermal/thermal_zone0/temp", "r") as f:
                temp_c = round(float(f.read().strip()) / 1000.0, 1)
    except Exception:
        pass
    try:
        if os.path.exists("/proc/meminfo"):
            mt, ma = 1.0, 1.0
            with open("/proc/meminfo", "r") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        mt = float(line.split()[1])
                    elif line.startswith("MemAvailable:"):
                        ma = float(line.split()[1])
            ram_pct = round(((mt - ma) / mt) * 100.0, 1)
    except Exception:
        pass
    try:
        if hasattr(os, "getloadavg"):
            load_1m = round(os.getloadavg()[0], 2)
    except Exception:
        pass
    try:
        out = subprocess.check_output(["vcgencmd", "get_throttled"], timeout=0.2, stderr=subprocess.DEVNULL)
        text = out.decode("ascii", errors="ignore").strip()
        if "=" in text:
            throttled = text.split("=", 1)[1]
    except Exception:
        throttled = "N/A"
    return {"temp_c": temp_c, "ram_pct": ram_pct, "load_1m": load_1m, "throttled": throttled}


class SerialBridge:
    def __init__(self, port: str, baud: int = 115200, mock: bool = False):
        self.mock = mock
        self.ser = None
        self.last_tx = "INIT"
        self.esp_stat = {
            "online": False,
            "left_pwm": 0,
            "right_pwm": 0,
            "failsafe": True,
            "l_rpwm": 0,
            "l_lpwm": 0,
            "r_rpwm": 0,
            "r_lpwm": 0,
            "last_event": "NONE",
            "last_rx_ts": 0.0,
        }
        if not mock:
            import serial
            self.ser = serial.Serial(port, baud, timeout=0)

    def send_drive(self, left_pwm: int, right_pwm: int) -> None:
        msg = f"M,{left_pwm},{right_pwm}"
        self.last_tx = msg
        if self.mock:
            inv_r = -right_pwm
            self.esp_stat.update({
                "online": True,
                "left_pwm": left_pwm,
                "right_pwm": right_pwm,
                "failsafe": False,
                "l_rpwm": max(0, left_pwm),
                "l_lpwm": max(0, -left_pwm),
                "r_rpwm": max(0, inv_r),
                "r_lpwm": max(0, -inv_r),
                "last_rx_ts": time.monotonic(),
            })
            return
        if self.ser and self.ser.is_open:
            self.ser.write((msg + "\n").encode("ascii"))

    def send_stop(self) -> None:
        self.last_tx = "S"
        if self.mock:
            self.esp_stat.update({
                "online": True,
                "left_pwm": 0,
                "right_pwm": 0,
                "failsafe": True,
                "l_rpwm": 0,
                "l_lpwm": 0,
                "r_rpwm": 0,
                "r_lpwm": 0,
                "last_event": "ACK,STOP",
                "last_rx_ts": time.monotonic(),
            })
            return
        if self.ser and self.ser.is_open:
            self.ser.write(b"S\n")

    def poll_rx(self) -> None:
        if self.mock or not (self.ser and self.ser.is_open):
            return
        try:
            while self.ser.in_waiting > 0:
                raw = self.ser.readline().decode("ascii", errors="ignore").strip()
                if not raw:
                    continue
                if raw.startswith("STAT,"):
                    parts = raw.split(",")
                    if len(parts) == 8:
                        self.esp_stat.update({
                            "online": True,
                            "left_pwm": int(parts[1]),
                            "right_pwm": int(parts[2]),
                            "failsafe": parts[3] == "1",
                            "l_rpwm": int(parts[4]),
                            "l_lpwm": int(parts[5]),
                            "r_rpwm": int(parts[6]),
                            "r_lpwm": int(parts[7]),
                            "last_rx_ts": time.monotonic(),
                        })
                else:
                    self.esp_stat["last_event"] = raw
                    self.esp_stat["last_rx_ts"] = time.monotonic()
        except Exception:
            pass

    def get_snapshot(self) -> dict:
        snap = dict(self.esp_stat)
        age = time.monotonic() - snap["last_rx_ts"] if snap["last_rx_ts"] > 0 else 999.0
        snap["online"] = age <= 1.0
        snap.pop("last_rx_ts", None)
        return snap


def main():
    parser = argparse.ArgumentParser(description="STARFORGE HW-1 Rover Pi Node")
    parser.add_argument("--ground-ip", default="127.0.0.1", help="Ground station laptop IP")
    parser.add_argument("--video-port", type=int, default=8001, help="UDP video/telemetry target port")
    parser.add_argument("--cmd-port", type=int, default=9000, help="UDP command/heartbeat listen port")
    parser.add_argument("--serial-port", default="/dev/ttyACM0", help="ESP32-S3 serial port")
    parser.add_argument("--camera", default="0", help="Camera index (e.g. 0) or device path")
    parser.add_argument("--cap-kbps", type=float, default=250.0, help="Initial bandwidth cap (kbps)")
    parser.add_argument("--mock", action="store_true", help="Run without physical ESP32-S3/camera")
    parser.add_argument("--v2-advisor", action="store_true", help="Enable V2 zero-training OpenCV corridor advisor (advisory only)")
    args = parser.parse_args()

    v2_advisor = None
    if args.v2_advisor:
        from v2_corridor_advisor import CorridorAdvisor
        v2_advisor = CorridorAdvisor()
        print("[V2] Zero-training Corridor Advisor ENABLED (advisory-only, never overrides WASD)")

    scheduler = TrafficBudgetScheduler(cap_kbps=args.cap_kbps)
    bridge = SerialBridge(args.serial_port, mock=args.mock)

    state = {
        "left_pwm": 0,
        "right_pwm": 0,
        "last_hb_ts": 0.0,
        "last_cmd_seq": 0,
        "link_alive": False,
        "estop": False,
    }
    state_lock = threading.Lock()

    cmd_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    cmd_sock.bind(("0.0.0.0", args.cmd_port))
    cmd_sock.setblocking(False)

    def command_loop():
        period = 0.05  # 20 Hz
        next_tick = time.monotonic()
        was_alive = False
        while True:
            while True:
                try:
                    data, _ = cmd_sock.recvfrom(128)
                except (BlockingIOError, OSError):
                    break

                scheduler.record_packet(len(data), category="command")
                if len(data) == CMD_STRUCT.size:
                    left_pct, right_pct, flags, seq = CMD_STRUCT.unpack(data)
                    estop = bool(flags & 1)
                    if estop:
                        left_pct, right_pct = 0, 0
                    with state_lock:
                        state["left_pwm"] = int(max(-100, min(100, left_pct)) * 2.55)
                        state["right_pwm"] = int(max(-100, min(100, right_pct)) * 2.55)
                        state["last_hb_ts"] = time.monotonic()
                        state["last_cmd_seq"] = seq
                        state["estop"] = estop
                        state["link_alive"] = True
                elif data.startswith(b"CAP:"):
                    try:
                        scheduler.set_cap_kbps(float(data.decode("ascii").split(":", 1)[1]))
                    except ValueError:
                        pass

            now = time.monotonic()
            with state_lock:
                alive = (state["last_hb_ts"] > 0.0) and ((now - state["last_hb_ts"]) <= 0.25)
                state["link_alive"] = alive
                lp, rp, estop = state["left_pwm"], state["right_pwm"], state["estop"]

            if alive:
                if estop:
                    bridge.send_stop()
                else:
                    bridge.send_drive(lp, rp)
                was_alive = True
            elif was_alive:
                bridge.send_stop()
                was_alive = False

            bridge.poll_rx()

            next_tick += period
            sleep_for = next_tick - time.monotonic()
            if sleep_for > 0:
                time.sleep(sleep_for)
            else:
                next_tick = time.monotonic()

    threading.Thread(target=command_loop, daemon=True).start()

    cap = None
    if not args.mock:
        cam_src = int(args.camera) if args.camera.isdigit() else args.camera
        cap = cv2.VideoCapture(cam_src, cv2.CAP_V4L2)
        if not cap.isOpened():
            cap = cv2.VideoCapture(cam_src)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            print(f"[ROVER] USB camera opened: {cam_src}")
        else:
            print(f"[ROVER] WARNING: Could not open camera '{cam_src}'. Using fallback frames.")

    video_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    last_telem_ts = 0.0
    last_health_ts = 0.0
    pi_health = read_pi_health()
    last_encode_ms = 0.0
    v2_result = None
    frame_id = 0

    print(f"[ROVER] Listening UDP cmds on :{args.cmd_port}, streaming to {args.ground_ip}:{args.video_port} (cap={args.cap_kbps} kbps)")
    while True:
        profile = scheduler.adapt()
        frame_interval = 1.0 / max(1, profile.fps)
        t_start = time.monotonic()

        frame = None
        if cap is not None and cap.isOpened():
            ret, read_frame = cap.read()
            if ret:
                frame = read_frame

        if frame is None:
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
            label = f"MOCK ROVER | {profile.name} ({profile.width}x{profile.height})" if args.mock else f"NO CAM ({args.camera}) | {profile.name}"
            cv2.putText(frame, label, (24, 240), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 220, 120), 2)
            bx = int((time.monotonic() * 140) % 580)
            cv2.rectangle(frame, (bx, 290), (bx + 50, 320), (88, 166, 255), -1)

        if v2_advisor is not None:
            v2_result = v2_advisor.analyze(frame)

        t_enc = time.perf_counter()
        resized = cv2.resize(frame, (profile.width, profile.height))
        if profile.grayscale:
            resized = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)

        # Dynamically trim JPEG quality so each frame actually fits the cap instead of stalling/dropping
        frame_budget = scheduler.get_frame_byte_budget(profile.fps)
        q = profile.jpeg_quality
        ok, enc = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), q])
        while ok and len(enc) + VID_HDR_STRUCT.size > frame_budget and q > 12:
            q = max(12, q - 12)
            ok, enc = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), q])

        last_encode_ms = round((time.perf_counter() - t_enc) * 1000.0, 2)
        if ok:
            jpg = enc.tobytes()
            tx_ms = int(time.time() * 1000) & 0xFFFFFFFF
            frame_id = (frame_id + 1) & 0xFFFFFFFF
            packet = VID_HDR_STRUCT.pack(b"VID:", frame_id, tx_ms) + jpg
            if len(packet) < 60000 and scheduler.can_send_video_frame(len(packet)):
                video_sock.sendto(packet, (args.ground_ip, args.video_port))
                scheduler.record_packet(len(packet), category="video")

        now = time.monotonic()
        if now - last_health_ts >= 1.5:
            pi_health = read_pi_health()
            last_health_ts = now
        if now - last_telem_ts >= (1.0 / profile.telemetry_hz):
            with state_lock:
                link_ok = state["link_alive"]
                cmd_age_ms = round((now - state["last_hb_ts"]) * 1000.0, 1) if state["last_hb_ts"] > 0 else -1
                cmd_seq = state["last_cmd_seq"]
                estop = state["estop"]
            payload_obj = {
                "link": link_ok,
                "estop": estop,
                "cmd_seq": cmd_seq,
                "cmd_age_ms": cmd_age_ms,
                "encode_ms": last_encode_ms,
                "pi_health": pi_health,
                "pi_uart_tx": bridge.last_tx,
                "esp32": bridge.get_snapshot(),
                "usage": scheduler.get_usage(),
            }
            if v2_result is not None:
                payload_obj["v2"] = {
                    "c": v2_result["code"],
                    "s": v2_result["suggestion"],
                    "l": [round(v2_result["clutter"]["LEFT"]), round(v2_result["clutter"]["STRAIGHT"]), round(v2_result["clutter"]["RIGHT"])],
                    "ms": v2_result["latency_ms"],
                }
            telem_payload = json.dumps(payload_obj).encode("utf-8")
            tlm_packet = b"TLM:" + telem_payload
            video_sock.sendto(tlm_packet, (args.ground_ip, args.video_port))
            scheduler.record_packet(len(tlm_packet), category="telemetry")
            last_telem_ts = now

        elapsed = time.monotonic() - t_start
        if elapsed < frame_interval:
            time.sleep(frame_interval - elapsed)


if __name__ == "__main__":
    main()
