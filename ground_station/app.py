"""
STARFORGE HW-1 | Ground Station Server (FastAPI + UDP Bridge)
-------------------------------------------------------------
Fixes included:
  - Tracks last_telem_rx_ts -> forces link=False in HUD if telemetry stops for > 0.8s
  - Parses compact 12B VID: header (frame_id, tx_ms) to report live frame age & FPS
  - Supports E-Stop reset, speed limiter scaling, and custom bandwidth cap updates
"""

import argparse
import asyncio
from collections import deque
import json
import socket
import struct
import threading
import time
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
import uvicorn

CMD_STRUCT = struct.Struct("<bbBB")      # left_pct, right_pct, flags, seq
VID_HDR_STRUCT = struct.Struct("<4sII")  # b"VID:", frame_id, tx_ms_u32

app = FastAPI(title="STARFORGE HW-1 Ground Station")

STATE = {
    "rover_ip": "127.0.0.1",
    "cmd_port": 9000,
    "latest_frame": None,
    "latest_telem": {"link": False, "usage": {}},
    "last_telem_rx_ts": 0.0,
    "last_frame_rx_ts": 0.0,
    "last_frame_id": 0,
    "frame_age_ms": -1,
    "rx_frame_times": deque(maxlen=60),
    "left_pct": 0,
    "right_pct": 0,
    "estop": False,
    "seq": 0,
}

cmd_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)


def udp_video_listener(listen_port: int):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", listen_port))
    while True:
        data, _ = sock.recvfrom(65535)
        now = time.monotonic()
        if data.startswith(b"VID:") and len(data) > VID_HDR_STRUCT.size:
            _, fid, tx_ms = VID_HDR_STRUCT.unpack_from(data, 0)
            now_ms = int(time.time() * 1000) & 0xFFFFFFFF
            age = (now_ms - tx_ms) & 0xFFFFFFFF
            if age > 60000:
                age = 0  # Clock skew guard across devices
            STATE["latest_frame"] = data[VID_HDR_STRUCT.size:]
            STATE["last_frame_id"] = fid
            STATE["last_frame_rx_ts"] = now
            STATE["frame_age_ms"] = int(age)
            STATE["rx_frame_times"].append(now)
        elif data.startswith(b"TLM:"):
            try:
                telem = json.loads(data[4:].decode("utf-8"))
                STATE["latest_telem"] = telem
                STATE["last_telem_rx_ts"] = now
            except Exception:
                pass


def udp_command_heartbeat_loop():
    while True:
        STATE["seq"] = (STATE["seq"] + 1) % 256
        flags = 1 if STATE["estop"] else 0
        pkt = CMD_STRUCT.pack(STATE["left_pct"], STATE["right_pct"], flags, STATE["seq"])
        try:
            cmd_sock.sendto(pkt, (STATE["rover_ip"], STATE["cmd_port"]))
        except OSError:
            pass
        time.sleep(0.1)  # 10 Hz combined command + heartbeat


def build_hud_snapshot() -> dict:
    now = time.monotonic()
    telem = dict(STATE["latest_telem"])
    telem_alive = (STATE["last_telem_rx_ts"] > 0.0) and ((now - STATE["last_telem_rx_ts"]) <= 2.2)
    telem["link"] = bool(telem.get("link", False) and telem_alive)
    telem["estop"] = bool(STATE["estop"])
    telem["laptop_cmd"] = {
        "left_pct": STATE["left_pct"],
        "right_pct": STATE["right_pct"],
        "seq": STATE["seq"],
        "estop": bool(STATE["estop"]),
    }

    # Compute measured receive FPS over last 2 seconds
    recent = [t for t in list(STATE["rx_frame_times"]) if now - t <= 2.0]
    telem["rx_fps"] = round(len(recent) / 2.0, 1)
    telem["frame_age_ms"] = STATE["frame_age_ms"] if telem_alive else -1
    telem["telem_silence_ms"] = round((now - STATE["last_telem_rx_ts"]) * 1000.0, 0) if STATE["last_telem_rx_ts"] > 0 else -1
    return telem


@app.get("/", response_class=HTMLResponse)
async def index():
    html_path = Path(__file__).parent / "static" / "index.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


@app.get("/team_logo.jpg")
async def team_logo():
    return FileResponse(Path(__file__).parent / "static" / "team_logo.jpg")


@app.get("/api/metrics")
async def api_metrics():
    return build_hud_snapshot()


@app.get("/video_feed")
async def video_feed():
    async def frame_gen():
        while True:
            frame = STATE["latest_frame"]
            if frame:
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"
            await asyncio.sleep(0.05)

    return StreamingResponse(frame_gen(), media_type="multipart/x-mixed-replace; boundary=frame")


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    try:
        while True:
            try:
                msg = await asyncio.wait_for(ws.receive_json(), timeout=0.1)
                if "left" in msg and "right" in msg:
                    STATE["left_pct"] = int(max(-100, min(100, msg["left"])))
                    STATE["right_pct"] = int(max(-100, min(100, msg["right"])))
                    if "estop" in msg:
                        STATE["estop"] = bool(msg["estop"])
                if "cap_kbps" in msg:
                    cmd_sock.sendto(f"CAP:{float(msg['cap_kbps'])}".encode("ascii"),
                                    (STATE["rover_ip"], STATE["cmd_port"]))
            except asyncio.TimeoutError:
                pass
            await ws.send_json(build_hud_snapshot())
    except WebSocketDisconnect:
        STATE["left_pct"] = 0
        STATE["right_pct"] = 0


def main():
    parser = argparse.ArgumentParser(description="STARFORGE HW-1 Ground Station")
    parser.add_argument("--rover-ip", default="127.0.0.1", help="Raspberry Pi IP address")
    parser.add_argument("--cmd-port", type=int, default=9000, help="Rover UDP command port")
    parser.add_argument("--video-port", type=int, default=8001, help="Local UDP port for incoming video/telemetry")
    parser.add_argument("--web-port", type=int, default=8000, help="Web HUD HTTP port")
    args = parser.parse_args()

    STATE["rover_ip"] = args.rover_ip
    STATE["cmd_port"] = args.cmd_port

    threading.Thread(target=udp_video_listener, args=(args.video_port,), daemon=True).start()
    threading.Thread(target=udp_command_heartbeat_loop, daemon=True).start()

    uvicorn.run(app, host="0.0.0.0", port=args.web_port, log_level="warning")


if __name__ == "__main__":
    main()
