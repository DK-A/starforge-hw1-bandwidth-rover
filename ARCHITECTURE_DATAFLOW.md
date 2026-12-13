# STARFORGE HW-1 — Complete System, Dashboard & Dataflow Guide

This document explains **how the frontend, backend, storage/CSV logging, Raspberry Pi 5, USB camera, ESP32-S3, and motor drivers work together**—and exactly how every byte moves between modules.

---

## 1. End-to-End Dataflow Diagram

```text
[USB Camera]
     │  (V4L2 MJPG, 640×480, BUFFERSIZE=1)
     ▼
[Raspberry Pi 5 — rover_node.py]
  ├── Optional V2 CorridorAdvisor (6.3–6.9 ms, local 640×480, advisory only)
  ├── In-Memory Resize + Dynamic JPEG Trimmer (Q70 → Q12, 640→160, Grayscale)
  ├── Thread-Safe TrafficBudgetScheduler (IP-layer + MTU frag accounting + hysteresis)
  ├── Pi 5 Health Reader (/sys thermal, /proc/meminfo, vcgencmd get_throttled)
  └── 20 Hz Non-Blocking UDP Cmd Rx + 250 ms LOS Link Monitor
     │                                             ▲
     │  UDP :8001 (Data Plane)                     │  UDP :9000 (Control Plane)
     │  • "VID:" + frame_id(4B) + tx_ms(4B) + JPG  │  • 4B binary (<bbBB): L%, R%, flags, seq
     │  • "TLM:" + JSON (1.5–8 Hz)                 │  • "CAP:<kbps>" on live cap change
     ▼                                             │
[Laptop Backend — ground_station/app.py (FastAPI)]
  ├── Thread 1: UDP Listener (:8001) → updates in-memory STATE dict
  ├── Thread 2: UDP Sender (:9000, 10 Hz) → sends latest cmd + heartbeat
  ├── HTTP /video_feed → local MJPEG stream to <img>
  ├── HTTP /api/metrics → JSON snapshot endpoint
  └── WebSocket /ws (10 Hz) ↔ browser telemetry & controls
     │
     ▼
[Laptop Frontend — ground_station/static/index.html]
  ├── Controls: W/A/S/D keycaps, Speed Gears (35/55/80%), Cap Presets, E-Stop/Reset
  ├── Centerpiece: Dark Camera + Radial Speedometer + Stacked Bar + Timeline Chart
  ├── Right Panel: KPIs + Safe Path & Relative Dead-Reckoning Map + 3-Step Signal Path
  ├── Expandable Tech Drawer: G4/G5/G7/G15 PWM bars, UART TX, Encode/Frame/Cmd ms, Temp/RAM
  └── Storage: Browser CSV export (no database server overhead)

[Raspberry Pi 5] ◄── USB-Serial UART (115200 bps, /dev/ttyACM0) ──► [ESP32-S3 Safety MCU]
   TX (20 Hz): "M,<L>,<R>\n" or "S\n"                                  ├── Fixed char[64] parser
   RX (5 Hz):  "STAT,<L>,<R>,<fs>,<lR>,<lL>,<rR>,<rL>\n"               ├── 450 ms hardware watchdog
                                                                       └── 20 kHz LEDC PWM → Dual IBT-2/BTS7960 → 4× 12V Motors
```

---

## 2. Frontend, Backend & "Database" (How Each Works)

### A. Frontend (`ground_station/static/index.html`)
- Pure HTML + CSS + vanilla JavaScript (zero build step, zero external framework bloat).
- Connects to `app.py` over **two local loopback channels** (`0 kbps` impact on the rover Wi-Fi link!):
  1. `<img src="/video_feed">` — displays the live MJPEG video stream.
  2. `new WebSocket("ws://<host>/ws")` — sends drive/cap/E-Stop JSON messages *up* and receives telemetry JSON *down* every `~100 ms`.
- **Rendering & State:**
  - Radial SVG speedometer updates `stroke-dashoffset` based on `total_kbps / cap_kbps`.
  - Stacked bar splits `video_kbps`, `telemetry_kbps`, and `command_kbps`.
  - `<canvas id="bw-chart">` plots the live sliding timeline (`80` samples) against the red dashed cap line.
  - `<canvas id="map-canvas">` draws an **estimated dead-reckoning path** from commanded `(left_pct, right_pct)` over `dt` plus optional **V2 local hazard arcs (`LEFT / STRAIGHT / RIGHT`)** and safe-path arrow.

### B. Backend (`ground_station/app.py` — FastAPI + Uvicorn)
- Runs **3 concurrent execution paths**:
  1. **UDP Receiver Thread (`:8001`):** Receives `VID:` frames (parses `12 B` header for `frame_id`, `tx_ms`, `frame_age_ms`, `rx_fps`) and `TLM:` JSON packets (updates `last_telem_rx_ts`).
  2. **UDP Control/Heartbeat Thread (`:9000`, `10 Hz`):** Packs the **latest** `(left_pct, right_pct, flags, seq)` into **4 bytes (`<bbBB`)** and sends it to the Pi 5 every `100 ms`—using **latest-command semantics** so stale steering is never queued.
  3. **FastAPI Async Event Loop (`:8000`):** Serves `index.html`, streams `/video_feed` MJPEG, and runs the `/ws` WebSocket handler. Forces `link=False` if no `TLM:` packet arrives within `2.2 s`.

### C. Database / Storage (Why There Is No SQL / MongoDB Server)
- **Intentional design choice:** A database server (SQLite/PostgreSQL/MongoDB) adds disk I/O, locking, and unnecessary complexity for a real-time 24-hour teleoperation loop.
- **How data is stored instead:**
  1. **Live State (Hot Data):** Held strictly in **in-memory Python structures** (`STATE` dict, bounded `collections.deque(maxlen=60)` for FPS, `1 s` sliding-window `deque` inside `TrafficBudgetScheduler`).
  2. **Benchmark Logging (Persistent Data):** Clicking **`● Record CSV`** buffers timestamped rows in browser memory (`ts, cap_kbps, total_kbps, video_kbps, telem_kbps, cmd_kbps, tier, rx_fps, encode_ms, frame_age_ms, cmd_age_ms, dropped_frames, temp_c, ram_pct, load_1m, throttled`) and downloads a `.csv` file when you click **`■ Save CSV`**.
  3. **Post-Run Analysis:** `scripts/analyze_v1_csv.py` reads that `.csv` to generate publication plots (`assets/v1_real_hardware_benchmark.png`).

---

## 3. Exact Module-to-Module Transmission Details

### 1. USB Camera → Raspberry Pi 5
- **Interface:** USB 2.0/3.0 via OpenCV **`cv2.CAP_V4L2`** (`MJPG` fourcc, fixed `640×480`).
- **Low-Latency Setting:** `CAP_PROP_BUFFERSIZE = 1` discards old driver-buffered frames so the Pi always reads the freshest image.

### 2. Inside Raspberry Pi 5 (`rover_pi/rover_node.py` + `bandwidth_manager.py`)
- **Main Video Thread:**
  1. Calls `scheduler.adapt()` (hysteresis: fast step-down on `>85%` utilization or frame drops; slow step-up on `<55%` sustained for `2.0 s` with zero drops).
  2. *(Optional `--v2-advisor`)* Runs `CorridorAdvisor.analyze(frame)` on the local `640×480` frame (`~6.3–6.9 ms`).
  3. Resizes in-memory (`640×480` → `160×120`, optional grayscale) and trims JPEG quality (`Q70 → Q12`) to fit `(cap - 12 kbps) / fps`.
  4. Prepends `12 B` header (`b"VID:" + frame_id + tx_ms`) and checks `scheduler.can_send_video_frame()` (**fragmentation-aware IPv4/UDP byte guard**). Drops the frame rather than breaching the cap.
  5. Sends throttled `TLM:` JSON (`8 Hz → 1.5 Hz`) with bandwidth usage, `encode_ms`, `cmd_age_ms`, `pi_health`, `pi_uart_tx`, `esp32` status, and optional `v2` suggestion.
- **Command Thread (`20 Hz`, `threading.Lock` protected):**
  1. Drains all queued UDP `:9000` packets **non-blocking** (`setblocking(False)`).
  2. Records IP-layer command bytes into the shared `TrafficBudgetScheduler`.
  3. **250 ms Link Monitor:** If laptop packets are healthy, writes `M,<L>,<R>\n` (or `S\n` on E-Stop) at `20 Hz` to ESP32-S3. If silent `> 250 ms`, sends explicit `S\n` once and stops feeding so the hardware watchdog also trips.
  4. Polls incoming ESP32-S3 `STAT,...` lines non-blocking.

### 3. Raspberry Pi 5 ↔ ESP32-S3 (USB-Serial UART)
- **Port:** `/dev/ttyACM0` (QinHeng CH343 USB-Serial bridge) at **`115200 bps`**.
- **Pi → ESP32-S3 (`20 Hz`):**
  - Drive: `M,<left_pwm>,<right_pwm>\n` (`-255` to `255`)
  - Stop: `S\n`
  - Heartbeat check: `PING\n` → `PONG\r\n`
- **ESP32-S3 → Pi (`5 Hz` + immediate on Stop/Failsafe):**
  - `STAT,<left_cmd>,<right_cmd>,<failsafe>,<L_RPWM>,<L_LPWM>,<R_RPWM>,<R_LPWM>\n`
  - Events: `STARFORGE_ESP32S3_READY`, `ACK,STOP`, `WARN,FAILSAFE_STOP`

### 4. ESP32-S3 → Dual IBT-2 / BTS7960 → 4× 12V DC Motors
- **Fixed-Buffer Parser:** Uses `char inputBuffer[64]` (zero heap fragmentation).
- **20 kHz LEDC PWM (8-bit, `0–255`):**
  - Left Driver (`FL + RL` parallel): `RPWM = GPIO 4`, `LPWM = GPIO 5`, `R_EN = GPIO 6`, `L_EN = GPIO 9`
  - Right Driver (`FR + RR` parallel): `RPWM = GPIO 7`, `LPWM = GPIO 15`, `R_EN = GPIO 16`, `L_EN = GPIO 10`
- **Hardware Watchdog (`450 ms`):** If no valid `M,...` or `PING` arrives within `450 ms`, forces all 4 PWM outputs to `0`, turns status LED (`GPIO 2`) OFF, emits `WARN,FAILSAFE_STOP`, and sends `STAT` with `failsafe = 1`.

---

## 4. Running Loops & Timing Summary

| Component | Loop / Rate | Timeout / Safety Trigger |
| :--- | :---: | :--- |
| Laptop → Pi UDP Control (`:9000`) | `10 Hz` | Latest-command overwrite |
| Pi → Laptop Telemetry (`:8001`) | `1.5 – 8 Hz` *(adaptive)* | HUD flips `LINK LOST` after `2.2 s` silence |
| Pi `command_loop()` | `20 Hz` *(non-blocking drain)* | Sends `S\n` & halts feed after `250 ms` silence |
| Pi Video Loop | `3 – 15 FPS` *(adaptive)* | Drops frame if IP-layer cap would be exceeded |
| Pi Health Reader | `0.67 Hz` *(every `1.5 s`)* | Reports `temp_c`, `ram_pct`, `load_1m`, `throttled` |
| ESP32-S3 Serial Watchdog | Continuous in `loop()` | Forces `PWM = 0` after `450 ms` silence |
| ESP32-S3 `STAT` Feedback | `5 Hz` *(every `200 ms`)* | Immediate send on `S` or watchdog trip |
