"""Generate exact cm-marked PVC blueprint: 4 side crossbar Tees + 4 downward wheel Tees + 1 mast Tee = 9 Tees, 5 Elbows, 10ft pipe."""

import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle

os.makedirs("assets", exist_ok=True)


def draw_pipe(ax, x1, y1, x2, y2, label="", lw=6, color="#cbd5e1", edge="#334155", label_offset=(0, 0)):
    ax.plot([x1, x2], [y1, y2], color=edge, linewidth=lw + 2.2, solid_capstyle="butt", zorder=2)
    ax.plot([x1, x2], [y1, y2], color=color, linewidth=lw, solid_capstyle="butt", zorder=3)
    if label:
        mx, my = (x1 + x2) / 2 + label_offset[0], (y1 + y2) / 2 + label_offset[1]
        ax.text(mx, my, label, ha="center", va="center", fontsize=7.6, fontweight="bold",
                color="#0f172a", bbox=dict(boxstyle="round,pad=0.15", facecolor="#fef08a", edgecolor="#ca8a04", lw=0.8), zorder=6)


def draw_fitting(ax, x, y, name, kind="T"):
    if kind == "T_DOWN":
        fc, ec = "#a78bfa", "#5b21b6"  # Purple: downward wheel-drop Tees
    elif kind == "T":
        fc, ec = "#38bdf8", "#0369a1"  # Blue: crossbar / mast Tees
    else:
        fc, ec = "#fb923c", "#c2410c"  # Orange: Elbows
    c = Circle((x, y), radius=1.55, facecolor=fc, edgecolor=ec, linewidth=1.6, zorder=5)
    ax.add_patch(c)
    ax.text(x, y, name, ha="center", va="center", fontsize=7.3, fontweight="bold", color="#0f172a", zorder=7)


def main():
    fig = plt.figure(figsize=(14, 8.0), dpi=240)
    fig.patch.set_facecolor("#ffffff")

    ax_top = fig.add_axes([0.04, 0.14, 0.44, 0.74])
    ax_side = fig.add_axes([0.52, 0.34, 0.44, 0.54])
    ax_list = fig.add_axes([0.52, 0.05, 0.44, 0.25])

    fig.suptitle("STARFORGE HW-1 — PVC Pipe Rover Blueprint (9/9 Tees | 5/5 Elbows | 10 ft Pipe)",
                 fontsize=13, fontweight="bold", color="#0f172a", y=0.96)

    # --- 1. TOP-DOWN PLAN VIEW ---
    # Width: x=0 to x=30 (28cm bars); Length: y=0 (Rear E1/E2) to y=36 (Front E3/E4)
    # y positions: E1/E2=0, Wheel=6, Rear Crossbar=13, Front Crossbar=23, Wheel=30, E3/E4=36
    ax_top.set_xlim(-9, 39)
    ax_top.set_ylim(-6, 42)
    ax_top.set_aspect("equal")
    ax_top.grid(True, linestyle=":", color="#cbd5e1", zorder=0)
    ax_top.set_title("TOP-DOWN PLAN VIEW (Units: cm)", fontsize=10.5, fontweight="bold", color="#1e293b", pad=8)
    ax_top.set_xlabel("Width (cm)")
    ax_top.set_ylabel("Length — Rear (0) to Front (36 cm)")

    # Left & Right Side Rails (5 + 6 + 10 + 6 + 5)
    for x_pos, off in [(0, -3.3), (30, 3.3)]:
        draw_pipe(ax_top, x_pos, 0, x_pos, 6, "5 cm", label_offset=(off, 0))
        draw_pipe(ax_top, x_pos, 6, x_pos, 13, "6 cm", label_offset=(off, 0))
        draw_pipe(ax_top, x_pos, 13, x_pos, 23, "10 cm", label_offset=(off, 0))
        draw_pipe(ax_top, x_pos, 23, x_pos, 30, "6 cm", label_offset=(off, 0))
        draw_pipe(ax_top, x_pos, 30, x_pos, 36, "5 cm", label_offset=(off, 0))

    # Outer Rear & Front Bars + 2 Inner Crossbars
    draw_pipe(ax_top, 0, 0, 30, 0, "28 cm (Rear Bar)", label_offset=(0, -2.5))
    draw_pipe(ax_top, 0, 13, 30, 13, "28 cm (Crossbar 1)", label_offset=(0, -2.2))
    draw_pipe(ax_top, 0, 23, 15, 23, "13 cm", label_offset=(0, -2.2))
    draw_pipe(ax_top, 15, 23, 30, 23, "13 cm", label_offset=(0, -2.2))
    draw_pipe(ax_top, 0, 36, 30, 36, "28 cm (Front Bumper)", label_offset=(0, 2.5))

    # Electronics & Battery Deck area
    ax_top.add_patch(Rectangle((4, 13), 22, 10, facecolor="#dcfce7", edgecolor="#16a34a", linestyle="--", alpha=0.55, zorder=1))
    ax_top.text(15, 18, "Electronics & 12V Battery\n(Pi 4/5 + ESP32-S3 + Driver)", ha="center", va="center", fontsize=7.8, fontweight="bold", color="#166534")

    # 4 Wheels below T5-T8
    for wx, wy in [(-4.8, 3.0), (31.8, 3.0), (-4.8, 27.0), (31.8, 27.0)]:
        ax_top.add_patch(Rectangle((wx, wy), 3.0, 6.0, facecolor="#1e293b", edgecolor="#0f172a", zorder=4))

    # Fittings (Top View)
    draw_fitting(ax_top, 0, 0, "E1", "E")
    draw_fitting(ax_top, 30, 0, "E2", "E")
    draw_fitting(ax_top, 0, 36, "E3", "E")
    draw_fitting(ax_top, 30, 36, "E4", "E")

    draw_fitting(ax_top, 0, 6, "T5↓", "T_DOWN")
    draw_fitting(ax_top, 0, 30, "T6↓", "T_DOWN")
    draw_fitting(ax_top, 30, 6, "T7↓", "T_DOWN")
    draw_fitting(ax_top, 30, 30, "T8↓", "T_DOWN")

    draw_fitting(ax_top, 0, 13, "T1", "T")
    draw_fitting(ax_top, 0, 23, "T2", "T")
    draw_fitting(ax_top, 30, 13, "T3", "T")
    draw_fitting(ax_top, 30, 23, "T4", "T")
    draw_fitting(ax_top, 15, 23, "T9↑", "T")

    # --- 2. SIDE PROFILE VIEW ---
    ax_side.set_xlim(-5, 41)
    ax_side.set_ylim(-11, 33)
    ax_side.set_aspect("equal")
    ax_side.grid(True, linestyle=":", color="#cbd5e1", zorder=0)
    ax_side.set_title("SIDE PROFILE VIEW — Wheel Drop-Legs & Mast (Units: cm)", fontsize=10.5, fontweight="bold", color="#1e293b", pad=8)
    ax_side.set_xlabel("Rear (0 cm)  →  Front (36 cm)")
    ax_side.set_ylabel("Height (cm)")

    # Base rail segments
    draw_pipe(ax_side, 0, 0, 6, 0, "5", label_offset=(0, 2.2))
    draw_pipe(ax_side, 6, 0, 13, 0, "6", label_offset=(0, 2.2))
    draw_pipe(ax_side, 13, 0, 23, 0, "10", label_offset=(0, 2.2))
    draw_pipe(ax_side, 23, 0, 30, 0, "6", label_offset=(0, 2.2))
    draw_pipe(ax_side, 30, 0, 36, 0, "5", label_offset=(0, 2.2))

    # Downward Wheel Drop-Legs (6 cm down)
    draw_pipe(ax_side, 6, 0, 6, -6, "6 cm\n(Wheel)", label_offset=(-3.8, -1))
    draw_pipe(ax_side, 30, 0, 30, -6, "6 cm\n(Wheel)", label_offset=(3.8, -1))
    ax_side.add_patch(Circle((6, -6), radius=3.5, facecolor="none", edgecolor="#1e293b", linewidth=2.5, zorder=4))
    ax_side.add_patch(Circle((30, -6), radius=3.5, facecolor="none", edgecolor="#1e293b", linewidth=2.5, zorder=4))

    # Camera Mast on T9 (y=23)
    draw_pipe(ax_side, 23, 0, 23, 26, "26 cm (Mast)", label_offset=(4.8, 0))
    draw_pipe(ax_side, 23, 26, 27, 26, "4 cm", label_offset=(0, 2.2))
    ax_side.add_patch(Rectangle((27, 24.5), 2.5, 3.0, facecolor="#ef4444", edgecolor="#991b1b", zorder=6))
    ax_side.text(30.5, 26, "Pi Camera\n(Tilted Down)", ha="left", va="center", fontsize=8, fontweight="bold", color="#991b1b")

    # Fittings (Side View)
    draw_fitting(ax_side, 0, 0, "E1", "E")
    draw_fitting(ax_side, 6, 0, "T5↓", "T_DOWN")
    draw_fitting(ax_side, 13, 0, "T1", "T")
    draw_fitting(ax_side, 23, 0, "T2/T9↑", "T")
    draw_fitting(ax_side, 30, 0, "T6↓", "T_DOWN")
    draw_fitting(ax_side, 36, 0, "E3", "E")
    draw_fitting(ax_side, 23, 26, "E5", "E")

    # --- 3. CUT LIST & INVENTORY ---
    ax_list.axis("off")
    summary = (
        "EXACT PIPE CUT LIST (10 ft = 304.8 cm)                           FITTING INVENTORY (9/9 Tees + 5/5 Elbows)\n"
        "─────────────────────────────────────────────────────────        ────────────────────────────────────────────────────\n"
        "• 4 ×  5 cm  (Corner Elbows to Wheel Tees)        = 20 cm        • Side Crossbar Tees (4): T1, T2 (Left) & T3, T4 (Right)\n"
        "• 4 ×  6 cm  (Wheel Tees to Crossbar Tees)        = 24 cm        • Downward Wheel Tees (4): T5↓, T6↓, T7↓, T8↓ (Face DOWN)\n"
        "• 2 × 10 cm  (Between Crossbar 1 & Crossbar 2)    = 20 cm        • Mast Base Tee (1): T9↑ (Center of Front Crossbar) → 9 / 9\n"
        "• 4 ×  6 cm  (Downward Wheel-Drop Motor Stubs)    = 24 cm        • Elbows (5): E1–E4 (4 Outer Corners), E5 (Mast Top) → 5 / 5\n"
        "• 3 × 28 cm  (Rear Bar + Crossbar 1 + Bumper)     = 84 cm        • Total Pipe Used: 228 cm / 304.8 cm (76.8 cm spare!)\n"
        "• 2 × 13 cm  (Crossbar 2 Halves T2–T9–T4)         = 26 cm\n"
        "• 1 × 26 cm  (Mast) + 1 × 4 cm (Camera Tip)       = 30 cm        Note: Cut lengths include ~1.5 cm socket depth; dry-fit first!"
    )
    ax_list.text(0.01, 0.94, summary, ha="left", va="top", family="monospace", fontsize=8.1, color="#0f172a",
                 bbox=dict(boxstyle="round,pad=0.48", facecolor="#f8fafc", edgecolor="#94a3b8", lw=1.2))

    plt.savefig("assets/pvc_frame_cutlist_blueprint.png", dpi=240, bbox_inches="tight")
    plt.close()
    print("Updated assets/pvc_frame_cutlist_blueprint.png (9/9 Tees, 5/5 Elbows)")


if __name__ == "__main__":
    main()
