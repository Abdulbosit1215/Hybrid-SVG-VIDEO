"""Tests for Phase 4 Local Web Studio FastAPI endpoints and WebSocket render stream."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from hybrid_video import studio_api
from hybrid_video.compositor import ProbeMetadata
from hybrid_video.pipeline import RenderResult, SceneRenderSummary
from hybrid_video.scaffold import init_project


def test_studio_rest_endpoints_and_preview(tmp_path: Path) -> None:
    proj = tmp_path / "studio_proj"
    init_project(proj, name="studio-demo", duration=3.0)

    app = studio_api.create_studio_app(proj)
    client = TestClient(app)

    # Studio frontend HTML
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Hybrid SVG + RIFE Studio" in resp.text

    # Config read
    cfg = client.get("/api/config").json()
    assert cfg["name"] == "studio-demo"
    assert cfg["scenes"][0]["id"] == "scene_01"

    # Validation endpoint
    val = client.get("/api/validate").json()
    assert val["ok"] is True

    # Live Layer 1 SVG generation at timestamp
    svg_resp = client.get("/api/scenes/scene_01/bg.svg", params={"t": 1.25})
    assert svg_resp.status_code == 200
    assert "image/svg+xml" in svg_resp.headers["content-type"]
    assert "<svg" in svg_resp.text

    # Live Layer 2 HTML with studio bridge + base href
    fg_resp = client.get("/api/scenes/scene_01/fg.html")
    assert fg_resp.status_code == 200
    assert "window.__SCENE_CONFIG__" in fg_resp.text
    assert '<base href="/api/scenes/scene_01/assets/"' in fg_resp.text

    # Beat update persists to scene_config.json
    beat_resp = client.patch(
        "/api/scenes/scene_01/beats",
        json={"beats": {"title_in": 0.4, "accent_pulse": 1.8, "outro_fade": 2.6}},
    )
    assert beat_resp.status_code == 200
    assert beat_resp.json()["beats"]["accent_pulse"] == 1.8
    assert client.get("/api/config").json()["scenes"][0]["beats"]["accent_pulse"] == 1.8

    # Out-of-range beat rejected with 422
    bad_beat = client.patch(
        "/api/scenes/scene_01/beats",
        json={"beats": {"too_late": 9.5}},
    )
    assert bad_beat.status_code == 422

    # Path traversal blocked on assets endpoint
    trav = client.get("/api/scenes/scene_01/assets/../../../../etc/passwd")
    assert trav.status_code in (403, 404)


def test_studio_websocket_render_progress(tmp_path: Path, monkeypatch) -> None:
    proj = tmp_path / "ws_proj"
    init_project(proj, name="ws-demo", duration=2.0)
    fake_mp4 = proj / "build" / "ws-demo.mp4"
    fake_mp4.parent.mkdir(parents=True, exist_ok=True)
    fake_mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42")

    def fake_render(project_dir, output_mp4, use_rife, use_nvenc, strict_validate, on_progress):
        if on_progress:
            on_progress("scene_01", "bg_svg", 1, 2)
            on_progress("scene_01", "bg_resvg", 2, 2)
            on_progress("scene_01", "fg_capture", 2, 2)
        return RenderResult(
            output_mp4=str(fake_mp4),
            elapsed_seconds=0.42,
            metadata=ProbeMetadata(width=1920, height=1080, r_frame_rate="60/1", duration=2.0),
            scenes=[
                SceneRenderSummary(
                    scene_id="scene_01",
                    used_rife=use_rife,
                    rife_reason="mocked",
                    codec="h264_nvenc" if use_nvenc else "libx264",
                    elapsed_seconds=0.4,
                    scene_mp4=str(fake_mp4),
                )
            ],
        )

    monkeypatch.setattr(studio_api, "render_project", fake_render)

    app = studio_api.create_studio_app(proj)
    client = TestClient(app)

    with client.websocket_connect("/ws/render") as ws:
        ws.send_json({"action": "render", "use_rife": True, "use_nvenc": False})
        events = []
        while True:
            msg = ws.receive_json()
            events.append(msg)
            if msg["type"] in ("completed", "error"):
                break

    event_types = [e["type"] for e in events]
    assert event_types[0] == "started"
    assert "progress" in event_types
    assert event_types[-1] == "completed"
    assert events[-1]["result"]["metadata"]["r_frame_rate"] == "60/1"

    # Output MP4 download endpoint now serves the file
    out_resp = client.get("/api/render/output")
    assert out_resp.status_code == 200
    assert out_resp.headers["content-type"] == "video/mp4"
