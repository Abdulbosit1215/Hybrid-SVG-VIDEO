"""Starter Layer 1 deterministic SVG generator (no <text>, opaque background)."""

from __future__ import annotations

import math


def _clamp(val: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, val))


def _ease_out_cubic(x: float) -> float:
    x = _clamp(x)
    return 1.0 - (1.0 - x) ** 3


def generate_frame(
    frame_idx: int,
    t: float,
    total_frames: int,
    config: dict,
    scene: dict,
) -> str:
    """Return a deterministic SVG string for timestamp t (seconds)."""
    w = int(config["width"])
    h = int(config["height"])
    dur = max(0.001, float(scene["duration"]))
    progress = _clamp(t / dur)

    beats = scene.get("beats", {})
    pulse_t = float(beats.get("accent_pulse", dur * 0.5))
    pulse = math.exp(-((t - pulse_t) / 0.35) ** 2)

    cx1 = w * (0.28 + 0.14 * math.sin(progress * math.pi * 1.4))
    cy1 = h * (0.36 + 0.10 * math.cos(progress * math.pi * 1.1))
    r1 = min(w, h) * (0.28 + 0.05 * pulse)

    cx2 = w * (0.74 - 0.12 * math.cos(progress * math.pi * 1.2))
    cy2 = h * (0.64 - 0.08 * math.sin(progress * math.pi * 1.3))
    r2 = min(w, h) * (0.24 + 0.04 * pulse)

    ring_r = min(w, h) * (0.18 + 0.16 * _ease_out_cubic(progress))
    ring_opacity = 0.22 + 0.25 * pulse
    rot = progress * 45.0

    # Subtle architectural grid lines
    grid_lines: list[str] = []
    step = max(60, w // 16)
    for x in range(step, w, step):
        grid_lines.append(
            f'<line x1="{x}" y1="0" x2="{x}" y2="{h}" stroke="#1f2937" stroke-opacity="0.28" stroke-width="1"/>'
        )
    for y in range(step, h, step):
        grid_lines.append(
            f'<line x1="0" y1="{y}" x2="{w}" y2="{y}" stroke="#1f2937" stroke-opacity="0.28" stroke-width="1"/>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#07090f"/>
      <stop offset="50%" stop-color="#0d1322"/>
      <stop offset="100%" stop-color="#080c16"/>
    </linearGradient>
    <radialGradient id="orbA" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="orbB" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#818cf8" stop-opacity="0.48"/>
      <stop offset="100%" stop-color="#818cf8" stop-opacity="0"/>
    </radialGradient>
    <filter id="softGlow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="48"/>
    </filter>
  </defs>

  <!-- Mandatory opaque background rect (prevents RIFE alpha corruption) -->
  <rect width="100%" height="100%" fill="url(#bgGrad)"/>

  <g>{"".join(grid_lines)}</g>

  <g filter="url(#softGlow)">
    <circle cx="{cx1:.2f}" cy="{cy1:.2f}" r="{r1:.2f}" fill="url(#orbA)"/>
    <circle cx="{cx2:.2f}" cy="{cy2:.2f}" r="{r2:.2f}" fill="url(#orbB)"/>
  </g>

  <g transform="translate({w / 2:.2f}, {h / 2:.2f}) rotate({rot:.2f})">
    <circle r="{ring_r:.2f}" fill="none" stroke="#38bdf8" stroke-opacity="{ring_opacity:.3f}" stroke-width="2.5" stroke-dasharray="18 12"/>
    <circle r="{ring_r * 0.72:.2f}" fill="none" stroke="#94a3b8" stroke-opacity="0.22" stroke-width="1.5"/>
  </g>
</svg>
"""
