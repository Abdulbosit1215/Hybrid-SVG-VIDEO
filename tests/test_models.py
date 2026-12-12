"""Tests for ProjectConfig, SceneConfig, and zero-drift frame-timing math."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from hybrid_video.models import ProjectConfig, SceneConfig


def test_default_project_timing_zero_drift() -> None:
    cfg = ProjectConfig(
        width=1920,
        height=1080,
        bg_fps=24,
        target_fps=60,
        rife_model="rife-v4.6",
        scenes=[SceneConfig(id="scene_01", duration=3.0, beats={"title_in": 0.5})],
    )
    scene = cfg.scenes[0]
    assert cfg.target_frame_count(scene) == 180
    assert cfg.bg_frame_count(scene, use_rife=True) == 72
    assert cfg.bg_frame_count(scene, use_rife=False) == 180

    fg_ts = cfg.fg_timestamps(scene)
    bg_ts = cfg.bg_timestamps(scene, use_rife=True)
    assert len(fg_ts) == 180
    assert len(bg_ts) == 72
    assert bg_ts[0] == pytest.approx(fg_ts[0])
    # Endpoints must match identically so RIFE's linear mapping has zero drift!
    assert bg_ts[-1] == pytest.approx(fg_ts[-1])


def test_non_integer_duration_bg_fps_alignment() -> None:
    cfg = ProjectConfig(
        bg_fps=24,
        target_fps=60,
        scenes=[SceneConfig(id="s1", duration=1.37)],
    )
    scene = cfg.scenes[0]
    fg_ts = cfg.fg_timestamps(scene)
    bg_ts = cfg.bg_timestamps(scene, use_rife=True)
    assert bg_ts[0] == 0.0
    assert bg_ts[-1] == pytest.approx(fg_ts[-1])


def test_rejects_odd_dimensions() -> None:
    with pytest.raises(ValidationError):
        ProjectConfig(
            width=1921,
            height=1080,
            scenes=[SceneConfig(id="s1", duration=2.0)],
        )


def test_rejects_beat_outside_duration() -> None:
    with pytest.raises(ValidationError):
        SceneConfig(id="s1", duration=2.0, beats={"late": 2.5})


def test_rejects_duplicate_scene_ids() -> None:
    with pytest.raises(ValidationError):
        ProjectConfig(
            scenes=[
                SceneConfig(id="dup", duration=1.0),
                SceneConfig(id="dup", duration=2.0),
            ]
        )


def test_rife_v4_version_detection() -> None:
    cfg_v4 = ProjectConfig(rife_model="rife-v4.6", scenes=[SceneConfig(id="s1", duration=1.0)])
    cfg_v3 = ProjectConfig(rife_model="rife-v3.1", scenes=[SceneConfig(id="s1", duration=1.0)])
    assert cfg_v4.is_rife_v4_plus() is True
    assert cfg_v3.is_rife_v4_plus() is False
