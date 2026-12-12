"""Project scaffolder and preset templates for hybrid-svg-video."""

from __future__ import annotations

from pathlib import Path

from hybrid_video.models import ProjectConfig, SceneConfig
from hybrid_video.presets import PRESETS, get_preset

STARTER_BG_GENERATOR = PRESETS["kinetic-title"].bg_generator
STARTER_FG_OVERLAY = PRESETS["kinetic-title"].fg_overlay


def _scale_beats(default_beats: dict[str, float], default_dur: float, target_dur: float) -> dict[str, float]:
    if default_dur <= 0:
        return {}
    ratio = target_dur / default_dur
    return {
        k: round(min(target_dur, max(0.0, v * ratio)), 3)
        for k, v in default_beats.items()
    }


def init_project(
    project_dir: Path,
    name: str = "demo-motion",
    width: int = 1920,
    height: int = 1080,
    bg_fps: int = 24,
    target_fps: int = 60,
    duration: float | None = None,
    rife_model: str = "rife-v4.6",
    preset: str = "kinetic-title",
    overwrite: bool = False,
) -> ProjectConfig:
    """Scaffold a ready-to-run hybrid-svg-video project directory from a motion preset."""
    project_dir = project_dir.resolve()
    project_dir.mkdir(parents=True, exist_ok=True)

    config_path = project_dir / "scene_config.json"
    if config_path.exists() and not overwrite:
        raise FileExistsError(
            f"Project already exists at {project_dir}. Pass overwrite=True to replace."
        )

    preset_obj = get_preset(preset)
    actual_duration = duration if duration is not None else preset_obj.default_duration
    beats = _scale_beats(preset_obj.default_beats, preset_obj.default_duration, actual_duration)

    config = ProjectConfig(
        name=name,
        width=width,
        height=height,
        bg_fps=bg_fps,
        target_fps=target_fps,
        rife_model=rife_model,
        scenes=[
            SceneConfig(
                id="scene_01",
                duration=actual_duration,
                beats=beats,
                bg_generator="bg_generator.py",
                fg_overlay="fg_overlay.html",
                fg_mode="html",
            )
        ],
    )

    scene_dir = project_dir / "scenes" / "scene_01"
    scene_dir.mkdir(parents=True, exist_ok=True)
    (scene_dir / "bg_generator.py").write_text(preset_obj.bg_generator, encoding="utf-8")
    (scene_dir / "fg_overlay.html").write_text(preset_obj.fg_overlay, encoding="utf-8")
    config.save(config_path)
    return config
