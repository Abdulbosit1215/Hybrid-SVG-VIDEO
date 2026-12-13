# hybrid-svg-video

An open-source **two-layer hybrid SVG + RIFE GPU 60 fps** motion-design video engine, CLI, MCP Server, Local Web Studio, and reusable Agent Skill.

![Single-Layer RIFE vs Two-Layer Hybrid 60fps Comparison](assets/hero_comparison.gif)

## Why Two Layers?

Frame interpolators like RIFE make heavy vector motion buttery smooth, but optical flow smears or warps fast-moving typography and sharp UI lines. `hybrid-svg-video` splits every scene into two deterministic layers:

1. **Layer 1 (Background / Heavy Motion):** Deterministic SVG frames rendered at 24 fps via `resvg`, stripped to 3-channel RGB (preventing `rife-ncnn-vulkan` RGBA stride corruption), and interpolated to 60 fps on the GPU using a **RIFE v4+** model (`rife-v4.6`).
2. **Layer 2 (Foreground / Crisp Typography & UI):** Transparent HTML/CSS/GSAP (or SVG) overlays captured natively at 60 fps with alpha channel via a single reused Playwright/Chromium session driven by `window.__seekTo(t)`.
3. **Composite & Encode:** FFmpeg merges Layer 2 over Layer 1 per isolated scene (zero cross-scene RIFE morphing), concatenates scenes, muxes optional audio (`volume`, `fade_in`, `fade_out`), encodes with `h264_nvenc` (auto-fallback to `libx264`), and verifies resolution, `60/1` frame rate, and duration via `ffprobe`.

---

## Installation

### 1. Install the Agent Skill (1 command)

```bash
npx skills add Abdulbosit1215/Hybrid-SVG-VIDEO
```

### 2. Install via npm / npx or Python (`uv`)

```bash
# Run via npx (automatically delegates to local hybrid-video or uvx)
npx hybrid-svg-video check-env
npx hybrid-svg-video presets

# Or install globally with npm
npm install -g hybrid-svg-video

# Or install Python CLI directly with uv (recommended)
uv tool install "git+https://github.com/Abdulbosit1215/Hybrid-SVG-VIDEO.git"

# Or from a local clone with all extras (CLI + MCP Server + Local Web Studio + tests)
git clone https://github.com/Abdulbosit1215/Hybrid-SVG-VIDEO.git
cd Hybrid-SVG-VIDEO
uv sync --extra all
uv run playwright install chromium
```

### 3. External Binaries & GPU/Vulkan Setup

| Binary | Purpose | Install |
| --- | --- | --- |
| **`resvg`** | Parallel SVG rasterization | `winget install linebender.resvg` / `brew install resvg` / `cargo install resvg` |
| **`ffmpeg` + `ffprobe`** | Overlay, concat, NVENC/x264 encode, verification | `winget install Gyan.FFmpeg` / `brew install ffmpeg` |
| **`rife-ncnn-vulkan` + `rife-v4.6`** | Vulkan GPU 24 → 60 fps interpolation (**RIFE v4+ required** for 2.5x multiplier) | Download latest release from [nihui/rife-ncnn-vulkan](https://github.com/nihui/rife-ncnn-vulkan/releases), extract, and add to `PATH` (or set `RIFE_BIN` / `RIFE_MODEL_DIR`) |
| **Playwright Chromium** | Transparent 60 fps Layer 2 capture | `uv run playwright install chromium` |

Verify everything in one step:

```bash
uv run hybrid-video check-env
```

> **CPU-only / Missing GPU fallback:** If Vulkan drivers, `rife-ncnn-vulkan`, or `h264_nvenc` are unavailable, `hybrid-svg-video` automatically falls back to native 60 fps Layer 1 rendering and `libx264` CPU encoding with a clear warning.

---

## CLI Quick Start

```bash
# List built-in starter presets
uv run hybrid-video presets

# Scaffold a new project from any preset
uv run hybrid-video init examples/my_reveal --preset product-reveal

# Static composition lint (catches <text> in Layer 1, missing opaque bg rect, non-deterministic JS)
uv run hybrid-video validate examples/my_reveal

# Fast composite snapshot PNGs (skips RIFE for instant layout inspection)
uv run hybrid-video snapshot examples/my_reveal

# Full 60 fps GPU render + ffprobe verification
uv run hybrid-video render examples/my_reveal

# Launch Local Web Studio UI (dual-layer canvas + timeline scrubber + draggable beat markers + WS render)
uv run hybrid-video studio examples/my_reveal --port 8765
```

### Built-In Motion Presets

| Preset ID | Default Duration | Description |
| --- | --- | --- |
| `product-reveal` | `3.5s` | Dark chrome hardware silhouette, specular sweep, and spec pills |
| `kinetic-title` | `3.0s` | Architectural grid, ambient glow orbs, and kinetic headline card |
| `metric-counter` | `3.0s` | Telemetry wave & radial progress gauge beneath tabular-numeral KPI counters |
| `logo-outro` | `2.5s` | Converging orbital rings & geometric emblem with clean brand lockup fade |

---

## MCP Server Setup (Antigravity, Claude Code, Codex, Cursor)

Add `hybrid-svg-video` to your MCP client configuration to expose all 5 authoring & rendering tools (`init_project`, `write_layer`, `capture_snapshots`, `render_video`, `export_skill`):

```json
{
  "mcpServers": {
    "hybrid-svg-video": {
      "command": "uv",
      "args": [
        "--directory",
        "/path/to/hybrid-svg-video",
        "run",
        "hybrid-video",
        "mcp",
        "--transport",
        "stdio"
      ]
    }
  }
}
```

---

## Benchmarks (Real Measured Numbers)

Measured on **Windows 11, NVIDIA GeForce GTX 1650 (4 GB VRAM), `resvg 0.51.0` (8 parallel workers), `rife-ncnn-vulkan` (`rife-v4.6`), `ffmpeg 9.1` (`libx264`)** via `uv run hybrid-video benchmark --duration 3.0` (`1920x1080`, `3.0s` = `180` frames, `540` animated SVG paths + `feGaussianBlur` + `feTurbulence`):

| Mode | Layer 1 (s) | Layer 2 (s) | Encode (s) | Total (s) | Quality vs Native 60 fps |
| --- | ---: | ---: | ---: | ---: | --- |
| **Native 60 fps** (`resvg` 180 frames) | 13.21 | 10.02 | 5.42 | **28.64** | Reference |
| **Hybrid 24→60 fps** (`resvg` 72 + RIFE v4.6) | 23.60 | 10.02 | 4.04 | **37.66** | **45.56 dB Avg PSNR** (Min 37.91 dB, MAE 0.568/255) |

- **Visual fidelity:** RIFE v4.6 achieves **45.56 dB average PSNR** (sub-pixel MAE `0.568 / 255`) on smooth vector motion while Layer 2 typography remains 100% pixel-exact native 60 fps.
- **Speed crossover:** Because parallel Rust `resvg 0.51.0` renders moderate scenes at ~73 ms/frame effective across cores, Native 60 fps is faster on entry-level GPUs (GTX 1650) for moderately heavy SVGs. RIFE overtakes Native 60 fps when per-frame Layer 1 rasterization exceeds ~170 ms/frame (ultra-heavy filter graphs / 4K scenes) or on faster Vulkan GPUs (RTX 3060/4070+ class). Toggle `"use_rife": false` per scene or pass `--no-rife` anytime.

---

## Development & Tests

```bash
uv run ruff check src tests scripts
uv run pytest -v
```

## License

Apache-2.0 — see [LICENSE](LICENSE).
