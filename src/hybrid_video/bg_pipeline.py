"""Layer 1 pipeline: deterministic SVG generation -> resvg rasterization -> RIFE GPU interpolation."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import shutil
import subprocess
import warnings
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from pathlib import Path

from PIL import Image

from hybrid_video.env_check import find_rife_binary, resolve_rife_model_path
from hybrid_video.models import ProjectConfig, SceneConfig
from hybrid_video.validate import validate_svg

ProgressCallback = Callable[[str, int, int], None]


def load_bg_generator(generator_path: Path):
    """Load a scene's Layer 1 generator with a unique mtime-keyed module name for clean hot reload."""
    resolved = generator_path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Layer 1 generator not found: {resolved}")
    stat = resolved.stat()
    key = hashlib.blake2b(
        f"{resolved}:{stat.st_mtime_ns}:{stat.st_size}".encode(),
        digest_size=8,
    ).hexdigest()
    spec = importlib.util.spec_from_file_location(f"hybrid_bg_gen_{key}", resolved)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load generator module: {resolved}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, "generate_frame"):
        raise AttributeError(
            f"Generator {resolved} must define "
            "generate_frame(frame_idx, t, total_frames, config, scene) -> str"
        )
    return module.generate_frame


def resolve_scene_asset(project_dir: Path, scene: SceneConfig, relative_path: str) -> Path:
    """Resolve an asset path inside scenes/<scene.id>/ or project_dir, blocking path traversal."""
    root = project_dir.resolve()
    candidates = [
        (root / "scenes" / scene.id / relative_path).resolve(),
        (root / relative_path).resolve(),
    ]
    for candidate in candidates:
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise ValueError(
                f"Asset path '{relative_path}' escapes project directory '{root}'."
            ) from exc
        if candidate.exists():
            return candidate
    return candidates[0]


def ensure_rgb_png(png_path: Path) -> Path:
    """Convert 4-channel RGBA PNGs (e.g. from resvg) to 3-channel RGB for rife-ncnn-vulkan.

    rife-ncnn-vulkan on Windows corrupts 4-channel RGBA inputs with a 4:3 RGB stride mismatch
    (producing vertical RGB stripes). Stripping the alpha channel eliminates this completely.
    """
    with Image.open(png_path) as img:
        if img.mode != "RGB":
            img.convert("RGB").save(png_path, compress_level=1)
    return png_path


def rasterize_svg(
    svg_path: Path,
    png_path: Path,
    width: int,
    height: int,
    resvg_bin: str | None = None,
    strip_alpha: bool = False,
) -> Path:
    """Rasterize a single SVG to PNG at exact width x height via resvg."""
    exe = resvg_bin or shutil.which("resvg")
    if not exe:
        raise FileNotFoundError("resvg binary not found on PATH.")
    png_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            exe,
            str(svg_path),
            str(png_path),
            "--width",
            str(width),
            "--height",
            str(height),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"resvg failed on {svg_path.name} (exit {proc.returncode}): {proc.stderr.strip()}"
        )
    if strip_alpha:
        ensure_rgb_png(png_path)
    return png_path


def generate_bg_svg_at_timestamp(
    project_dir: Path,
    config: ProjectConfig,
    scene: SceneConfig,
    timestamp: float,
    strict_validate: bool = True,
) -> str:
    """Generate a single Layer 1 SVG string at an arbitrary timestamp (used by Studio & snapshots)."""
    gen_path = resolve_scene_asset(project_dir, scene, scene.bg_generator)
    generate_frame = load_bg_generator(gen_path)
    total_frames = config.target_frame_count(scene)
    frame_idx = min(total_frames - 1, max(0, round(timestamp * config.target_fps)))
    svg_str = generate_frame(
        frame_idx=frame_idx,
        t=timestamp,
        total_frames=total_frames,
        config=config.model_dump(),
        scene=scene.model_dump(),
    )
    if strict_validate:
        vr = validate_svg(svg_str)
        if not vr.ok:
            raise ValueError(f"Layer 1 SVG validation failed: {'; '.join(vr.errors)}")
    return svg_str


def render_bg_timestamps(
    project_dir: Path,
    config: ProjectConfig,
    scene: SceneConfig,
    timestamps: list[float],
    out_paths: list[Path],
    strict_validate: bool = True,
    max_workers: int | None = None,
) -> list[Path]:
    """Load bg_generator once and rasterize multiple timestamps in parallel (fast snapshot mode)."""
    if len(timestamps) != len(out_paths):
        raise ValueError("timestamps and out_paths must have identical length.")

    gen_path = resolve_scene_asset(project_dir, scene, scene.bg_generator)
    generate_frame = load_bg_generator(gen_path)
    total_frames = config.target_frame_count(scene)
    cfg_dict = config.model_dump()
    scene_dict = scene.model_dump()

    resvg_bin = shutil.which("resvg")
    if not resvg_bin:
        raise FileNotFoundError("resvg binary not found on PATH.")

    workers = max_workers or min(os.cpu_count() or 4, max(1, len(timestamps)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures: list[Future[Path]] = []
        for idx, (ts, out_png) in enumerate(zip(timestamps, out_paths)):
            frame_idx = min(total_frames - 1, max(0, round(ts * config.target_fps)))
            svg_str = generate_frame(
                frame_idx=frame_idx,
                t=ts,
                total_frames=total_frames,
                config=cfg_dict,
                scene=scene_dict,
            )
            if strict_validate and idx == 0:
                vr = validate_svg(svg_str)
                if not vr.ok:
                    raise ValueError(f"Layer 1 SVG validation failed: {'; '.join(vr.errors)}")
            out_png.parent.mkdir(parents=True, exist_ok=True)
            svg_tmp = out_png.with_suffix(".svg")
            svg_tmp.write_text(svg_str, encoding="utf-8")
            futures.append(
                pool.submit(rasterize_svg, svg_tmp, out_png, config.width, config.height, resvg_bin)
            )
        for fut in futures:
            fut.result()
    return out_paths


def should_use_rife_for_scene(
    sample_svg: str,
    config: ProjectConfig,
    scene: SceneConfig,
    global_use_rife: bool,
    rife_available: bool,
) -> tuple[bool, str]:
    """Decide whether to run RIFE or smart-bypass to native target_fps."""
    if not global_use_rife:
        return False, "RIFE disabled globally"
    if scene.use_rife is False:
        return False, "RIFE disabled by scene config"
    if not rife_available:
        return False, "rife-ncnn-vulkan or RIFE v4+ model unavailable (fallback to native fps)"
    if config.bg_fps >= config.target_fps:
        return False, "bg_fps >= target_fps"
    if scene.use_rife is True:
        return True, "RIFE forced by scene config"

    vr = validate_svg(sample_svg)
    if not vr.has_heavy_filters and vr.element_count < 120:
        return False, "Smart bypass: lightweight flat SVG without heavy filters"
    return True, "Heavy SVG scene detected; using RIFE GPU interpolation"


def _render_svg_sequence(
    generate_frame: Callable[..., str],
    timestamps: list[float],
    bg_svg_dir: Path,
    bg_png_dir: Path,
    config: ProjectConfig,
    scene: SceneConfig,
    cfg_dict: dict,
    scene_dict: dict,
    resvg_bin: str,
    strip_alpha: bool,
    workers: int,
    sample_svg: str | None = None,
    on_progress: ProgressCallback | None = None,
) -> None:
    """Generate SVG frames and pipeline them into parallel resvg rasterization."""
    for d in (bg_svg_dir, bg_png_dir):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True, exist_ok=True)

    total_bg = len(timestamps)
    target_total = config.target_frame_count(scene)
    completed = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures: dict[Future[Path], Path] = {}
        for idx, t in enumerate(timestamps):
            if (
                sample_svg is not None
                and idx == 0
                and abs(t) < 1e-9
                and total_bg == target_total
            ):
                svg_str = sample_svg
            else:
                svg_str = generate_frame(
                    frame_idx=idx,
                    t=t,
                    total_frames=total_bg,
                    config=cfg_dict,
                    scene=scene_dict,
                )
            svg_file = bg_svg_dir / f"{idx + 1:06d}.svg"
            svg_file.write_text(svg_str, encoding="utf-8")
            if on_progress:
                on_progress("bg_svg", idx + 1, total_bg)
            fut = pool.submit(
                rasterize_svg,
                svg_file,
                bg_png_dir / f"{svg_file.stem}.png",
                config.width,
                config.height,
                resvg_bin,
                strip_alpha,
            )
            futures[fut] = svg_file

        for fut in as_completed(futures):
            fut.result()
            completed += 1
            if on_progress:
                on_progress("bg_resvg", completed, total_bg)


def render_layer1_scene(
    project_dir: Path,
    config: ProjectConfig,
    scene: SceneConfig,
    scene_build_dir: Path,
    use_rife: bool = True,
    strict_validate: bool = True,
    allow_rife_fallback: bool = True,
    max_workers: int | None = None,
    on_progress: ProgressCallback | None = None,
) -> tuple[Path, bool, str]:
    """Generate Layer 1 frames with pipelined SVG->resvg rasterization and optional RIFE GPU pass."""
    gen_path = resolve_scene_asset(project_dir, scene, scene.bg_generator)
    generate_frame = load_bg_generator(gen_path)

    cfg_dict = config.model_dump()
    scene_dict = scene.model_dump()

    rife_bin = find_rife_binary()
    rife_model_path = resolve_rife_model_path(config.rife_model, rife_bin) if rife_bin else None
    rife_ready = bool(rife_bin and rife_model_path and config.is_rife_v4_plus())

    sample_svg = generate_frame(
        frame_idx=0,
        t=0.0,
        total_frames=config.target_frame_count(scene),
        config=cfg_dict,
        scene=scene_dict,
    )
    if strict_validate:
        vr = validate_svg(sample_svg)
        if not vr.ok:
            raise ValueError(
                f"Layer 1 SVG validation failed for scene '{scene.id}': {'; '.join(vr.errors)}"
            )

    actual_rife, reason = should_use_rife_for_scene(
        sample_svg=sample_svg,
        config=config,
        scene=scene,
        global_use_rife=use_rife,
        rife_available=rife_ready,
    )

    bg_svg_dir = scene_build_dir / "bg_svg"
    bg_png_dir = scene_build_dir / "bg_png"
    bg_rife_dir = scene_build_dir / "bg_rife"
    if bg_rife_dir.exists():
        shutil.rmtree(bg_rife_dir)
    bg_rife_dir.mkdir(parents=True, exist_ok=True)

    resvg_bin = shutil.which("resvg")
    if not resvg_bin:
        raise FileNotFoundError("resvg binary not found on PATH.")

    target_frames = config.target_frame_count(scene)
    timestamps = config.bg_timestamps(scene, use_rife=actual_rife)
    workers = max_workers or min(os.cpu_count() or 4, 8)

    _render_svg_sequence(
        generate_frame=generate_frame,
        timestamps=timestamps,
        bg_svg_dir=bg_svg_dir,
        bg_png_dir=bg_png_dir,
        config=config,
        scene=scene,
        cfg_dict=cfg_dict,
        scene_dict=scene_dict,
        resvg_bin=resvg_bin,
        strip_alpha=actual_rife,
        workers=workers,
        sample_svg=sample_svg,
        on_progress=on_progress,
    )

    if not actual_rife:
        _reconcile_frame_count(bg_png_dir, target_frames)
        return bg_png_dir, False, reason

    assert rife_bin is not None and rife_model_path is not None
    if on_progress:
        on_progress("bg_rife", 0, target_frames)

    rife_error: str | None = None
    try:
        proc = subprocess.run(
            [
                rife_bin,
                "-i",
                str(bg_png_dir),
                "-o",
                str(bg_rife_dir),
                "-m",
                str(rife_model_path),
                "-n",
                str(target_frames),
                "-f",
                "%06d.png",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            rife_error = (
                f"exit {proc.returncode}: {proc.stderr.strip() or proc.stdout.strip()}"
            )
    except OSError as exc:
        rife_error = str(exc)

    if rife_error is not None:
        if not allow_rife_fallback:
            raise RuntimeError(
                f"rife-ncnn-vulkan failed for scene '{scene.id}' ({rife_error})"
            )
        fallback_reason = (
            f"RIFE GPU runtime failed ({rife_error}); fell back to native {config.target_fps}fps"
        )
        warnings.warn(fallback_reason, RuntimeWarning, stacklevel=2)
        native_timestamps = config.bg_timestamps(scene, use_rife=False)
        _render_svg_sequence(
            generate_frame=generate_frame,
            timestamps=native_timestamps,
            bg_svg_dir=bg_svg_dir,
            bg_png_dir=bg_png_dir,
            config=config,
            scene=scene,
            cfg_dict=cfg_dict,
            scene_dict=scene_dict,
            resvg_bin=resvg_bin,
            strip_alpha=False,
            workers=workers,
            sample_svg=sample_svg,
            on_progress=on_progress,
        )
        _reconcile_frame_count(bg_png_dir, target_frames)
        return bg_png_dir, False, fallback_reason

    _reconcile_frame_count(bg_rife_dir, target_frames)
    if on_progress:
        on_progress("bg_rife", target_frames, target_frames)

    return bg_rife_dir, True, reason


def _reconcile_frame_count(frames_dir: Path, expected_count: int) -> None:
    """Ensure exact 1-based %06d.png frame count after RIFE interpolation."""
    pngs = sorted(frames_dir.glob("*.png"))
    if not pngs:
        raise RuntimeError(f"No PNG frames produced in {frames_dir}")

    if pngs[0].name != "000001.png":
        tmp_paths: list[Path] = []
        for idx, p in enumerate(pngs, start=1):
            tmp = frames_dir / f"__norm_{idx:06d}.png"
            p.rename(tmp)
            tmp_paths.append(tmp)
        pngs = []
        for idx, tmp in enumerate(tmp_paths, start=1):
            final = frames_dir / f"{idx:06d}.png"
            tmp.rename(final)
            pngs.append(final)

    actual = len(pngs)
    if actual > expected_count:
        for extra in pngs[expected_count:]:
            extra.unlink()
    elif actual < expected_count:
        last_frame = pngs[-1]
        for idx in range(actual + 1, expected_count + 1):
            shutil.copy2(last_frame, frames_dir / f"{idx:06d}.png")
