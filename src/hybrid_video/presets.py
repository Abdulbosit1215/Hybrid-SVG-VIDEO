"""Phase 5 reusable motion-design presets (Layer 1 SVG + Layer 2 HTML pairs)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MotionPreset:
    id: str
    name: str
    description: str
    default_duration: float
    default_beats: dict[str, float]
    bg_generator: str
    fg_overlay: str


# ---------------------------------------------------------------------------
# 1. Product Reveal
# ---------------------------------------------------------------------------
PRODUCT_REVEAL_BG = '''"""Product Reveal — Layer 1 dark-chrome hardware glow and specular sweep."""

from __future__ import annotations

import math


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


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
    w = int(config["width"])
    h = int(config["height"])
    dur = max(0.001, float(scene["duration"]))
    p = _clamp(t / dur)
    beats = scene.get("beats", {})
    pulse_t = float(beats.get("accent_pulse", dur * 0.5))
    pulse = math.exp(-((t - pulse_t) / 0.30) ** 2)

    # Specular diagonal sweep across the frame
    sweep_x = -w * 0.4 + p * (w * 1.8)
    card_w = w * 0.42
    card_h = h * 0.48
    card_x = (w - card_w) * 0.5
    card_y = (h - card_h) * 0.52 - 22.0 * _ease_out_cubic(p)
    glow_r = min(w, h) * (0.34 + 0.06 * pulse)

    # Fine chrome horizon lines
    lines = []
    for i in range(12):
        y = int(h * (0.58 + i * 0.036))
        op = max(0.04, 0.24 - i * 0.018)
        lines.append(
            f'<line x1="0" y1="{y}" x2="{w}" y2="{y}" stroke="#64748b" stroke-opacity="{op:.3f}" stroke-width="1"/>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <linearGradient id="studioBg" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#05070b"/>
      <stop offset="55%" stop-color="#0b101b"/>
      <stop offset="100%" stop-color="#06080d"/>
    </linearGradient>
    <radialGradient id="rimGlow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="{0.48 + 0.22 * pulse:.3f}"/>
      <stop offset="55%" stop-color="#6366f1" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#6366f1" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="chassisGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#1e293b"/>
      <stop offset="50%" stop-color="#0f172a"/>
      <stop offset="100%" stop-color="#1e293b"/>
    </linearGradient>
    <linearGradient id="sweepGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0"/>
      <stop offset="50%" stop-color="#e0f2fe" stop-opacity="{0.22 + 0.16 * pulse:.3f}"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>
    <filter id="chromeBlur" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="54"/>
    </filter>
  </defs>

  <rect width="100%" height="100%" fill="url(#studioBg)"/>
  <g>{"".join(lines)}</g>

  <g filter="url(#chromeBlur)">
    <circle cx="{w * 0.5:.1f}" cy="{h * 0.48:.1f}" r="{glow_r:.1f}" fill="url(#rimGlow)"/>
  </g>

  <rect x="{card_x:.1f}" y="{card_y:.1f}" width="{card_w:.1f}" height="{card_h:.1f}" rx="28"
        fill="url(#chassisGrad)" stroke="#94a3b8" stroke-opacity="{0.35 + 0.25 * pulse:.3f}" stroke-width="2"/>
  <rect x="{card_x + 18:.1f}" y="{card_y + 18:.1f}" width="{card_w - 36:.1f}" height="{card_h - 36:.1f}" rx="18"
        fill="#070b14" stroke="#38bdf8" stroke-opacity="0.25" stroke-width="1"/>

  <g transform="translate({sweep_x:.1f}, 0) skewX(-22)">
    <rect x="0" y="0" width="{w * 0.18:.1f}" height="{h}" fill="url(#sweepGrad)"/>
  </g>
</svg>
"""
'''

PRODUCT_REVEAL_FG = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Product Reveal Overlay</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    html, body {
      width: 100%; height: 100%; overflow: hidden;
      background: transparent;
      font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, "Inter", sans-serif;
      -webkit-font-smoothing: antialiased;
    }
    .frame {
      width: 100%; height: 100%;
      display: flex; flex-direction: column;
      align-items: center; justify-content: center;
      gap: 20px; color: #f8fafc; text-align: center;
    }
    .tag {
      font-size: 16px; font-weight: 700; letter-spacing: 0.2em;
      color: #7dd3fc; text-transform: uppercase; opacity: 0;
    }
    .headline {
      font-size: 84px; font-weight: 800; letter-spacing: -0.03em;
      line-height: 1.02; color: #ffffff; opacity: 0;
    }
    .specs {
      display: flex; gap: 14px; margin-top: 8px; opacity: 0;
    }
    .pill {
      padding: 8px 18px; border-radius: 6px;
      border: 1px solid rgba(148, 163, 184, 0.35);
      background: rgba(15, 23, 42, 0.72);
      font-size: 16px; font-weight: 600; color: #e2e8f0;
      letter-spacing: 0.04em;
    }
  </style>
</head>
<body>
  <div class="frame">
    <div id="tag" class="tag">SERIES ONE HARDWARE</div>
    <h1 id="headline" class="headline">Engineered in Chrome</h1>
    <div id="specs" class="specs">
      <span class="pill">60 FPS Native UI</span>
      <span class="pill">RIFE v4.6 Motion</span>
      <span class="pill">Zero Text Smear</span>
    </div>
  </div>
  <script>
    const cfg = window.__SCENE_CONFIG__ || {
      duration: 3.5,
      beats: { title_in: 0.35, accent_pulse: 1.75, outro_fade: 2.9 }
    };
    const elTag = document.getElementById("tag");
    const elHead = document.getElementById("headline");
    const elSpecs = document.getElementById("specs");

    const clamp = (v, lo = 0, hi = 1) => Math.max(lo, Math.min(hi, v));
    const easeOut = (x) => 1 - Math.pow(1 - clamp(x), 3);

    window.__seekTo = function (t) {
      const b = cfg.beats || {};
      const dur = cfg.duration || 3.5;
      const tIn = b.title_in ?? 0.35;
      const tPulse = b.accent_pulse ?? dur * 0.5;
      const tOut = b.outro_fade ?? dur * 0.84;

      const master = 1 - easeOut((t - tOut) / Math.max(0.15, dur - tOut));
      const pTag = easeOut((t - (tIn - 0.12)) / 0.45);
      const pHead = easeOut((t - tIn) / 0.55);
      const pSpecs = easeOut((t - (tIn + 0.32)) / 0.55);
      const pulse = Math.exp(-Math.pow((t - tPulse) / 0.24, 2));

      elTag.style.opacity = (pTag * master).toFixed(4);
      elTag.style.transform = `translateY(${((1 - pTag) * 14).toFixed(2)}px)`;

      elHead.style.opacity = (pHead * master).toFixed(4);
      elHead.style.transform = `translateY(${((1 - pHead) * 26).toFixed(2)}px) scale(${(1 + 0.02 * pulse).toFixed(4)})`;

      elSpecs.style.opacity = (pSpecs * master).toFixed(4);
      elSpecs.style.transform = `translateY(${((1 - pSpecs) * 18).toFixed(2)}px)`;
    };
    window.__seekTo(0);
  </script>
</body>
</html>
"""

# ---------------------------------------------------------------------------
# 2. Kinetic Title Card
# ---------------------------------------------------------------------------
KINETIC_TITLE_BG = '''"""Kinetic Title Card — Layer 1 geometric grid, diagonal beams, and soft glow."""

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

    ring_r = min(w, h) * (0.18 + 0.16 * (1.0 - (1.0 - p) ** 3))
    rot = p * 45.0

    grid = []
    step = max(60, w // 16)
    for x in range(step, w, step):
        grid.append(f'<line x1="{x}" y1="0" x2="{x}" y2="{h}" stroke="#1f2937" stroke-opacity="0.28" stroke-width="1"/>')
    for y in range(step, h, step):
        grid.append(f'<line x1="0" y1="{y}" x2="{w}" y2="{y}" stroke="#1f2937" stroke-opacity="0.28" stroke-width="1"/>')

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

  <rect width="100%" height="100%" fill="url(#bgGrad)"/>
  <g>{"".join(grid)}</g>

  <g filter="url(#softGlow)">
    <circle cx="{cx1:.2f}" cy="{cy1:.2f}" r="{r1:.2f}" fill="url(#orbA)"/>
    <circle cx="{cx2:.2f}" cy="{cy2:.2f}" r="{r2:.2f}" fill="url(#orbB)"/>
  </g>

  <g transform="translate({w / 2:.2f}, {h / 2:.2f}) rotate({rot:.2f})">
    <circle r="{ring_r:.2f}" fill="none" stroke="#38bdf8" stroke-opacity="{0.22 + 0.25 * pulse:.3f}" stroke-width="2.5" stroke-dasharray="18 12"/>
    <circle r="{ring_r * 0.72:.2f}" fill="none" stroke="#94a3b8" stroke-opacity="0.22" stroke-width="1.5"/>
  </g>
</svg>
"""
'''

KINETIC_TITLE_FG = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Kinetic Title Card Overlay</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    html, body {
      width: 100%; height: 100%; overflow: hidden;
      background: transparent;
      font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, "Inter", sans-serif;
      -webkit-font-smoothing: antialiased;
    }
    .stage {
      width: 100%; height: 100%;
      display: flex; flex-direction: column;
      align-items: center; justify-content: center;
      gap: 18px; text-align: center; color: #f8fafc;
    }
    .badge {
      padding: 8px 18px; border-radius: 999px;
      border: 1px solid rgba(56, 189, 248, 0.45);
      background: rgba(15, 23, 42, 0.58);
      color: #7dd3fc; font-size: 18px; font-weight: 600;
      letter-spacing: 0.16em; text-transform: uppercase; opacity: 0;
    }
    .title {
      font-size: 88px; font-weight: 800; letter-spacing: -0.03em;
      line-height: 1.05; color: #ffffff; opacity: 0;
    }
    .accent-bar {
      width: 120px; height: 4px; border-radius: 999px;
      background: linear-gradient(90deg, #38bdf8, #818cf8);
      transform: scaleX(0); opacity: 0;
    }
    .subtitle {
      font-size: 28px; font-weight: 400; color: rgba(226, 232, 240, 0.88); opacity: 0;
    }
  </style>
</head>
<body>
  <div class="stage">
    <div id="badge" class="badge">HYBRID SVG + RIFE 60FPS</div>
    <h1 id="title" class="title">Razor-Sharp Motion</h1>
    <div id="accent" class="accent-bar"></div>
    <p id="subtitle" class="subtitle">GPU-smoothed vectors beneath native 60 fps typography</p>
  </div>
  <script>
    const cfg = window.__SCENE_CONFIG__ || {
      duration: 3.0,
      beats: { title_in: 0.25, accent_pulse: 1.5, outro_fade: 2.46 }
    };
    const elBadge = document.getElementById("badge");
    const elTitle = document.getElementById("title");
    const elAccent = document.getElementById("accent");
    const elSub = document.getElementById("subtitle");

    const clamp = (v, lo = 0, hi = 1) => Math.max(lo, Math.min(hi, v));
    const easeOut = (x) => 1 - Math.pow(1 - clamp(x), 3);

    window.__seekTo = function (t) {
      const b = cfg.beats || {};
      const dur = cfg.duration || 3.0;
      const tIn = b.title_in ?? 0.25;
      const tPulse = b.accent_pulse ?? dur * 0.5;
      const tOut = b.outro_fade ?? dur * 0.82;

      const master = 1 - easeOut((t - tOut) / Math.max(0.15, dur - tOut));
      const pBadge = easeOut((t - (tIn - 0.1)) / 0.45);
      const pTitle = easeOut((t - tIn) / 0.55);
      const pAccent = easeOut((t - (tIn + 0.25)) / 0.50);
      const pSub = easeOut((t - (tIn + 0.35)) / 0.55);
      const pulse = Math.exp(-Math.pow((t - tPulse) / 0.22, 2));

      elBadge.style.opacity = (pBadge * master).toFixed(4);
      elBadge.style.transform = `translateY(${((1 - pBadge) * 16).toFixed(2)}px)`;

      elTitle.style.opacity = (pTitle * master).toFixed(4);
      elTitle.style.transform = `translateY(${((1 - pTitle) * 28).toFixed(2)}px) scale(${(1 + 0.025 * pulse).toFixed(4)})`;

      elAccent.style.opacity = (pAccent * master).toFixed(4);
      elAccent.style.transform = `scaleX(${(pAccent * (1 + 0.35 * pulse)).toFixed(4)})`;

      elSub.style.opacity = (pSub * master).toFixed(4);
      elSub.style.transform = `translateY(${((1 - pSub) * 20).toFixed(2)}px)`;
    };
    window.__seekTo(0);
  </script>
</body>
</html>
"""

# ---------------------------------------------------------------------------
# 3. Data / Metric Counter
# ---------------------------------------------------------------------------
METRIC_COUNTER_BG = '''"""Data / Metric Counter — Layer 1 telemetry wave, radial gauge, and glow."""

from __future__ import annotations

import math


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def _ease_out_quart(x: float) -> float:
    x = _clamp(x)
    return 1.0 - (1.0 - x) ** 4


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
    eased = _ease_out_quart(_clamp(p / 0.72))

    # Animated waveform across lower third
    pts = []
    steps = 48
    for i in range(steps + 1):
        nx = i / steps
        x = nx * w
        wave = (
            math.sin(nx * math.pi * 4.0 - p * 4.5) * 34.0
            + math.cos(nx * math.pi * 7.0 + p * 3.0) * 16.0
        ) * (0.35 + 0.65 * eased)
        y = h * 0.76 + wave - nx * h * 0.14 * eased
        pts.append(f"{x:.1f},{y:.1f}")
    poly_points = " ".join(pts)
    area_points = f"0,{h} " + poly_points + f" {w},{h}"

    # Animated radial progress arc
    ring_r = min(w, h) * 0.30
    circumference = 2.0 * math.pi * ring_r
    dash_offset = circumference * (1.0 - 0.78 * eased)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <linearGradient id="dataBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#06090e"/>
      <stop offset="100%" stop-color="#0b1220"/>
    </linearGradient>
    <linearGradient id="areaGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#10b981" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="#10b981" stop-opacity="0"/>
    </linearGradient>
    <filter id="dataGlow" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="36"/>
    </filter>
  </defs>

  <rect width="100%" height="100%" fill="url(#dataBg)"/>

  <g filter="url(#dataGlow)">
    <circle cx="{w * 0.5:.1f}" cy="{h * 0.44:.1f}" r="{ring_r * 0.9:.1f}" fill="#10b981" fill-opacity="0.18"/>
  </g>

  <polygon points="{area_points}" fill="url(#areaGrad)"/>
  <polyline points="{poly_points}" fill="none" stroke="#34d399" stroke-width="3" stroke-opacity="0.85"/>

  <g transform="translate({w * 0.5:.1f}, {h * 0.44:.1f}) rotate(-90)">
    <circle r="{ring_r:.1f}" fill="none" stroke="#1e293b" stroke-width="10"/>
    <circle r="{ring_r:.1f}" fill="none" stroke="#10b981" stroke-width="10"
            stroke-linecap="round"
            stroke-dasharray="{circumference:.2f}"
            stroke-dashoffset="{dash_offset:.2f}"/>
  </g>
</svg>
"""
'''

METRIC_COUNTER_FG = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Metric Counter Overlay</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    html, body {
      width: 100%; height: 100%; overflow: hidden;
      background: transparent;
      font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, "Inter", sans-serif;
      -webkit-font-smoothing: antialiased;
    }
    .center {
      width: 100%; height: 100%;
      display: flex; flex-direction: column;
      align-items: center; justify-content: center;
      padding-bottom: 12vh;
      color: #f8fafc; text-align: center; gap: 10px;
    }
    .label {
      font-size: 20px; font-weight: 600; letter-spacing: 0.14em;
      text-transform: uppercase; color: #6ee7b7; opacity: 0;
    }
    .metric {
      font-size: 132px; font-weight: 800; letter-spacing: -0.04em;
      font-variant-numeric: tabular-nums;
      line-height: 1.0; color: #ffffff; opacity: 0;
    }
    .sub {
      font-size: 24px; color: #cbd5e1; font-variant-numeric: tabular-nums; opacity: 0;
    }
  </style>
</head>
<body>
  <div class="center">
    <div id="label" class="label">THROUGHPUT SPEEDUP</div>
    <div id="metric" class="metric">0.0×</div>
    <div id="sub" class="sub">0 → 60 FPS GPU-Interpolated</div>
  </div>
  <script>
    const cfg = window.__SCENE_CONFIG__ || {
      duration: 3.0,
      beats: { count_start: 0.2, accent_pulse: 2.1, outro_fade: 2.55 }
    };
    const elLabel = document.getElementById("label");
    const elMetric = document.getElementById("metric");
    const elSub = document.getElementById("sub");

    const clamp = (v, lo = 0, hi = 1) => Math.max(lo, Math.min(hi, v));
    const easeOutQuart = (x) => 1 - Math.pow(1 - clamp(x), 4);

    window.__seekTo = function (t) {
      const b = cfg.beats || {};
      const dur = cfg.duration || 3.0;
      const tStart = b.count_start ?? 0.2;
      const tPeak = b.accent_pulse ?? dur * 0.7;
      const tOut = b.outro_fade ?? dur * 0.85;

      const master = 1 - easeOutQuart((t - tOut) / Math.max(0.15, dur - tOut));
      const pIn = easeOutQuart((t - tStart) / 0.4);
      const pCount = easeOutQuart((t - tStart) / Math.max(0.3, tPeak - tStart));

      const mult = (1.0 + 1.5 * pCount).toFixed(1);
      const fps = Math.round(24 + 36 * pCount);

      elLabel.style.opacity = (pIn * master).toFixed(4);
      elMetric.style.opacity = (pIn * master).toFixed(4);
      elMetric.textContent = `${mult}×`;
      elSub.style.opacity = (pIn * master).toFixed(4);
      elSub.textContent = `24 → ${fps} FPS GPU-Interpolated`;
    };
    window.__seekTo(0);
  </script>
</body>
</html>
"""

# ---------------------------------------------------------------------------
# 4. Logo Outro
# ---------------------------------------------------------------------------
LOGO_OUTRO_BG = '''"""Logo Outro — Layer 1 converging orbital rings and radiant core."""

from __future__ import annotations

import math


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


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
    w = int(config["width"])
    h = int(config["height"])
    dur = max(0.001, float(scene["duration"]))
    p = _clamp(t / dur)
    beats = scene.get("beats", {})
    lock_t = float(beats.get("accent_pulse", dur * 0.48))
    pulse = math.exp(-((t - lock_t) / 0.28) ** 2)

    converge = _ease_out_cubic(_clamp(p / 0.55))
    r_outer = min(w, h) * (0.44 - 0.22 * converge)
    r_inner = min(w, h) * (0.06 + 0.08 * converge)
    rot_a = p * 90.0
    rot_b = -p * 60.0
    fade_end = 1.0 - _ease_out_cubic(_clamp((p - 0.80) / 0.20))

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <radialGradient id="outroBg" cx="50%" cy="46%" r="68%">
      <stop offset="0%" stop-color="#111827"/>
      <stop offset="100%" stop-color="#05070c"/>
    </radialGradient>
    <radialGradient id="coreGlow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#60a5fa" stop-opacity="{(0.55 + 0.30 * pulse) * fade_end:.3f}"/>
      <stop offset="100%" stop-color="#60a5fa" stop-opacity="0"/>
    </radialGradient>
    <filter id="outroBlur" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="42"/>
    </filter>
  </defs>

  <rect width="100%" height="100%" fill="url(#outroBg)"/>

  <g filter="url(#outroBlur)">
    <circle cx="{w * 0.5:.1f}" cy="{h * 0.42:.1f}" r="{min(w, h) * 0.26:.1f}" fill="url(#coreGlow)"/>
  </g>

  <g transform="translate({w * 0.5:.1f}, {h * 0.42:.1f})" opacity="{fade_end:.3f}">
    <g transform="rotate({rot_a:.2f})">
      <circle r="{r_outer:.2f}" fill="none" stroke="#60a5fa" stroke-width="2.5" stroke-opacity="0.55" stroke-dasharray="28 16"/>
    </g>
    <g transform="rotate({rot_b:.2f})">
      <polygon points="0,{-r_inner:.1f} {r_inner * 0.866:.1f},{r_inner * 0.5:.1f} {-r_inner * 0.866:.1f},{r_inner * 0.5:.1f}"
               fill="none" stroke="#f8fafc" stroke-width="4" stroke-linejoin="round"/>
    </g>
  </g>
</svg>
"""
'''

LOGO_OUTRO_FG = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Logo Outro Overlay</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    html, body {
      width: 100%; height: 100%; overflow: hidden;
      background: transparent;
      font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, "Inter", sans-serif;
      -webkit-font-smoothing: antialiased;
    }
    .lockup {
      width: 100%; height: 100%;
      display: flex; flex-direction: column;
      align-items: center; justify-content: flex-end;
      padding-bottom: 18vh; gap: 12px;
      color: #f8fafc; text-align: center;
    }
    .brand {
      font-size: 56px; font-weight: 800; letter-spacing: 0.08em;
      text-transform: uppercase; opacity: 0;
    }
    .cta {
      font-size: 22px; color: #93c5fd; letter-spacing: 0.06em; opacity: 0;
    }
  </style>
</head>
<body>
  <div class="lockup">
    <div id="brand" class="brand">HYBRID VIDEO</div>
    <div id="cta" class="cta">github.com/hybrid-svg-video</div>
  </div>
  <script>
    const cfg = window.__SCENE_CONFIG__ || {
      duration: 2.5,
      beats: { title_in: 0.4, accent_pulse: 1.2, outro_fade: 2.0 }
    };
    const elBrand = document.getElementById("brand");
    const elCta = document.getElementById("cta");

    const clamp = (v, lo = 0, hi = 1) => Math.max(lo, Math.min(hi, v));
    const easeOut = (x) => 1 - Math.pow(1 - clamp(x), 3);

    window.__seekTo = function (t) {
      const b = cfg.beats || {};
      const dur = cfg.duration || 2.5;
      const tIn = b.title_in ?? 0.4;
      const tOut = b.outro_fade ?? dur * 0.8;

      const master = 1 - easeOut((t - tOut) / Math.max(0.15, dur - tOut));
      const pBrand = easeOut((t - tIn) / 0.45);
      const pCta = easeOut((t - (tIn + 0.22)) / 0.45);

      elBrand.style.opacity = (pBrand * master).toFixed(4);
      elBrand.style.transform = `translateY(${((1 - pBrand) * 18).toFixed(2)}px)`;
      elCta.style.opacity = (pCta * master).toFixed(4);
      elCta.style.transform = `translateY(${((1 - pCta) * 14).toFixed(2)}px)`;
    };
    window.__seekTo(0);
  </script>
</body>
</html>
"""


PRESETS: dict[str, MotionPreset] = {
    "product-reveal": MotionPreset(
        id="product-reveal",
        name="Product Reveal",
        description="Dark chrome hardware silhouette, specular sweep, and crisp spec pills.",
        default_duration=3.5,
        default_beats={"title_in": 0.35, "accent_pulse": 1.75, "outro_fade": 2.9},
        bg_generator=PRODUCT_REVEAL_BG,
        fg_overlay=PRODUCT_REVEAL_FG,
    ),
    "kinetic-title": MotionPreset(
        id="kinetic-title",
        name="Kinetic Title Card",
        description="Architectural grid, glowing ambient orbs, and kinetic headline card.",
        default_duration=3.0,
        default_beats={"title_in": 0.25, "accent_pulse": 1.5, "outro_fade": 2.46},
        bg_generator=KINETIC_TITLE_BG,
        fg_overlay=KINETIC_TITLE_FG,
    ),
    "metric-counter": MotionPreset(
        id="metric-counter",
        name="Data / Metric Counter",
        description="Animated radial gauge & telemetry wave beneath tabular-numeral KPI counters.",
        default_duration=3.0,
        default_beats={"count_start": 0.2, "accent_pulse": 2.1, "outro_fade": 2.55},
        bg_generator=METRIC_COUNTER_BG,
        fg_overlay=METRIC_COUNTER_FG,
    ),
    "logo-outro": MotionPreset(
        id="logo-outro",
        name="Logo Outro",
        description="Converging orbital rings & geometric emblem with clean brand lockup fade.",
        default_duration=2.5,
        default_beats={"title_in": 0.4, "accent_pulse": 1.2, "outro_fade": 2.0},
        bg_generator=LOGO_OUTRO_BG,
        fg_overlay=LOGO_OUTRO_FG,
    ),
}


def get_preset(preset_id: str) -> MotionPreset:
    key = preset_id.strip().lower()
    if key not in PRESETS:
        available = ", ".join(sorted(PRESETS))
        raise ValueError(f"Unknown preset '{preset_id}'. Available presets: {available}")
    return PRESETS[key]


def list_presets() -> list[MotionPreset]:
    return [PRESETS[k] for k in ("product-reveal", "kinetic-title", "metric-counter", "logo-outro")]
