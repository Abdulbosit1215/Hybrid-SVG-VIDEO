"""Phase 4 Local Web Studio FastAPI backend with live preview and WebSocket render progress."""

from __future__ import annotations

import asyncio
import json
import mimetypes
import re
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, Field

from hybrid_video.bg_pipeline import generate_bg_svg_at_timestamp, resolve_scene_asset
from hybrid_video.env_check import check_environment
from hybrid_video.models import ProjectConfig
from hybrid_video.pipeline import render_project, validate_project

STATIC_DIR = Path(__file__).resolve().parent / "studio_static"
HEAD_CLOSE_RE = re.compile(r"</head>", re.IGNORECASE)
SCRIPT_OPEN_RE = re.compile(r"<script\b", re.IGNORECASE)


class BeatsUpdatePayload(BaseModel):
    beats: dict[str, float] = Field(default_factory=dict)


def _inject_studio_bridge(html_text: str, config: ProjectConfig, scene_id: str) -> str:
    """Inject window.__SCENE_CONFIG__ and postMessage seek listener into Layer 2 HTML for Studio preview."""
    scene = config.get_scene(scene_id)
    payload = {
        "width": config.width,
        "height": config.height,
        "fps": config.target_fps,
        "sceneId": scene.id,
        "duration": scene.duration,
        "beats": scene.beats,
    }
    bridge = (
        f'<base href="/api/scenes/{scene.id}/assets/" />\n'
        "<script>\n"
        f"window.__SCENE_CONFIG__ = {json.dumps(payload)};\n"
        "window.addEventListener('message', function(ev) {\n"
        "  const msg = ev.data;\n"
        "  if (!msg || typeof msg !== 'object') return;\n"
        "  if (msg.type === 'config' && msg.config && window.__SCENE_CONFIG__) {\n"
        "    Object.assign(window.__SCENE_CONFIG__, msg.config);\n"
        "  }\n"
        "  if ((msg.type === 'seek' || msg.type === 'config') && typeof window.__seekTo === 'function') {\n"
        "    const targetT = typeof msg.t === 'number' ? msg.t : (window.__STUDIO_LAST_T__ || 0);\n"
        "    window.__STUDIO_LAST_T__ = targetT;\n"
        "    window.__seekTo(targetT);\n"
        "  }\n"
        "});\n"
        "</script>\n"
    )
    if SCRIPT_OPEN_RE.search(html_text):
        return SCRIPT_OPEN_RE.sub(lambda m: bridge + m.group(0), html_text, count=1)
    if HEAD_CLOSE_RE.search(html_text):
        return HEAD_CLOSE_RE.sub(lambda m: bridge + m.group(0), html_text, count=1)
    return bridge + html_text


def create_studio_app(project_dir: Path) -> FastAPI:
    """Create a FastAPI application bound to a hybrid-svg-video project directory."""
    resolved_project = project_dir.resolve()
    config_file = resolved_project / "scene_config.json"
    if not config_file.is_file():
        raise FileNotFoundError(f"scene_config.json not found in {resolved_project}")

    app = FastAPI(title="Hybrid SVG + RIFE Studio", version="0.1.0")
    app.state.project_dir = resolved_project
    app.state.render_lock = asyncio.Lock()
    app.state.last_output_mp4 = None
    app.state.env_cache = None

    def _load_config() -> ProjectConfig:
        return ProjectConfig.load(resolved_project / "scene_config.json")

    @app.get("/", response_class=HTMLResponse)
    def studio_index() -> HTMLResponse:
        index_path = STATIC_DIR / "index.html"
        if not index_path.is_file():
            raise HTTPException(status_code=500, detail="Studio frontend asset index.html missing.")
        return HTMLResponse(index_path.read_text(encoding="utf-8"))

    @app.get("/api/config")
    def get_config() -> dict[str, Any]:
        return _load_config().model_dump()

    @app.put("/api/config")
    def put_config(payload: ProjectConfig) -> dict[str, Any]:
        payload.save(resolved_project / "scene_config.json")
        return payload.model_dump()

    @app.patch("/api/scenes/{scene_id}/beats")
    def update_scene_beats(scene_id: str, payload: BeatsUpdatePayload) -> dict[str, Any]:
        config = _load_config()
        try:
            scene = config.get_scene(scene_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        updated_scenes = []
        for s in config.scenes:
            if s.id == scene.id:
                s = s.model_copy(update={"beats": payload.beats})
            updated_scenes.append(s.model_dump())

        try:
            new_config = ProjectConfig.model_validate(
                {**config.model_dump(), "scenes": updated_scenes}
            )
        except Exception as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        new_config.save(resolved_project / "scene_config.json")
        return new_config.get_scene(scene_id).model_dump()

    @app.get("/api/env")
    def get_env(refresh: bool = Query(default=False)) -> dict[str, Any]:
        if refresh or app.state.env_cache is None:
            app.state.env_cache = check_environment()
        report = app.state.env_cache
        return {
            **report.model_dump(),
            "can_render_basic": report.can_render_basic,
            "can_use_rife": report.can_use_rife,
            "can_use_nvenc": report.can_use_nvenc,
            "can_capture_html": report.can_capture_html,
            "all_ready": report.all_ready,
        }

    @app.get("/api/validate")
    def get_validation() -> dict[str, Any]:
        results = validate_project(resolved_project)
        return {
            "ok": all(v.ok for v in results.values()),
            "results": {k: v.model_dump() for k, v in results.items()},
        }

    @app.get("/api/scenes/{scene_id}/bg.svg")
    def get_scene_bg_svg(scene_id: str, t: float = Query(default=0.0, ge=0.0)) -> Response:
        config = _load_config()
        try:
            scene = config.get_scene(scene_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        clamped_t = min(max(0.0, t), scene.duration)
        try:
            svg_text = generate_bg_svg_at_timestamp(
                project_dir=resolved_project,
                config=config,
                scene=scene,
                timestamp=clamped_t,
                strict_validate=False,
            )
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Layer 1 render error: {exc}") from exc

        return Response(
            content=svg_text,
            media_type="image/svg+xml",
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/scenes/{scene_id}/fg.html", response_class=HTMLResponse)
    def get_scene_fg_html(scene_id: str) -> HTMLResponse:
        config = _load_config()
        try:
            scene = config.get_scene(scene_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        if scene.fg_mode != "html" or not scene.fg_overlay:
            return HTMLResponse(
                "<!doctype html><html><body style='margin:0;background:transparent;'></body></html>"
            )

        html_path = resolve_scene_asset(resolved_project, scene, scene.fg_overlay)
        if not html_path.is_file():
            raise HTTPException(status_code=404, detail=f"Overlay not found: {html_path.name}")

        raw = html_path.read_text(encoding="utf-8")
        injected = _inject_studio_bridge(raw, config, scene_id)
        return HTMLResponse(content=injected, headers={"Cache-Control": "no-store"})

    @app.get("/api/scenes/{scene_id}/assets/{asset_path:path}")
    def get_scene_asset(scene_id: str, asset_path: str) -> Response:
        config = _load_config()
        try:
            scene = config.get_scene(scene_id)
            target = resolve_scene_asset(resolved_project, scene, asset_path)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        if not target.is_file():
            raise HTTPException(status_code=404, detail="Asset not found.")
        mime, _ = mimetypes.guess_type(str(target))
        return FileResponse(target, media_type=mime or "application/octet-stream")

    @app.get("/api/render/output")
    def get_render_output() -> FileResponse:
        config = _load_config()
        candidate = app.state.last_output_mp4 or (resolved_project / "build" / f"{config.name}.mp4")
        if not candidate or not Path(candidate).is_file():
            raise HTTPException(status_code=404, detail="No rendered MP4 available yet.")
        return FileResponse(Path(candidate), media_type="video/mp4", filename=Path(candidate).name)

    @app.websocket("/ws/render")
    async def ws_render(websocket: WebSocket) -> None:
        await websocket.accept()
        try:
            while True:
                msg = await websocket.receive_json()
                action = msg.get("action")
                if action != "render":
                    await websocket.send_json({"type": "error", "message": f"Unknown action: {action}"})
                    continue

                if app.state.render_lock.locked():
                    await websocket.send_json(
                        {"type": "error", "message": "A render is already in progress."}
                    )
                    continue

                use_rife = bool(msg.get("use_rife", True))
                use_nvenc = bool(msg.get("use_nvenc", True))

                async with app.state.render_lock:
                    loop = asyncio.get_running_loop()
                    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

                    def _on_progress(
                        scene_id: str,
                        stage: str,
                        current: int,
                        total: int,
                        _loop: asyncio.AbstractEventLoop = loop,
                        _queue: asyncio.Queue[dict[str, Any] | None] = queue,
                    ) -> None:
                        pct = round((current / total) * 100.0, 1) if total > 0 else 0.0
                        _loop.call_soon_threadsafe(
                            _queue.put_nowait,
                            {
                                "type": "progress",
                                "scene_id": scene_id,
                                "stage": stage,
                                "current": current,
                                "total": total,
                                "percent": pct,
                            },
                        )

                    await websocket.send_json(
                        {
                            "type": "started",
                            "use_rife": use_rife,
                            "use_nvenc": use_nvenc,
                        }
                    )

                    async def _drain_progress(
                        _queue: asyncio.Queue[dict[str, Any] | None] = queue,
                    ) -> None:
                        while True:
                            event = await _queue.get()
                            if event is None:
                                break
                            await websocket.send_json(event)

                    def _run_render_worker(
                        _loop: asyncio.AbstractEventLoop = loop,
                        _queue: asyncio.Queue[dict[str, Any] | None] = queue,
                        _use_rife: bool = use_rife,
                        _use_nvenc: bool = use_nvenc,
                        _cb: Any = _on_progress,
                    ) -> Any:
                        try:
                            return render_project(
                                resolved_project,
                                None,
                                _use_rife,
                                _use_nvenc,
                                True,
                                _cb,
                            )
                        finally:
                            _loop.call_soon_threadsafe(_queue.put_nowait, None)

                    drain_task = asyncio.create_task(_drain_progress())
                    try:
                        result = await asyncio.to_thread(_run_render_worker)
                        await drain_task
                        app.state.last_output_mp4 = Path(result.output_mp4)
                        await websocket.send_json(
                            {
                                "type": "completed",
                                "result": result.model_dump(),
                                "video_url": f"/api/render/output?ts={int(time.time())}",
                            }
                        )
                    except Exception as exc:  # noqa: BLE001
                        await drain_task
                        await websocket.send_json({"type": "error", "message": str(exc)})
        except WebSocketDisconnect:
            return

    return app
