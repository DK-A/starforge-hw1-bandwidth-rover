"""Generate physical placement & wiring diagram for 12V Lead-Acid, 2 Motor Drivers, Pi 5, and ESP32-S3."""

import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

os.makedirs("assets", exist_ok=True)


def box(ax, x, y, w, h, title, sub, fc, ec, lw=1.8):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.05,rounding_size=0.18",
                                facecolor=fc, edgecolor=ec, linewidth=lw, zorder=3))
    ax.text(x + w / 2, y + h * 0.65, title, ha="center", va="center", fontsize=9.5, fontweight="bold", color="#0f172a", zorder=4)
    ax.text(x + w / 2, y + h * 0.30, sub, ha="center", va="center", fontsize=7.6, color="#334155", zorder=4)


def wire(ax, x1, y1, x2, y2, label="", color="#dc2626", lw=2.0, ls="-", off=(0, 0.18)):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.25", color=color, lw=lw, linestyle=ls), zorder=5)
    if label:
        ax.text((x1 + x2) / 2 + off[0], (y1 + y2) / 2 + off[1], label, ha="center", va="center",
                fontsize=7.3, fontweight="bold", color=color,
                bbox=dict(boxstyle="round,pad=0.14", facecolor="#ffffff", edgecolor="none", alpha=0.9), zorder=6)


def main():
    fig, ax = plt.subplots(figsize=(13, 7.2), dpi=220)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#ffffff")
    ax.set_xlim(0, 13)
    ax.set_ylim(0, 7.6)
    ax.axis("off")

    ax.text(6.5, 7.3, "STARFORGE HW-1 — Component Placement & Wiring Map",
            ha="center", va="center", fontsize=13, fontweight="bold", color="#0f172a")
    ax.text(6.5, 6.98, "Top-Down Deck Layout: 12V Lead-Acid Battery (Bottom/Center) + Pi 5 + ESP32-S3 + 2 Motor Drivers",
            ha="center", va="center", fontsize=9, color="#475569")

    # Outer chassis outline
    ax.add_patch(FancyBboxPatch((1.2, 0.6), 10.6, 6.0, boxstyle="round,pad=0.05,rounding_size=0.2",
                                facecolor="#f8fafc", edgecolor="#64748b", linestyle="--", linewidth=1.5, zorder=1))
    ax.text(6.5, 6.42, "FRONT (Camera Mast on Crossbar 2)  ▲", ha="center", va="center", fontsize=8.5, fontweight="bold", color="#334155")

    # 12V Lead-Acid Battery (Heavy -> dead center, strapped under/between crossbars)
    box(ax, 4.7, 1.0, 3.6, 1.4, "12V Lead-Acid Battery", "Heavy! Strap LOW & DEAD-CENTER\n+ Inline Main Fuse (15–20A) + Switch", "#fef3c7", "#b45309")

    # 5V / 5A Buck Converter (for Pi 5)
    box(ax, 4.9, 2.85, 3.2, 0.9, "5V / 5A Buck Converter", "Step-down 12V → 5V (Dedicated for Pi 5)", "#ffedd5", "#c2410c")

    # Raspberry Pi 5 & ESP32-S3 (Top Deck Plate)
    box(ax, 3.6, 4.35, 2.7, 1.4, "Raspberry Pi 5 (Top Deck)", "CSI/USB Camera + Wi-Fi\nPowered via 5V/5A USB-C", "#dcfce7", "#15803d")
    box(ax, 6.8, 4.35, 2.6, 1.4, "ESP32-S3 (Top Deck)", "Powered & Controlled via\nUSB Cable from Pi 5", "#dbeafe", "#1d4ed8")

    # 2 Motor Drivers (Left & Right edges near wheels)
    box(ax, 1.5, 2.35, 2.3, 1.5, "Left Motor Driver", "Ch. A/B → FL + RL Motors\n12V In + PWM/DIR from S3", "#fee2e2", "#b91c1c")
    box(ax, 9.2, 2.35, 2.3, 1.5, "Right Motor Driver", "Ch. A/B → FR + RR Motors\n12V In + PWM/DIR from S3", "#fee2e2", "#b91c1c")

    # 4 Motors (outside corners)
    box(ax, 0.1, 4.7, 1.1, 0.9, "FL 12V", "Motor", "#e2e8f0", "#334155")
    box(ax, 0.1, 0.9, 1.1, 0.9, "RL 12V", "Motor", "#e2e8f0", "#334155")
    box(ax, 11.8, 4.7, 1.1, 0.9, "FR 12V", "Motor", "#e2e8f0", "#334155")
    box(ax, 11.8, 0.9, 1.1, 0.9, "RR 12V", "Motor", "#e2e8f0", "#334155")

    # Power wires (Red/Orange)
    wire(ax, 4.7, 1.7, 2.65, 2.35, "12V + GND", color="#dc2626", off=(-0.4, 0.22))
    wire(ax, 8.3, 1.7, 10.35, 2.35, "12V + GND", color="#dc2626", off=(0.4, 0.22))
    wire(ax, 6.5, 2.4, 6.5, 2.85, "12V", color="#dc2626", off=(0.35, 0))
    wire(ax, 5.7, 3.75, 5.0, 4.35, "5V / 5A", color="#ea580c", off=(-0.55, 0))

    # USB Data + Power (Pi 5 -> ESP32-S3)
    wire(ax, 6.3, 5.05, 6.8, 5.05, "USB", color="#1d4ed8", off=(0, 0.25))

    # Signal wires (ESP32-S3 -> Drivers)
    wire(ax, 6.8, 4.55, 3.8, 3.55, "GPIO (PWM+DIR+GND)", color="#2563eb", ls="--", off=(-0.3, 0.22))
    wire(ax, 8.8, 4.35, 10.35, 3.85, "GPIO (PWM+DIR+GND)", color="#2563eb", ls="--", off=(0.45, 0.22))

    # Motor outputs
    wire(ax, 1.5, 3.5, 1.2, 5.0, "", color="#0f172a")
    wire(ax, 1.5, 2.7, 1.2, 1.4, "", color="#0f172a")
    wire(ax, 11.5, 3.5, 11.8, 5.0, "", color="#0f172a")
    wire(ax, 11.5, 2.7, 11.8, 1.4, "", color="#0f172a")

    ax.text(6.5, 0.22, "CRITICAL: Tie ESP32-S3 GND to Both Motor Driver Logic GNDs!  |  Keep 12V motor wires short & thick (14–16 AWG).",
            ha="center", va="center", fontsize=8.3, fontweight="bold", color="#991b1b")

    plt.tight_layout()
    plt.savefig("assets/rover_deck_wiring_layout.png", dpi=220, bbox_inches="tight")
    plt.close()
    print("Generated assets/rover_deck_wiring_layout.png")


if __name__ == "__main__":
    main()
