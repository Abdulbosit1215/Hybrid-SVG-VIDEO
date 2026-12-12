"""Environment and binary diagnostics for hybrid-svg-video."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from pydantic import BaseModel

RIFE_V4_DIR_RE = re.compile(r"^rife-v([4-9]|\d{2,})(\.\d+)?$", re.IGNORECASE)


class ToolStatus(BaseModel):
    name: str
    available: bool
    path: str | None = None
    version: str | None = None
    details: str | None = None


class EnvReport(BaseModel):
    python: ToolStatus
    resvg: ToolStatus
    rife: ToolStatus
    rife_models: list[str]
    ffmpeg: ToolStatus
    ffprobe: ToolStatus
    nvenc: ToolStatus
    playwright: ToolStatus

    @property
    def can_render_basic(self) -> bool:
        """Minimum required for CPU fallback rendering (resvg + ffmpeg + ffprobe)."""
        return self.resvg.available and self.ffmpeg.available and self.ffprobe.available

    @property
    def can_use_rife(self) -> bool:
        return self.rife.available and len(self.rife_models) > 0

    @property
    def can_use_nvenc(self) -> bool:
        return self.ffmpeg.available and self.nvenc.available

    @property
    def can_capture_html(self) -> bool:
        return self.playwright.available

    @property
    def all_ready(self) -> bool:
        return self.can_render_basic and self.can_use_rife and self.can_capture_html


def _run_probe(cmd: list[str], timeout: int = 10) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return -1, "", str(exc)


def find_rife_binary() -> str | None:
    env_bin = os.environ.get("RIFE_BIN")
    if env_bin and Path(env_bin).is_file():
        return str(Path(env_bin).resolve())
    for candidate in ("rife-ncnn-vulkan", "rife-ncnn-vulkan.exe"):
        found = shutil.which(candidate)
        if found:
            return found
    # Check standard local install locations (useful on Windows before a shell restart picks up PATH)
    local_roots = [
        Path.home() / ".local" / "bin",
        Path(os.environ.get("LOCALAPPDATA", "")) / "hybrid-svg-video" / "rife",
    ]
    for root in local_roots:
        if not root.is_dir():
            continue
        for match in sorted(root.rglob("rife-ncnn-vulkan*")):
            if match.is_file() and match.name.lower() in ("rife-ncnn-vulkan", "rife-ncnn-vulkan.exe"):
                return str(match.resolve())
    return None


def find_rife_v4_models(rife_bin: str | None) -> list[str]:
    """Locate RIFE v4+ model directories adjacent to binary or via RIFE_MODEL_DIR."""
    search_roots: list[Path] = []
    env_dir = os.environ.get("RIFE_MODEL_DIR")
    if env_dir:
        p = Path(env_dir)
        if p.is_dir():
            if RIFE_V4_DIR_RE.match(p.name):
                search_roots.append(p.parent)
            else:
                search_roots.append(p)
    if rife_bin:
        search_roots.append(Path(rife_bin).resolve().parent)

    models: list[str] = []
    seen: set[str] = set()
    for root in search_roots:
        if not root.is_dir():
            continue
        for child in sorted(root.iterdir()):
            if child.is_dir() and RIFE_V4_DIR_RE.match(child.name):
                resolved = str(child.resolve())
                if resolved not in seen:
                    seen.add(resolved)
                    models.append(resolved)
    return models


def resolve_rife_model_path(model_name: str, rife_bin: str | None = None) -> Path | None:
    """Resolve a configured model name (e.g. 'rife-v4.6') or explicit directory path."""
    explicit = Path(model_name)
    if explicit.is_dir():
        return explicit.resolve()

    for model_dir_str in find_rife_v4_models(rife_bin):
        model_dir = Path(model_dir_str)
        if model_dir.name.lower() == model_name.lower():
            return model_dir

    models = find_rife_v4_models(rife_bin)
    if models:
        return Path(models[0])
    return None


def check_python() -> ToolStatus:
    ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    ok = sys.version_info >= (3, 11)
    return ToolStatus(
        name="python",
        available=ok,
        path=sys.executable,
        version=ver,
        details=None if ok else "Requires Python 3.11+",
    )


def check_resvg() -> ToolStatus:
    path = shutil.which("resvg")
    if not path:
        return ToolStatus(name="resvg", available=False, details="Not found on PATH")
    code, out, err = _run_probe([path, "--version"])
    version = (out or err).splitlines()[0] if (out or err) else None
    return ToolStatus(
        name="resvg",
        available=(code == 0),
        path=path,
        version=version,
        details=None if code == 0 else (err or f"exit {code}"),
    )


def check_rife() -> tuple[ToolStatus, list[str]]:
    path = find_rife_binary()
    if not path:
        return (
            ToolStatus(
                name="rife-ncnn-vulkan",
                available=False,
                details="Not found on PATH or RIFE_BIN",
            ),
            [],
        )
    models = find_rife_v4_models(path)
    details = (
        f"Found {len(models)} RIFE v4+ model(s)"
        if models
        else "Binary found, but no RIFE v4+ model directory (e.g. rife-v4.6) detected"
    )
    return (
        ToolStatus(
            name="rife-ncnn-vulkan",
            available=True,
            path=path,
            details=details,
        ),
        models,
    )


def check_ffmpeg_binary(name: str) -> ToolStatus:
    path = shutil.which(name)
    if not path:
        return ToolStatus(name=name, available=False, details="Not found on PATH")
    code, out, err = _run_probe([path, "-version"])
    first_line = (out or err).splitlines()[0] if (out or err) else None
    return ToolStatus(
        name=name,
        available=(code == 0),
        path=path,
        version=first_line,
        details=None if code == 0 else (err or f"exit {code}"),
    )


def check_nvenc(ffmpeg_path: str | None) -> ToolStatus:
    if not ffmpeg_path:
        return ToolStatus(name="h264_nvenc", available=False, details="ffmpeg not installed")
    code, _out, err = _run_probe(
        [
            ffmpeg_path,
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=64x64:d=0.04",
            "-frames:v",
            "1",
            "-c:v",
            "h264_nvenc",
            "-bf",
            "0",
            "-pix_fmt",
            "yuv420p",
            "-f",
            "null",
            "-",
        ],
        timeout=15,
    )
    if code == 0:
        return ToolStatus(name="h264_nvenc", available=True, details="GPU NVENC encode verified")
    return ToolStatus(
        name="h264_nvenc",
        available=False,
        details=f"Unavailable (will fallback to libx264): {err.splitlines()[0] if err else 'probe failed'}",
    )


def check_playwright() -> ToolStatus:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return ToolStatus(
            name="playwright",
            available=False,
            details="Python package 'playwright' not installed",
        )
    try:
        with sync_playwright() as p:
            exe = p.chromium.executable_path
            exists = bool(exe and Path(exe).is_file())
            return ToolStatus(
                name="playwright",
                available=exists,
                path=exe if exists else None,
                details=(
                    "Chromium ready"
                    if exists
                    else "Playwright installed, run 'playwright install chromium'"
                ),
            )
    except Exception as exc:  # noqa: BLE001
        return ToolStatus(name="playwright", available=False, details=str(exc))


def check_environment(
    *,
    probe_nvenc: bool = True,
    probe_playwright: bool = True,
) -> EnvReport:
    """Check local binaries and optionally skip expensive probes when not needed."""
    ffmpeg = check_ffmpeg_binary("ffmpeg")
    ffprobe = check_ffmpeg_binary("ffprobe")
    rife_status, rife_models = check_rife()
    nvenc = (
        check_nvenc(ffmpeg.path if ffmpeg.available else None)
        if probe_nvenc
        else ToolStatus(name="h264_nvenc", available=False, details="Skipped probe")
    )
    playwright = (
        check_playwright()
        if probe_playwright
        else ToolStatus(name="playwright", available=False, details="Skipped probe")
    )
    return EnvReport(
        python=check_python(),
        resvg=check_resvg(),
        rife=rife_status,
        rife_models=rife_models,
        ffmpeg=ffmpeg,
        ffprobe=ffprobe,
        nvenc=nvenc,
        playwright=playwright,
    )
