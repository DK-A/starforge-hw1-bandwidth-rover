"""
Thread-Safe Central Traffic Budget Scheduler & IP-Layer Bandwidth Meter for STARFORGE HW-1.

Fixes included:
  - threading.Lock() protecting shared sliding-window deque across command & video threads
  - MTU-aware IPv4/UDP fragmentation header accounting (20B per 1472B fragment + 8B UDP)
  - Exposes live Resolution, FPS, JPEG Quality, Grayscale, and Tier in telemetry
  - Hysteresis controller: fast step-down (>85%), slow step-up (<55% for 2.0s)
"""

from collections import deque
from dataclasses import dataclass
import math
import threading
import time
from typing import Deque, Tuple


IPV4_HEADER_BYTES = 20
UDP_HEADER_BYTES = 8
MAX_UDP_PAYLOAD_NO_FRAG = 1472  # 1500 MTU - 20 IPv4 - 8 UDP


def estimate_ip_udp_wire_bytes(udp_payload_bytes: int) -> int:
    """Estimate IP-layer bytes including IPv4 fragmentation headers."""
    if udp_payload_bytes <= 0:
        return 0
    num_frags = max(1, math.ceil((udp_payload_bytes + UDP_HEADER_BYTES) / 1480.0))
    return udp_payload_bytes + UDP_HEADER_BYTES + (num_frags * IPV4_HEADER_BYTES)


@dataclass(frozen=True)
class QualityProfile:
    name: str
    width: int
    height: int
    fps: int
    jpeg_quality: int
    grayscale: bool
    telemetry_hz: float


QUALITY_TIERS = [
    QualityProfile("ULTRA_LOW", 160, 120, 3, 18, True, 1.5),
    QualityProfile("LOW",       240, 180, 6, 28, False, 2.0),
    QualityProfile("MEDIUM",    320, 240, 10, 40, False, 4.0),
    QualityProfile("HIGH",      480, 360, 12, 55, False, 6.0),
    QualityProfile("MAX",       640, 480, 15, 70, False, 8.0),
]


class TrafficBudgetScheduler:
    """Thread-safe 1-second sliding-window IP-layer meter and budget scheduler."""

    def __init__(self, cap_kbps: float = 250.0, window_sec: float = 1.0):
        self.cap_kbps = max(40.0, float(cap_kbps))
        self.window_sec = window_sec
        self._samples: Deque[Tuple[float, int, str]] = deque()
        self._lock = threading.Lock()
        self.tier_index: int = 2  # Start at MEDIUM (320x240 @ 10 FPS)
        self._last_adapt_ts: float = 0.0
        self._low_util_since: float | None = None
        self._last_drop_ts: float = 0.0
        self._recent_drops: int = 0
        self.total_bytes: int = 0
        self.dropped_frames: int = 0

    def set_cap_kbps(self, cap_kbps: float) -> None:
        with self._lock:
            self.cap_kbps = max(40.0, float(cap_kbps))
            self._low_util_since = None
            self._recent_drops = 0
            # Snap immediately to a realistic starting tier for instant, clear cap transitions
            if self.cap_kbps <= 95.0:
                self.tier_index = 0  # ULTRA_LOW (160x120 GRAY)
            elif self.cap_kbps <= 170.0:
                self.tier_index = 1  # LOW (240x180)
            elif self.cap_kbps <= 280.0:
                self.tier_index = 2  # MEDIUM (320x240)
            elif self.cap_kbps <= 500.0:
                self.tier_index = 3  # HIGH (480x360)
            else:
                self.tier_index = 4  # MAX (640x480 @ 15 FPS Q70)

    def record_packet(self, udp_payload_bytes: int, category: str = "video") -> int:
        """Record transmitted/received packet bytes at the IP layer (fragmentation-aware)."""
        wire_bytes = estimate_ip_udp_wire_bytes(udp_payload_bytes)
        now = time.monotonic()
        with self._lock:
            self._samples.append((now, wire_bytes, category))
            self.total_bytes += wire_bytes
            self._prune_locked(now)
        return wire_bytes

    def _prune_locked(self, now: float) -> None:
        cutoff = now - self.window_sec
        while self._samples and self._samples[0][0] < cutoff:
            self._samples.popleft()

    def _usage_locked(self, now: float) -> dict:
        self._prune_locked(now)
        by_cat = {"video": 0, "telemetry": 0, "command": 0}
        for _, nbytes, cat in self._samples:
            by_cat[cat] = by_cat.get(cat, 0) + nbytes

        scale = 8.0 / (self.window_sec * 1000.0)
        video_kbps = by_cat["video"] * scale
        telem_kbps = by_cat["telemetry"] * scale
        cmd_kbps = by_cat["command"] * scale
        total_kbps = video_kbps + telem_kbps + cmd_kbps
        utilization = (total_kbps / self.cap_kbps) * 100.0 if self.cap_kbps > 0 else 0.0
        profile = QUALITY_TIERS[self.tier_index]

        return {
            "total_kbps": round(total_kbps, 2),
            "video_kbps": round(video_kbps, 2),
            "telemetry_kbps": round(telem_kbps, 2),
            "command_kbps": round(cmd_kbps, 2),
            "cap_kbps": round(self.cap_kbps, 1),
            "utilization_pct": round(utilization, 1),
            "exceeded": total_kbps > self.cap_kbps,
            "dropped_frames": self.dropped_frames,
            "total_kb": round(self.total_bytes / 1024.0, 2),
            "tier": profile.name,
            "resolution": f"{profile.width}x{profile.height}",
            "fps": profile.fps,
            "jpeg_quality": profile.jpeg_quality,
            "grayscale": profile.grayscale,
            "measurement_boundary": "IP-layer (payload + UDP + fragmented IPv4 headers)",
        }

    def get_usage(self) -> dict:
        """Return IP-layer bandwidth breakdown in kbps."""
        with self._lock:
            return self._usage_locked(time.monotonic())

    @property
    def current_profile(self) -> QualityProfile:
        with self._lock:
            return QUALITY_TIERS[self.tier_index]

    def get_frame_byte_budget(self, fps: int, reserved_kbps: float = 12.0) -> int:
        """Target max UDP payload bytes per video frame so frames fit smoothly without dropping."""
        with self._lock:
            avail_kbps = max(16.0, self.cap_kbps - reserved_kbps)
        return max(800, int((avail_kbps * 1000.0 / 8.0) / max(1, fps)))

    def can_send_video_frame(self, udp_payload_bytes: int, safety_margin_kbps: float = 6.0) -> bool:
        """Hard budget guard: drop frame if sending it (+ fragmentation headers) would breach cap."""
        est_wire_bytes = estimate_ip_udp_wire_bytes(udp_payload_bytes)
        now = time.monotonic()
        with self._lock:
            usage = self._usage_locked(now)
            projected_kbps = usage["total_kbps"] + (est_wire_bytes * 8.0 / (self.window_sec * 1000.0))
            allowed = projected_kbps <= max(20.0, self.cap_kbps - safety_margin_kbps)
            if not allowed:
                self.dropped_frames += 1
                self._recent_drops += 1
                self._last_drop_ts = now
            return allowed

    def adapt(self) -> QualityProfile:
        """Hysteresis controller: step down fast on high load OR frame drops; step up slowly only with zero drops."""
        now = time.monotonic()
        with self._lock:
            usage = self._usage_locked(now)
            util = usage["utilization_pct"]
            drop_pressure = self._recent_drops > 0 or (self._last_drop_ts > 0 and (now - self._last_drop_ts) < 0.8)

            if util > 85.0 or self._recent_drops > 0:
                self._low_util_since = None
                if self.tier_index > 0 and (now - self._last_adapt_ts >= 0.4):
                    self.tier_index -= 1
                    self._last_adapt_ts = now
                    self._recent_drops = 0
            elif util < 55.0 and not drop_pressure:
                if self._low_util_since is None:
                    self._low_util_since = now
                elif (now - self._low_util_since >= 2.0) and self.tier_index < len(QUALITY_TIERS) - 1:
                    self.tier_index += 1
                    self._last_adapt_ts = now
                    self._low_util_since = None
            else:
                self._low_util_since = None

            return QUALITY_TIERS[self.tier_index]
