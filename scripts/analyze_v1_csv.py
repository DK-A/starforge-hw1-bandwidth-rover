"""Analyze real STARFORGE V1 hardware benchmark CSV and generate judge-ready plots."""

import sys
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

CSV_PATH = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\Asus\Downloads\starforge_v1_benchmark_1797100821608.csv"
df = pd.read_csv(CSV_PATH)
df["ts"] = pd.to_datetime(df["ts"])
df["t_sec"] = (df["ts"] - df["ts"].iloc[0]).dt.total_seconds()

print(f"Total samples: {len(df)} | Duration: {df['t_sec'].max():.1f} s")
print("\n=== PER-CAP REAL HARDWARE SUMMARY ===")
for cap, g in df.groupby("cap_kbps"):
    viol = int((g["total_kbps"] > g["cap_kbps"]).sum())
    print(
        f"Cap {cap:>6.0f} kbps | n={len(g):>3} | Avg={g['total_kbps'].mean():>6.2f} "
        f"| Peak={g['total_kbps'].max():>6.2f} | Viol={viol} "
        f"| RxFPS={g['rx_fps'].mean():>4.1f} | Enc={g['encode_ms'].mean():>4.2f}ms "
        f"| CmdAge={g['cmd_age_ms'].mean():>4.1f}ms | Drop={int(g['dropped_frames'].max()-g['dropped_frames'].min())} "
        f"| Temp={g['temp_c'].mean():>4.1f}C | RAM={g['ram_pct'].mean():>4.1f}% "
        f"| Tiers={g['tier'].value_counts().to_dict()}"
    )

print(f"\nOverall Cap Violations: {int((df['total_kbps'] > df['cap_kbps']).sum())} / {len(df)} samples")
print(f"Throttle Flags Seen: {df['throttled'].unique().tolist()}")

# Generate 3-panel real hardware benchmark plot
fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(10.5, 7.6), dpi=200, sharex=True,
                                     gridspec_kw={"height_ratios": [2.2, 1.1, 1.1]})
fig.patch.set_facecolor("#ffffff")

# Panel 1: Real IP-Layer Bandwidth vs Organizer Cap
ax1.step(df["t_sec"], df["cap_kbps"], where="post", color="#dc2626", linestyle="--", lw=2, label="Configured Cap (kbps)")
ax1.plot(df["t_sec"], df["total_kbps"], color="#2563eb", lw=1.8, label="Measured IP-Layer Total (kbps)")
ax1.fill_between(df["t_sec"], df["total_kbps"], 0, color="#2563eb", alpha=0.10)
ax1.set_ylabel("Bandwidth (kbps)")
ax1.set_title("STARFORGE HW-1 — Measured Physical Rover V1 Benchmark (Real Hardware Run)",
              fontsize=12.5, fontweight="bold", pad=10)
ax1.grid(True, linestyle=":", color="#cbd5e1")
ax1.legend(loc="upper right", frameon=True)

# Panel 2: Measured Rx FPS
ax2.plot(df["t_sec"], df["rx_fps"], color="#15803d", lw=1.8, label="Measured Rx FPS")
ax2.set_ylabel("Rx FPS")
ax2.grid(True, linestyle=":", color="#cbd5e1")
ax2.legend(loc="upper right", frameon=True)

# Panel 3: Pi Encode Time & Command Age (ms)
ax3.plot(df["t_sec"], df["encode_ms"], color="#0891b2", lw=1.6, label="Pi Encode Time (ms)")
ax3.plot(df["t_sec"], df["cmd_age_ms"], color="#d97706", lw=1.6, label="Command Age (ms)")
ax3.set_ylabel("Latency (ms)")
ax3.set_xlabel("Elapsed Time (seconds)")
ax3.grid(True, linestyle=":", color="#cbd5e1")
ax3.legend(loc="upper right", frameon=True)

plt.tight_layout()
out_path = "assets/v1_real_hardware_benchmark.png"
plt.savefig(out_path, dpi=200, bbox_inches="tight")
plt.close()
print(f"\nSaved plot to {out_path}")
