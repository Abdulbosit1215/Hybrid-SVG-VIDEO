"""Layer 2 pipeline: deterministic 60fps transparent HTML/GSAP (or SVG) capture."""

from __future__ import annotations

import json
import os
import shutil
import warnings
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from types import TracebackType
from typing import Any, Self

from hybrid_video.bg_pipeline import _reconcile_frame_count, rasterize_svg, resolve_scene_asset
from hybrid_video.models import ProjectConfig, SceneConfig
from hybrid_video.validate import validate_html_overlay

ProgressCallback = Callable[[str, int, int], None]


def _build_scene_payload(config: ProjectConfig, scene: SceneConfig) -> dict[str, Any]:
    return {
        "width": config.width,
        "height": config.height,
        "fps": config.target_fps,
        "sceneId": scene.id,
        "duration": scene.duration,
        "beats": scene.beats,
    }


class Layer2CaptureSession:
    """Reuses a single headless Chromium browser across multiple scenes to eliminate cold starts."""

    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self._pw_cm: Any = None
        self._browser: Any = None

    def __enter__(self) -> Self:
        return self

    def _ensure_browser(self) -> Any:
        if self._browser is not None:
            return self._browser
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RuntimeError(
                "Playwright is required for HTML Layer 2 capture. "
                "Install with: pip install playwright && playwright install chromium"
            ) from exc
        self._pw_cm = sync_playwright()
        pw = self._pw_cm.__enter__()
        self._browser = pw.chromium.launch(
            headless=True,
            args=["--font-render-hinting=none"],
        )
        return self._browser

    def capture_html(
        self,
        html_path: Path,
        config: ProjectConfig,
        scene: SceneConfig,
        timestamps: list[float],
        out_paths: list[Path],
        strict_validate: bool = True,
        on_progress: ProgressCallback | None = None,
    ) -> list[Path]:
        if len(timestamps) != len(out_paths):
            raise ValueError("timestamps and out_paths must have identical length.")
        if not html_path.is_file():
            raise FileNotFoundError(f"Layer 2 HTML overlay not found: {html_path}")

        html_text = html_path.read_text(encoding="utf-8")
        if strict_validate:
            vr = validate_html_overlay(html_text)
            if not vr.ok:
                raise ValueError(
                    f"Layer 2 HTML validation failed for scene '{scene.id}': {'; '.join(vr.errors)}"
                )

        browser = self._ensure_browser()
        payload = _build_scene_payload(config, scene)
        init_script = f"window.__SCENE_CONFIG__ = {json.dumps(payload)};"
        file_uri = html_path.resolve().as_uri()
        total = len(timestamps)

        for p in out_paths:
            p.parent.mkdir(parents=True, exist_ok=True)

        context = browser.new_context(
            viewport={"width": config.width, "height": config.height},
            device_scale_factor=1,
        )
        try:
            page = context.new_page()
            page.add_init_script(init_script)
            page.goto(file_uri, wait_until="load")
            font_errors = page.evaluate(
                """async () => {
                    if (!document.fonts) return [];
                    await document.fonts.ready;
                    const failed = [];
                    for (const f of document.fonts) {
                        if (f.status === 'error') failed.push(f.family);
                    }
                    return failed;
                }"""
            )
            if font_errors:
                warnings.warn(
                    f"Layer 2 overlay {html_path.name} failed to load font(s): {', '.join(font_errors)}",
                    RuntimeWarning,
                    stacklevel=2,
                )

            has_seek = page.evaluate("() => typeof window.__seekTo === 'function'")
            if not has_seek:
                raise RuntimeError(
                    f"Layer 2 overlay {html_path} did not define window.__seekTo(t) after load."
                )

            for idx, (t, out_png) in enumerate(zip(timestamps, out_paths), start=1):
                page.evaluate("(ts) => window.__seekTo(ts)", float(t))
                page.screenshot(
                    path=str(out_png),
                    omit_background=True,
                    animations="allow",
                )
                if on_progress:
                    on_progress("fg_capture", idx, total)
        finally:
            context.close()

        return out_paths

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._browser is not None:
            self._browser.close()
            self._browser = None
        if self._pw_cm is not None:
            self._pw_cm.__exit__(exc_type, exc, tb)
            self._pw_cm = None


def capture_html_timestamps(
    html_path: Path,
    config: ProjectConfig,
    scene: SceneConfig,
    timestamps: list[float],
    out_paths: list[Path],
    strict_validate: bool = True,
    on_progress: ProgressCallback | None = None,
    session: Layer2CaptureSession | None = None,
) -> list[Path]:
    """Capture transparent PNGs at specified timestamps using an existing or fresh browser session."""
    if session is not None:
        return session.capture_html(
            html_path=html_path,
            config=config,
            scene=scene,
            timestamps=timestamps,
            out_paths=out_paths,
            strict_validate=strict_validate,
            on_progress=on_progress,
        )
    with Layer2CaptureSession(config.width, config.height) as local_session:
        return local_session.capture_html(
            html_path=html_path,
            config=config,
            scene=scene,
            timestamps=timestamps,
            out_paths=out_paths,
            strict_validate=strict_validate,
            on_progress=on_progress,
        )


def capture_svg_timestamps(
    svg_dir: Path,
    config: ProjectConfig,
    scene: SceneConfig,
    timestamps: list[float],
    out_paths: list[Path],
) -> list[Path]:
    """Rasterize selected timestamps from a Layer 2 fg_svg/ sequence directory (for snapshots)."""
    if not svg_dir.is_dir():
        raise FileNotFoundError(f"Layer 2 fg_svg directory not found: {svg_dir}")
    svg_files = sorted(svg_dir.glob("*.svg"))
    if not svg_files:
        raise RuntimeError(f"No .svg files found in {svg_dir}")
    resvg_bin = shutil.which("resvg")
    if not resvg_bin:
        raise FileNotFoundError("resvg binary not found on PATH.")

    max_idx = len(svg_files) - 1
    workers = min(os.cpu_count() or 4, max(1, len(timestamps)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = []
        for ts, out_png in zip(timestamps, out_paths):
            idx = min(max_idx, max(0, round(ts * config.target_fps)))
            futures.append(
                pool.submit(rasterize_svg, svg_files[idx], out_png, config.width, config.height, resvg_bin)
            )
        for fut in futures:
            fut.result()
    return out_paths


def render_layer2_scene(
    project_dir: Path,
    config: ProjectConfig,
    scene: SceneConfig,
    scene_build_dir: Path,
    strict_validate: bool = True,
    max_workers: int | None = None,
    on_progress: ProgressCallback | None = None,
    session: Layer2CaptureSession | None = None,
) -> Path | None:
    """Render Layer 2 transparent 60fps PNGs for a scene. Returns fg_png_dir or None."""
    if scene.fg_mode == "none" or not scene.fg_overlay:
        return None

    fg_png_dir = scene_build_dir / "fg_png"
    if fg_png_dir.exists():
        shutil.rmtree(fg_png_dir)
    fg_png_dir.mkdir(parents=True, exist_ok=True)

    overlay_path = resolve_scene_asset(project_dir, scene, scene.fg_overlay)
    timestamps = config.fg_timestamps(scene)
    target_frames = len(timestamps)
    out_paths = [fg_png_dir / f"{i:06d}.png" for i in range(1, target_frames + 1)]

    if scene.fg_mode == "html":
        capture_html_timestamps(
            html_path=overlay_path,
            config=config,
            scene=scene,
            timestamps=timestamps,
            out_paths=out_paths,
            strict_validate=strict_validate,
            on_progress=on_progress,
            session=session,
        )
        _reconcile_frame_count(fg_png_dir, target_frames)
        return fg_png_dir

    if scene.fg_mode == "svg":
        if not overlay_path.is_dir():
            raise FileNotFoundError(f"Layer 2 fg_svg directory not found: {overlay_path}")
        svg_files = sorted(overlay_path.glob("*.svg"))
        if not svg_files:
            raise RuntimeError(f"No .svg files found in {overlay_path}")
        resvg_bin = shutil.which("resvg")
        if not resvg_bin:
            raise FileNotFoundError("resvg binary not found on PATH.")

        workers = max_workers or min(os.cpu_count() or 4, 8)
        completed = 0
        total = len(svg_files)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(
                    rasterize_svg,
                    svg_file,
                    fg_png_dir / f"{idx:06d}.png",
                    config.width,
                    config.height,
                    resvg_bin,
                ): svg_file
                for idx, svg_file in enumerate(svg_files, start=1)
            }
            for fut in as_completed(futures):
                fut.result()
                completed += 1
                if on_progress:
                    on_progress("fg_svg_resvg", completed, total)

        _reconcile_frame_count(fg_png_dir, target_frames)
        return fg_png_dir

    raise ValueError(f"Unsupported fg_mode: {scene.fg_mode}")
