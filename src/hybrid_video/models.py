"""Pydantic schemas and frame-timing math for hybrid-svg-video projects."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

SCENE_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]+$")
RIFE_V4_PATTERN = re.compile(r"rife-v([4-9]|\d{2,})(\.\d+)?", re.IGNORECASE)


class AudioConfig(BaseModel):
    """Optional audio track muxed into the final video."""

    path: str = Field(..., description="Path to audio file relative to project directory.")
    volume: float = Field(default=1.0, ge=0.0, le=4.0)
    fade_in: float = Field(default=0.0, ge=0.0)
    fade_out: float = Field(default=0.0, ge=0.0)


class SceneConfig(BaseModel):
    """Configuration for a single isolated scene (never RIFE-interpolated across cuts)."""

    id: str = Field(..., description="Unique scene slug (alphanumeric, _, -).")
    duration: float = Field(..., gt=0.0, le=300.0, description="Scene duration in seconds.")
    beats: dict[str, float] = Field(
        default_factory=dict,
        description="Named timeline beat markers in seconds (e.g. title_in, accent_pulse).",
    )
    use_rife: bool | None = Field(
        default=None,
        description="Override RIFE usage for this scene (None = auto/global setting).",
    )
    bg_generator: str = Field(
        default="bg_generator.py",
        description="Path to Layer 1 SVG generator script (scene-relative or project-relative).",
    )
    fg_overlay: str | None = Field(
        default="fg_overlay.html",
        description="Path to Layer 2 HTML overlay or SVG directory; None for background-only.",
    )
    fg_mode: Literal["html", "svg", "none"] = Field(
        default="html",
        description="Layer 2 capture mode: Playwright HTML, resvg SVG sequence, or none.",
    )

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        if not SCENE_ID_PATTERN.match(value):
            raise ValueError(
                f"Invalid scene id '{value}'. Use only letters, digits, underscores, and hyphens."
            )
        return value

    @model_validator(mode="after")
    def validate_beats_within_duration(self) -> SceneConfig:
        for beat_name, ts in self.beats.items():
            if ts < 0.0 or ts > self.duration:
                raise ValueError(
                    f"Beat '{beat_name}' ({ts}s) in scene '{self.id}' "
                    f"must be within [0, {self.duration}]."
                )
        if self.fg_mode == "none":
            self.fg_overlay = None
        return self


class ProjectConfig(BaseModel):
    """Root schema for scene_config.json."""

    name: str = Field(default="hybrid-video-project", min_length=1)
    width: int = Field(default=1920, ge=64, le=7680)
    height: int = Field(default=1080, ge=64, le=4320)
    bg_fps: int = Field(default=24, ge=1, le=240)
    target_fps: int = Field(default=60, ge=1, le=240)
    rife_model: str = Field(default="rife-v4.6")
    scenes: list[SceneConfig] = Field(..., min_length=1)
    audio: AudioConfig | None = None

    @field_validator("width", "height")
    @classmethod
    def validate_even_dimensions(cls, value: int) -> int:
        if value % 2 != 0:
            raise ValueError(
                f"Video dimension {value} must be even for yuv420p H.264 compatibility."
            )
        return value

    @model_validator(mode="after")
    def validate_project_invariants(self) -> ProjectConfig:
        if self.target_fps < self.bg_fps:
            raise ValueError(
                f"target_fps ({self.target_fps}) must be >= bg_fps ({self.bg_fps})."
            )
        seen_ids: set[str] = set()
        for scene in self.scenes:
            if scene.id in seen_ids:
                raise ValueError(f"Duplicate scene id '{scene.id}'.")
            seen_ids.add(scene.id)
        return self

    def is_rife_v4_plus(self) -> bool:
        """Return True if configured rife_model is RIFE v4+ (required for 24->60fps)."""
        return bool(RIFE_V4_PATTERN.search(self.rife_model))

    def target_frame_count(self, scene: SceneConfig) -> int:
        """Exact number of output frames at target_fps for a scene."""
        return max(1, round(scene.duration * self.target_fps))

    def bg_frame_count(self, scene: SceneConfig, use_rife: bool) -> int:
        """Number of Layer 1 frames to generate before RIFE (or native target_fps)."""
        if not use_rife or self.bg_fps == self.target_fps:
            return self.target_frame_count(scene)
        return max(2, round(scene.duration * self.bg_fps))

    def fg_timestamps(self, scene: SceneConfig) -> list[float]:
        """Exact timestamps for Layer 2 frames (0 .. target_frames - 1)."""
        total = self.target_frame_count(scene)
        return [i / self.target_fps for i in range(total)]

    def bg_timestamps(self, scene: SceneConfig, use_rife: bool) -> list[float]:
        """Exact timestamps for Layer 1 frames aligned with RIFE's linear frame mapping.

        rife-ncnn-vulkan maps output frame j in [0, target_frames - 1] linearly across
        input frames [0, bg_frames - 1]. Matching the endpoint (target_frames - 1) / target_fps
        guarantees zero drift between Layer 1 (RIFE) and Layer 2 (native 60fps).
        """
        if not use_rife or self.bg_fps == self.target_fps:
            return self.fg_timestamps(scene)
        bg_total = self.bg_frame_count(scene, use_rife=True)
        target_total = self.target_frame_count(scene)
        if target_total <= 1:
            return [0.0]
        last_t = (target_total - 1) / self.target_fps
        return [(i / (bg_total - 1)) * last_t for i in range(bg_total)]

    def get_scene(self, scene_id: str) -> SceneConfig:
        for scene in self.scenes:
            if scene.id == scene_id:
                return scene
        raise KeyError(f"Scene '{scene_id}' not found in project '{self.name}'.")

    @classmethod
    def load(cls, config_path: Path) -> ProjectConfig:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
        return cls.model_validate(raw)

    def save(self, config_path: Path) -> None:
        config_path.write_text(
            self.model_dump_json(indent=2) + "\n",
            encoding="utf-8",
        )
