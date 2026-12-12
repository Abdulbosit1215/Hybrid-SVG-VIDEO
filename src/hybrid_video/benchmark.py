"""Phase 5 benchmark engine comparing Native 60fps vs 24fps + RIFE GPU on heavy SVG filter scenes."""

from __future__ import annotations

import math
import shutil
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageStat
from pydantic import BaseModel

from hybrid_video.bg_pipeline import render_layer1_scene
from hybrid_video.compositor import encode_scene
from hybrid_video.env_check import check_environment
from hybrid_video.fg_capture import Layer2CaptureSession, render_layer2_scene
from hybrid_video.models import ProjectConfig, SceneConfig
from hybrid_video.presets import PRESETS

HEAVY_STRESS_BG_GENERATOR = '''"""Heavy SVG stress-test scene (540+ animated paths + feGaussianBlur + feTurbulence)."""

from __future__ import annotations

import math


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
    p = max(0.0, min(1.0, t / dur))
    angle = p * math.pi * 2.0

    # 540 animated vector paths across 3 parallax layers
    paths: list[str] = []
    for i in range(540):
        layer = i % 3
        col = i % 30
        row = i // 30
        bx = (col + 0.5) * (w / 30.0)
        by = (row + 0.5) * (h / 18.0)
        dx = math.sin(angle + row * 0.35 + layer * 1.1) * (18.0 + layer * 10.0)
        dy = math.cos(angle * 0.8 + col * 0.25) * (14.0 + layer * 8.0)
        x0 = bx + dx
        y0 = by + dy
        cx = x0 + 26.0 * math.cos(angle + i * 0.08)
        cy = y0 - 24.0 * math.sin(angle + i * 0.08)
        x1 = x0 + 42.0
        y1 = y0 + 18.0 * math.sin(angle + col * 0.2)
        color = ("#38bdf8", "#818cf8", "#34d399")[layer]
        op = (0.18, 0.14, 0.12)[layer]
        paths.append(
            f'<path d="M{x0:.1f},{y0:.1f} Q{cx:.1f},{cy:.1f} {x1:.1f},{y1:.1f}" '
            f'fill="none" stroke="{color}" stroke-opacity="{op}" stroke-width="1.6"/>'
        )

    orb1_x = w * (0.30 + 0.16 * math.sin(angle))
    orb1_y = h * (0.40 + 0.12 * math.cos(angle))
    orb2_x = w * (0.70 - 0.14 * math.cos(angle))
    orb2_y = h * (0.60 - 0.10 * math.sin(angle))

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <linearGradient id="heavyBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#05080f"/>
      <stop offset="100%" stop-color="#0f172a"/>
    </linearGradient>
    <filter id="heavyGlow" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur stdDeviation="42"/>
    </filter>
    <filter id="nebulaNoise" x="0%" y="0%" width="100%" height="100%">
      <feTurbulence type="fractalNoise" baseFrequency="0.012" numOctaves="3" seed="7" result="noise"/>
      <feColorMatrix type="matrix" values="0 0 0 0 0.22  0 0 0 0 0.55  0 0 0 0 0.95  0 0 0 0.14 0"/>
    </filter>
  </defs>

  <rect width="100%" height="100%" fill="url(#heavyBg)"/>
  <rect width="100%" height="100%" filter="url(#nebulaNoise)" opacity="0.65"/>

  <g filter="url(#heavyGlow)">
    <circle cx="{orb1_x:.1f}" cy="{orb1_y:.1f}" r="{min(w, h) * 0.28:.1f}" fill="#38bdf8" fill-opacity="0.42"/>
    <circle cx="{orb2_x:.1f}" cy="{orb2_y:.1f}" r="{min(w, h) * 0.25:.1f}" fill="#818cf8" fill-opacity="0.38"/>
  </g>

  <g>{"".join(paths)}</g>
</svg>
"""
'''


class ModeBenchmark(BaseModel):
    mode: str
    used_rife: bool
    codec: str
    layer1_seconds: float
    layer2_seconds: float
    encode_seconds: float
    total_seconds: float
    frame_count: int
    output_mp4: str


class QualityMetrics(BaseModel):
    frames_compared: int
    avg_psnr_db: float
    min_psnr_db: float
    avg_mae_255: float


class BenchmarkReport(BaseModel):
    width: int
    height: int
    duration: float
    bg_fps: int
    target_fps: int
    rife_model: str
    native_60fps: ModeBenchmark
    hybrid_rife_60fps: ModeBenchmark
    layer1_speedup: float
    total_speedup: float
    quality: QualityMetrics


def compute_frame_quality(ref_dir: Path, test_dir: Path, sample_step: int = 5) -> QualityMetrics:
    """Compute PSNR (dB) and MAE (0-255) comparing RIFE Layer 1 frames against Native 60fps frames."""
    ref_frames = sorted(ref_dir.glob("*.png"))
    test_frames = sorted(test_dir.glob("*.png"))
    count = min(len(ref_frames), len(test_frames))
    if count == 0:
        raise RuntimeError("No frames available to compare quality.")

    psnrs: list[float] = []
    maes: list[float] = []
    for idx in range(0, count, max(1, sample_step)):
        with (
            Image.open(ref_frames[idx]).convert("RGB") as im_ref,
            Image.open(test_frames[idx]).convert("RGB") as im_test,
        ):
            diff = ImageChops.difference(im_ref, im_test)
            stat = ImageStat.Stat(diff)
            mse = sum(stat.rms[c] ** 2 for c in range(3)) / 3.0
            mae = sum(stat.mean) / 3.0
            psnr = 99.0 if mse < 1e-9 else 10.0 * math.log10((255.0 ** 2) / mse)
            psnrs.append(psnr)
            maes.append(mae)

    return QualityMetrics(
        frames_compared=len(psnrs),
        avg_psnr_db=round(sum(psnrs) / len(psnrs), 2),
        min_psnr_db=round(min(psnrs), 2),
        avg_mae_255=round(sum(maes) / len(maes), 3),
    )


def run_benchmark(
    work_dir: Path,
    width: int = 1920,
    height: int = 1080,
    duration: float = 3.0,
    bg_fps: int = 24,
    target_fps: int = 60,
    use_nvenc: bool = True,
) -> BenchmarkReport:
    """Run an apples-to-apples Native 60fps vs 24fps + RIFE GPU benchmark on a 540-path heavy SVG scene."""
    work_dir = work_dir.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)

    scene = SceneConfig(
        id="heavy_stress",
        duration=duration,
        beats={"title_in": round(duration * 0.1, 3), "accent_pulse": round(duration * 0.5, 3)},
        use_rife=None,
        bg_generator="bg_generator.py",
        fg_overlay="fg_overlay.html",
        fg_mode="html",
    )
    config = ProjectConfig(
        name="heavy-benchmark",
        width=width,
        height=height,
        bg_fps=bg_fps,
        target_fps=target_fps,
        rife_model="rife-v4.6",
        scenes=[scene],
    )
    scene_dir = work_dir / "scenes" / scene.id
    scene_dir.mkdir(parents=True, exist_ok=True)
    (scene_dir / "bg_generator.py").write_text(HEAVY_STRESS_BG_GENERATOR, encoding="utf-8")
    (scene_dir / "fg_overlay.html").write_text(PRESETS["kinetic-title"].fg_overlay, encoding="utf-8")
    config.save(work_dir / "scene_config.json")

    env = check_environment(probe_nvenc=use_nvenc, probe_playwright=True)
    if not env.can_render_basic:
        raise RuntimeError("Missing resvg/ffmpeg/ffprobe required for benchmark.")
    if not env.can_capture_html:
        raise RuntimeError("Missing Playwright Chromium required for benchmark.")
    effective_nvenc = use_nvenc and env.can_use_nvenc

    # Capture Layer 2 once and time it cleanly (shared across both modes for fair comparison)
    shared_fg_build = work_dir / "build" / "shared_fg"
    t_fg0 = time.perf_counter()
    with Layer2CaptureSession(width, height) as session:
        fg_dir = render_layer2_scene(
            project_dir=work_dir,
            config=config,
            scene=scene,
            scene_build_dir=shared_fg_build,
            strict_validate=True,
            session=session,
        )
    layer2_s = round(time.perf_counter() - t_fg0, 3)

    def _run_mode(mode_name: str, use_rife: bool) -> tuple[ModeBenchmark, Path]:
        mode_build = work_dir / "build" / mode_name
        if mode_build.exists():
            shutil.rmtree(mode_build)
        mode_build.mkdir(parents=True, exist_ok=True)

        t1 = time.perf_counter()
        bg_dir, used_rife, _reason = render_layer1_scene(
            project_dir=work_dir,
            config=config,
            scene=scene,
            scene_build_dir=mode_build,
            use_rife=use_rife,
            strict_validate=True,
            allow_rife_fallback=not use_rife,
        )
        l1_s = round(time.perf_counter() - t1, 3)

        t_enc = time.perf_counter()
        mp4_path, codec = encode_scene(
            bg_frames_dir=bg_dir,
            fg_frames_dir=fg_dir,
            out_mp4=mode_build / f"{mode_name}.mp4",
            fps=target_fps,
            use_nvenc=effective_nvenc,
        )
        enc_s = round(time.perf_counter() - t_enc, 3)
        total_s = round(l1_s + layer2_s + enc_s, 3)
        return (
            ModeBenchmark(
                mode=mode_name,
                used_rife=used_rife,
                codec=codec,
                layer1_seconds=l1_s,
                layer2_seconds=layer2_s,
                encode_seconds=enc_s,
                total_seconds=total_s,
                frame_count=config.target_frame_count(scene),
                output_mp4=str(mp4_path),
            ),
            bg_dir,
        )

    native_bench, native_bg_dir = _run_mode("native_60fps", use_rife=False)
    rife_bench, rife_bg_dir = _run_mode("hybrid_rife_60fps", use_rife=True)

    quality = compute_frame_quality(native_bg_dir, rife_bg_dir, sample_step=3)
    l1_speedup = round(native_bench.layer1_seconds / max(0.001, rife_bench.layer1_seconds), 2)
    total_speedup = round(native_bench.total_seconds / max(0.001, rife_bench.total_seconds), 2)

    report = BenchmarkReport(
        width=width,
        height=height,
        duration=duration,
        bg_fps=bg_fps,
        target_fps=target_fps,
        rife_model=config.rife_model,
        native_60fps=native_bench,
        hybrid_rife_60fps=rife_bench,
        layer1_speedup=l1_speedup,
        total_speedup=total_speedup,
        quality=quality,
    )
    (work_dir / "benchmark_report.json").write_text(
        report.model_dump_json(indent=2) + "\n",
        encoding="utf-8",
    )
    return report
