---
name: hybrid-svg-video
description: Create, lint, preview, and GPU-render smooth 60 fps motion-design videos using a two-layer hybrid architecture (24 fps SVG + RIFE v4+ GPU interpolation beneath native 60 fps transparent HTML/GSAP typography).
---

# Hybrid SVG + RIFE GPU Video Skill

Build and render razor-sharp 60 fps motion-design videos via CLI, MCP tools, or the Local Web Studio.

## Architecture

1. **Layer 1 (`bg_generator.py` → `resvg` → `rife-ncnn-vulkan`):** Deterministic 24 fps SVG frames converted to 3-channel RGB PNGs and GPU-interpolated to 60 fps using a RIFE v4+ model (`rife-v4.6`).
2. **Layer 2 (`fg_overlay.html` → Playwright):** Transparent HTML/CSS/GSAP overlay captured natively at 60 fps (`omit_background=True`) driven by `window.__seekTo(t)`.
3. **Composite & Encode (FFmpeg):** Overlays Layer 2 over Layer 1 per isolated scene (zero cross-scene RIFE morphing), concatenates scenes, muxes optional audio (`volume`, `fade_in`, `fade_out`), encodes with `h264_nvenc` (auto-fallback to `libx264`), and verifies via `ffprobe`.

For exact contracts and frame-alignment math, see [references/architecture.md](references/architecture.md).

## Hard Rules

- **Layer 1 SVGs:**
  - Never include `<text>`, `<tspan>`, or `<textPath>` elements (typography belongs in Layer 2).
  - Always include a rendered opaque background `<rect width="100%" height="100%" fill="...">` outside `<defs>`/`<clipPath>`.
- **Layer 2 HTML:**
  - Always set `html, body { background: transparent; }` in CSS.
  - Always expose `window.__seekTo(t)` and pause any GSAP timelines (`paused: true`).
  - Never call `Date.now()`, `new Date()`, `setTimeout()`, `setInterval()`, or unseeded `Math.random()`.
- **Multi-Scene Cuts:**
  - Keep every hard cut as a separate entry in `scene_config.json` `scenes[]` so RIFE never morphs across cuts.
- **RIFE Version:**
  - Always require a RIFE v4+ model (`rife-v4.6`) for arbitrary 24 → 60 fps (2.5x) multipliers.

## Built-In Motion Presets

- `product-reveal` — Dark chrome hardware silhouette, specular sweep, and spec pills
- `kinetic-title` — Architectural grid, ambient glow orbs, and kinetic headline card
- `metric-counter` — Animated telemetry wave & radial gauge beneath tabular-numeral KPI counters
- `logo-outro` — Converging orbital rings & geometric emblem with clean brand lockup fade

## Agent Workflow (Make Mode → Use Mode)

1. **Check environment:** `hybrid-video check-env` (or `python scripts/check_env.py`).
2. **Initialize project:** `hybrid-video init <dir> --preset product-reveal` (or MCP `init_project`).
3. **Author layers:** Edit `scene_config.json`, `scenes/<id>/bg_generator.py`, and `scenes/<id>/fg_overlay.html` (or MCP `write_layer`, which auto-lints).
4. **Lint:** `hybrid-video validate <dir>`.
5. **Fast visual check (skips RIFE):** `hybrid-video snapshot <dir>` (or MCP `capture_snapshots`) and inspect the composite PNGs.
6. **Full 60 fps render & `ffprobe` verification:** `hybrid-video render <dir>` (or MCP `render_video`).
7. **Interactive polish (optional):** `hybrid-video studio <dir>` for live timeline scrubbing and draggable beat markers.
