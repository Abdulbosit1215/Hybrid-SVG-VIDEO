"""Phase 3 MCP Server exposing hybrid-svg-video authoring and rendering tools to AI agents."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path
from typing import Any, Literal

try:
    from mcp.server import MCPServer as FastMCP
except ImportError:  # pragma: no cover - fallback for mcp 1.x
    from mcp.server.fastmcp import FastMCP  # type: ignore[no-redef]

from hybrid_video.bg_pipeline import load_bg_generator, resolve_scene_asset
from hybrid_video.models import ProjectConfig, SceneConfig
from hybrid_video.pipeline import capture_snapshots as run_capture_snapshots
from hybrid_video.pipeline import render_project as run_render_project
from hybrid_video.presets import get_preset
from hybrid_video.validate import ValidationResult, validate_html_overlay, validate_svg

SKILL_SOURCE_DIR = Path(__file__).resolve().parents[2] / "skills" / "hybrid-svg-video"

mcp = FastMCP(
    name="hybrid-svg-video",
    instructions=(
        "Create, lint, snapshot, and GPU-render 60fps two-layer motion-design videos "
        "(Layer 1: 24fps SVG + RIFE v4+; Layer 2: 60fps transparent HTML/GSAP overlay)."
    ),
)


def _init_project_impl(
    project_dir: str,
    name: str = "demo-motion",
    width: int = 1920,
    height: int = 1080,
    bg_fps: int = 24,
    target_fps: int = 60,
    scenes: list[dict[str, Any]] | None = None,
    rife_model: str = "rife-v4.6",
    preset: str = "kinetic-title",
    overwrite: bool = False,
) -> dict[str, Any]:
    root = Path(project_dir).resolve()
    config_path = root / "scene_config.json"
    if config_path.exists() and not overwrite:
        raise FileExistsError(
            f"Project already exists at {root}. Pass overwrite=True to replace."
        )

    preset_obj = get_preset(preset)
    if scenes:
        parsed_scenes = [SceneConfig.model_validate(s) for s in scenes]
    else:
        parsed_scenes = [
            SceneConfig(
                id="scene_01",
                duration=preset_obj.default_duration,
                beats=dict(preset_obj.default_beats),
            )
        ]

    config = ProjectConfig(
        name=name,
        width=width,
        height=height,
        bg_fps=bg_fps,
        target_fps=target_fps,
        rife_model=rife_model,
        scenes=parsed_scenes,
    )

    root.mkdir(parents=True, exist_ok=True)
    created_files: list[str] = []
    for scene in config.scenes:
        scene_dir = root / "scenes" / scene.id
        scene_dir.mkdir(parents=True, exist_ok=True)
        bg_file = scene_dir / scene.bg_generator
        bg_file.parent.mkdir(parents=True, exist_ok=True)
        bg_file.write_text(preset_obj.bg_generator, encoding="utf-8")
        created_files.append(str(bg_file))

        if scene.fg_mode == "html" and scene.fg_overlay:
            fg_file = scene_dir / scene.fg_overlay
            fg_file.parent.mkdir(parents=True, exist_ok=True)
            fg_file.write_text(preset_obj.fg_overlay, encoding="utf-8")
            created_files.append(str(fg_file))

    config.save(config_path)
    created_files.append(str(config_path))

    return {
        "ok": True,
        "project_dir": str(root),
        "config_path": str(config_path),
        "created_files": created_files,
        "config": config.model_dump(),
    }


def _write_layer_impl(
    project_dir: str,
    scene_id: str,
    layer_type: Literal["bg_generator", "fg_overlay", "layer1", "layer2"],
    code: str,
) -> dict[str, Any]:
    root = Path(project_dir).resolve()
    config = ProjectConfig.load(root / "scene_config.json")
    scene = config.get_scene(scene_id)

    is_layer1 = layer_type in ("bg_generator", "layer1")
    if is_layer1:
        target = resolve_scene_asset(root, scene, scene.bg_generator)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(code, encoding="utf-8")
        try:
            generate_frame = load_bg_generator(target)
            sample_svg = generate_frame(
                frame_idx=0,
                t=0.0,
                total_frames=config.target_frame_count(scene),
                config=config.model_dump(),
                scene=scene.model_dump(),
            )
            vr = validate_svg(sample_svg)
        except Exception as exc:  # noqa: BLE001
            vr = ValidationResult(
                ok=False,
                errors=[f"Layer 1 generator failed on frame 0: {type(exc).__name__}: {exc}"],
            )
    else:
        if scene.fg_mode != "html" or not scene.fg_overlay:
            raise ValueError(
                f"Scene '{scene_id}' does not use an HTML Layer 2 overlay (fg_mode={scene.fg_mode})."
            )
        target = resolve_scene_asset(root, scene, scene.fg_overlay)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(code, encoding="utf-8")
        vr = validate_html_overlay(code)

    return {
        "ok": vr.ok,
        "scene_id": scene_id,
        "layer_type": "layer1" if is_layer1 else "layer2",
        "path": str(target),
        "validation": vr.model_dump(),
    }


def _capture_snapshots_impl(
    project_dir: str,
    scene_id: str | None = None,
    timestamps: list[float] | None = None,
) -> dict[str, Any]:
    paths = run_capture_snapshots(
        project_dir=Path(project_dir),
        scene_id=scene_id,
        timestamps=timestamps,
    )
    return {
        "ok": True,
        "scene_id": scene_id,
        "snapshots": [str(p) for p in paths],
    }


def _render_video_impl(
    project_dir: str,
    use_rife: bool = True,
    use_nvenc: bool = True,
    output_mp4: str | None = None,
) -> dict[str, Any]:
    result = run_render_project(
        project_dir=Path(project_dir),
        output_mp4=Path(output_mp4) if output_mp4 else None,
        use_rife=use_rife,
        use_nvenc=use_nvenc,
    )
    return {
        "ok": True,
        **result.model_dump(),
    }


def _export_skill_impl(target_dir: str, overwrite: bool = False) -> dict[str, Any]:
    if not SKILL_SOURCE_DIR.is_dir():
        raise FileNotFoundError(f"Skill bundle directory not found: {SKILL_SOURCE_DIR}")

    dest = Path(target_dir).resolve()
    if dest.exists():
        if not overwrite:
            raise FileExistsError(
                f"Target directory already exists: {dest}. Pass overwrite=True to replace."
            )
        shutil.rmtree(dest)

    shutil.copytree(SKILL_SOURCE_DIR, dest)
    exported_files = sorted(str(p.relative_to(dest).as_posix()) for p in dest.rglob("*") if p.is_file())
    return {
        "ok": True,
        "target_dir": str(dest),
        "files": exported_files,
    }


@mcp.tool()
def init_project(
    project_dir: str,
    name: str = "demo-motion",
    width: int = 1920,
    height: int = 1080,
    bg_fps: int = 24,
    target_fps: int = 60,
    scenes: list[dict[str, Any]] | None = None,
    rife_model: str = "rife-v4.6",
    preset: str = "kinetic-title",
    overwrite: bool = False,
) -> dict[str, Any]:
    """Initialize a new hybrid-svg-video project from a motion preset (product-reveal, kinetic-title, metric-counter, logo-outro)."""
    return _init_project_impl(
        project_dir=project_dir,
        name=name,
        width=width,
        height=height,
        bg_fps=bg_fps,
        target_fps=target_fps,
        scenes=scenes,
        rife_model=rife_model,
        preset=preset,
        overwrite=overwrite,
    )


@mcp.tool()
def write_layer(
    project_dir: str,
    scene_id: str,
    layer_type: Literal["bg_generator", "fg_overlay", "layer1", "layer2"],
    code: str,
) -> dict[str, Any]:
    """Write Layer 1 (bg_generator.py) or Layer 2 (fg_overlay.html) code and validate it automatically."""
    return _write_layer_impl(
        project_dir=project_dir,
        scene_id=scene_id,
        layer_type=layer_type,
        code=code,
    )


@mcp.tool()
def capture_snapshots(
    project_dir: str,
    scene_id: str | None = None,
    timestamps: list[float] | None = None,
) -> dict[str, Any]:
    """Render fast composite snapshot PNGs (skipping RIFE) for visual self-inspection."""
    return _capture_snapshots_impl(
        project_dir=project_dir,
        scene_id=scene_id,
        timestamps=timestamps,
    )


@mcp.tool()
def render_video(
    project_dir: str,
    use_rife: bool = True,
    use_nvenc: bool = True,
    output_mp4: str | None = None,
) -> dict[str, Any]:
    """Run the full two-layer GPU pipeline, verify with ffprobe, and return MP4 path + metadata."""
    return _render_video_impl(
        project_dir=project_dir,
        use_rife=use_rife,
        use_nvenc=use_nvenc,
        output_mp4=output_mp4,
    )


@mcp.tool()
def export_skill(target_dir: str, overwrite: bool = False) -> dict[str, Any]:
    """Export the hybrid-svg-video Agent Skill bundle (SKILL.md, scripts, templates) to target_dir."""
    return _export_skill_impl(target_dir=target_dir, overwrite=overwrite)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run the hybrid-svg-video MCP server.")
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse", "streamable-http"],
        default="stdio",
        help="MCP transport protocol (default: stdio).",
    )
    args = parser.parse_args(argv)
    mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()
