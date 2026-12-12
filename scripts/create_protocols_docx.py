"""Generate a formatted landscape Word document for the STARFORGE HW-1 protocols table."""

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn, nsdecls


def set_cell_shading(cell, fill_hex: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def set_cell_margins(cell, top=110, bottom=110, left=140, right=140) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for m, val in [("top", top), ("bottom", bottom), ("left", left), ("right", right)]:
        node = OxmlElement(f"w:{m}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def main() -> None:
    doc = Document()

    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width = Inches(11.69)
    section.page_height = Inches(8.27)
    section.top_margin = Inches(0.6)
    section.bottom_margin = Inches(0.6)
    section.left_margin = Inches(0.6)
    section.right_margin = Inches(0.6)

    title = doc.add_heading("STARFORGE HW-1: Protocols & Trade-Off Analysis", level=1)
    title.runs[0].font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

    subtitle = doc.add_paragraph(
        "Bandwidth-Capped Teleoperation Rover — Complete Link-by-Link Protocol Selection Matrix"
    )
    subtitle.runs[0].font.size = Pt(10.5)
    subtitle.runs[0].font.color.rgb = RGBColor(0x47, 0x55, 0x69)

    headers = ["Link", "Our Protocol", "Alternatives Considered", "Why We Chose Ours (Trade-Off)"]
    rows = [
        (
            "Control & Heartbeat\n(Laptop -> Pi)",
            "Custom 4-Byte Binary over UDP (:9000)",
            "TCP, HTTP REST, WebSockets, MQTT",
            "Zero handshake/retransmit stalls; tiny 32 B IPv4/UDP packet; latest-command semantics (stale steering discarded).",
            "No delivery guarantee — solved by 10 Hz repeat sending + 250 ms watchdog.",
        ),
        (
            "Video Stream\n(Pi -> Laptop)",
            "Timestamped JPEG Frames over UDP (:8001)",
            "RTSP/H.264, WebRTC, MJPEG/HTTP (TCP), ROS 2 DDS",
            "Frame-independent (1 lost frame does not corrupt the next), instant per-frame resize/quality change with zero encoder restart, simple 12 B header for Frame Age.",
            "Less compression than H.264/H.265; multi-fragment UDP frames risk drop over noisy Wi-Fi.",
        ),
        (
            "Telemetry\n(Pi -> Laptop)",
            "Throttled JSON over UDP (:8001)",
            "MQTT, gRPC, ROS 2 Topics",
            "Zero broker overhead, readable/debuggable, rate scales down (8 Hz -> 1 Hz) under tight caps.",
            "Slightly larger than packed binary (~140 B), acceptable at 1–8 Hz.",
        ),
        (
            "Ground Station UI\n(Backend <-> Browser)",
            "HTTP MJPEG + WebSocket (local loopback only)",
            "WebRTC, Polling REST",
            "Zero Wi-Fi cap impact (runs locally inside the laptop), instant browser rendering with live sparkline.",
            "Not used over the constrained rover link.",
        ),
        (
            "Pi 5 <-> ESP32-S3",
            "USB-Serial UART (115200 bps, ASCII M,L,R\\n)",
            "I2C, SPI, Wi-Fi/ESP-NOW, CAN",
            "Wired, noise-immune, powers the ESP32-S3 from one cable, easy to debug in Serial Monitor.",
            "Requires one USB port; slightly more bytes than binary UART (negligible on a wired link).",
        ),
        (
            "ESP32-S3 <-> Drivers",
            "20 kHz LEDC PWM + Enable Pins",
            "Low-freq PWM (1 kHz), Servo/ESC PPM",
            "Above audible range (quiet motors), smooth low-speed control.",
            "Slightly higher switching loss in MOSFETs than 5 kHz (easily handled by BTS7960).",
        ),
        (
            "Wireless Medium",
            "Dedicated Laptop Wi-Fi Hotspot (Local LAN)",
            "Venue Wi-Fi, LoRa, Bluetooth/BLE, NRF24",
            "High headroom for testing caps (80–250+ kbps), no venue firewall/isolation.",
            "Shorter range than LoRa (acceptable for indoor obstacle course).",
        ),
    ]

    col_widths = [Inches(1.85), Inches(2.25), Inches(2.15), Inches(4.24)]
    table = doc.add_table(rows=1, cols=4)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    table.autofit = False

    hdr_cells = table.rows[0].cells
    for i, text in enumerate(headers):
        cell = hdr_cells[i]
        cell.width = col_widths[i]
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        set_cell_shading(cell, "0F172A")
        set_cell_margins(cell)
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(3)
        p.paragraph_format.space_after = Pt(3)
        run = p.add_run(text)
        run.bold = True
        run.font.size = Pt(10)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    for r_idx, (link, proto, alts, wins, tradeoff) in enumerate(rows):
        cells = table.add_row().cells
        bg = "F8FAFC" if r_idx % 2 == 1 else "FFFFFF"
        vals = [link, proto, alts, None]
        for i, val in enumerate(vals):
            cell = cells[i]
            cell.width = col_widths[i]
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            set_cell_shading(cell, bg)
            set_cell_margins(cell)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(3)
            p.paragraph_format.space_after = Pt(3)
            if i == 0:
                run = p.add_run(val)
                run.bold = True
                run.font.size = Pt(9.5)
                run.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)
            elif i < 3:
                run = p.add_run(val)
                run.font.size = Pt(9.5)
            else:
                r1 = p.add_run("Wins: ")
                r1.bold = True
                r1.font.size = Pt(9.5)
                r1.font.color.rgb = RGBColor(0x15, 0x80, 0x3D)
                r2 = p.add_run(wins + "\n")
                r2.font.size = Pt(9.5)
                r3 = p.add_run("Trade-off: ")
                r3.bold = True
                r3.font.size = Pt(9.5)
                r3.font.color.rgb = RGBColor(0xB9, 0x1C, 0x1C)
                r4 = p.add_run(tradeoff)
                r4.font.size = Pt(9.5)

    note = doc.add_paragraph()
    note.paragraph_format.space_before = Pt(12)
    nr = note.add_run("Note on ROS 2 / DDS: ")
    nr.bold = True
    nr.font.size = Pt(9.2)
    nr2 = note.add_run(
        "ROS 2 DDS discovery and QoS headers add heavy background traffic and complexity, "
        "making it harder to keep strictly under an 80 kbps cap during a 24-hour hackathon."
    )
    nr2.font.size = Pt(9.2)
    nr2.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

    out_path = r"f:\HACKATHONS\STARFORGE\STARFORGE_Protocols_Tradeoffs.docx"
    doc.save(out_path)
    print(f"Saved {out_path}")


if __name__ == "__main__":
    main()
