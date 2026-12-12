"""Starter Layer 1 deterministic SVG generator (no <text>, opaque background)."""

from __future__ import annotations

import math


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def generate_frame(
    frame_idx: int,
    t: float,
    total_frames: int,
    config: dict,
    scene: dict,
) -> str:
    w = int(config["width"])
    h = int(config["height"])
    dur = max(0.001, float(scene["duration"]))
    p = _clamp(t / dur)
    beats = scene.get("beats", {})
    pulse_t = float(beats.get("accent_pulse", dur * 0.5))
    pulse = math.exp(-((t - pulse_t) / 0.35) ** 2)

    cx1 = w * (0.28 + 0.14 * math.sin(p * math.pi * 1.4))
    cy1 = h * (0.36 + 0.10 * math.cos(p * math.pi * 1.1))
    r1 = min(w, h) * (0.28 + 0.05 * pulse)

    cx2 = w * (0.74 - 0.12 * math.cos(p * math.pi * 1.2))
    cy2 = h * (0.64 - 0.08 * math.sin(p * math.pi * 1.3))
    r2 = min(w, h) * (0.24 + 0.04 * pulse)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#07090f"/>
      <stop offset="100%" stop-color="#0d1322"/>
    </linearGradient>
    <filter id="softGlow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="48"/>
    </filter>
  </defs>
  <rect width="100%" height="100%" fill="url(#bgGrad)"/>
  <g filter="url(#softGlow)">
    <circle cx="{cx1:.2f}" cy="{cy1:.2f}" r="{r1:.2f}" fill="#38bdf8" fill-opacity="0.45"/>
    <circle cx="{cx2:.2f}" cy="{cy2:.2f}" r="{r2:.2f}" fill="#818cf8" fill-opacity="0.40"/>
  </g>
</svg>
"""
