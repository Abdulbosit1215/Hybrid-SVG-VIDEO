# Two-Layer Hybrid Pipeline Reference

## Why Two Layers?

Optical-flow frame interpolators like RIFE excel at smooth motion (gradients, glows, floating geometry, camera pans), but smear or warp crisp typography and fine UI borders when interpolating from 24 fps to 60 fps.

Splitting every scene into two deterministic layers eliminates the trade-off:
1. **Layer 1 (`bg_generator.py` → `resvg` → 3-channel RGB PNG → `rife-ncnn-vulkan` v4.6):**
   - Rendered at `bg_fps` (default 24) with endpoints aligned to `(target_frames - 1) / target_fps` for zero drift.
   - Stripped from 4-channel RGBA to 3-channel RGB before RIFE to avoid `rife-ncnn-vulkan` stride corruption.
   - Always isolated per scene directory (`build/<scene_id>/`) so RIFE never morphs across hard cuts.
2. **Layer 2 (`fg_overlay.html` → Playwright Chromium `omit_background=True`):**
   - Rendered natively at `target_fps` (default 60) using a single reused Chromium page.
   - Driven deterministically via `window.__SCENE_CONFIG__` and `window.__seekTo(t)` after `document.fonts.ready`.
3. **Composite & Encode (FFmpeg):**
   - `[0:v][1:v]overlay=0:0:shortest=1,format=yuv420p[v]` per scene.
   - Encodes with `h264_nvenc` (`-bf 0`) when supported by GPU/driver, automatically falling back to `libx264`.
   - Verifies resolution, `60/1` frame rate, and duration via `ffprobe`.

## Contracts

### Layer 1 (`bg_generator.py`)
```python
def generate_frame(
    frame_idx: int,
    t: float,
    total_frames: int,
    config: dict,
    scene: dict,
) -> str:
    ...
```

### Layer 2 (`fg_overlay.html`)
- Must set `background: transparent` in CSS.
- Must define `window.__seekTo(t)` synchronously updating DOM/GSAP (`paused: true`).
- Must never call `Date.now()`, `new Date()`, `setTimeout()`, `setInterval()`, or unseeded `Math.random()`.
