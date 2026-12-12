"""
STARFORGE HW-1 | Standalone ESP32-S3 + Dual BTS7960/IBT-2 Driver Test HUD
-------------------------------------------------------------------------
Completely separate from Pi 5 / camera / Ground Station.
Plug ESP32-S3 directly into your laptop USB port and run:
  python scripts/esp32_driver_test_hud.py --port COM11
Open: http://localhost:8050
"""

import argparse
import asyncio
from collections import deque
import threading
import time

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
import serial
import uvicorn

app = FastAPI(title="ESP32-S3 Driver Bench Test HUD")

STATE = {
    "ser": None,
    "port": "COM11",
    "connected": False,
    "left_pwm": 0,
    "right_pwm": 0,
    "active_drive": False,
    "watchdog_test_until": 0.0,
    "esp": {
        "left_cmd": 0,
        "right_cmd": 0,
        "failsafe": True,
        "l_rpwm": 0,
        "l_lpwm": 0,
        "r_rpwm": 0,
        "r_lpwm": 0,
    },
    "logs": deque(maxlen=40),
}
lock = threading.Lock()


def add_log(line: str) -> None:
    ts = time.strftime("%H:%M:%S")
    with lock:
        STATE["logs"].append(f"[{ts}] {line}")


def serial_worker(port: str, baud: int) -> None:
    try:
        ser = serial.Serial(port, baud, timeout=0.05)
        with lock:
            STATE["ser"] = ser
            STATE["connected"] = True
        add_log(f"Connected to {port} @ {baud}")
    except Exception as exc:
        add_log(f"ERROR opening {port}: {exc}")
        return

    next_tx = time.monotonic()
    while True:
        # Read all incoming lines
        try:
            while ser.in_waiting > 0:
                raw = ser.readline().decode("ascii", errors="ignore").strip()
                if not raw:
                    continue
                if raw.startswith("STAT,"):
                    parts = raw.split(",")
                    if len(parts) == 8:
                        with lock:
                            STATE["esp"] = {
                                "left_cmd": int(parts[1]),
                                "right_cmd": int(parts[2]),
                                "failsafe": parts[3] == "1",
                                "l_rpwm": int(parts[4]),
                                "l_lpwm": int(parts[5]),
                                "r_rpwm": int(parts[6]),
                                "r_lpwm": int(parts[7]),
                            }
                else:
                    add_log(f"RX: {raw}")
        except Exception as exc:
            add_log(f"RX error: {exc}")
            with lock:
                STATE["connected"] = False
            break

        # Periodic 10 Hz TX (paused during watchdog test so ESP32-S3 times out)
        now = time.monotonic()
        if now >= next_tx:
            next_tx = now + 0.1
            with lock:
                lp = STATE["left_pwm"]
                rp = STATE["right_pwm"]
                driving = STATE["active_drive"]
                paused = now < STATE["watchdog_test_until"]
            if not paused and driving:
                try:
                    ser.write(f"M,{lp},{rp}\n".encode("ascii"))
                except Exception as exc:
                    add_log(f"TX error: {exc}")

        time.sleep(0.01)


HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>ESP32-S3 + Driver Bench Test HUD</title>
  <style>
    body { margin: 0; font-family: system-ui, -apple-system, sans-serif; background: #0d1117; color: #e6edf3; }
    header { padding: 12px 20px; background: #161b22; border-bottom: 1px solid #30363d; display: flex; justify-content: space-between; align-items: center; }
    .wrap { max-width: 1020px; margin: 16px auto; padding: 0 16px; display: grid; grid-template-columns: 1.2fr 1fr; gap: 16px; }
    .card { background: #161b22; border: 1px solid #30363d; border-radius: 10px; padding: 14px; }
    .btn { padding: 10px 14px; border: 1px solid #30363d; border-radius: 7px; background: #21262d; color: #e6edf3; cursor: pointer; font-weight: 700; font-size: 13px; }
    .btn:hover { background: #30363d; }
    .btn-red { background: #da3633; border-color: #f85149; }
    .btn-amber { background: #9e6a03; border-color: #d29922; }
    .dpad { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin: 10px 0; }
    .pins { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin: 10px 0; text-align: center; }
    .pin { background: #0d1117; border: 1px solid #30363d; border-radius: 7px; padding: 8px; font-family: monospace; font-size: 12px; }
    .pin b { font-size: 18px; display: block; margin-top: 4px; color: #58a6ff; }
    .log { background: #0d1117; border: 1px solid #30363d; border-radius: 7px; padding: 8px; height: 220px; overflow-y: auto; font-family: monospace; font-size: 11.5px; white-space: pre-wrap; }
    input[type=range] { width: 100%; }
    label { font-size: 13px; color: #8b949e; display: flex; justify-content: space-between; margin-top: 8px; }
  </style>
</head>
<body>
  <header>
    <div><strong>ESP32-S3 + Dual BTS7960/IBT-2</strong> — Standalone Bench Test HUD</div>
    <div id="status" style="font-weight:700;">CONNECTING...</div>
  </header>
  <div class="wrap">
    <div class="card">
      <h3 style="margin:0 0 8px;">Quick Drive (Hold Button or W/A/S/D)</h3>
      <label><span>Speed Limit (PWM 0–255)</span><b id="spd-val">100</b></label>
      <input id="spd" type="range" min="30" max="255" value="100" oninput="document.getElementById('spd-val').textContent=this.value" />
      <div class="dpad">
        <div></div>
        <button class="btn" onmousedown="drive(1,1)" onmouseup="stopNow()" onmouseleave="stopNow()">▲ FWD (W)</button>
        <div></div>
        <button class="btn" onmousedown="drive(-1,1)" onmouseup="stopNow()" onmouseleave="stopNow()">◀ LEFT (A)</button>
        <button class="btn btn-red" onclick="stopNow()">■ STOP (Space)</button>
        <button class="btn" onmousedown="drive(1,-1)" onmouseup="stopNow()" onmouseleave="stopNow()">▶ RIGHT (D)</button>
        <div></div>
        <button class="btn" onmousedown="drive(-1,-1)" onmouseup="stopNow()" onmouseleave="stopNow()">▼ REV (S)</button>
        <div></div>
      </div>

      <h3 style="margin:12px 0 6px;">Individual Driver Sliders (Direct Test)</h3>
      <label><span>Left Driver PWM (FL + RL)</span><b id="l-val">0</b></label>
      <input id="sl-l" type="range" min="-255" max="255" value="0" oninput="sendSliders()" />
      <label><span>Right Driver PWM (FR + RR)</span><b id="r-val">0</b></label>
      <input id="sl-r" type="range" min="-255" max="255" value="0" oninput="sendSliders()" />

      <div style="display:flex;gap:8px;margin-top:12px;">
        <button class="btn btn-red" style="flex:1;" onclick="stopNow()">STOP ALL (0,0)</button>
        <button class="btn btn-amber" style="flex:1;" onclick="testWatchdog()">Test Watchdog (Pause 1s)</button>
      </div>
    </div>

    <div class="card">
      <h3 style="margin:0 0 6px;">ESP32-S3 Live Pin Telemetry</h3>
      <div id="esp-state" style="font-size:16px;font-weight:700;margin-bottom:6px;">FAILSAFE | L:0 R:0</div>
      <div class="pins">
        <div class="pin">L_RPWM (G4)<b id="p-lr">0</b></div>
        <div class="pin">L_LPWM (G5)<b id="p-ll">0</b></div>
        <div class="pin">R_RPWM (G7)<b id="p-rr">0</b></div>
        <div class="pin">R_LPWM (G15)<b id="p-rl">0</b></div>
      </div>
      <h3 style="margin:10px 0 6px;">Serial Monitor Log</h3>
      <div id="log" class="log"></div>
    </div>
  </div>
  <script>
    const ws = new WebSocket(`ws://${location.host}/ws`);
    const keys = new Set();
    function send(obj) { if (ws.readyState === 1) ws.send(JSON.stringify(obj)); }
    function drive(ld, rd) {
      const s = Number(document.getElementById('spd').value);
      const l = ld * s, r = rd * s;
      document.getElementById('sl-l').value = l; document.getElementById('l-val').textContent = l;
      document.getElementById('sl-r').value = r; document.getElementById('r-val').textContent = r;
      send({ cmd: 'drive', left: l, right: r });
    }
    function sendSliders() {
      const l = Number(document.getElementById('sl-l').value);
      const r = Number(document.getElementById('sl-r').value);
      document.getElementById('l-val').textContent = l;
      document.getElementById('r-val').textContent = r;
      send({ cmd: 'drive', left: l, right: r });
    }
    function stopNow() {
      keys.clear();
      document.getElementById('sl-l').value = 0; document.getElementById('l-val').textContent = 0;
      document.getElementById('sl-r').value = 0; document.getElementById('r-val').textContent = 0;
      send({ cmd: 'stop' });
    }
    function testWatchdog() { send({ cmd: 'watchdog_test' }); }

    window.addEventListener('keydown', e => {
      if (e.code === 'Space') { e.preventDefault(); stopNow(); return; }
      const k = e.key.toLowerCase();
      if ('wasd'.includes(k) && !keys.has(k)) { keys.add(k); updateKeys(); }
    });
    window.addEventListener('keyup', e => {
      const k = e.key.toLowerCase();
      if (keys.has(k)) { keys.delete(k); keys.size ? updateKeys() : stopNow(); }
    });
    function updateKeys() {
      const fwd = (keys.has('w') ? 1 : 0) - (keys.has('s') ? 1 : 0);
      const turn = (keys.has('d') ? 1 : 0) - (keys.has('a') ? 1 : 0);
      const s = Number(document.getElementById('spd').value);
      const l = Math.max(-255, Math.min(255, (fwd + turn) * s));
      const r = Math.max(-255, Math.min(255, (fwd - turn) * s));
      document.getElementById('sl-l').value = l; document.getElementById('l-val').textContent = l;
      document.getElementById('sl-r').value = r; document.getElementById('r-val').textContent = r;
      send({ cmd: 'drive', left: l, right: r });
    }

    ws.onmessage = (ev) => {
      const d = JSON.parse(ev.data);
      const st = document.getElementById('status');
      st.textContent = d.connected ? `CONNECTED (${d.port})` : `DISCONNECTED (${d.port})`;
      st.style.color = d.connected ? '#3fb950' : '#f85149';
      const e = d.esp;
      const es = document.getElementById('esp-state');
      es.textContent = `${e.failsafe ? 'FAILSAFE' : 'ACTIVE'} | L:${e.left_cmd} R:${e.right_cmd}`;
      es.style.color = e.failsafe ? '#f85149' : '#3fb950';
      document.getElementById('p-lr').textContent = e.l_rpwm;
      document.getElementById('p-ll').textContent = e.l_lpwm;
      document.getElementById('p-rr').textContent = e.r_rpwm;
      document.getElementById('p-rl').textContent = e.r_lpwm;
      const log = document.getElementById('log');
      log.textContent = d.logs.join('\n');
      log.scrollTop = log.scrollHeight;
    };
  </script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
async def index():
    return HTMLResponse(HTML)


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    try:
        while True:
            try:
                msg = await asyncio.wait_for(ws.receive_json(), timeout=0.1)
                action = msg.get("cmd")
                if action == "drive":
                    with lock:
                        STATE["left_pwm"] = max(-255, min(255, int(msg.get("left", 0))))
                        STATE["right_pwm"] = max(-255, min(255, int(msg.get("right", 0))))
                        STATE["active_drive"] = True
                elif action == "stop":
                    with lock:
                        STATE["left_pwm"] = 0
                        STATE["right_pwm"] = 0
                        STATE["active_drive"] = False
                        ser = STATE["ser"]
                    if ser and ser.is_open:
                        ser.write(b"S\n")
                elif action == "watchdog_test":
                    with lock:
                        STATE["watchdog_test_until"] = time.monotonic() + 1.0
                    add_log("WATCHDOG TEST: Pausing TX for 1.0s (expect WARN,FAILSAFE_STOP)...")
            except asyncio.TimeoutError:
                pass

            with lock:
                snap = {
                    "connected": STATE["connected"],
                    "port": STATE["port"],
                    "esp": dict(STATE["esp"]),
                    "logs": list(STATE["logs"]),
                }
            await ws.send_json(snap)
    except WebSocketDisconnect:
        with lock:
            STATE["left_pwm"] = 0
            STATE["right_pwm"] = 0
            STATE["active_drive"] = False
            ser = STATE["ser"]
        if ser and ser.is_open:
            ser.write(b"S\n")


def main():
    parser = argparse.ArgumentParser(description="Standalone ESP32-S3 + Dual Driver Test HUD")
    parser.add_argument("--port", default="COM11", help="Serial port (e.g. COM11 or /dev/ttyACM0)")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--web-port", type=int, default=8050)
    args = parser.parse_args()

    STATE["port"] = args.port
    threading.Thread(target=serial_worker, args=(args.port, args.baud), daemon=True).start()
    print(f"[BENCH HUD] Open http://localhost:{args.web_port}  (serial={args.port} @ {args.baud})")
    uvicorn.run(app, host="0.0.0.0", port=args.web_port, log_level="warning")


if __name__ == "__main__":
    main()
