"""Run a reproducible, offline mock demonstration of the integrated studio pipeline."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from production.orchestrator import create_state, run_ready_stages
from production.workflow import build_workflow
from production.demo_storyboard import build_offline_storyboard


def run_demo(repository_root: Path, output_dir: Path) -> dict[str, Any]:
    """Execute real planning/orchestration code while keeping media backends simulated."""
    root = repository_root.resolve()
    output = output_dir.resolve()
    if not output.is_relative_to(root):
        raise ValueError("offline demo output must stay inside the repository")
    sample_config_path = root / "examples" / "integrated-project.template.json"
    screenplay_path = root / "examples" / "sample-screenplay.fountain"
    project = json.loads(sample_config_path.read_text(encoding="utf-8"))
    approval_path = output / "approvals" / "creative-baselines.json"
    approval_path.parent.mkdir(parents=True, exist_ok=True)
    approval_path.write_text(
        json.dumps({"approved": True, "approval_type": "offline_demo",
                    "note": "Temporary demo approval; not a real creative sign-off."},
                   indent=2) + "\n",
        encoding="utf-8",
    )

    relative_output = output.relative_to(root).as_posix()
    project.update({
        "project_id": "offline-demo",
        "title": "The Last Light — Offline Demonstration",
        "screenplay": str(screenplay_path),
        "output_dir": relative_output,
        "creative_approval_file": approval_path.relative_to(root).as_posix(),
        # Do not depend on user-specific voice approvals or local audio files.
        "approved_voice_cast": None,
        "audio_asset_catalog": None,
        "delivery_manifest_input": None,
        "generate_missing_audio": False,
        "backends": {"image": "mock", "video": "mock", "tts": "mock"},
    })
    screenplay_text = screenplay_path.read_text(encoding='utf-8')
    storyboard = build_offline_storyboard(screenplay_text, output / 'storyboard', project['title'])
    workflow = build_workflow(project)
    state = run_ready_stages(
        workflow, create_state(workflow, root), root=root,
    )

    stage_rows = []
    for stage in workflow["stages"]:
        record = state["stages"].get(stage["id"], {})
        stage_rows.append({
            "id": stage["id"],
            "name": stage["name"],
            "status": record.get("status", "not_run"),
            "error": record.get("error"),
        })

    artifacts = []
    for path in sorted(output.rglob("*")):
        if path.is_file():
            artifacts.append({
                "path": path.relative_to(root).as_posix(),
                "size_bytes": path.stat().st_size,
            })

    video_manifest_path = output / "video_manifest.json"
    video_summary = None
    if video_manifest_path.is_file():
        manifest = json.loads(video_manifest_path.read_text(encoding="utf-8"))
        video_summary = {
            "request_count": manifest.get("request_count", 0),
            "simulated_count": manifest.get("simulated_count", 0),
            "succeeded_count": manifest.get("succeeded_count", 0),
            "failed_count": manifest.get("failed_count", 0),
            "execution_mode": "simulation",
        }

    completed = sum(row["status"] == "completed" for row in stage_rows)
    report = {
        "schema_version": "1.0.0",
        "project_id": project["project_id"],
        "demo_mode": "offline_simulation",
        "real_ai_media_generated": False,
        "real_audio_generated": False,
        "workflow_stage_count": len(stage_rows),
        "completed_stage_count": completed,
        "awaiting_approval": [row["id"] for row in stage_rows
                              if row["status"] == "awaiting_approval"],
        "failed_stages": [row for row in stage_rows if row["status"] == "failed"],
        "stages": stage_rows,
        "video": video_summary,
        "storyboard": storyboard,
        "artifacts": artifacts,
        "limitations": [
            "Mock image and video adapters validate requests; they do not create renderable media.",
            "The demo stops at approval/configuration gates and does not fabricate approvals.",
            "A real film render still requires configured image/video models, voice assets, audio files and FFmpeg assembly.",
        ],
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "offline_demo_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    lines = [
        "# AI Video Production Studio — Offline Demo",
        "",
        "**Mode:** Offline simulation only",
        "",
        "**Real AI images/video/audio generated:** No",
        "",
        f"- Workflow stages: {len(stage_rows)}",
        f"- Completed stages: {completed}",
        f"- Awaiting approval: {', '.join(report['awaiting_approval']) or 'None'}",
        "",
        "## Stage results",
        "",
        "| Stage | Status |",
        "|---|---|",
    ]
    lines.extend(f"| {row['name']} | {row['status']} |" for row in stage_rows)
    lines.extend(["", "## Video request check", ""])
    if video_summary:
        lines.extend([
            f"- Requests: {video_summary['request_count']}",
            f"- Simulated: {video_summary['simulated_count']}",
            f"- Real clips generated: {video_summary['succeeded_count']}",
            f"- Failed: {video_summary['failed_count']}",
        ])
    else:
        lines.append("No video manifest was produced.")
    lines.extend(["", "## Important limitations", ""])
    lines.extend(f"- {item}" for item in report["limitations"])
    lines.extend(["", "## Generated workflow artifacts", ""])
    lines.extend(f"- `{item['path']}` ({item['size_bytes']} bytes)" for item in artifacts)
    (output / "offline_demo_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the studio's offline demonstration without paid services or model downloads."
    )
    parser.add_argument("--output-dir", type=Path, default=Path("build/offline-demo"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    report = run_demo(root, args.output_dir if args.output_dir.is_absolute()
                      else root / args.output_dir)
    print(f"Offline demo finished: {report['completed_stage_count']}/"
          f"{report['workflow_stage_count']} stages completed.")
    print(f"Report: {args.output_dir / 'offline_demo_report.md'}")
    print("Simulation only: no real AI media was generated.")


if __name__ == "__main__":
    main()
