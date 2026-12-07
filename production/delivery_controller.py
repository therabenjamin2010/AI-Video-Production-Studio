"""Coordinate final exports, audio/subtitle packaging, provenance, manifest, QC and readiness."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from audio.mixer import render_timeline
from production.delivery import build_delivery_manifest, standard_delivery_assets
from production.exports import render_exports
from production.release_gate import evaluate_release_readiness
from quality.release_qc import build_release_qc_report
from quality.subtitle_qc import inspect_srt


def _safe(root: Path, value: str) -> Path:
    supplied = Path(value)
    candidate = supplied if supplied.is_absolute() else root / supplied
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"delivery path escapes project root: {value}")
    return resolved


def _relative(root: Path, path: Path) -> str:
    return str(path.resolve().relative_to(root.resolve()))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run_delivery_controller(config_file: str | Path = "examples/delivery-controller.template.json",
                            base_dir: str | Path = ".", ffmpeg: str = "ffmpeg",
                            ffprobe: str = "ffprobe", plan_only: bool = False) -> dict[str, Any]:
    """Run deterministic packaging stages; never publishes or approves the release."""
    root = Path(base_dir).resolve()
    config_path = _safe(root, str(config_file))
    if not config_path.is_file():
        raise FileNotFoundError(f"delivery controller config not found: {config_path}")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("delivery controller config must be a JSON object")
    project = config.get("project")
    if not isinstance(project, dict) or not str(project.get("project_id", "")).strip():
        raise ValueError("config.project.project_id is required")
    stages: list[dict[str, Any]] = []
    outputs: dict[str, str] = {}

    def record(name: str, status: str, **details: Any) -> None:
        stages.append({"stage": name, "status": status, **details})

    master_value = str(config.get("master_file", "build/final_film.mp4"))
    master = _safe(root, master_value)
    if plan_only:
        exports_cfg = config.get("exports", {})
        audio_cfg = config.get("audio", {})
        subtitle_cfg = config.get("subtitles", {})
        planned = {
            "master_file": master_value,
            "exports": exports_cfg.get("profiles", []),
            "audio_timeline": audio_cfg.get("timeline_file"),
            "audio_output": audio_cfg.get("output_file", "build/final_audio.wav"),
            "subtitle_source": subtitle_cfg.get("source_file"),
            "subtitle_output": subtitle_cfg.get("output_file", "build/final_film.srt"),
            "manifest": "build/delivery_manifest.json",
            "qc_report": "build/qc_report.json",
            "release_approval": "human action required; not performed",
        }
        record("plan", "ready", **planned)
        report = {"schema_version": "1.0.0", "engine": "production_delivery_controller",
                  "status": "planned", "plan_only": True, "stages": stages, "outputs": outputs,
                  "release_approval_performed": False, "publishing_performed": False}
        _write_json(_safe(root, "build/delivery_controller_report.json"), report)
        return report

    try:
        if not master.is_file():
            raise FileNotFoundError(f"reviewed master film is missing: {master_value}")
        record("master_validation", "passed", file=master_value, size_bytes=master.stat().st_size)

        export_cfg = config.get("exports", {})
        profiles = export_cfg.get("profiles", [])
        if profiles:
            export_dir = _safe(root, str(export_cfg.get("output_dir", "build/exports")))
            result = render_exports(master, export_dir, profiles, ffmpeg,
                                    str(export_cfg.get("fit", "pad")), ffprobe)
            outputs["exports"] = [item["output"] for item in result["exports"]]
            record("platform_exports", "completed", count=len(outputs["exports"]),
                   files=outputs["exports"])
        else:
            record("platform_exports", "skipped", reason="No export profiles selected in config.")

        audio_cfg = config.get("audio", {})
        timeline_value = audio_cfg.get("timeline_file")
        if timeline_value:
            timeline_path = _safe(root, str(timeline_value))
            if not timeline_path.is_file():
                raise FileNotFoundError(f"audio timeline not found: {timeline_value}")
            timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
            audio_output = _safe(root, str(audio_cfg.get("output_file", "build/final_audio.wav")))
            mixed = render_timeline(timeline, audio_output, ffmpeg,
                                    duck_music=bool(audio_cfg.get("duck_music", True)),
                                    strict_assets=True)
            outputs["final_audio_mix"] = _relative(root, audio_output)
            record("audio_mix", "completed", output=outputs["final_audio_mix"],
                   size_bytes=mixed["size_bytes"], warnings=mixed["warnings"])
        else:
            record("audio_mix", "skipped", reason="No audio timeline configured.")

        subtitle_cfg = config.get("subtitles", {})
        subtitle_source_value = subtitle_cfg.get("source_file")
        if subtitle_source_value:
            subtitle_source = _safe(root, str(subtitle_source_value))
            if not subtitle_source.is_file():
                raise FileNotFoundError(f"subtitle source not found: {subtitle_source_value}")
            subtitle_check = inspect_srt(subtitle_source)
            if subtitle_check.get("status") != "inspected":
                raise ValueError("subtitle source failed structural QC: " +
                                 json.dumps(subtitle_check.get("issues", [])))
            subtitle_output = _safe(root, str(subtitle_cfg.get("output_file", "build/final_film.srt")))
            subtitle_output.parent.mkdir(parents=True, exist_ok=True)
            if subtitle_source.resolve() != subtitle_output.resolve():
                shutil.copy2(subtitle_source, subtitle_output)
            outputs["subtitle_file"] = _relative(root, subtitle_output)
            record("subtitle_package", "completed", output=outputs["subtitle_file"],
                   cue_count=subtitle_check.get("cue_count", 0))
        else:
            record("subtitle_package", "skipped", reason="No subtitle source configured.")

        provenance_path = _safe(root, str(config.get("provenance_file", "build/provenance.json")))
        provenance_sources = [("delivery_config", config_path)]
        project_file = _safe(root, "studio-project.json")
        workflow_file = _safe(root, "build/studio-workflow.json")
        if project_file.is_file():
            provenance_sources.append(("studio_project", project_file))
        if workflow_file.is_file():
            provenance_sources.append(("studio_workflow", workflow_file))
        provenance_sources.append(("reviewed_master_film", master))
        if timeline_value:
            provenance_sources.append(("audio_timeline", _safe(root, str(timeline_value))))
        if subtitle_source_value:
            provenance_sources.append(("subtitle_source", _safe(root, str(subtitle_source_value))))
        provenance = {
            "schema_version": "1.0.0", "engine": "local_delivery_provenance",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "project": project,
            "source_files": [{"role": role, "path": _relative(root, path),
                              "sha256": _sha256(path), "size_bytes": path.stat().st_size}
                             for role, path in provenance_sources],
            "outputs": outputs,
            "limitations": ["Provenance hashes establish byte identity, not ownership, license validity or model authorship.",
                            "No cloud upload, platform publication or distribution is performed."],
        }
        _write_json(provenance_path, provenance)
        outputs["provenance_record"] = _relative(root, provenance_path)
        record("provenance_record", "completed", output=outputs["provenance_record"])

        metadata = config.get("asset_metadata", {})
        if not isinstance(metadata, dict):
            raise ValueError("asset_metadata must be an object keyed by delivery role")
        path_overrides = config.get("path_overrides", {})
        if not isinstance(path_overrides, dict):
            raise ValueError("path_overrides must be an object keyed by delivery role")
        required_roles = project.get("required_roles", [])
        if not isinstance(required_roles, list):
            raise ValueError("project.required_roles must be a list")
        selected_roles = set(required_roles) | {"film_master", "provenance_record", "qc_report"}
        if profiles:
            selected_roles.update({"landscape_export": "landscape_1080p",
                                   "vertical_export": "vertical_1080p",
                                   "square_export": "square_1080p"}[profile]
                                  for profile in profiles)
        if timeline_value:
            selected_roles.add("final_audio_mix")
        if subtitle_source_value:
            selected_roles.add("subtitle_file")
        inventory = [asset for asset in standard_delivery_assets(root, path_overrides)
                     if asset["role"] in selected_roles]
        for asset in inventory:
            details = metadata.get(asset["role"], {})
            if details:
                if not isinstance(details, dict):
                    raise ValueError(f"asset_metadata.{asset['role']} must be an object")
                asset.update({key: details[key] for key in ("license", "source", "model")
                              if key in details})
        custom_assets = config.get("additional_assets", [])
        if not isinstance(custom_assets, list):
            raise ValueError("additional_assets must be a list")
        inventory.extend(custom_assets)
        manifest = build_delivery_manifest(project, inventory, root)
        manifest_path = _safe(root, "build/delivery_manifest.json")
        _write_json(manifest_path, manifest)
        record("delivery_manifest", "completed", output="build/delivery_manifest.json",
               present=manifest["summary"]["present_count"],
               total=manifest["summary"]["asset_count"],
               release_status=manifest["release_status"])

        qc = build_release_qc_report(manifest, root, ffprobe, ffmpeg)
        qc_path = _safe(root, "build/qc_report.json")
        _write_json(qc_path, qc)
        record("technical_release_qc", "completed", output="build/qc_report.json",
               release_qc_status=qc["release_qc_status"],
               failed=qc["summary"]["failed_count"],
               warnings=qc["summary"]["warning_count"])

        # Rebuild to include the final QC report's hash in the release inventory.
        final_manifest = build_delivery_manifest(project, inventory, root)
        _write_json(manifest_path, final_manifest)
        record("final_manifest_refresh", "completed",
               release_status=final_manifest["release_status"],
               qc_report_hashed=any(x.get("role") == "qc_report" and x.get("sha256")
                                    for x in final_manifest["assets"]))

        readiness = evaluate_release_readiness(root)
        record("release_readiness", "ready" if readiness["ready"] else "blocked",
               blockers=readiness["blockers"])
        status = "ready_for_human_approval" if readiness["ready"] else "blocked"
        report = {
            "schema_version": "1.0.0", "engine": "production_delivery_controller",
            "status": status, "plan_only": False, "created_at": datetime.now(timezone.utc).isoformat(),
            "project": project, "stages": stages, "outputs": outputs,
            "manifest_summary": final_manifest["summary"],
            "technical_qc_summary": qc["summary"], "release_readiness": readiness,
            "release_approval_performed": False, "publishing_performed": False,
            "next_action": "A named human reviewer must inspect the final film and use the separate release approval gate."
                if readiness["ready"] else "Resolve blockers, update asset metadata or source files, then rerun the delivery controller.",
        }
        _write_json(_safe(root, "build/delivery_controller_report.json"), report)
        return report
    except Exception as exc:
        record("delivery_controller", "failed", error=str(exc))
        report = {"schema_version": "1.0.0", "engine": "production_delivery_controller",
                  "status": "failed", "plan_only": False, "stages": stages, "outputs": outputs,
                  "error": str(exc), "release_approval_performed": False,
                  "publishing_performed": False}
        _write_json(_safe(root, "build/delivery_controller_report.json"), report)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the complete local film delivery and QC workflow.")
    parser.add_argument("--config", type=Path, default=Path("examples/delivery-controller.template.json"))
    parser.add_argument("--base-dir", type=Path, default=Path("."))
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--plan-only", action="store_true")
    args = parser.parse_args()
    result = run_delivery_controller(args.config, args.base_dir, args.ffmpeg,
                                     args.ffprobe, args.plan_only)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if result["status"] in {"blocked", "failed"}:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
