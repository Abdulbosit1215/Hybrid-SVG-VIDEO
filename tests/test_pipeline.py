"""Tests for project scaffolding, validation, and smart RIFE bypass logic."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from hybrid_video.bg_pipeline import (
    _reconcile_frame_count,
    ensure_rgb_png,
    resolve_scene_asset,
    should_use_rife_for_scene,
)
from hybrid_video.compositor import build_audio_filter, concat_and_mux
from hybrid_video.models import AudioConfig, ProjectConfig, SceneConfig
from hybrid_video.pipeline import validate_project
from hybrid_video.scaffold import init_project


def test_scaffold_and_validate_project(tmp_path: Path) -> None:
    proj = tmp_path / "demo"
    cfg = init_project(proj, name="test-demo", duration=2.0)
    assert (proj / "scene_config.json").is_file()
    assert (proj / "scenes" / "scene_01" / "bg_generator.py").is_file()
    assert (proj / "scenes" / "scene_01" / "fg_overlay.html").is_file()
    assert cfg.scenes[0].duration == 2.0

    results = validate_project(proj)
    assert results["scene_01:layer1_svg"].ok is True
    assert results["scene_01:layer2_html"].ok is True
    assert results["scene_01:layer1_svg"].has_heavy_filters is True


def test_smart_rife_bypass_for_lightweight_flat_svg() -> None:
    cfg = ProjectConfig(scenes=[SceneConfig(id="s1", duration=2.0)])
    flat_svg = '<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080"><rect width="100%" height="100%" fill="#000"/><circle cx="10" cy="10" r="5" fill="#fff"/></svg>'
    use_rife, reason = should_use_rife_for_scene(
        sample_svg=flat_svg,
        config=cfg,
        scene=cfg.scenes[0],
        global_use_rife=True,
        rife_available=True,
    )
    assert use_rife is False
    assert "bypass" in reason.lower()


def test_reconcile_frame_count_pads_and_trims(tmp_path: Path) -> None:
    frames_dir = tmp_path / "rife_out"
    frames_dir.mkdir()
    for i in range(1, 5):
        (frames_dir / f"{i:08d}.png").write_bytes(b"PNG" + bytes([i]))

    # Pad 4 -> 5 and normalize 8-digit -> 6-digit
    _reconcile_frame_count(frames_dir, expected_count=5)
    files = sorted(p.name for p in frames_dir.glob("*.png"))
    assert files == ["000001.png", "000002.png", "000003.png", "000004.png", "000005.png"]

    # Trim 5 -> 3
    _reconcile_frame_count(frames_dir, expected_count=3)
    files = sorted(p.name for p in frames_dir.glob("*.png"))
    assert files == ["000001.png", "000002.png", "000003.png"]


def test_resolve_scene_asset_blocks_path_traversal(tmp_path: Path) -> None:
    scene = SceneConfig(id="scene_01", duration=2.0)
    with pytest.raises(ValueError, match="escapes project directory"):
        resolve_scene_asset(tmp_path, scene, "../../outside.py")


def test_audio_filter_supports_volume_fade_in_and_fade_out() -> None:
    audio = AudioConfig(path="track.mp3", volume=0.8, fade_in=0.5, fade_out=1.0)
    af = build_audio_filter(audio, total_duration=4.0)
    assert af == "volume=0.8,afade=t=in:st=0:d=0.500,afade=t=out:st=3.000:d=1.000"


def test_single_scene_concat_fast_path_copies_without_ffmpeg(tmp_path: Path) -> None:
    src = tmp_path / "scene_01.mp4"
    dst = tmp_path / "final.mp4"
    src.write_bytes(b"FAKE_MP4_DATA")
    out = concat_and_mux([src], dst, tmp_path, audio=None)
    assert out == dst
    assert dst.read_bytes() == b"FAKE_MP4_DATA"


def test_ensure_rgb_png_strips_alpha_for_rife(tmp_path: Path) -> None:
    rgba_path = tmp_path / "frame.png"
    Image.new("RGBA", (32, 32), (10, 20, 30, 255)).save(rgba_path)
    ensure_rgb_png(rgba_path)
    with Image.open(rgba_path) as converted:
        assert converted.mode == "RGB"
