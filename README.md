<div align="center">

# Hybrid SVG + RIFE GPU Video

**Two-layer 60 fps motion-design video engine — GPU-smoothed SVG backgrounds beneath razor-sharp native 60 fps HTML/GSAP typography.**

[![License](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/tag/Abdulbosit1215/Hybrid-SVG-VIDEO?label=release&color=2563eb)](https://github.com/Abdulbosit1215/Hybrid-SVG-VIDEO/tags)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776ab?logo=python&logoColor=white)](pyproject.toml)
[![Node](https://img.shields.io/badge/Node-18%2B-339933?logo=node.js&logoColor=white)](package.json)
[![MCP](https://img.shields.io/badge/MCP-5%20Tools-7c3aed)](src/hybrid_video/mcp_server.py)
[![RIFE](https://img.shields.io/badge/RIFE-v4.6%20Vulkan-f59e0b)](https://github.com/nihui/rife-ncnn-vulkan)
[![GitHub Stars](https://img.shields.io/github/stars/Abdulbosit1215/Hybrid-SVG-VIDEO?style=social)](https://github.com/Abdulbosit1215/Hybrid-SVG-VIDEO)

<br />

<img src="assets/hero_comparison.gif" alt="Single-Layer RIFE vs Two-Layer Hybrid 60fps Comparison" width="880" />

<sub><b>Left:</b> Single-layer RIFE (24 → 60 fps) warps fast-moving text and background lines &nbsp;•&nbsp; <b>Right:</b> Two-Layer Hybrid keeps typography pixel-exact at native 60 fps over RIFE-smoothed SVG motion.</sub>

</div>

---

## Highlights

- **Zero Text Smear at 60 fps:** Separates heavy vector motion (Layer 1) from crisp HTML/CSS/GSAP UI & typography (Layer 2).
- **Zero-Drift 24 → 60 fps Alignment:** Aligns Layer 1 endpoints to `(target_frames - 1) / target_fps` and strips `resvg` RGBA output to 3-channel RGB before RIFE, preventing both timing drift and Windows `rife-ncnn-vulkan` stride striping.
- **Per-Scene Cut Isolation:** Every scene renders in an isolated folder before FFmpeg concatenation—zero optical-flow morphing across hard cuts.
- **Built-In Static Linter:** Blocks `<text>` in Layer 1, missing opaque background `<rect>`, unpaused GSAP timelines, and non-deterministic JS (`Date.now()`, `setTimeout()`, `Math.random()`).
- **One Engine, Four Interfaces:** **CLI** (`hybrid-video`), **MCP Server** (5 tools for AI coding agents), **Local Web Studio UI** (dual-layer canvas + draggable beat pins + live WebSocket render progress), and **Agent Skill** (`skills/hybrid-svg-video/`).
- **Graceful Hardware Fallbacks:** Auto-falls back from `h264_nvenc` to `libx264` and from `rife-ncnn-vulkan` to native 60 fps on CPU-only machines.

---

## Architecture

```mermaid
flowchart LR
    C["scene_config.json"] --> L1["Layer 1: bg_generator.py<br/>24 fps SVG"]
    C --> L2["Layer 2: fg_overlay.html<br/>60 fps Transparent UI"]

    L1 --> R["resvg (parallel)<br/>3-ch RGB PNG"]
    R --> RIFE["rife-ncnn-vulkan<br/>RIFE v4.6 GPU (60 fps)"]

    L2 --> PW["Playwright Chromium<br/>omit_background=True"]

    RIFE --> FF["FFmpeg Overlay & Concat<br/>h264_nvenc / libx264 + Audio"]
    PW --> FF
    FF --> VER["ffprobe Verify<br/>60/1 fps • Res • Duration"]
    VER --> OUT["Final 60 fps MP4"]
```

---

## Installation

### 1. Agent Skill (1 command)

```bash
npx skills add Abdulbosit1215/Hybrid-SVG-VIDEO
```

### 2. CLI via `npm` / `npx` or Python (`uv`)

```bash
# Run on-demand via npx (delegates to local hybrid-video or uvx)
npx hybrid-svg-video check-env
npx hybrid-svg-video presets

# Or install globally via npm
npm install -g hybrid-svg-video

# Or install Python CLI directly via uv (recommended)
uv tool install "git+https://github.com/Abdulbosit1215/Hybrid-SVG-VIDEO.git"

# Or clone locally with all extras (CLI + MCP Server + Local Web Studio + dev tests)
git clone https://github.com/Abdulbosit1215/Hybrid-SVG-VIDEO.git
cd Hybrid-SVG-VIDEO
uv sync --extra all
uv run playwright install chromium
```

### 3. External Binaries & GPU Setup

| Binary | Role | Install |
| --- | --- | --- |
| **`resvg`** | Parallel SVG rasterization | `winget install linebender.resvg` / `brew install resvg` / `cargo install resvg` |
| **`ffmpeg` + `ffprobe`** | Overlay, concat, audio mux, encode, verify | `winget install Gyan.FFmpeg` / `brew install ffmpeg` |
| **`rife-ncnn-vulkan`** + **`rife-v4.6`** | Vulkan GPU 24 → 60 fps interpolation (**RIFE v4+ required**) | Download from [nihui/rife-ncnn-vulkan](https://github.com/nihui/rife-ncnn-vulkan/releases), extract, and add to `PATH` (or set `RIFE_BIN` / `RIFE_MODEL_DIR`) |
| **Playwright Chromium** | Native 60 fps alpha-channel Layer 2 capture | `uv run playwright install chromium` |

Verify your setup:

```bash
uv run hybrid-video check-env
```

---

## Quick Start

```bash
# List built-in motion presets
uv run hybrid-video presets

# Scaffold a new project from a preset
uv run hybrid-video init examples/my_reveal --preset product-reveal

# Static composition lint (Layer 1 SVG + Layer 2 HTML rules)
uv run hybrid-video validate examples/my_reveal

# Fast composite snapshots (skips RIFE for instant layout inspection)
uv run hybrid-video snapshot examples/my_reveal

# Full 60 fps GPU render + ffprobe verification
uv run hybrid-video render examples/my_reveal

# Launch Local Web Studio UI (dual-layer preview + draggable beat markers + live WS progress)
uv run hybrid-video studio examples/my_reveal --port 8765
```

### Built-In Motion Presets

| Preset ID | Duration | Style & Use Case |
| --- | :---: | --- |
| `product-reveal` | `3.5s` | Dark chrome hardware silhouette, specular sweep, and crisp spec pills |
| `kinetic-title` | `3.0s` | Architectural grid, ambient glow orbs, and kinetic headline card |
| `metric-counter` | `3.0s` | Telemetry wave & radial progress gauge beneath tabular-numeral (`tabular-nums`) KPI counters |
| `logo-outro` | `2.5s` | Converging orbital rings & geometric emblem with clean brand lockup fade |

---

## MCP Server (Antigravity, Claude Code, Codex, Cursor)

Register `hybrid-svg-video` in your MCP client config to expose all **5 authoring & render tools** (`init_project`, `write_layer`, `capture_snapshots`, `render_video`, `export_skill`):

```json
{
  "mcpServers": {
    "hybrid-svg-video": {
      "command": "uv",
      "args": [
        "--directory",
        "/path/to/Hybrid-SVG-VIDEO",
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

## Benchmarks

Measured on **Windows 11, NVIDIA GeForce GTX 1650 (4 GB VRAM), `resvg 0.51.0` (8 parallel workers), `rife-ncnn-vulkan` (`rife-v4.6`), `ffmpeg 9.1` (`libx264`)** using `uv run hybrid-video benchmark --duration 3.0` (`1920x1080`, `3.0s` = `180` frames, `540` animated SVG paths + `feGaussianBlur` + `feTurbulence`):

| Mode | Layer 1 | Layer 2 | Encode | Total | Quality vs Native 60 fps |
| --- | ---: | ---: | ---: | ---: | --- |
| **Native 60 fps** (`resvg` 180 frames) | 13.21s | 10.02s | 5.42s | **28.64s** | Reference |
| **Hybrid 24→60 fps** (`resvg` 72 + RIFE v4.6) | 23.60s | 10.02s | 4.04s | **37.66s** | **45.56 dB Avg PSNR** (Min `37.91 dB`, MAE `0.568/255`) |

> **Engineering Takeaway:** RIFE v4.6 delivers near-lossless motion (**45.56 dB PSNR**, sub-pixel MAE) while Layer 2 typography stays pixel-exact at native 60 fps. Because parallel Rust `resvg 0.51.0` is fast (~73 ms/frame effective), Native 60 fps is faster on entry-level GPUs (GTX 1650) for moderately heavy SVGs, whereas RIFE wins when Layer 1 exceeds ~170 ms/frame (ultra-dense filter graphs / 4K scenes) or on RTX 3060/4070+ GPUs. Set `"use_rife": false` per scene or pass `--no-rife` anytime.

---

## Development

```bash
uv run ruff check src tests scripts
uv run pytest -v
```

## License

Licensed under the **Apache License 2.0** — see [LICENSE](LICENSE) for details.
