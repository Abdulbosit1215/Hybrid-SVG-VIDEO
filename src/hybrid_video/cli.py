"""Command-line interface for hybrid-svg-video."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from hybrid_video.env_check import check_environment
from hybrid_video.pipeline import capture_snapshots, render_project, validate_project
from hybrid_video.presets import list_presets
from hybrid_video.scaffold import init_project

app = typer.Typer(
    name="hybrid-video",
    help="Two-layer hybrid SVG + RIFE GPU 60fps motion-design video tool.",
    no_args_is_help=True,
)
console = Console()


@app.command("check-env")
def cmd_check_env(
    as_json: Annotated[bool, typer.Option("--json", help="Print machine-readable JSON.")] = False,
) -> None:
    """Verify local binaries (resvg, rife-ncnn-vulkan, ffmpeg, ffprobe, playwright) and GPU status."""
    report = check_environment()
    if as_json:
        console.print(report.model_dump_json(indent=2))
        raise typer.Exit(code=0 if report.all_ready else 1)

    table = Table(title="hybrid-svg-video Environment Check")
    table.add_column("Component", style="bold")
    table.add_column("Status")
    table.add_column("Details")

    for st in (
        report.python,
        report.resvg,
        report.rife,
        report.ffmpeg,
        report.ffprobe,
        report.nvenc,
        report.playwright,
    ):
        status = "[green]OK[/green]" if st.available else "[red]MISSING[/red]"
        detail = st.version or st.details or ""
        table.add_row(st.name, status, detail)

    console.print(table)
    if report.rife_models:
        console.print(f"[cyan]RIFE v4+ models:[/cyan] {', '.join(report.rife_models)}")
    raise typer.Exit(code=0 if report.all_ready else 1)


@app.command("presets")
def cmd_presets() -> None:
    """List built-in motion-design starter presets."""
    table = Table(title="Built-in Motion Presets")
    table.add_column("Preset ID", style="bold cyan")
    table.add_column("Name")
    table.add_column("Duration")
    table.add_column("Description")
    for p in list_presets():
        table.add_row(p.id, p.name, f"{p.default_duration:.1f}s", p.description)
    console.print(table)


@app.command("init")
def cmd_init(
    project_dir: Annotated[Path, typer.Argument(help="Target directory for the new project.")],
    name: Annotated[str, typer.Option("--name", "-n", help="Project name.")] = "demo-motion",
    preset: Annotated[
        str,
        typer.Option("--preset", "-p", help="Preset: product-reveal, kinetic-title, metric-counter, logo-outro."),
    ] = "kinetic-title",
    width: Annotated[int, typer.Option("--width", "-w")] = 1920,
    height: Annotated[int, typer.Option("--height", "-h")] = 1080,
    duration: Annotated[
        float | None,
        typer.Option("--duration", "-d", help="Scene duration in seconds (defaults to preset duration)."),
    ] = None,
    overwrite: Annotated[bool, typer.Option("--overwrite", help="Overwrite existing project files.")] = False,
) -> None:
    """Scaffold a starter hybrid-svg-video project from a motion preset."""
    cfg = init_project(
        project_dir=project_dir,
        name=name,
        width=width,
        height=height,
        duration=duration,
        preset=preset,
        overwrite=overwrite,
    )
    console.print(
        f"[green]Initialized project[/green] '{cfg.name}' (preset={preset}) at {project_dir.resolve()}"
    )


@app.command("validate")
def cmd_validate(
    project_dir: Annotated[Path, typer.Argument(help="Project directory containing scene_config.json.")],
) -> None:
    """Lint Layer 1 SVGs and Layer 2 HTML overlays against hybrid pipeline rules."""
    results = validate_project(project_dir)
    all_ok = True
    for key, vr in results.items():
        if vr.ok:
            console.print(f"[green]PASS[/green] {key}")
        else:
            all_ok = False
            console.print(f"[red]FAIL[/red] {key}")
            for err in vr.errors:
                console.print(f"  - {err}")
        for warn in vr.warnings:
            console.print(f"  [yellow]WARN:[/yellow] {warn}")
    raise typer.Exit(code=0 if all_ok else 1)


@app.command("snapshot")
def cmd_snapshot(
    project_dir: Annotated[Path, typer.Argument(help="Project directory.")],
    scene: Annotated[str | None, typer.Option("--scene", "-s", help="Scene ID (defaults to first).")] = None,
    timestamps: Annotated[
        str | None,
        typer.Option("--timestamps", "-t", help="Comma-separated timestamps in seconds (e.g. 0.0,1.2,2.8)."),
    ] = None,
    out_dir: Annotated[Path | None, typer.Option("--out-dir", "-o")] = None,
) -> None:
    """Render fast composite snapshot PNGs (skips RIFE)."""
    ts_list = [float(x.strip()) for x in timestamps.split(",") if x.strip()] if timestamps else None
    paths = capture_snapshots(
        project_dir=project_dir,
        scene_id=scene,
        timestamps=ts_list,
        out_dir=out_dir,
    )
    for p in paths:
        console.print(f"[green]Snapshot:[/green] {p}")


@app.command("render")
def cmd_render(
    project_dir: Annotated[Path, typer.Argument(help="Project directory.")],
    output: Annotated[Path | None, typer.Option("--output", "-o", help="Output MP4 path.")] = None,
    no_rife: Annotated[bool, typer.Option("--no-rife", help="Disable RIFE and render Layer 1 at target_fps.")] = False,
    no_nvenc: Annotated[bool, typer.Option("--no-nvenc", help="Force libx264 CPU encoding.")] = False,
) -> None:
    """Render all scenes via two-layer pipeline, composite, mux audio, and verify via ffprobe."""

    def _on_progress(scene_id: str, stage: str, current: int, total: int) -> None:
        if current == total or current == 1:
            console.print(f"  [{scene_id}] {stage}: {current}/{total}", markup=False)

    result = render_project(
        project_dir=project_dir,
        output_mp4=output,
        use_rife=not no_rife,
        use_nvenc=not no_nvenc,
        on_progress=_on_progress,
    )
    console.print(f"\n[bold green]Rendered:[/bold green] {result.output_mp4}")
    console.print(
        f"Verified: {result.metadata.width}x{result.metadata.height} @ "
        f"{result.metadata.r_frame_rate} ({result.metadata.duration:.2f}s) "
        f"in {result.elapsed_seconds:.2f}s"
    )
    for sc in result.scenes:
        console.print(
            f"  - {sc.scene_id}: RIFE={sc.used_rife} ({sc.rife_reason}) | codec={sc.codec} | {sc.elapsed_seconds:.2f}s"
        )


@app.command("mcp")
def cmd_mcp(
    transport: Annotated[
        str,
        typer.Option("--transport", "-t", help="MCP transport: stdio, sse, or streamable-http."),
    ] = "stdio",
) -> None:
    """Start the hybrid-svg-video MCP server for AI coding agents."""
    from hybrid_video.mcp_server import main as mcp_main

    mcp_main(["--transport", transport])


@app.command("studio")
def cmd_studio(
    project_dir: Annotated[Path, typer.Argument(help="Project directory containing scene_config.json.")],
    host: Annotated[str, typer.Option("--host", help="Bind address.")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", "-p", help="HTTP port.")] = 8765,
) -> None:
    """Launch the Local Web Studio UI (FastAPI + live dual-layer timeline preview)."""
    import uvicorn

    from hybrid_video.studio_api import create_studio_app

    studio_app = create_studio_app(project_dir)
    console.print(
        f"[bold green]Hybrid Studio running at[/bold green] http://{host}:{port} "
        f"(project: {project_dir.resolve()})"
    )
    uvicorn.run(studio_app, host=host, port=port, log_level="info")


@app.command("benchmark")
def cmd_benchmark(
    work_dir: Annotated[
        Path,
        typer.Option("--work-dir", "-w", help="Directory for benchmark artifacts and report."),
    ] = Path("build/benchmark"),
    width: Annotated[int, typer.Option("--width")] = 1920,
    height: Annotated[int, typer.Option("--height")] = 1080,
    duration: Annotated[float, typer.Option("--duration", "-d")] = 3.0,
    no_nvenc: Annotated[bool, typer.Option("--no-nvenc")] = False,
) -> None:
    """Benchmark Native 60fps vs 24fps + RIFE GPU on a 540-path heavy-filter SVG scene."""
    from hybrid_video.benchmark import run_benchmark

    console.print(
        f"Running heavy SVG benchmark ({width}x{height}, {duration:.1f}s, 540 paths + blur + turbulence)..."
    )
    report = run_benchmark(
        work_dir=work_dir,
        width=width,
        height=height,
        duration=duration,
        use_nvenc=not no_nvenc,
    )
    table = Table(title="Native 60fps vs 24fps + RIFE GPU Benchmark")
    table.add_column("Mode", style="bold")
    table.add_column("Layer 1 (s)")
    table.add_column("Layer 2 (s)")
    table.add_column("Encode (s)")
    table.add_column("Total (s)")
    for m in (report.native_60fps, report.hybrid_rife_60fps):
        table.add_row(
            m.mode,
            f"{m.layer1_seconds:.2f}",
            f"{m.layer2_seconds:.2f}",
            f"{m.encode_seconds:.2f}",
            f"{m.total_seconds:.2f}",
        )
    console.print(table)
    console.print(
        f"[bold green]Layer 1 speedup:[/bold green] {report.layer1_speedup:.2f}x | "
        f"[bold green]Total speedup:[/bold green] {report.total_speedup:.2f}x"
    )
    console.print(
        f"[cyan]Visual quality (RIFE vs Native 60fps):[/cyan] "
        f"Avg PSNR = {report.quality.avg_psnr_db:.2f} dB | "
        f"Min PSNR = {report.quality.min_psnr_db:.2f} dB | "
        f"Avg MAE = {report.quality.avg_mae_255:.3f}/255"
    )
