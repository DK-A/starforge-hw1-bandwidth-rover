<div align="center">

# STARFORGE HW-1 — Bandwidth-Capped Teleoperated Planetary Rover
### Hardware Track (`HW-1`) • Release **`v1.0-verified`** • BMS Institute of Technology & Management (BMSIT&M)

[![Release](https://img.shields.io/badge/Release-v1.0--verified-16a34a?style=for-the-badge)](https://github.com/DK-A/starforge-hw1-bandwidth-rover/releases/tag/v1.0-verified)
[![Track](https://img.shields.io/badge/Track-Hardware_HW--1-0f172a?style=for-the-badge)](STARFORGE_HW1_REPORT.md)
[![Onboard SBC](https://img.shields.io/badge/SBC-Raspberry_Pi_5-C51A4A?style=for-the-badge&logo=raspberrypi&logoColor=white)](rover_pi/)
[![Safety MCU](https://img.shields.io/badge/MCU-ESP32--S3-E7352C?style=for-the-badge&logo=espressif&logoColor=white)](esp32_s3_firmware/)
[![Ground Station](https://img.shields.io/badge/HUD-FastAPI_Flight_Console-009688?style=for-the-badge&logo=fastapi&logoColor=white)](ground_station/)
[![Verified Run](https://img.shields.io/badge/Hardware_Benchmark-1%2C127_Samples-2563eb?style=for-the-badge)](#-real-hardware-benchmark-results-v10-verified)

*A stall-free, safety-verified planetary teleoperation rover engineered for extreme deep-space bandwidth limits (`80 kbps` – `2 Mbps`), combining **drop-pressure hysteresis**, **fragmentation-aware IP-layer budgeting**, **isolated UDP control/data planes**, and a **3-stage ESP32-S3 hardware watchdog with live `STAT` pin feedback**.*

---

[Overview](#-mission-overview--real-novelty) •
[Live Benchmarks](#-real-hardware-benchmark-results-v10-verified) •
[Architecture](#-ieee-system-architecture) •
[Protocol & Stack Research](#-protocol--technology-stack-research) •
[Why No LiDAR / AI](#-why-no-lidar--why-deterministic-v1-first) •
[Mechanical & Power](#-mechanical--electrical-engineering) •
[Quickstart](#-reproducible-quickstart)

</div>

<div align="center">
  <img src="assets/rover_hardware_prototype.jpg" alt="STARFORGE HW-1 Physical Rover Prototype (Top-Down)" width="54%" />
  <br />
  <sub><b>Physical Hardware Prototype:</b> PVC spaceframe chassis carrying Raspberry Pi 5, ESP32-S3, dual BTS7960/IBT-2 motor drivers, <code>12V</code> drive battery + isolated <code>5V</code> compute power bank, Lenovo FHD USB camera, and 4× geared motors.</sub>
</div>

---

## 🎯 Mission Overview & Real Novelty

On Lunar and Mars surface missions, **video, telemetry, and motor commands share a severely constrained RF link**. A standard `640×480 @ 20–30 FPS` camera stream consumes **`2,000–5,000 kbps`**—immediately breaking an `80–250 kbps` cap, inducing multi-second buffering lag, and starving `STOP` commands.

Most baseline implementations simply lower JPEG quality over a single stream. **`STARFORGE HW-1` introduces four concrete, hardware-validated engineering contributions:**

| Core Problem in Naive Systems | Our Engineering Contribution (`v1.0-verified`) |
| :--- | :--- |
| **`0-FPS` Feedback Inversion:** Dropping oversized frames makes measured usage look low, tricking naive controllers into stepping quality *up* and locking at `0 FPS`. | **Drop-Pressure Hysteresis:** Couples utilization *and* recent drop events—stepping down immediately on overload or drops, and stepping up only after `2.0 s` of clean zero-drop headroom (plus instant tier-snap on live cap switches). |
| **Undercounted Network Overhead:** Counting raw JPEG bytes ignores UDP headers and IPv4 fragmentation across Wi-Fi MTUs. | **Fragmentation-Aware IP-Layer Budgeting:** Models `ceil((payload + 8) / 1480) × 20 + 8` bytes *before* transmission, reserving control/telemetry first and trimming JPEG quality per-frame (`Q70 → Q12`) to fit `(cap - 12 kbps) / fps`. |
| **Blind Actuation & Single-Point Failsafe:** One-way PWM commands give no proof the MCU applied safe values if a link degrades or the SBC stalls. | **3-Stage Watchdog + Bidirectional `STAT` Verification:** `HUD 2.2 s telemetry timeout` → `Pi 250 ms non-blocking 20 Hz LOS monitor (explicit S\n)` → `ESP32-S3 450 ms hardware watchdog (PWM = 0)`, with **`5 Hz` live `STAT` pin echo (`G4/G5/G7/G15`)**. |
| **Unmeasured "Demo-Only" Claims:** Subjective obstacle runs with no latency, power, or violation audit. | **Self-Instrumenting Flight Console:** Real-time High-Contrast Hybrid HUD recording `Avg/Peak kbps`, `Violations`, `Rx FPS`, `Pi Encode (ms)`, `Command Age (ms)`, `Temp/RAM/Throttle Flag`, and **1-click CSV export**. |

---

## 📊 Real Hardware Benchmark Results (`v1.0-verified`)

Measured on the **physical rover stack** (`Raspberry Pi 5 + Lenovo USB FHD Webcam (V4L2 MJPG, BUFFERSIZE=1) + ESP32-S3 + Dual BTS7960/IBT-2`) over **`122.2 seconds` (`1,127` live samples)** spanning **`80 kbps` → `2,000 kbps`**:

<div align="center">
  <img src="assets/v1_real_hardware_benchmark.png" alt="STARFORGE HW-1 Real Hardware Benchmark" width="95%" />
  <br />
  <sub><b>Figure 1:</b> Measured physical rover performance across six cap stages (generated from live CSV via <code>scripts/analyze_v1_csv.py</code>).</sub>
</div>

| Configured Cap (`kbps`) | Samples (`n`) | Avg IP-Layer (`kbps`) | Peak (`kbps`) | Cap Violations | Mean Rx FPS | Mean Encode (`ms`) | Mean Cmd Age (`ms`) | Pi Temp / RAM | Dominant Mode |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`80`** | `315` | `42.61` | `72.27` | **`0`** | `2.9` | **`0.64`** | `53.6` | `44.7 °C / 6.7%` | `ULTRA_LOW (160×120 B&W)` |
| **`150`** | `194` | `46.50` | `106.26` | **`0`** | `3.1` | **`0.66`** | `54.7` | `44.4 °C / 6.7%` | `ULTRA_LOW` |
| **`250`** | `402` | `63.80` | `308.87`* | `7`* | `3.3` | **`0.70`** | `65.9` | `43.4 °C / 6.7%` | `ULTRA_LOW / LOW` |
| **`500`** | `21` | `400.08` | `420.42` | **`0`** | **`9.0`** | `2.35` | **`34.0`** | `42.0 °C / 6.8%` | `MEDIUM (320×240)` |
| **`1000`** | `121` | `623.40` | `975.61` | **`0`** | **`8.4`** | `2.01` | `47.8` | `42.9 °C / 6.8%` | `MEDIUM / LOW / MAX` |
| **`2000`** | `74` | `1075.18` | `1951.59` | **`0`** | **`9.6`** | `3.52` | `70.1` | `43.3 °C / 6.8%` | `MEDIUM / HIGH / MAX` |

> **Honest Engineering Notes:**
> - **\*`7 / 1,127` (`0.6%`) Transient Samples:** All 7 violations occurred during the sharp step-down from **`2000/1000 kbps → 250 kbps`**, while the 1-second sliding window still contained the previous second's high-bitrate frames. Steady-state compliance at `80`, `150`, `500`, `1000`, and `2000 kbps` was **100% (`0` violations)**.
> - **Power Flag (`0x50000`):** Historical (since boot) undervoltage/throttle bit from an earlier battery test; **zero active throttling** occurred during the benchmark (`lower bits = 0x0`).
> - **Measurement Boundary:** Explicitly tracks **IP-layer traffic** (payload + `8 B` UDP + `20 B` per `1480 B` IPv4 fragment), *not* Wi-Fi MAC/PHY airtime or retransmissions.

---

## 🏗️ IEEE System Architecture

Designed so both **technical and non-technical reviewers** can trace the complete control, video, and safety loops in one glance:

<div align="center">
  <img src="assets/starforge_bw_ieee_architecture.jpg" alt="Black and White IEEE System Architecture" width="95%" />
  <br />
  <sub><b>Figure 2:</b> Monochrome IEEE-format system architecture showing the Operator Laptop, Constrained Wireless Link, Raspberry Pi 5 Video/Link Manager, and ESP32-S3 Safety/Drive Subsystem.</sub>
</div>

<details>
<summary><b>View Interactive Mermaid Architecture Diagram</b></summary>

```mermaid
flowchart LR
    subgraph GS["I. Ground Station (Laptop — FastAPI + Flight Console)"]
        HUD["WASD Keycaps • Speed Gears • Radial Gauge • CSV Logger"]
    end

    subgraph RF["II. Constrained RF Link (80 kbps – 2 Mbps)"]
        CHA["UDP :9000 — 4B Binary Cmd + 10Hz HB"]
        CHB["UDP :8001 — Timestamped JPEG + Throttled TLM"]
    end

    subgraph PI["III. Onboard SBC (Raspberry Pi 5)"]
        CAM["V4L2 MJPG (640×480, Buf=1)<br/>+ In-Memory Resize & Q-Trim"]
        SCH["Traffic Budget Scheduler<br/>Drop-Pressure Hysteresis + Lock"]
        MON["20Hz Non-Blocking Cmd Rx<br/>+ 250ms LOS Monitor"]
    end

    subgraph MCU["IV. Safety MCU & Actuation"]
        S3["ESP32-S3 (char[64] Parser)<br/>450ms Watchdog • 5Hz STAT"]
        DRV["Dual IBT-2 / BTS7960<br/>4× 12V DC Geared Motors"]
    end

    HUD --> CHA --> MON -->|"USB-Serial 115200 bps"| S3 --> DRV
    S3 -.->|"STAT: L,R,FS,PWM"| MON
    CAM --> SCH --> CHB --> HUD
```

</details>

---

## 🔬 Protocol & Technology Stack Research

Every component and protocol was selected by explicit engineering trade-offs (full landscape document available in [`STARFORGE_Protocols_Tradeoffs.docx`](STARFORGE_Protocols_Tradeoffs.docx)):

| Layer / Link | Selected Technology | Alternatives Evaluated | Rationale & Trade-Off |
| :--- | :--- | :--- | :--- |
| **Control & Heartbeat** | **4-Byte Binary over UDP (`:9000`)** | TCP, HTTP REST, WebSockets, MQTT | **No handshake/retransmit stalls;** `32 B` IPv4/UDP packet (`2.56–5.12 kbps` @ `10–20 Hz`), latest-command semantics. Loss handled by `10 Hz` repeat + `250 ms` watchdog. |
| **Video Stream** | **In-Memory JPEG over UDP (`:8001`)** | H.264/RTSP, WebRTC, HTTP MJPEG (TCP), ROS 2 DDS | **Frame-independent & zero restart:** adapts `Res / FPS / Q / Grayscale` on the very next frame; `12 B` header (`frame_id, tx_ms`) tracks Frame Age. Trades lower bit-efficiency than H.264 for zero keyframe stalls. |
| **Telemetry** | **Throttled JSON over UDP (`:8001`)** | MQTT, gRPC, ROS 2 Topics | Zero broker overhead, scales **`8 Hz → 1.5 Hz`** under tight caps; human-readable & debuggable. |
| **Ground UI Link** | **Local HTTP MJPEG + WebSocket** | WebRTC, REST polling | Runs strictly on laptop loopback (`0 kbps` RF link impact) with live radial gauge & sparklines. |
| **SBC ↔ Safety MCU** | **USB-Serial UART (`115200 bps`)** | I2C, SPI, ESP-NOW, CAN | Noise-immune wired bus, single-cable `5V` power + data, trivial serial debugging (`M,L,R\n` / `S\n` / `STAT,...`). |
| **Motor Drive** | **Dual IBT-2 / BTS7960 (`20 kHz` PWM)** | L298N (`~2 A/ch`), TB6612FNG | High current & thermal headroom for parallel `12V` geared motors; `20 kHz` eliminates audible motor whine. |
| **Compute Split** | **Raspberry Pi 5 + ESP32-S3** | Pi-only GPIO, ESP32-CAM only | Fault isolation: even if the Pi freezes or crashes, **ESP32-S3 halts all 4 motors independently** within `450 ms`. |
| **Why Not ROS 2?** | **Plain Python + FastAPI + OpenCV** | ROS 2 Humble + DDS | DDS discovery and QoS headers add heavy background traffic and complexity incompatible with tight `80 kbps` 24-hour constraints. |

---

## 🧠 Why No LiDAR — & Why Deterministic V1 First

- **Why We Rejected LiDAR:**
  1. **Rule Alignment:** `HW-1` explicitly requires human teleoperation via a **live camera feed**.
  2. **Bandwidth Penalty:** A 2D LiDAR stream (`5–10 Hz`) consumes **`15–60+ kbps`**, starving your `80–250 kbps` video budget.
  3. **Single-Plane Blind Spots:** Budget 2D LiDAR misses bricks, ramps, and obstacles above/below its horizontal plane, whereas an elevated camera provides full 3D context.
- **Why Deterministic V1 Before AI:**
  - `TrafficBudgetScheduler` is **zero-training, predictable, and uses `0.6–3.5 ms` CPU**—guaranteed to work on *any* unknown venue floor and obstacle set.
  - **V2 Modules (Prepared Separately, Zero Risk to V1):**
    - [`rover_pi/v2_corridor_advisor.py`](rover_pi/v2_corridor_advisor.py) — Zero-training OpenCV `Canny + Lab` floor-contrast corridor advisor (`6.7–8.5 ms/frame`, 5-frame smoothing, `LEFT / STRAIGHT / RIGHT / NO SAFE SUGGESTION`).
    - [`scripts/export_executorch_int8.py`](scripts/export_executorch_int8.py) + [`rover_pi/edge_ai_advisor.py`](rover_pi/edge_ai_advisor.py) — Verified **ExecuTorch `1.5.1` + XNNPACK PT2E Dynamic INT8** export (`MobileNetV3-Small` `.pte`, **`2.40 MB`**) targeting Armv8.2-A NEON/SDOT on Pi 5.

---

## 🛠️ Mechanical & Electrical Engineering

<table>
  <tr>
    <td width="50%" align="center">
      <img src="assets/pvc_rover_concept_gallery.jpg" alt="4-Angle PVC Rover Concept Gallery" width="100%" />
      <br /><sub><b>Figure 3:</b> 4-angle PVC spaceframe rover concept.</sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/pvc_frame_cutlist_blueprint.png" alt="Exact PVC Pipe Cut-List Blueprint" width="100%" />
      <br /><sub><b>Figure 4:</b> Exact cm cut-list (<code>9/9 Tees, 5/5 Elbows, 228/304.8 cm</code> pipe).</sub>
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <img src="assets/rover_deck_wiring_layout.jpg" alt="Rover Deck Placement and Wiring Layout" width="76%" />
      <br /><sub><b>Figure 5:</b> Low-CoG battery placement, star-point power isolation (<code>15–20A</code> fuse + <code>5.1V/5A</code> switching buck for Pi 5), and signal/power wire separation.</sub>
    </td>
  </tr>
</table>

### Key Analytical Design Models
<details>
<summary><b>Expand Pre-Build Analytical Projections (Budget Slicing, Hysteresis, Stopping Distance)</b></summary>
<p align="center">
  <img src="assets/budget_allocation_chart.png" width="48%" alt="Budget Allocation Chart" />
  <img src="assets/adaptive_hysteresis_profile.png" width="48%" alt="Adaptive Hysteresis Profile" />
  <br />
  <img src="assets/stopping_distance_analysis.png" width="60%" alt="Stopping Distance Analysis" />
</p>
<sub><i>Note: These three charts are pre-build analytical design projections used to size control budgets and cap demo speed at <code>0.35–0.50 m/s</code>. Empirical physical run data is shown in Figure 1.</i></sub>
</details>

---

## 🚀 Reproducible Quickstart

### 1. Local Simulation (`--mock`, No Hardware Required)
```bash
pip install -r requirements.txt

# Terminal 1: Mock Rover Node
python rover_pi/rover_node.py --mock --ground-ip 127.0.0.1 --cap-kbps 250

# Terminal 2: Flight Telemetry Console
python ground_station/app.py --rover-ip 127.0.0.1
```
Open **http://localhost:8000** — test **`250 / 150 / 80 / 1000 kbps`**, **`W/A/S/D`**, **`Spacebar` E-Stop**, **`R` Reset**, and **`● Record CSV`**.

### 2. Physical Rover Deployment (`Pi 5 + ESP32-S3`)
1. Flash [`esp32_s3_firmware/starforge_rover_esp32s3/starforge_rover_esp32s3.ino`](esp32_s3_firmware/starforge_rover_esp32s3/starforge_rover_esp32s3.ino) via Arduino IDE (`Board: ESP32S3 Dev Module`, `USB CDC On Boot: Disabled`).
2. Copy `rover_pi/` to the Pi 5 and run:
   ```bash
   python3 ~/rover_pi/rover_node.py --ground-ip <LAPTOP_IP> --serial-port /dev/ttyACM0 --camera 0 --cap-kbps 250
   ```
3. Run the Ground Station on your laptop:
   ```bash
   python ground_station/app.py --rover-ip <PI_IP>
   ```
4. Analyze any exported benchmark CSV:
   ```bash
   python scripts/analyze_v1_csv.py path/to/starforge_v1_benchmark.csv
   ```

---

## 📁 Repository Structure

```text
├── assets/                          # Real benchmark plot, IEEE diagrams, PVC blueprint & wiring map
├── esp32_s3_firmware/
│   ├── starforge_rover_esp32s3/     # Production Dual BTS7960/IBT-2 + 450 ms watchdog + 5 Hz STAT
│   └── esp32_wifi_driver_test/      # Standalone ESP32-S3 Wi-Fi AP driver test sketch
├── ground_station/                  # FastAPI UDP bridge + High-Contrast Hybrid Flight Console HUD
├── rover_pi/
│   ├── bandwidth_manager.py         # Thread-safe scheduler, frag-aware meter & drop-pressure hysteresis
│   ├── rover_node.py                # V4L2 MJPG capture, Q-trimmer, 20 Hz UDP Rx, Pi health telemetry
│   ├── v2_corridor_advisor.py       # Separate V2 zero-training OpenCV corridor advisor
│   └── edge_ai_advisor.py           # Separate V2 ExecuTorch (.pte) advisory wrapper
├── scripts/                         # Benchmark runner, CSV analyzer, ExecuTorch export, diagrams
├── STARFORGE_HW1_REPORT.md          # Complete technical report & requirements traceability matrix
└── STARFORGE_Protocols_Tradeoffs.docx # Formatted protocol & trade-off research matrix
```
