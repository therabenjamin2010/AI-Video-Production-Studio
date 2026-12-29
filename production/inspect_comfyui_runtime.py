"""Read-only ComfyUI runtime discovery; never installs models or submits jobs.

Run from the repository root:
    python -m production.inspect_comfyui_runtime
    python -m production.inspect_comfyui_runtime --server http://127.0.0.1:8188

The report contains actual /system_stats, /object_info and model-folder listings.
It does not download weights, install nodes, upload files, or enqueue workflows.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from production.smoke_tests import inspect_comfyui


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Inspect a local ComfyUI API without generating media.")
    parser.add_argument("--server", default="http://127.0.0.1:8188",
                        help="Loopback ComfyUI URL (default: http://127.0.0.1:8188)")
    parser.add_argument("--output", default="build/runtime-inspection/comfyui-runtime-report.json",
                        help="Project-relative JSON report destination.")
    return parser


def run(server: str, output: str, root: str | Path = ".") -> dict[str, Any]:
    project = Path(root).resolve()
    destination_arg = Path(output)
    if destination_arg.is_absolute():
        raise ValueError("Output path must be project-relative.")
    destination = (project / destination_arg).resolve()
    if not destination.is_relative_to(project):
        raise ValueError("Output path must remain inside the project.")
    report: dict[str, Any] = {
        "report_type": "read_only_comfyui_runtime_inspection",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "generation_started": False,
        "workflow_submitted": False,
        "weights_downloaded": False,
        "nodes_installed": False,
    }
    try:
        report["inspection"] = inspect_comfyui(server)
        report["status"] = "inspection_completed"
    except (ValueError, OSError, RuntimeError) as exc:
        report["status"] = "inspection_failed"
        report["error"] = str(exc)[:2000]
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report["report_path"] = str(destination.relative_to(project))
    return report


def main() -> int:
    args = build_parser().parse_args()
    report = run(args.server, args.output)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["status"] == "inspection_completed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
