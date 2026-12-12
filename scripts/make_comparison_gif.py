"""Generate a 3-second side-by-side comparison GIF & MP4:
Left : Single-Layer RIFE (text baked into Layer 1 at 24fps -> RIFE v4.6 -> smeared/warped glyphs)
Right: Two-Layer Hybrid  (Layer 1 SVG 24fps -> RIFE v4.6 + Layer 2 native 60fps transparent HTML)
"""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hybrid_video.bg_pipeline import rasterize_svg
from hybrid_video.env_check import find_rife_binary, resolve_rife_model_path
from hybrid_video.fg_capture import capture_html_timestamps
from hybrid_video.models import ProjectConfig, SceneConfig

W = 640
H = 420
DURATION = 3.0
BG_FPS = 24
TARGET_FPS = 60


def _bg_svg(t: float, include_text: bool) -> str:
    p = max(0.0, min(1.0, t / DURATION))
    angle = p * math.pi * 2.0

    # Fast kinetic horizontal + vertical sweep to highlight RIFE text-warping vs sharp Layer 2
    slide_x = math.sin(p * math.pi * 2.5) * 140.0
    orb_x = W * (0.32 + 0.22 * math.sin(angle))
    orb_y = H * (0.45 + 0.14 * math.cos(angle))
    orb2_x = W * (0.68 - 0.20 * math.cos(angle))
    orb2_y = H * (0.58 - 0.12 * math.sin(angle))
    ring_r = 92.0 + 28.0 * math.sin(p * math.pi * 2.0)

    grid = []
    for x in range(40, W, 40):
        grid.append(f'<line x1="{x}" y1="0" x2="{x}" y2="{H}" stroke="#1e293b" stroke-opacity="0.45" stroke-width="1"/>')
    for y in range(40, H, 40):
        grid.append(f'<line x1="0" y1="{y}" x2="{W}" y2="{y}" stroke="#1e293b" stroke-opacity="0.45" stroke-width="1"/>')

    baked_text = ""
    if include_text:
        tx = W * 0.5 + slide_x
        baked_text = f"""
  <g transform="translate({tx:.2f}, {H * 0.5:.2f})">
    <rect x="-135" y="-68" width="270" height="28" rx="14" fill="#0f172a" fill-opacity="0.72" stroke="#38bdf8" stroke-opacity="0.5"/>
    <text x="0" y="-49" text-anchor="middle" fill="#7dd3fc" font-family="Segoe UI, Arial, sans-serif" font-size="12" font-weight="700" letter-spacing="2">FAST 60 FPS MOTION</text>
    <text x="0" y="6" text-anchor="middle" fill="#ffffff" font-family="Segoe UI, Arial, sans-serif" font-size="46" font-weight="800">Razor Sharp</text>
    <text x="0" y="38" text-anchor="middle" fill="#cbd5e1" font-family="Segoe UI, Arial, sans-serif" font-size="16" font-weight="500">1920x1080 • 60.00 fps • Zero Artifacts</text>
  </g>"""

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#060911"/>
      <stop offset="100%" stop-color="#0f172a"/>
    </linearGradient>
    <filter id="glow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="28"/>
    </filter>
  </defs>
  <rect width="100%" height="100%" fill="url(#bg)"/>
  <g>{"".join(grid)}</g>
  <g filter="url(#glow)">
    <circle cx="{orb_x:.1f}" cy="{orb_y:.1f}" r="115" fill="#38bdf8" fill-opacity="0.45"/>
    <circle cx="{orb2_x:.1f}" cy="{orb2_y:.1f}" r="100" fill="#818cf8" fill-opacity="0.42"/>
  </g>
  <g transform="translate({W * 0.5:.1f}, {H * 0.5:.1f}) rotate({p * 90:.1f})">
    <circle r="{ring_r:.1f}" fill="none" stroke="#38bdf8" stroke-opacity="0.38" stroke-width="2" stroke-dasharray="14 10"/>
  </g>
  {baked_text}
</svg>
"""


LAYER2_HTML = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {W}px; height: {H}px; overflow: hidden;
    background: transparent;
    font-family: "Segoe UI", Arial, sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  .stage {{
    position: relative; width: 100%; height: 100%;
    display: flex; align-items: center; justify-content: center;
  }}
  .group {{
    display: flex; flex-direction: column; align-items: center; gap: 8px;
    text-align: center; will-change: transform;
  }}
  .pill {{
    padding: 5px 16px; border-radius: 14px;
    background: rgba(15, 23, 42, 0.72);
    border: 1px solid rgba(56, 189, 248, 0.5);
    color: #7dd3fc; font-size: 12px; font-weight: 700; letter-spacing: 2px;
  }}
  .title {{
    font-size: 46px; font-weight: 800; color: #ffffff; line-height: 1.05;
  }}
  .sub {{
    font-size: 16px; font-weight: 500; color: #cbd5e1;
  }}
</style>
</head>
<body>
  <div class="stage">
    <div id="grp" class="group">
      <div class="pill">FAST 60 FPS MOTION</div>
      <div class="title">Razor Sharp</div>
      <div class="sub">1920x1080 • 60.00 fps • Zero Artifacts</div>
    </div>
  </div>
  <script>
    const grp = document.getElementById("grp");
    window.__seekTo = function (t) {{
      const p = Math.max(0, Math.min(1, t / {DURATION}));
      const slideX = Math.sin(p * Math.PI * 2.5) * 140.0;
      grp.style.transform = `translateX(${{slideX.toFixed(2)}}px)`;
    }};
    window.__seekTo(0);
  </script>
</body>
</html>
"""


def _run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stderr}")


def build_comparison(assets_dir: Path) -> tuple[Path, Path, Path]:
    assets_dir.mkdir(parents=True, exist_ok=True)
    resvg = shutil.which("resvg")
    ffmpeg = shutil.which("ffmpeg")
    rife = find_rife_binary()
    model = resolve_rife_model_path("rife-v4.6", rife) if rife else None
    if not (resvg and ffmpeg and rife and model):
        raise RuntimeError("Missing resvg, ffmpeg, or rife-ncnn-vulkan (rife-v4.6).")

    cfg = ProjectConfig(
        name="comparison",
        width=W,
        height=H,
        bg_fps=BG_FPS,
        target_fps=TARGET_FPS,
        rife_model="rife-v4.6",
        scenes=[SceneConfig(id="cmp", duration=DURATION)],
    )
    scene = cfg.scenes[0]
    bg_ts = cfg.bg_timestamps(scene, use_rife=True)
    fg_ts = cfg.fg_timestamps(scene)
    target_n = len(fg_ts)

    with tempfile.TemporaryDirectory(prefix="hybrid_cmp_") as tmp:
        root = Path(tmp)
        single_svg = root / "single_svg"
        single_png = root / "single_png"
        single_rife = root / "single_rife"
        hybrid_svg = root / "hybrid_svg"
        hybrid_png = root / "hybrid_png"
        hybrid_rife = root / "hybrid_rife"
        fg_png = root / "fg_png"
        for d in (single_svg, single_png, single_rife, hybrid_svg, hybrid_png, hybrid_rife, fg_png):
            d.mkdir(parents=True, exist_ok=True)

        # 1. Generate & rasterize 24fps inputs (strip alpha for RIFE)
        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = []
            for idx, t in enumerate(bg_ts, start=1):
                s_file = single_svg / f"{idx:06d}.svg"
                h_file = hybrid_svg / f"{idx:06d}.svg"
                s_file.write_text(_bg_svg(t, include_text=True), encoding="utf-8")
                h_file.write_text(_bg_svg(t, include_text=False), encoding="utf-8")
                futs.append(pool.submit(rasterize_svg, s_file, single_png / f"{idx:06d}.png", W, H, resvg, True))
                futs.append(pool.submit(rasterize_svg, h_file, hybrid_png / f"{idx:06d}.png", W, H, resvg, True))
            for fut in futs:
                fut.result()

        # 2. Interpolate BOTH sequences 24 -> 60fps via RIFE v4.6 GPU
        _run([rife, "-i", str(single_png), "-o", str(single_rife), "-m", str(model), "-n", str(target_n), "-f", "%06d.png"])
        _run([rife, "-i", str(hybrid_png), "-o", str(hybrid_rife), "-m", str(model), "-n", str(target_n), "-f", "%06d.png"])

        # 3. Capture native 60fps transparent Layer 2 HTML
        html_file = root / "fg.html"
        html_file.write_text(LAYER2_HTML, encoding="utf-8")
        capture_html_timestamps(
            html_path=html_file,
            config=cfg,
            scene=scene,
            timestamps=fg_ts,
            out_paths=[fg_png / f"{i:06d}.png" for i in range(1, target_n + 1)],
            strict_validate=True,
        )

        # 4. Compose side-by-side comparison MP4 with crisp resvg-rendered banner overlay (no Fontconfig needed)
        out_mp4 = assets_dir / "hero_comparison.mp4"
        out_gif = assets_dir / "hero_comparison.gif"
        out_still = assets_dir / "hero_comparison_still.png"

        banner_svg = root / "banner.svg"
        banner_png = root / "banner.png"
        banner_svg.write_text(
            f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W * 2}" height="{H}" viewBox="0 0 {W * 2} {H}">
  <rect x="0" y="0" width="{W * 2}" height="38" fill="#090d16" fill-opacity="0.92"/>
  <line x1="0" y1="38" x2="{W * 2}" y2="38" stroke="#1e293b" stroke-width="1"/>
  <line x1="{W}" y1="0" x2="{W}" y2="{H}" stroke="#38bdf8" stroke-opacity="0.85" stroke-width="2"/>
  <text x="{W * 0.5:.0f}" y="24" text-anchor="middle" fill="#fca5a5"
        font-family="Segoe UI, Arial, sans-serif" font-size="14" font-weight="700">Single-Layer RIFE (24 -> 60 fps)  |  Warped / Smeared Text</text>
  <text x="{W * 1.5:.0f}" y="24" text-anchor="middle" fill="#86efac"
        font-family="Segoe UI, Arial, sans-serif" font-size="14" font-weight="700">Two-Layer Hybrid (RIFE BG + Native 60 fps UI)</text>
</svg>
""",
            encoding="utf-8",
        )
        rasterize_svg(banner_svg, banner_png, W * 2, H, resvg, strip_alpha=False)

        filter_complex = (
            "[1:v][2:v]overlay=0:0:shortest=1[right_raw];"
            "[0:v][right_raw]hstack=inputs=2[stacked];"
            "[stacked][3:v]overlay=0:0,format=yuv420p[v]"
        )

        _run(
            [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-framerate", str(TARGET_FPS), "-i", str(single_rife / "%06d.png"),
                "-framerate", str(TARGET_FPS), "-i", str(hybrid_rife / "%06d.png"),
                "-framerate", str(TARGET_FPS), "-i", str(fg_png / "%06d.png"),
                "-i", str(banner_png),
                "-filter_complex", filter_complex,
                "-map", "[v]", "-r", str(TARGET_FPS),
                "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                str(out_mp4),
            ]
        )

        # 5. Export crisp mid-motion comparison still + palette-optimized 30fps README GIF (1000px wide)
        _run(
            [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-ss", "1.18", "-i", str(out_mp4), "-frames:v", "1", str(out_still),
            ]
        )
        _run(
            [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(out_mp4),
                "-vf", "fps=30,scale=1000:-1:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=192:stats_mode=diff[p];[s1][p]paletteuse=dither=bayer:bayer_scale=4",
                str(out_gif),
            ]
        )
        return out_mp4, out_gif, out_still


if __name__ == "__main__":
    repo_root = Path(__file__).resolve().parents[1]
    mp4, gif, still = build_comparison(repo_root / "assets")
    print(f"MP4  : {mp4} ({mp4.stat().st_size / 1024:.1f} KB)")
    print(f"GIF  : {gif} ({gif.stat().st_size / 1024:.1f} KB)")
    print(f"STILL: {still} ({still.stat().st_size / 1024:.1f} KB)")
