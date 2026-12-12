"""High-level render and snapshot orchestration shared by CLI, MCP server, and Studio UI."""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import BaseModel, Field

from hybrid_video.bg_pipeline import (
    load_bg_generator,
    render_bg_timestamps,
    render_layer1_scene,
    resolve_scene_asset,
)
from hybrid_video.compositor import (
    ProbeMetadata,
    composite_single_snapshot,
    concat_and_mux,
    encode_scene,
    export_verification_frames,
    verify_rendered_video,
)
from hybrid_video.env_check import check_environment
from hybrid_video.fg_capture import (
    Layer2CaptureSession,
    capture_html_timestamps,
    capture_svg_timestamps,
    render_layer2_scene,
)
from hybrid_video.models import ProjectConfig
from hybrid_video.validate import ValidationResult, validate_html_overlay, validate_svg

ProgressCallback = Callable[[str, str, int, int], None]


class SceneRenderSummary(BaseModel):
    scene_id: str
    used_rife: bool
    rife_reason: str
    codec: str
    elapsed_seconds: float
    scene_mp4: str


class RenderResult(BaseModel):
    output_mp4: str
    elapsed_seconds: float
    metadata: ProbeMetadata
    scenes: list[SceneRenderSummary]
    verification_frames: list[str] = Field(default_factory=list)


def validate_project(project_dir: Path) -> dict[str, ValidationResult]:
    """Run static validation across every scene's Layer 1 SVG (frame 0) and Layer 2 HTML."""
    project_dir = project_dir.resolve()
    config = ProjectConfig.load(project_dir / "scene_config.json")
    results: dict[str, ValidationResult] = {}

    for scene in config.scenes:
        gen_path = resolve_scene_asset(project_dir, scene, scene.bg_generator)
        generate_frame = load_bg_generator(gen_path)
        sample_svg = generate_frame(
            frame_idx=0,
            t=0.0,
            total_frames=config.target_frame_count(scene),
            config=config.model_dump(),
            scene=scene.model_dump(),
        )
        results[f"{scene.id}:layer1_svg"] = validate_svg(sample_svg)

        if scene.fg_mode == "html" and scene.fg_overlay:
            html_path = resolve_scene_asset(project_dir, scene, scene.fg_overlay)
            html_text = html_path.read_text(encoding="utf-8")
            results[f"{scene.id}:layer2_html"] = validate_html_overlay(html_text)

    return results


def capture_snapshots(
    project_dir: Path,
    scene_id: str | None = None,
    timestamps: list[float] | None = None,
    out_dir: Path | None = None,
    strict_validate: bool = True,
) -> list[Path]:
    """Fast composite snapshot mode (skips RIFE; runs Layer 1 and Layer 2 concurrently)."""
    project_dir = project_dir.resolve()
    config = ProjectConfig.load(project_dir / "scene_config.json")
    scene = config.get_scene(scene_id) if scene_id else config.scenes[0]

    if not timestamps:
        mid = next(iter(scene.beats.values()), scene.duration * 0.5)
        timestamps = [0.0, round(mid, 3), round(max(0.0, scene.duration - 0.1), 3)]

    snap_dir = (out_dir or (project_dir / "build" / "snapshots" / scene.id)).resolve()
    snap_dir.mkdir(parents=True, exist_ok=True)

    bg_pngs = [snap_dir / f"bg_{idx:02d}_{ts:.2f}s.png" for idx, ts in enumerate(timestamps, start=1)]
    fg_out_paths = [snap_dir / f"fg_{idx:02d}_{ts:.2f}s.png" for idx, ts in enumerate(timestamps, start=1)]
    fg_pngs: list[Path | None] = [None] * len(timestamps)

    has_fg = scene.fg_mode in ("html", "svg") and bool(scene.fg_overlay)

    with ThreadPoolExecutor(max_workers=2 if has_fg else 1) as pool:
        bg_fut = pool.submit(
            render_bg_timestamps,
            project_dir,
            config,
            scene,
            timestamps,
            bg_pngs,
            strict_validate,
        )
        fg_fut = None
        if has_fg and scene.fg_overlay:
            overlay_path = resolve_scene_asset(project_dir, scene, scene.fg_overlay)
            if scene.fg_mode == "html":
                fg_fut = pool.submit(
                    capture_html_timestamps,
                    overlay_path,
                    config,
                    scene,
                    timestamps,
                    fg_out_paths,
                    strict_validate,
                )
            elif scene.fg_mode == "svg":
                fg_fut = pool.submit(
                    capture_svg_timestamps,
                    overlay_path,
                    config,
                    scene,
                    timestamps,
                    fg_out_paths,
                )

        bg_fut.result()
        if fg_fut is not None:
            fg_fut.result()
            fg_pngs = list(fg_out_paths)

    composites: list[Path] = []
    for idx, (ts, bg_p, fg_p) in enumerate(zip(timestamps, bg_pngs, fg_pngs), start=1):
        comp_path = snap_dir / f"snapshot_{idx:02d}_{ts:.2f}s.png"
        composite_single_snapshot(bg_p, fg_p, comp_path)
        composites.append(comp_path)

    return composites


def render_project(
    project_dir: Path,
    output_mp4: Path | None = None,
    use_rife: bool = True,
    use_nvenc: bool = True,
    strict_validate: bool = True,
    on_progress: ProgressCallback | None = None,
) -> RenderResult:
    """Run the full two-layer hybrid pipeline across all scenes and verify the final MP4."""
    t_start = time.perf_counter()
    project_dir = project_dir.resolve()
    config = ProjectConfig.load(project_dir / "scene_config.json")

    needs_html = any(s.fg_mode == "html" and s.fg_overlay for s in config.scenes)
    env = check_environment(probe_nvenc=use_nvenc, probe_playwright=needs_html)
    if not env.can_render_basic:
        missing = [
            st.name
            for st in (env.resvg, env.ffmpeg, env.ffprobe)
            if not st.available
        ]
        raise RuntimeError(
            f"Missing required binaries for rendering: {', '.join(missing)}. "
            "Run 'hybrid-video check-env' for details."
        )
    if needs_html and not env.can_capture_html:
        raise RuntimeError(
            f"HTML Layer 2 requires Playwright Chromium: {env.playwright.details}"
        )

    effective_nvenc = use_nvenc and env.can_use_nvenc
    build_root = project_dir / "build"
    build_root.mkdir(parents=True, exist_ok=True)
    final_mp4 = (output_mp4 or (build_root / f"{config.name}.mp4")).resolve()

    scene_mp4s: list[Path] = []
    scene_summaries: list[SceneRenderSummary] = []

    with Layer2CaptureSession(config.width, config.height) as fg_session:
        for scene in config.scenes:
            s_start = time.perf_counter()
            scene_build_dir = build_root / scene.id
            scene_build_dir.mkdir(parents=True, exist_ok=True)

            def _cb(stage: str, current: int, total: int, sid: str = scene.id) -> None:
                if on_progress:
                    on_progress(sid, stage, current, total)

            bg_frames_dir, used_rife, rife_reason = render_layer1_scene(
                project_dir=project_dir,
                config=config,
                scene=scene,
                scene_build_dir=scene_build_dir,
                use_rife=use_rife,
                strict_validate=strict_validate,
                on_progress=_cb,
            )

            fg_frames_dir = render_layer2_scene(
                project_dir=project_dir,
                config=config,
                scene=scene,
                scene_build_dir=scene_build_dir,
                strict_validate=strict_validate,
                on_progress=_cb,
                session=fg_session,
            )

            scene_mp4 = scene_build_dir / f"{scene.id}.mp4"
            encoded_mp4, codec_used = encode_scene(
                bg_frames_dir=bg_frames_dir,
                fg_frames_dir=fg_frames_dir,
                out_mp4=scene_mp4,
                fps=config.target_fps,
                use_nvenc=effective_nvenc,
            )
            scene_mp4s.append(encoded_mp4)
            scene_summaries.append(
                SceneRenderSummary(
                    scene_id=scene.id,
                    used_rife=used_rife,
                    rife_reason=rife_reason,
                    codec=codec_used,
                    elapsed_seconds=round(time.perf_counter() - s_start, 3),
                    scene_mp4=str(encoded_mp4),
                )
            )

    total_dur = sum(s.duration for s in config.scenes)
    concat_and_mux(
        scene_mp4s=scene_mp4s,
        out_mp4=final_mp4,
        project_dir=project_dir,
        audio=config.audio,
        total_duration=total_dur,
    )

    meta = verify_rendered_video(final_mp4, config)

    beats = config.scenes[0].beats
    mid_ts = beats.get("accent_pulse", total_dur * 0.5)
    verify_timestamps = [0.0, round(mid_ts, 3), round(max(0.0, total_dur - 0.1), 3)]
    verify_frames = export_verification_frames(
        video_path=final_mp4,
        out_dir=build_root / "verify",
        timestamps=verify_timestamps,
    )

    return RenderResult(
        output_mp4=str(final_mp4),
        elapsed_seconds=round(time.perf_counter() - t_start, 3),
        metadata=meta,
        scenes=scene_summaries,
        verification_frames=[str(p) for p in verify_frames],
    )
