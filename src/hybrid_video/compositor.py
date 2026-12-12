"""FFmpeg compositing, multi-scene concatenation, audio muxing, and ffprobe verification."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import warnings
from pathlib import Path

from PIL import Image
from pydantic import BaseModel

from hybrid_video.bg_pipeline import _reconcile_frame_count
from hybrid_video.models import AudioConfig, ProjectConfig


class ProbeMetadata(BaseModel):
    width: int
    height: int
    r_frame_rate: str
    duration: float
    nb_frames: int | None = None
    codec_name: str | None = None


def _require_bin(name: str) -> str:
    exe = shutil.which(name)
    if not exe:
        raise FileNotFoundError(f"{name} binary not found on PATH.")
    return exe


def composite_single_snapshot(bg_png: Path, fg_png: Path | None, out_png: Path) -> Path:
    """Alpha-composite a single Layer 2 PNG over a Layer 1 PNG using Pillow (fast, no FFmpeg needed)."""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(bg_png).convert("RGBA") as base:
        if fg_png and fg_png.is_file():
            with Image.open(fg_png).convert("RGBA") as overlay:
                if overlay.size != base.size:
                    overlay = overlay.resize(base.size, Image.Resampling.LANCZOS)
                composed = Image.alpha_composite(base, overlay)
                composed.convert("RGB").save(out_png)
        else:
            base.convert("RGB").save(out_png)
    return out_png


def align_layer_frame_counts(bg_frames_dir: Path, fg_frames_dir: Path | None) -> int:
    """Guarantee Layer 1 and Layer 2 contain identical %06d.png frame counts before FFmpeg overlay."""
    bg_pngs = sorted(bg_frames_dir.glob("*.png"))
    if not bg_pngs:
        raise RuntimeError(f"No Layer 1 frames found in {bg_frames_dir}")
    if fg_frames_dir is None:
        return len(bg_pngs)

    fg_pngs = sorted(fg_frames_dir.glob("*.png"))
    if not fg_pngs:
        raise RuntimeError(f"No Layer 2 frames found in {fg_frames_dir}")

    if len(bg_pngs) != len(fg_pngs):
        target = max(len(bg_pngs), len(fg_pngs))
        warnings.warn(
            f"Layer frame mismatch (Layer 1={len(bg_pngs)}, Layer 2={len(fg_pngs)}); "
            f"reconciling both layers to {target} frames.",
            RuntimeWarning,
            stacklevel=2,
        )
        _reconcile_frame_count(bg_frames_dir, target)
        _reconcile_frame_count(fg_frames_dir, target)
        return target
    return len(bg_pngs)


def encode_scene(
    bg_frames_dir: Path,
    fg_frames_dir: Path | None,
    out_mp4: Path,
    fps: int,
    use_nvenc: bool = True,
) -> tuple[Path, str]:
    """Composite Layer 2 over Layer 1 and encode a single isolated scene MP4."""
    ffmpeg = _require_bin("ffmpeg")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    align_layer_frame_counts(bg_frames_dir, fg_frames_dir)

    codec_args = (
        ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "18", "-bf", "0", "-pix_fmt", "yuv420p"]
        if use_nvenc
        else ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p"]
    )
    codec_used = "h264_nvenc" if use_nvenc else "libx264"

    cmd: list[str] = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-framerate",
        str(fps),
        "-i",
        str(bg_frames_dir / "%06d.png"),
    ]

    if fg_frames_dir is not None:
        cmd.extend(
            [
                "-framerate",
                str(fps),
                "-i",
                str(fg_frames_dir / "%06d.png"),
                "-filter_complex",
                "[0:v][1:v]overlay=0:0:shortest=1,format=yuv420p[v]",
                "-map",
                "[v]",
            ]
        )
    else:
        cmd.extend(["-vf", "format=yuv420p"])

    cmd.extend(["-r", str(fps), *codec_args, "-movflags", "+faststart", str(out_mp4)])

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 and use_nvenc:
        return encode_scene(
            bg_frames_dir=bg_frames_dir,
            fg_frames_dir=fg_frames_dir,
            out_mp4=out_mp4,
            fps=fps,
            use_nvenc=False,
        )
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg scene encode failed: {proc.stderr.strip()}")
    return out_mp4, codec_used


def build_audio_filter(audio: AudioConfig, total_duration: float | None = None) -> str | None:
    """Construct FFmpeg audio filter string for volume, fade_in, and fade_out."""
    af_parts: list[str] = []
    if audio.volume != 1.0:
        af_parts.append(f"volume={audio.volume}")
    if audio.fade_in > 0.0:
        af_parts.append(f"afade=t=in:st=0:d={audio.fade_in:.3f}")
    if audio.fade_out > 0.0 and total_duration is not None and total_duration > 0.0:
        fade_d = min(audio.fade_out, total_duration)
        fade_st = max(0.0, total_duration - fade_d)
        af_parts.append(f"afade=t=out:st={fade_st:.3f}:d={fade_d:.3f}")
    return ",".join(af_parts) if af_parts else None


def concat_and_mux(
    scene_mp4s: list[Path],
    out_mp4: Path,
    project_dir: Path,
    audio: AudioConfig | None = None,
    total_duration: float | None = None,
) -> Path:
    """Concatenate isolated scene MP4s and optionally mux an audio track."""
    if not scene_mp4s:
        raise ValueError("No scene MP4s provided to concatenate.")

    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    # Fast path: single scene without audio requires no FFmpeg concat pass
    if len(scene_mp4s) == 1 and audio is None:
        if scene_mp4s[0].resolve() != out_mp4.resolve():
            shutil.copy2(scene_mp4s[0], out_mp4)
        return out_mp4

    ffmpeg = _require_bin("ffmpeg")
    with tempfile.TemporaryDirectory(prefix="hybrid_concat_") as tmp_dir:
        concat_list = Path(tmp_dir) / "concat_list.txt"
        lines = []
        for mp4 in scene_mp4s:
            posix_path = mp4.resolve().as_posix().replace("'", "'\\''")
            lines.append(f"file '{posix_path}'")
        concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")

        cmd: list[str] = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
        ]

        if audio is not None:
            audio_path = (project_dir / audio.path).resolve()
            if not audio_path.is_file():
                raise FileNotFoundError(f"Configured audio file not found: {audio_path}")
            cmd.extend(["-i", str(audio_path)])
            af = build_audio_filter(audio, total_duration=total_duration)
            if af:
                cmd.extend(["-af", af])
            cmd.extend(
                [
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-c:v",
                    "copy",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    "-shortest",
                    "-movflags",
                    "+faststart",
                    str(out_mp4),
                ]
            )
        else:
            cmd.extend(["-c", "copy", "-movflags", "+faststart", str(out_mp4)])

        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg concat/mux failed: {proc.stderr.strip()}")
    return out_mp4


def probe_video(video_path: Path) -> ProbeMetadata:
    """Inspect rendered MP4 metadata via ffprobe."""
    ffprobe = _require_bin("ffprobe")
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,r_frame_rate,nb_frames,duration,codec_name",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {video_path}: {proc.stderr.strip()}")
    data = json.loads(proc.stdout)
    streams = data.get("streams") or []
    if not streams:
        raise RuntimeError(f"No video streams found in {video_path}")
    s = streams[0]
    dur_raw = s.get("duration") or (data.get("format") or {}).get("duration") or 0.0
    nb_raw = s.get("nb_frames")
    return ProbeMetadata(
        width=int(s["width"]),
        height=int(s["height"]),
        r_frame_rate=str(s["r_frame_rate"]),
        duration=float(dur_raw),
        nb_frames=int(nb_raw) if nb_raw and str(nb_raw).isdigit() else None,
        codec_name=s.get("codec_name"),
    )


def verify_rendered_video(video_path: Path, config: ProjectConfig) -> ProbeMetadata:
    """Assert rendered MP4 matches configured resolution, target_fps, and duration tolerance."""
    meta = probe_video(video_path)
    expected_rate = f"{config.target_fps}/1"
    if meta.width != config.width or meta.height != config.height:
        raise AssertionError(
            f"Resolution mismatch: expected {config.width}x{config.height}, got {meta.width}x{meta.height}"
        )
    if meta.r_frame_rate != expected_rate:
        raise AssertionError(
            f"Frame rate mismatch: expected {expected_rate}, got {meta.r_frame_rate}"
        )
    expected_dur = sum(s.duration for s in config.scenes)
    tolerance = max(0.15, 2.0 / config.target_fps)
    if abs(meta.duration - expected_dur) > tolerance:
        raise AssertionError(
            f"Duration mismatch: expected ~{expected_dur:.2f}s (±{tolerance:.2f}s), got {meta.duration:.2f}s"
        )
    return meta


def export_verification_frames(
    video_path: Path,
    out_dir: Path,
    timestamps: list[float],
) -> list[Path]:
    """Extract verification PNGs from the final rendered MP4 at given timestamps."""
    ffmpeg = _require_bin("ffmpeg")
    out_dir.mkdir(parents=True, exist_ok=True)
    exported: list[Path] = []
    for idx, ts in enumerate(timestamps, start=1):
        out_png = out_dir / f"verify_{idx:02d}_{ts:.2f}s.png"
        proc = subprocess.run(
            [
                ffmpeg,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{max(0.0, ts):.3f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                str(out_png),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and out_png.is_file():
            exported.append(out_png)
    return exported
