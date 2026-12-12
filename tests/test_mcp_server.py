"""Tests for Phase 3 MCP Server tools."""

from __future__ import annotations

import asyncio
from pathlib import Path

from hybrid_video.mcp_server import (
    _export_skill_impl,
    _init_project_impl,
    _write_layer_impl,
    mcp,
)


def test_mcp_server_registers_five_expected_tools() -> None:
    tools = asyncio.run(mcp.list_tools())
    names = {t.name for t in tools}
    assert names == {
        "init_project",
        "write_layer",
        "capture_snapshots",
        "render_video",
        "export_skill",
    }


def test_mcp_init_project_and_write_layer_validation(tmp_path: Path) -> None:
    proj = tmp_path / "agent_proj"
    res = _init_project_impl(
        project_dir=str(proj),
        name="chrome-intro",
        width=1280,
        height=720,
        scenes=[
            {"id": "intro", "duration": 2.0, "beats": {"title_in": 0.3}},
            {"id": "outro", "duration": 1.5, "beats": {"outro_fade": 1.0}},
        ],
    )
    assert res["ok"] is True
    assert (proj / "scenes" / "intro" / "bg_generator.py").is_file()
    assert (proj / "scenes" / "outro" / "fg_overlay.html").is_file()

    # Invalid Layer 1 (contains <text>) must fail validation cleanly without crashing
    bad_bg = (
        "def generate_frame(frame_idx, t, total_frames, config, scene):\n"
        '    return \'<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720">'
        '<rect width="100%" height="100%" fill="#000"/><text>Bad</text></svg>\'\n'
    )
    bad_res = _write_layer_impl(str(proj), "intro", "layer1", bad_bg)
    assert bad_res["ok"] is False
    assert any("<text>" in err for err in bad_res["validation"]["errors"])

    # Syntax error in Layer 1 must also return structured error instead of raising
    syntax_res = _write_layer_impl(str(proj), "intro", "bg_generator", "def broken(:\n")
    assert syntax_res["ok"] is False
    assert any("SyntaxError" in err for err in syntax_res["validation"]["errors"])

    # Valid Layer 2 HTML passes validation
    good_fg = (
        "<html><head><style>html,body{background:transparent;}</style></head>"
        "<body><script>window.__seekTo=(t)=>{};</script></body></html>"
    )
    good_res = _write_layer_impl(str(proj), "intro", "fg_overlay", good_fg)
    assert good_res["ok"] is True


def test_mcp_export_skill(tmp_path: Path) -> None:
    dest = tmp_path / "exported_skill"
    res = _export_skill_impl(str(dest))
    assert res["ok"] is True
    assert "SKILL.md" in res["files"]
    assert "scripts/check_env.py" in res["files"]
    assert "templates/scene_config.json" in res["files"]
