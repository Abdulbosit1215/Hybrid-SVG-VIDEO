"""Tests for Phase 5 motion presets, RIFE runtime fallback, frame alignment, and benchmark metrics."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from PIL import Image

from hybrid_video import bg_pipeline
from hybrid_video.benchmark import HEAVY_STRESS_BG_GENERATOR, compute_frame_quality
from hybrid_video.compositor import align_layer_frame_counts
from hybrid_video.models import ProjectConfig, SceneConfig
from hybrid_video.pipeline import validate_project
from hybrid_video.presets import PRESETS, get_preset, list_presets
from hybrid_video.scaffold import init_project
from hybrid_video.validate import validate_svg


@pytest.mark.parametrize("preset_id", list(PRESETS.keys()))
def test_all_presets_scaffold_and_pass_validation(tmp_path: Path, preset_id: str) -> None:
    proj = tmp_path / f"proj_{preset_id}"
    cfg = init_project(proj, name=f"test-{preset_id}", preset=preset_id)
    assert len(cfg.scenes) == 1
    results = validate_project(proj)
    assert results["scene_01:layer1_svg"].ok is True
    assert results["scene_01:layer1_svg"].has_heavy_filters is True
    assert results["scene_01:layer2_html"].ok is True


def test_preset_custom_duration_scales_beats_within_bounds(tmp_path: Path) -> None:
    proj = tmp_path / "scaled"
    cfg = init_project(proj, preset="product-reveal", duration=1.37)
    scene = cfg.scenes[0]
    assert scene.duration == 1.37
    for ts in scene.beats.values():
        assert 0.0 <= ts <= 1.37


def test_unknown_preset_raises_value_error() -> None:
    assert len(list_presets()) == 4
    with pytest.raises(ValueError, match="Unknown preset"):
        get_preset("does-not-exist")


def test_align_layer_frame_counts_reconciles_one_frame_mismatch(tmp_path: Path) -> None:
    bg_dir = tmp_path / "bg"
    fg_dir = tmp_path / "fg"
    bg_dir.mkdir()
    fg_dir.mkdir()
    for i in range(1, 6):
        Image.new("RGB", (16, 16), (i * 10, 0, 0)).save(bg_dir / f"{i:06d}.png")
    for i in range(1, 7):
        Image.new("RGBA", (16, 16), (0, i * 10, 0, 255)).save(fg_dir / f"{i:06d}.png")

    with pytest.warns(RuntimeWarning, match="Layer frame mismatch"):
        aligned = align_layer_frame_counts(bg_dir, fg_dir)

    assert aligned == 6
    assert len(list(bg_dir.glob("*.png"))) == 6
    assert len(list(fg_dir.glob("*.png"))) == 6


def test_rife_runtime_failure_falls_back_cleanly_to_native_fps(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    proj = tmp_path / "fallback_proj"
    cfg = init_project(proj, preset="kinetic-title", duration=0.25, bg_fps=24, target_fps=60)
    scene = cfg.scenes[0]
    build_dir = proj / "build" / scene.id
    build_dir.mkdir(parents=True)

    # Fake resvg by writing real tiny RGB PNGs directly
    def fake_rasterize(svg_path, png_path, width, height, resvg_bin=None, strip_alpha=False):
        png_path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (32, 32), (10, 20, 30)).save(png_path)
        return png_path

    def fake_rife_fail(*args, **kwargs):
        return subprocess.CompletedProcess(args=args[0], returncode=1, stdout="", stderr="Vulkan init failed")

    monkeypatch.setattr(bg_pipeline, "rasterize_svg", fake_rasterize)
    monkeypatch.setattr(bg_pipeline.shutil, "which", lambda name: "resvg" if name == "resvg" else None)
    monkeypatch.setattr(bg_pipeline, "find_rife_binary", lambda: "rife-ncnn-vulkan")
    monkeypatch.setattr(bg_pipeline, "resolve_rife_model_path", lambda m, b: tmp_path / "rife-v4.6")
    monkeypatch.setattr(bg_pipeline.subprocess, "run", fake_rife_fail)

    with pytest.warns(RuntimeWarning, match="fell back to native 60fps"):
        out_dir, used_rife, reason = bg_pipeline.render_layer1_scene(
            project_dir=proj,
            config=cfg,
            scene=scene,
            scene_build_dir=build_dir,
            use_rife=True,
            allow_rife_fallback=True,
        )

    assert used_rife is False
    assert "fell back" in reason.lower()
    assert len(list(out_dir.glob("*.png"))) == cfg.target_frame_count(scene)


def test_heavy_benchmark_svg_has_500_plus_elements_and_filters(tmp_path: Path) -> None:
    gen_file = tmp_path / "heavy_bg.py"
    gen_file.write_text(HEAVY_STRESS_BG_GENERATOR, encoding="utf-8")
    generate_frame = bg_pipeline.load_bg_generator(gen_file)
    cfg = ProjectConfig(scenes=[SceneConfig(id="heavy", duration=3.0)])
    svg = generate_frame(0, 0.5, 180, cfg.model_dump(), cfg.scenes[0].model_dump())
    vr = validate_svg(svg)
    assert vr.ok is True
    assert vr.has_heavy_filters is True
    assert vr.element_count > 540


def test_compute_frame_quality_identical_and_perturbed(tmp_path: Path) -> None:
    d_ref = tmp_path / "ref"
    d_same = tmp_path / "same"
    d_diff = tmp_path / "diff"
    for d in (d_ref, d_same, d_diff):
        d.mkdir()
    Image.new("RGB", (32, 32), (100, 120, 140)).save(d_ref / "000001.png")
    Image.new("RGB", (32, 32), (100, 120, 140)).save(d_same / "000001.png")
    Image.new("RGB", (32, 32), (102, 122, 142)).save(d_diff / "000001.png")

    q_same = compute_frame_quality(d_ref, d_same, sample_step=1)
    assert q_same.avg_psnr_db == 99.0
    assert q_same.avg_mae_255 == 0.0

    q_diff = compute_frame_quality(d_ref, d_diff, sample_step=1)
    assert q_diff.avg_mae_255 == pytest.approx(2.0, abs=0.01)
    assert 40.0 < q_diff.avg_psnr_db < 45.0
