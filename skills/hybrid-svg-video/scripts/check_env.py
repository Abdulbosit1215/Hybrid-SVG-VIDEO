#!/usr/bin/env python3
"""Standalone environment check script for the hybrid-svg-video skill."""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Allow running directly from repo checkout without editable install.
REPO_SRC = Path(__file__).resolve().parents[3] / "src"
if REPO_SRC.is_dir() and str(REPO_SRC) not in sys.path:
    sys.path.insert(0, str(REPO_SRC))

from hybrid_video.env_check import check_environment  # noqa: E402


def main() -> int:
    report = check_environment()
    if "--json" in sys.argv:
        print(report.model_dump_json(indent=2))
    else:
        statuses = [
            report.python,
            report.resvg,
            report.rife,
            report.ffmpeg,
            report.ffprobe,
            report.nvenc,
            report.playwright,
        ]
        print("hybrid-svg-video Environment Check")
        print("-" * 50)
        for st in statuses:
            mark = "OK  " if st.available else "MISS"
            info = st.version or st.details or ""
            print(f"[{mark}] {st.name:<18} {info}")
        if report.rife_models:
            print(f"       RIFE v4+ models: {', '.join(Path(m).name for m in report.rife_models)}")
        print("-" * 50)
        print(f"Basic CPU render ready : {report.can_render_basic}")
        print(f"RIFE GPU interp ready  : {report.can_use_rife}")
        print(f"NVENC GPU encode ready : {report.can_use_nvenc}")
        print(f"HTML Layer 2 ready     : {report.can_capture_html}")
    return 0 if report.all_ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
