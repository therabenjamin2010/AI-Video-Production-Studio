"""Browser-based control panel for the integrated production workflow.

The server binds to loopback by default. Remote binding requires a bearer token.
It never accepts arbitrary shell commands; it only runs the validated workflow
produced by production.workflow through production.orchestrator.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import urllib.error
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlparse
from typing import Any

from production.orchestrator import assess_stages, create_state, load_config, run_ready_stages, _approval_fingerprints
from production.three_d_scene_bridge import build_three_d_scene_manifest, register_three_d_asset
from engines.blender_worker import prepare_blender_render, run_approved_blender_render
from production.workflow import build_workflow
from studio_ui.workspace import build_workspace, resolve_media
from quality.controlled_regeneration import prepare_regeneration
from quality.regeneration_executor import execute_approved_regeneration
from quality.shot_correction import approve_shot_correction, build_shot_correction_plan
from quality.available_diagnostics import run_available_diagnostics
from quality.video_regeneration_executor import execute_approved_video_regeneration
from production.release_gate import evaluate_release_readiness, prepare_release_approval, confirm_release
from production.delivery_controller import run_delivery_controller
from production.resources import load_resource_config, save_resource_config, run_resource_scan
from production.smoke_tests import run_piper_smoke_test, inspect_comfyui, run_comfyui_image_smoke_test, run_comfyui_video_smoke_test
from production.comfyui_validator import validate_comfyui_workflow
from production.comfyui_model_matcher import match_workflow_models
from production.hardware_workflow_advisor import recommend_workflow_settings
from production.pre_generation_readiness import assess_pre_generation_readiness
from production.image_readiness import assess_image_readiness
from generation.svd_xt_readiness import assess_svd_xt_readiness
from generation.vace_preflight import inspect_vace_runtime
from production.comfyui_workflow_builder import inspect_api_workflow, build_model_workflow_template
from production.generation_launcher import (prepare_generation_job, approve_generation_job,
    execute_approved_generation_job, get_generation_job, list_generation_jobs)
from production.shot_manifest_launcher import prepare_shot_manifest_jobs
from production.shot_job_manifest import export_shot_job_manifest
from production.shot_video_launcher import prepare_shot_video_jobs
from production.video_job_manifest import export_video_job_manifest
from production.kaggle_video_batch import export_kaggle_video_batch
from quality.video_qc import build_video_qc_report
from generation.asset_bridge import transfer_references
from generation.video_asset_bridge import localize_video_manifest
from production.scene_to_shot_pipeline import build_scene_to_shot_plan
from production.scene_generation_bridge import prepare_scene_generation_jobs
from production.scene_media_assembler import (build_scene_assembly_plan, prepare_assembly_approval, render_approved_assembly)

MAX_BODY = 12 * 1024 * 1024


def _safe_relative(root: Path, value: str) -> Path:
    candidate = Path(value)
    if candidate.is_absolute() or not value.strip():
        raise ValueError("project file paths must be non-empty and relative")
    resolved = (root / candidate).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError("project file path escapes the studio directory")
    return resolved


def _github_token() -> str:
    """Read an existing Codespaces GitHub CLI/environment token without exposing it."""
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token.strip()
    gh = shutil.which("gh")
    if gh:
        try:
            result = subprocess.run([gh, "auth", "token"], capture_output=True, text=True,
                                    check=True, timeout=10)
            return result.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    raise RuntimeError("No GitHub CLI login or GITHUB_TOKEN is available in this Codespace. Sign in to GitHub in the Codespace, then retry; do not paste a token into the dashboard.")


def _github_json(url: str, token: str) -> dict[str, Any]:
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json", "Authorization": "Bearer " + token,
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "AI-Video-Production-Studio",
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read(4 * 1024 * 1024 + 1))
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise RuntimeError("GitHub authentication is present but cannot read Actions artifacts. The Codespace token needs Actions: read access.") from exc
        raise RuntimeError(f"GitHub API request failed (HTTP {exc.code}).") from exc
    if not isinstance(data, dict):
        raise ValueError("GitHub returned an unexpected API response.")
    return data


def import_latest_svd_xt_artifact(root: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Fetch the newest successful SVD XT Actions artifact and import its verified evidence."""
    token = _github_token()
    repo = "therabenjamin2010/AI-Video-Production-Studio"
    api = "https://api.github.com/repos/" + repo
    runs = _github_json(api + "/actions/workflows/kaggle-svd-xt-reference-pilot.yml/runs?branch=main&status=completed&per_page=20", token)
    candidates = sorted((run for run in runs.get("workflow_runs", [])
                         if run.get("conclusion") == "success" and run.get("head_branch") == "main"),
                        key=lambda run: run.get("created_at", ""), reverse=True)
    if not candidates:
        raise FileNotFoundError("No successful SVD XT workflow run was found on main.")
    selected = candidates[0]
    artifacts = _github_json(api + "/actions/runs/" + str(int(selected["id"])) + "/artifacts?per_page=100", token)
    matches = [item for item in artifacts.get("artifacts", [])
               if item.get("name") == "svd-xt-reference-conditioned-pilot" and not item.get("expired")]
    if not matches:
        raise FileNotFoundError("The newest successful SVD XT run has no unexpired evidence artifact.")
    artifact = matches[0]
    size = int(artifact.get("size_in_bytes", 0))
    if size < 1 or size > 8 * 1024 * 1024:
        raise ValueError("The GitHub evidence artifact is empty or exceeds the 8 MB Studio transfer limit.")
    download_url = api + "/actions/artifacts/" + str(int(artifact["id"])) + "/zip"
    request = urllib.request.Request(download_url, headers={
        "Accept": "application/vnd.github+json", "Authorization": "Bearer " + token,
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "AI-Video-Production-Studio",
    })
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            archive_bytes = response.read(8 * 1024 * 1024 + 1)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub artifact download failed (HTTP {exc.code}).") from exc
    if not archive_bytes or len(archive_bytes) > 8 * 1024 * 1024:
        raise ValueError("Downloaded GitHub evidence ZIP is empty or exceeds the 8 MB limit.")
    expected_digest = str(artifact.get("digest", "")).removeprefix("sha256:")
    actual_digest = hashlib.sha256(archive_bytes).hexdigest()
    if expected_digest and actual_digest.lower() != expected_digest.lower():
        raise ValueError("GitHub artifact ZIP checksum does not match GitHub's artifact digest.")

    required = {"svd_xt_pilot_report.json", "svd_xt_reference_pilot_bundle.zip"}
    extracted: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(archive_bytes), "r") as archive:
        for entry in archive.infolist():
            name = entry.filename
            mode = entry.external_attr >> 16
            if (name.startswith("/") or ".." in Path(name).parts or "\\" in name
                    or entry.flag_bits & 0x1 or (mode and (mode & 0o170000) == 0o120000)):
                raise ValueError("GitHub evidence ZIP contains an unsafe, encrypted or linked entry.")
            if name in required:
                if name in extracted or entry.file_size > 8 * 1024 * 1024:
                    raise ValueError("GitHub evidence ZIP contains duplicate or oversized required files.")
                extracted[name] = archive.read(entry)
    if set(extracted) != required:
        raise ValueError("GitHub evidence ZIP is missing the required SVD XT report or video bundle.")

    recovered = root / "build" / "recovered"
    recovered.mkdir(parents=True, exist_ok=True)
    report_path = recovered / "svd_xt_pilot_report.json"
    bundle_path = recovered / "svd_xt_reference_pilot_bundle.zip"
    for path, data in ((report_path, extracted["svd_xt_pilot_report.json"]),
                       (bundle_path, extracted["svd_xt_reference_pilot_bundle.zip"])):
        if path.exists():
            if not path.is_file() or path.read_bytes() != data:
                raise FileExistsError(f"Refusing to overwrite different recovered evidence: {path.relative_to(root)}")
        else:
            with path.open("xb") as stream:
                stream.write(data)

    config_path = root / "studio-project.json"
    config = {}
    if config_path.is_file():
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            config = {}
    project_id = str(payload.get("project_id") or config.get("project_id") or "my-first-film")
    scene_id = str(payload.get("scene_id") or "scene-001")
    shot_id = str(payload.get("shot_id") or "shot-001")
    from production.svd_xt_import import import_svd_xt_result
    imported = import_svd_xt_result(root, "build/recovered/svd_xt_reference_pilot_bundle.zip",
                                    "build/recovered/svd_xt_pilot_report.json",
                                    project_id, scene_id, shot_id)
    imported["github_run_number"] = selected.get("run_number")
    imported["github_run_url"] = selected.get("html_url")
    imported["artifact_id"] = artifact.get("id")
    imported["artifact_sha256"] = actual_digest
    imported["message"] = "Automatically retrieved and verified GitHub Actions run #" + str(selected.get("run_number")) + ". " + imported["message"]
    return imported


def load_project_preset(root: Path, preset_id: str) -> dict[str, Any]:
    """Load one of the two reviewed, bundled production presets by fixed identifier."""
    presets = {
        "cooking-shorts": "examples/presets/cooking-shorts.json",
        "stickman-explainer": "examples/presets/stickman-explainer.json",
    }
    relative = presets.get(preset_id)
    if relative is None:
        raise ValueError("unknown production preset")
    path = _safe_relative(root, relative)
    config = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("production preset must contain a JSON object")
    return {"preset_id": preset_id, "config": config,
            "message": "Production preset loaded. Review the screenplay and settings, then save the project."}


def load_sample_project(root: Path) -> dict[str, Any]:
    """Return the bundled starter project without writing or changing project files."""
    template_path = _safe_relative(root, "examples/integrated-project.template.json")
    screenplay_path = _safe_relative(root, "examples/sample-screenplay.fountain")
    if not template_path.is_file() or not screenplay_path.is_file():
        raise FileNotFoundError("The bundled sample project files are missing.")
    config = json.loads(template_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("The bundled sample project configuration is malformed.")
    return {
        "config": config,
        "screenplay_text": screenplay_path.read_text(encoding="utf-8"),
        "message": "Sample project loaded. Review the settings, then save it to your workspace."
    }


def load_offline_demo_storyboard(root: Path) -> dict[str, str]:
    """Read the generated, self-contained offline storyboard preview safely."""
    preview = _safe_relative(root, "build/offline-demo/storyboard/storyboard_preview.html")
    if not preview.is_file():
        raise FileNotFoundError("Run the offline demo first; no storyboard preview exists yet.")
    return {"html": preview.read_text(encoding="utf-8"),
            "path": "build/offline-demo/storyboard/storyboard_preview.html"}


def save_project(root: Path, payload: dict[str, Any]) -> dict[str, Any]:
    config = payload.get("config")
    if not isinstance(config, dict):
        raise ValueError("request must contain a project config object")
    project_id = config.get("project_id")
    if not isinstance(project_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", project_id):
        raise ValueError("project_id must be 1-64 letters, numbers, underscores or hyphens")
    _safe_relative(root, str(config.get("output_dir", "build")))
    screenplay = config.get("screenplay")
    if not isinstance(screenplay, str) or not screenplay.strip():
        raise ValueError("project config requires a screenplay path")
    screenplay_path = _safe_relative(root, screenplay)
    screenplay_text = payload.get("screenplay_text")
    if screenplay_text is not None:
        if not isinstance(screenplay_text, str) or not screenplay_text.strip():
            raise ValueError("screenplay_text cannot be empty")
        screenplay_path.parent.mkdir(parents=True, exist_ok=True)
        screenplay_path.write_text(screenplay_text, encoding="utf-8")
    elif not screenplay_path.is_file():
        raise ValueError("screenplay file does not exist; paste the screenplay or provide the file")
    # Validate and normalize the selected production canvas before writing project files.
    from production.aspect_ratio import resolve_aspect_ratio
    config["aspect_ratio"] = (config.get("aspect_ratio") or "16:9")
    resolved_aspect = resolve_aspect_ratio(config)
    if config["aspect_ratio"] == "custom":
        config["aspect_width"] = resolved_aspect["width"]
        config["aspect_height"] = resolved_aspect["height"]
    workflow = build_workflow(config)
    (root / "build").mkdir(parents=True, exist_ok=True)
    (root / "studio-project.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    (root / "build" / "studio-workflow.json").write_text(
        json.dumps(workflow, indent=2) + "\n", encoding="utf-8"
    )
    return {"project_id": config["project_id"], "workflow_path": "build/studio-workflow.json",
            "stage_count": len(workflow["stages"]), "message": "Project saved and workflow built."}



def build_shot_corrections(root: Path) -> dict[str, Any]:
    """Build evidence-linked correction briefs from reports already in the project."""
    def read_first(paths: tuple[str, ...], required: bool = False) -> dict[str, Any] | None:
        for relative in paths:
            path = _safe_relative(root, relative)
            if path.is_file():
                value = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(value, dict):
                    raise ValueError(f"{relative} must contain a JSON object")
                return value
        if required:
            raise ValueError("Run visual review first; no visual review package was found.")
        return None

    review = read_first(("build/visual_review_package.json",
                         "visual_review_package.json", "video_review_package.json"), True)
    sequence = read_first(("build/sequence_continuity_report.json",))
    character = read_first(("build/character_review_package.json", "character_review_package.json"))
    visual = read_first(("build/visual_consistency_report.json", "visual_consistency_report.json"))
    face = read_first(("build/face_consistency_report.json",))
    regions = read_first(("build/region_consistency_report.json",))
    temporal = read_first(("build/temporal_consistency_report.json",))
    video = read_first(("build/video_qc_report.json",))
    plan = build_shot_correction_plan(review, sequence, character, visual, face, regions, temporal, video)
    output = _safe_relative(root, "build/shot_correction_plan.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"output_path": "build/shot_correction_plan.json",
            "summary": plan["summary"],
            "message": f"Built {plan['summary']['correction_count']} evidence-linked correction brief(s). No prompts or media were changed."}



DELIVERY_CONFIG_PATH = "build/delivery-controller.json"
DELIVERY_PROFILES = {"landscape_1080p", "vertical_1080p", "square_1080p"}
DELIVERY_ROLES = {"film_master", "landscape_export", "vertical_export", "square_export",
                  "final_audio_mix", "subtitle_file", "provenance_record", "qc_report"}


def load_delivery_config(root: Path) -> dict[str, Any]:
    path = _safe_relative(root, DELIVERY_CONFIG_PATH)
    if path.is_file():
        config = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise ValueError("saved delivery configuration must be a JSON object")
        return {"config": config, "config_path": DELIVERY_CONFIG_PATH, "saved": True}
    template = _safe_relative(root, "examples/delivery-controller.template.json")
    if template.is_file():
        config = json.loads(template.read_text(encoding="utf-8"))
    else:
        config = {
            "project": {"project_id": "my-film", "title": "My Film",
                        "required_roles": ["film_master", "provenance_record", "qc_report"]},
            "master_file": "build/final_film.mp4",
            "exports": {"profiles": ["landscape_1080p"], "output_dir": "build/exports", "fit": "pad"},
            "audio": {"timeline_file": None, "output_file": "build/final_audio.wav", "duck_music": True},
            "subtitles": {"source_file": None, "output_file": "build/final_film.srt"},
            "provenance_file": "build/provenance.json", "path_overrides": {},
            "asset_metadata": {}, "additional_assets": [],
        }
    return {"config": config, "config_path": DELIVERY_CONFIG_PATH, "saved": False}


def save_delivery_config(root: Path, payload: dict[str, Any]) -> dict[str, Any]:
    config = payload.get("config")
    if not isinstance(config, dict):
        raise ValueError("config must be a JSON object")
    project = config.get("project")
    if not isinstance(project, dict):
        raise ValueError("project settings are required")
    project_id = str(project.get("project_id", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", project_id):
        raise ValueError("project_id must be 1-64 safe letters, numbers, underscores or hyphens")
    title = str(project.get("title", "")).strip()
    assembly_revision_id = project.get("assembly_revision_id")
    if assembly_revision_id not in (None, "") and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", str(assembly_revision_id)):
        raise ValueError("assembly_revision_id must be a safe revision identifier")
    if not title:
        raise ValueError("film title is required")
    roles = project.get("required_roles", [])
    if not isinstance(roles, list) or not roles or any(role not in DELIVERY_ROLES for role in roles):
        raise ValueError("required_roles must contain one or more supported delivery roles")
    if len(set(roles)) != len(roles):
        raise ValueError("required_roles cannot contain duplicates")
    exports = config.get("exports", {})
    if not isinstance(exports, dict):
        raise ValueError("exports must be an object")
    profiles = exports.get("profiles", [])
    if not isinstance(profiles, list) or any(p not in DELIVERY_PROFILES for p in profiles):
        raise ValueError("select only supported landscape, vertical or square export profiles")
    if len(set(profiles)) != len(profiles):
        raise ValueError("export profiles cannot contain duplicates")
    fit = exports.get("fit", "pad")
    if fit not in {"pad", "crop"}:
        raise ValueError("export fit must be pad or crop")
    audio = config.get("audio", {})
    subtitles = config.get("subtitles", {})
    if not isinstance(audio, dict) or not isinstance(subtitles, dict):
        raise ValueError("audio and subtitles settings must be objects")
    path_values = {
        "master_file": config.get("master_file", "build/final_film.mp4"),
        "exports.output_dir": exports.get("output_dir", "build/exports"),
        "audio.output_file": audio.get("output_file", "build/final_audio.wav"),
        "subtitles.output_file": subtitles.get("output_file", "build/final_film.srt"),
        "provenance_file": config.get("provenance_file", "build/provenance.json"),
    }
    for label, value in path_values.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(label + " must be a non-empty project-relative path")
        _safe_relative(root, value)
    for label, value in (("audio.timeline_file", audio.get("timeline_file")),
                         ("subtitles.source_file", subtitles.get("source_file"))):
        if value not in (None, ""):
            if not isinstance(value, str):
                raise ValueError(label + " must be a project-relative path or blank")
            _safe_relative(root, value)
    metadata = config.get("asset_metadata", {})
    if not isinstance(metadata, dict):
        raise ValueError("asset_metadata must be an object")
    for role, details in metadata.items():
        if role not in DELIVERY_ROLES or not isinstance(details, dict):
            raise ValueError("asset_metadata must map supported roles to metadata objects")
        for field in ("license", "source", "model"):
            if field in details and not isinstance(details[field], str):
                raise ValueError("asset_metadata.%s.%s must be text" % (role, field))
    additional = config.get("additional_assets", [])
    if not isinstance(additional, list):
        raise ValueError("additional_assets must be a list")
    for item in additional:
        if not isinstance(item, dict) or not item.get("path") or not item.get("role"):
            raise ValueError("each additional asset requires a role and path")
        _safe_relative(root, str(item["path"]))
    normalized = {
        "project": {"project_id": project_id, "title": title,
                    "version": str(project.get("version", "1.0.0")),
                    "required_roles": roles,
                    **({"assembly_revision_id": str(assembly_revision_id)} if assembly_revision_id else {})},
        "master_file": path_values["master_file"],
        "exports": {"profiles": profiles, "output_dir": path_values["exports.output_dir"], "fit": fit},
        "audio": {"timeline_file": audio.get("timeline_file") or None,
                  "output_file": path_values["audio.output_file"],
                  "duck_music": bool(audio.get("duck_music", True))},
        "subtitles": {"source_file": subtitles.get("source_file") or None,
                      "output_file": path_values["subtitles.output_file"]},
        "provenance_file": path_values["provenance_file"],
        "path_overrides": config.get("path_overrides", {}),
        "asset_metadata": metadata, "additional_assets": additional,
    }
    path = _safe_relative(root, DELIVERY_CONFIG_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(normalized, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"config": normalized, "config_path": DELIVERY_CONFIG_PATH,
            "saved": True, "message": "Delivery configuration validated and saved."}


def delivery_controller_snapshot(root: Path, run: bool = False,
                                 config_file: str = "build/delivery-controller.json",
                                 ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe",
                                 plan_only: bool = False) -> dict[str, Any]:
    """Read the latest delivery controller report or execute the configured packaging pipeline."""
    report_path = _safe_relative(root, "build/delivery_controller_report.json")
    if not run:
        if not report_path.is_file():
            return {"status": "not_run", "message": "No delivery controller report exists yet.",
                    "report": None}
        return {"status": "available", "report": json.loads(report_path.read_text(encoding="utf-8"))}
    result = run_delivery_controller(config_file, root, ffmpeg, ffprobe, plan_only)
    return {"status": result.get("status"), "report": result,
            "message": "Delivery controller finished: " + str(result.get("status"))}


def release_qc_snapshot(root: Path, run: bool = False,
                        ffprobe: str = "ffprobe", ffmpeg: str = "ffmpeg") -> dict[str, Any]:
    """Read the latest release QC report or run it against the saved delivery manifest."""
    manifest_path = _safe_relative(root, "build/delivery_manifest.json")
    report_path = _safe_relative(root, "build/qc_report.json")
    if not manifest_path.is_file():
        return {"status": "not_ready", "message": "Build the delivery manifest first; expected build/delivery_manifest.json.",
                "report": None}
    if not run:
        if not report_path.is_file():
            return {"status": "not_run", "message": "Delivery manifest found. Run release QC to inspect the actual files.",
                    "report": None}
        report = json.loads(report_path.read_text(encoding="utf-8"))
        return {"status": "available", "message": "Latest saved release QC report.", "report": report}
    from quality.release_qc import build_release_qc_report
    delivery = json.loads(manifest_path.read_text(encoding="utf-8"))
    report = build_release_qc_report(delivery, root, ffprobe, ffmpeg)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"status": "completed", "message": "Release media QC completed and report saved.",
            "report": report, "report_path": "build/qc_report.json"}


def create_media_correction_approval(root: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Persist a specific human-approved correction request; never execute it here."""
    action = payload.get("action")
    if action not in {"audio_correction", "editing_timeline_correction"}:
        raise ValueError("action must be audio_correction or editing_timeline_correction")
    reviewer = str(payload.get("reviewer", "")).strip()
    approval_id = str(payload.get("approval_id", "")).strip()
    if not reviewer or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", approval_id):
        raise ValueError("a reviewer name and safe approval_id are required")
    operations = payload.get("operations")
    if not isinstance(operations, list) or not operations:
        raise ValueError("one or more explicit correction operations are required")
    record = {k: payload[k] for k in (
        "action", "operations", "timeline_file", "corrected_timeline_file",
        "shots_file", "video_manifest_file", "corrected_shots_file",
        "output_file", "audio_file", "subtitles_file") if k in payload}
    required = ({"timeline_file", "corrected_timeline_file", "output_file"}
                if action == "audio_correction" else
                {"shots_file", "video_manifest_file", "corrected_shots_file", "output_file"})
    missing = required - set(record)
    if missing:
        raise ValueError("missing correction paths: " + ", ".join(sorted(missing)))
    for key, value in record.items():
        if key.endswith("_file") and value:
            _safe_relative(root, str(value))
    record.update({"approved": True, "reviewer": reviewer,
                   "execution_status": "approved_not_executed",
                   "approval_kind": "explicit_media_correction"})
    path = _safe_relative(root, f"approvals/media-corrections/{approval_id}.json")
    if path.exists():
        raise ValueError("approval_id already exists; use a new ID for a fresh reviewed approval")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return {"approval_file": f"approvals/media-corrections/{approval_id}.json",
            "message": "Correction operations saved as a human-approved, one-use request. Nothing has rendered yet."}


def execute_media_correction(root: Path, approval_file: str, ffmpeg: str = "ffmpeg") -> dict[str, Any]:
    from quality.media_correction import execute_approved_correction
    return execute_approved_correction(root, approval_file, ffmpeg)






def prepare_routed_media_correction_approval(root: Path, asset_id: str,
                                             payload: dict[str, Any],
                                             plan_path: str = "build/shot_correction_plan.json") -> dict[str, Any]:
    """Bind explicit human-authored audio/edit operations to the routed asset lane."""
    from quality.correction_router import route_correction
    root = root.resolve()
    plan_file = (root / plan_path).resolve()
    if not plan_file.is_relative_to(root) or not plan_file.is_file():
        raise ValueError("shot correction plan is unavailable or outside the studio root")
    plan = json.loads(plan_file.read_text(encoding="utf-8"))
    if plan.get("automatic_generation_performed") is not False:
        raise ValueError("correction plan failed the no-automatic-generation safety check")
    draft = next((x for x in plan.get("corrections", []) if x.get("asset_id") == asset_id), None)
    if not draft:
        raise ValueError("no correction brief exists for this asset")
    route = draft.get("correction_route") or route_correction(
        draft.get("corrections", []), draft.get("diagnostic_evidence", []))
    expected = {"audio_correction": "audio_correction",
                "editing_timeline_correction": "editing_timeline_correction"}
    action = payload.get("action")
    if action not in expected or route.get("action") != expected[action]:
        raise ValueError("media correction action does not match this asset's routed correction lane")
    result = create_media_correction_approval(root, payload)
    approval_path = (root / result["approval_file"]).resolve()
    if not approval_path.is_relative_to(root):
        raise ValueError("media correction approval path escapes the studio root")
    record = json.loads(approval_path.read_text(encoding="utf-8"))
    record["asset_id"] = asset_id
    record["correction_route"] = route["action"]
    record["approval_kind"] = "routed_explicit_media_correction"
    approval_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    result.update({"asset_id": asset_id, "route": route["action"],
                   "message": "Explicit operations saved for this routed asset as a one-use human-approved request. Nothing has rendered yet."})
    return result


def prepare_image_correction_approval(root: Path, asset_id: str, reviewer: str,
                                      notes: str = "",
                                      plan_path: str = "build/shot_correction_plan.json",
                                      review_path: str = "build/visual_review_package.json") -> dict[str, Any]:
    """Bridge a reviewed image-keyframe correction into the existing retry-limited approval."""
    from quality.correction_router import route_correction
    from quality.controlled_regeneration import prepare_regeneration
    root = root.resolve()
    def safe(value: str) -> Path:
        path = (root / value).resolve()
        if not path.is_relative_to(root):
            raise ValueError("correction path escapes the studio directory")
        return path
    plan_file, review_file = safe(plan_path), safe(review_path)
    if not plan_file.is_file() or not review_file.is_file():
        raise ValueError("build a shot correction plan from the current visual review first")
    plan = json.loads(plan_file.read_text(encoding="utf-8"))
    review = json.loads(review_file.read_text(encoding="utf-8"))
    if plan.get("automatic_generation_performed") is not False or plan.get("automatic_prompt_rewrite_performed") is not False:
        raise ValueError("correction plan failed the no-automatic-generation and no-automatic-rewrite safety checks")
    draft = next((x for x in plan.get("corrections", []) if x.get("asset_id") == asset_id), None)
    if not draft:
        raise ValueError("no correction brief exists for this asset")
    route = draft.get("correction_route") or route_correction(draft.get("corrections", []), draft.get("diagnostic_evidence", []))
    if route.get("action") != "image_keyframe_regeneration_candidate":
        raise ValueError("asset is not routed to image keyframe regeneration")
    queued = next((x for x in review.get("regeneration_queue", []) if x.get("asset_id") == asset_id), None)
    if not queued or not isinstance(queued.get("regeneration_request"), dict):
        raise ValueError("original image generation request is unavailable")
    approved_file = safe("build/approved_shot_corrections.json")
    if not approved_file.is_file():
        raise ValueError("approve the revised shot prompt before preparing image regeneration")
    approved_doc = json.loads(approved_file.read_text(encoding="utf-8"))
    if approved_doc.get("automatic_generation_performed") is not False:
        raise ValueError("approved correction file failed the human-gated safety check")
    approved = next((x for x in approved_doc.get("approved_corrections", [])
                     if isinstance(x, dict) and x.get("approval", {}).get("asset_id") == asset_id), None)
    if not approved or approved.get("execution_status") != "approved_not_executed":
        raise ValueError("a current, unused human-approved prompt correction is required")
    approval_record = approved.get("approval", {})
    if approval_record.get("approved") is not True or not str(approval_record.get("reviewer", "")).strip():
        raise ValueError("image correction approval must include explicit approval and a named reviewer")
    if not isinstance(approved.get("revised_prompt"), str) or not approved["revised_prompt"].strip():
        raise ValueError("approved revised image prompt is missing")
    if approved.get("original_request") != queued["regeneration_request"]:
        raise ValueError("approved correction no longer matches the original image request")
    if draft.get("original_prompt") != queued["regeneration_request"].get("prompt"):
        raise ValueError("correction plan no longer matches the original image prompt; rebuild the plan")
    result = prepare_regeneration(root, asset_id, reviewer, notes, review_path=review_path)
    result["route"] = "image_keyframe_regeneration_candidate"
    result["message"] = "Human-approved image retry safely prepared with the original settings locked. No image generation has been executed."
    return result


def prepare_video_correction_approval(root: Path, asset_id: str, reviewer: str,
                                      approval_id: str, approved_keyframe_file: str,
                                      workflow_template_file: str,
                                      reference_image_filename: str,
                                      revised_prompt: str = "",
                                      plan_path: str = "build/shot_correction_plan.json",
                                      review_path: str = "build/visual_review_package.json") -> dict[str, Any]:
    """Bridge a routed video correction brief into a one-use video approval record."""
    from quality.correction_router import route_correction
    root = root.resolve()
    def safe(value: str) -> Path:
        path = (root / value).resolve()
        if not path.is_relative_to(root):
            raise ValueError("correction path escapes the studio directory")
        return path
    plan_file, review_file = safe(plan_path), safe(review_path)
    if not plan_file.is_file() or not review_file.is_file():
        raise ValueError("build a shot correction plan from the current visual review first")
    plan, review = json.loads(plan_file.read_text(encoding="utf-8")), json.loads(review_file.read_text(encoding="utf-8"))
    if plan.get("automatic_generation_performed") is not False:
        raise ValueError("correction plan failed the no-automatic-generation safety check")
    draft = next((x for x in plan.get("corrections", []) if x.get("asset_id") == asset_id), None)
    if not draft:
        raise ValueError("no correction brief exists for this asset")
    route = draft.get("correction_route") or route_correction(draft.get("corrections", []), draft.get("diagnostic_evidence", []))
    if route.get("action") != "video_regeneration_candidate":
        raise ValueError("this asset is not routed to video regeneration")
    approved_file = safe("build/approved_shot_corrections.json")
    if not approved_file.is_file():
        raise ValueError("approve the revised shot prompt in the review queue before preparing video regeneration")
    approved_doc = json.loads(approved_file.read_text(encoding="utf-8"))
    approved_edit = next((x for x in approved_doc.get("approved_corrections", [])
                          if x.get("approval", {}).get("asset_id") == asset_id
                          and x.get("approval", {}).get("approved") is True), None)
    if not approved_edit:
        raise ValueError("review and approve the shot correction prompt before preparing video regeneration")
    queued = next((x for x in review.get("regeneration_queue", []) if x.get("asset_id") == asset_id), None)
    if not queued or not isinstance(queued.get("regeneration_request"), dict):
        raise ValueError("original video generation request is unavailable")
    original = dict(queued["regeneration_request"])
    if original.get("prompt") != draft.get("original_prompt"):
        raise ValueError("original request changed; rebuild the correction plan")
    original.update({"approved_keyframe_file": approved_keyframe_file,
                     "workflow_template_file": workflow_template_file,
                     "reference_image_filename": reference_image_filename})
    payload = {"reviewer": reviewer, "approval_id": approval_id,
               "original_request": original, "revised_prompt": revised_prompt or approved_edit.get("revised_prompt"),
               "notes": approved_edit.get("approval", {}).get("notes", "")}
    result = create_video_regeneration_approval(root, payload)
    result["asset_id"] = asset_id
    result["route"] = route["action"]
    result["message"] = "Routed video correction converted to a one-use approval. Approved keyframe and original settings are locked; execution remains a separate action."
    return result



def create_video_regeneration_approval(root: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Save a one-use approval for a specific video request and immutable keyframe."""
    reviewer = str(payload.get("reviewer", "")).strip()
    approval_id = str(payload.get("approval_id", "")).strip()
    original = payload.get("original_request")
    if not reviewer or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", approval_id):
        raise ValueError("reviewer and a safe approval_id are required")
    if not isinstance(original, dict):
        raise ValueError("original_request object is required")
    required = ("job_id", "project_id", "scene_id", "shot_id", "prompt",
                "duration_seconds", "width", "height", "fps", "workflow_template_file",
                "approved_keyframe_file", "reference_image_filename")
    missing = [key for key in required if original.get(key) is None or original.get(key) == ""]
    if missing:
        raise ValueError("original video request is incomplete: " + ", ".join(missing))
    from generation.video import VideoGenerationRequest
    VideoGenerationRequest(job_id=str(original["job_id"]), project_id=str(original["project_id"]),
        scene_id=str(original["scene_id"]), shot_id=str(original["shot_id"]),
        prompt=str(original["prompt"]), negative_prompt=str(original.get("negative_prompt", "")),
        duration_seconds=float(original["duration_seconds"]), width=int(original["width"]),
        height=int(original["height"]), fps=int(original["fps"]), seed=original.get("seed"),
        reference_asset_ids=tuple(original.get("reference_asset_ids", [])),
        reference_image_filename=str(original["reference_image_filename"]),
        consistency_profile_id=original.get("consistency_profile_id")).validate()
    keyframe = _safe_relative(root, str(original["approved_keyframe_file"]))
    workflow = _safe_relative(root, str(original["workflow_template_file"]))
    if not keyframe.is_file() or not workflow.is_file():
        raise ValueError("approved keyframe and workflow template files must exist")
    if Path(str(original["reference_image_filename"])).name != str(original["reference_image_filename"]):
        raise ValueError("reference_image_filename must be a filename, not a path")
    import hashlib
    approved_original = dict(original)
    approved_original["approved_keyframe_sha256"] = hashlib.sha256(keyframe.read_bytes()).hexdigest()
    record = {"approval_id": approval_id, "approved": True, "reviewer": reviewer,
        "approval_kind": "explicit_video_clip_regeneration",
        "execution_status": "approved_not_executed", "original_request": approved_original,
        "revised_prompt": str(payload.get("revised_prompt", "")).strip() or None,
        "notes": str(payload.get("notes", "")).strip()}
    path = _safe_relative(root, f"approvals/video-regeneration/{approval_id}.json")
    if path.exists():
        raise ValueError("approval_id already exists; create a fresh approval ID")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"approval_file": f"approvals/video-regeneration/{approval_id}.json",
            "message": "Video retry approved and keyframe fingerprint locked. Nothing has generated yet."}



def project_status(root: Path) -> dict[str, Any]:
    config_path = root / "studio-project.json"
    workflow_path = root / "build" / "studio-workflow.json"
    state_path = root / "build" / "studio-state.json"
    if not config_path.is_file() or not workflow_path.is_file():
        return {"configured": False, "project": None, "stages": [], "state": None}
    project = json.loads(config_path.read_text(encoding="utf-8"))
    workflow = load_config(workflow_path)
    state = (json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file()
             else create_state(workflow, root))
    assessments = assess_stages(workflow, root)
    for item in assessments:
        record = state["stages"].setdefault(item["id"], {})
        if item["status"] == "completed":
            record["status"] = "completed"
        elif record.get("status") not in {"failed", "running"}:
            record["status"] = item["status"]
        item["status"] = record.get("status", item["status"])
        item["error"] = record.get("error")
        item["attempts"] = record.get("attempts", 0)
        item["last_started_at"] = record.get("last_started_at")
        item["last_finished_at"] = record.get("last_finished_at")
        item["exit_code"] = record.get("exit_code")
        item["stdout"] = record.get("stdout", "")
    return {"configured": True, "project": project, "stages": assessments,
            "state": state, "stage_count": len(assessments)}


def approve_stage(root: Path, stage_id: str, reviewer: str, notes: str) -> dict[str, Any]:
    workflow_path = root / "build" / "studio-workflow.json"
    if not workflow_path.is_file():
        raise ValueError("build a project workflow before approving stages")
    workflow = load_config(workflow_path)
    stage = next((item for item in workflow["stages"] if item["id"] == stage_id), None)
    if stage is None or not stage.get("approval_file"):
        raise ValueError("the selected stage is not an approval gate")
    readiness = next(item for item in assess_stages(workflow, root) if item["id"] == stage_id)
    if readiness["status"] != "awaiting_approval":
        raise ValueError("this approval gate is not ready; complete its dependencies and inputs first")
    approval_path = _safe_relative(root, stage["approval_file"])
    approval_path.parent.mkdir(parents=True, exist_ok=True)
    record = {"approved": True, "reviewer": reviewer.strip() or "Project owner",
              "approved_at": __import__("datetime").datetime.now(
                  __import__("datetime").timezone.utc).isoformat(),
              "notes": notes.strip()}
    fingerprint_inputs = stage.get("approval_fingerprint_inputs", [])
    if fingerprint_inputs:
        fingerprints = _approval_fingerprints(root, fingerprint_inputs)
        if fingerprints is None:
            raise ValueError("one or more approval inputs are missing; regenerate the workflow plan before approving")
        record["input_fingerprints"] = fingerprints
    approval_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return {"stage_id": stage_id, "approval_file": stage["approval_file"],
            "message": "Approval record saved. Review the relevant assets before approving."}


def run_project(root: Path, retry_failed: bool = False) -> dict[str, Any]:
    workflow_path = root / "build" / "studio-workflow.json"
    if not workflow_path.is_file():
        raise ValueError("create a project before running the workflow")
    workflow = load_config(workflow_path)
    state_path = root / "build" / "studio-state.json"
    state = (json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file()
             else create_state(workflow, root))
    state = run_ready_stages(workflow, state, root, retry_failed=retry_failed)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    return {"state": state, "stages": assess_stages(workflow, root)}


def make_handler(root: Path, token: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = "AIProductionStudio/0.1"

        def _send(self, status: int, value: Any, content_type: str = "application/json") -> None:
            raw = (json.dumps(value).encode("utf-8") if content_type == "application/json"
                   else value.encode("utf-8"))
            self.send_response(status)
            self.send_header("Content-Type", content_type + "; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _authorized(self) -> bool:
            if not token:
                return True
            supplied = self.headers.get("Authorization", "")
            if secrets.compare_digest(supplied, "Bearer " + token):
                return True
            self._send(401, {"error": "Enter the studio access token to continue."})
            return False

        def _body(self) -> dict[str, Any]:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError as exc:
                raise ValueError("invalid Content-Length") from exc
            if length < 1 or length > MAX_BODY:
                raise ValueError("request body must be between 1 byte and 12 MB")
            value = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(value, dict):
                raise ValueError("request body must be a JSON object")
            return value

        def do_GET(self) -> None:
            route = urlparse(self.path).path
            if route == "/":
                page = (Path(__file__).parent / "static" / "index.html").read_text(encoding="utf-8")
                self._send(200, page, "text/html")
                return
            if route == "/3d-workspace":
                page = (Path(__file__).parent / "static" / "three_d_workspace.html").read_text(encoding="utf-8")
                self._send(200, page, "text/html")
                return
            if not self._authorized():
                return
            if route == "/api/health":
                self._send(200, {"ok": True, "service": "AI Video Production Studio"})
            elif route == "/api/project-presets":
                from urllib.parse import parse_qs
                preset_id = parse_qs(urlparse(self.path).query).get("id", [""])[0]
                try:
                    self._send(200, load_project_preset(root, preset_id))
                except (ValueError, OSError, json.JSONDecodeError) as exc:
                    self._send(400, {"error": str(exc)})
            elif route == "/api/sample-project":
                try:
                    self._send(200, load_sample_project(root))
                except (ValueError, OSError, json.JSONDecodeError) as exc:
                    self._send(400, {"error": str(exc)})
            elif route == "/api/script-writing/continuity/load":
                from production.story_continuity import load_continuity
                try:
                    project_id = urlparse(self.path).query.split("project_id=")[-1] or "my-first-film"
                    self._send(200, load_continuity(root, project_id))
                except (ValueError, OSError, json.JSONDecodeError) as exc:
                    self._send(400, {"error": str(exc)})
            elif route == "/api/status":
                self._send(200, project_status(root))
            elif route == "/api/workspace":
                self._send(200, build_workspace(root))
            elif route == "/api/offline-demo/storyboard":
                try:
                    self._send(200, load_offline_demo_storyboard(root))
                except (ValueError, OSError) as exc:
                    self._send(404, {"error": str(exc)})
            elif route == "/api/release-qc":
                self._send(200, release_qc_snapshot(root))
            elif route == "/api/delivery":
                self._send(200, delivery_controller_snapshot(root))
            elif route == "/api/delivery-config":
                self._send(200, load_delivery_config(root))
            elif route == "/api/resources/config":
                self._send(200, load_resource_config(root))
            elif route == "/api/comfyui/workflow-nodes":
                from urllib.parse import parse_qs
                workflow_path = parse_qs(urlparse(self.path).query).get("path", [""])[0]
                try:
                    self._send(200, inspect_api_workflow(root, workflow_path))
                except (ValueError, OSError, RuntimeError) as exc:
                    self._send(400, {"error": str(exc)})
            elif route == "/api/comfyui/inspect":
                from urllib.parse import parse_qs
                server = parse_qs(urlparse(self.path).query).get("server", ["http://127.0.0.1:8188"])[0]
                try:
                    self._send(200, inspect_comfyui(server))
                except (ValueError, OSError, RuntimeError) as exc:
                    self._send(400, {"error": str(exc)})
            elif route == "/api/scene-to-shot/3d-manifest":
                from urllib.parse import parse_qs
                project_id = parse_qs(urlparse(self.path).query).get("project_id", [""])[0]
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", project_id):
                    self._send(400, {"error": "a safe project_id query is required"})
                else:
                    manifest_path = _safe_relative(root, f"build/three-d/{project_id}/scene_manifest.json")
                    if not manifest_path.is_file():
                        self._send(404, {"error": "No 3D scene manifest exists yet. Prepare it from the scene-to-shot package first."})
                    else:
                        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                        self._send(200, {"status": "ready_for_3d_asset_handoff", "manifest": manifest})
            elif route == "/api/scene-to-shot/latest":
                from urllib.parse import parse_qs
                project_id = parse_qs(urlparse(self.path).query).get("project_id", [""])[0]
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", project_id):
                    self._send(400, {"error": "a safe project_id query is required"})
                else:
                    package_path = _safe_relative(root, f"build/scene-to-shot/{project_id}/production_package.json")
                    if not package_path.is_file():
                        self._send(404, {"error": "No scene-to-shot package exists for this project yet."})
                    else:
                        package = json.loads(package_path.read_text(encoding="utf-8"))
                        self._send(200, {"status": package.get("production_status"), "package": package})
            elif route == "/api/scene-to-shot/assembly-quality":
                from urllib.parse import parse_qs
                project_id = parse_qs(urlparse(self.path).query).get("project_id", [""])[0]
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", project_id):
                    self._send(400, {"error": "a safe project_id query is required"})
                else:
                    report_path = _safe_relative(root, f"build/scene-to-shot/{project_id}/assembly-quality-report.json")
                    if not report_path.is_file():
                        self._send(404, {"error": "No post-render quality report exists yet."})
                    else:
                        self._send(200, json.loads(report_path.read_text(encoding="utf-8")))
            elif route == "/api/shot-repair/plan":
                config_path = _safe_relative(root, "studio-project.json")
                config = json.loads(config_path.read_text(encoding="utf-8")) if config_path.is_file() else {}
                output_root = str(config.get("output_dir", "build")).strip() or "build"
                plan_rel = str(Path(output_root) / "shot_repair_plan.json")
                plan_path = _safe_relative(root, plan_rel)
                if not plan_path.is_file():
                    self._send(404, {"error": "No shot repair plan exists. Complete the production workflow through Scene Continuity QC first."})
                else:
                    plan = json.loads(plan_path.read_text(encoding="utf-8"))
                    required = [str(Path(output_root) / "storyboard" / "shots.json"),
                                str(Path(output_root) / "resource_plan.json"),
                                str(Path(output_root) / "video_manifest_local.json")]
                    self._send(200, {"plan": plan, "plan_file": plan_rel,
                                     "execution_available": all(_safe_relative(root, p).is_file() for p in required)})
            elif route == "/api/scene-to-shot/corrections/verification":
                from urllib.parse import parse_qs
                project_id = parse_qs(urlparse(self.path).query).get("project_id", [""])[0]
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", project_id):
                    self._send(400, {"error": "a safe project_id query is required"})
                else:
                    report_path = _safe_relative(root, f"build/scene-to-shot/{project_id}/correction-verification-report.json")
                    if not report_path.is_file():
                        self._send(404, {"error": "No correction verification report exists yet."})
                    else:
                        self._send(200, json.loads(report_path.read_text(encoding="utf-8")))
            elif route == "/api/scene-to-shot/review":
                from urllib.parse import parse_qs
                from quality.final_film_review import build_review_workspace
                query = parse_qs(urlparse(self.path).query)
                project_id = query.get("project_id", [""])[0]
                revision_id = query.get("revision_id", [None])[0]
                try:
                    self._send(200, build_review_workspace(root, project_id, revision_id))
                except (ValueError, OSError, json.JSONDecodeError) as exc:
                    self._send(400, {"error": str(exc)})
            elif route == "/api/scene-to-shot/assembly":
                from urllib.parse import parse_qs
                project_id = parse_qs(urlparse(self.path).query).get("project_id", [""])[0]
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", project_id):
                    self._send(400, {"error": "a safe project_id query is required"})
                else:
                    plan_path = _safe_relative(root, f"build/scene-to-shot/{project_id}/assembly-plan.json")
                    if not plan_path.is_file():
                        self._send(404, {"error": "No assembly plan exists for this project yet."})
                    else:
                        self._send(200, json.loads(plan_path.read_text(encoding="utf-8")))
            elif route == "/api/scene-to-shot/queue":
                from urllib.parse import parse_qs
                project_id = parse_qs(urlparse(self.path).query).get("project_id", [""])[0]
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", project_id):
                    self._send(400, {"error": "a safe project_id query is required"})
                else:
                    queue_path = _safe_relative(root, f"build/scene-to-shot/{project_id}/generation-queue.json")
                    if not queue_path.is_file():
                        self._send(404, {"error": "No generation queue has been prepared for this project."})
                    else:
                        self._send(200, json.loads(queue_path.read_text(encoding="utf-8")))
            elif route == "/api/generation/jobs":
                from urllib.parse import parse_qs
                job_id = parse_qs(urlparse(self.path).query).get("job_id", [""])[0]
                try:
                    result = get_generation_job(root, job_id) if job_id else {"jobs": list_generation_jobs(root)}
                    self._send(200, result)
                except (ValueError, OSError, RuntimeError) as exc:
                    self._send(404, {"error": str(exc)})
            elif route == "/api/3d-assets/readiness":
                from production.asset_generation_router import generator_readiness
                try:
                    result = {"generators": generator_readiness(),
                              "weights_downloaded": False, "inference_started": False}
                    self._send(200, result)
                except (ValueError, OSError) as exc:
                    self._send(400, {"error": str(exc)})
            elif route == "/api/cloud/control":
                from production.cloud_control_plane import build_cloud_control_snapshot
                try:
                    self._send(200, build_cloud_control_snapshot(root))
                except (ValueError, OSError, RuntimeError, json.JSONDecodeError) as exc:
                    self._send(400, {"error": str(exc)})
            elif route == "/api/cloud/provider":
                from production.cloud_runtime import inspect_provider_readiness
                try:
                    self._send(200, inspect_provider_readiness(root))
                except (ValueError, OSError, RuntimeError, json.JSONDecodeError) as exc:
                    self._send(400, {"error": str(exc)})
            elif route == "/api/cloud/storage/providers":
                from production.storage_orchestrator import provider_status
                self._send(200, provider_status())
            elif route == "/api/cloud/storage/catalogue":
                from production.storage_orchestrator import read_catalogue
                try:
                    self._send(200, read_catalogue(root))
                except (ValueError, OSError, json.JSONDecodeError) as exc:
                    self._send(400, {"error": str(exc)})
            elif route == "/api/cloud/storage/replication/readiness":
                from production.storage_replication import transfer_readiness
                self._send(200, transfer_readiness())
            elif route == "/api/cloud/storage/sync-plan":
                from production.storage_replication import build_sync_plan
                try:
                    self._send(200, build_sync_plan(root))
                except (ValueError, OSError, RuntimeError, json.JSONDecodeError) as exc:
                    self._send(400, {"error": str(exc)})
            elif route == "/api/cloud/storage/replicas":
                from production.storage_replication import replica_inventory
                try:
                    self._send(200, replica_inventory(root))
                except (ValueError, OSError, RuntimeError, json.JSONDecodeError) as exc:
                    self._send(400, {"error": str(exc)})
            elif route == "/api/cloud/storage/integrity":
                from production.storage_sync import inspect_integrity
                try:
                    self._send(200, inspect_integrity(root))
                except (ValueError, OSError, RuntimeError, json.JSONDecodeError) as exc:
                    self._send(400, {"error": str(exc)})
            elif route == "/api/cloud/storage/recovery-plan":
                from production.storage_sync import build_recovery_plan
                try:
                    self._send(200, build_recovery_plan(root))
                except (ValueError, OSError, RuntimeError, json.JSONDecodeError) as exc:
                    self._send(400, {"error": str(exc)})
            elif route == "/api/cloud/storage/plan":
                from urllib.parse import parse_qs
                from production.storage_orchestrator import plan_storage
                query = parse_qs(urlparse(self.path).query)
                try:
                    result = plan_storage(
                        file_role=query.get("role", [""])[0],
                        privacy=query.get("privacy", ["private"])[0],
                        size_bytes=int(query.get("size_bytes", ["0"])[0]),
                        license_allows_public=query.get("license_allows_public", ["false"])[0].lower() == "true",
                        preferred=query.get("preferred", [None])[0],
                    )
                    self._send(200, result)
                except (ValueError, TypeError) as exc:
                    self._send(400, {"error": str(exc)})
            elif route == "/api/cloud/runpod/readiness":
                from production.runpod_v2 import inspect_readiness
                self._send(200, inspect_readiness())
            elif route == "/api/cloud/runpod/resources":
                from production.runpod_v2 import inspect_cloud_resources, RunpodReadOnlyError
                try:
                    self._send(200, inspect_cloud_resources())
                except (ValueError, OSError, RunpodReadOnlyError) as exc:
                    self._send(400, {"error": str(exc)})
            elif route == "/api/resources":
                report_path = _safe_relative(root, "build/resource-inventory.json")
                report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else None
                self._send(200, {"status": "available" if report else "not_scanned", "report": report})
            elif route == "/api/release-gate":
                self._send(200, evaluate_release_readiness(root))
            elif route == "/api/media":
                from urllib.parse import parse_qs
                relative = parse_qs(urlparse(self.path).query).get("path", [""])[0]
                try:
                    media_path, media_type = resolve_media(root, relative)
                    size = media_path.stat().st_size
                    start, end, status = 0, max(0, size - 1), 200
                    requested = self.headers.get("Range", "")
                    if requested:
                        match = re.fullmatch(r"bytes=(\d*)-(\d*)", requested.strip())
                        if not match or (not match.group(1) and not match.group(2)):
                            self.send_response(416); self.send_header("Content-Range", f"bytes */{size}"); self.end_headers(); return
                        if match.group(1):
                            start = int(match.group(1)); end = int(match.group(2)) if match.group(2) else size - 1
                        else:
                            suffix = int(match.group(2)); start = max(0, size - suffix)
                        if start >= size or end < start:
                            self.send_response(416); self.send_header("Content-Range", f"bytes */{size}"); self.end_headers(); return
                        end = min(end, size - 1); status = 206
                    length = max(0, end - start + 1)
                    with media_path.open("rb") as stream:
                        stream.seek(start); payload = stream.read(length)
                    self.send_response(status)
                    self.send_header("Content-Type", media_type)
                    self.send_header("Content-Length", str(len(payload)))
                    self.send_header("Accept-Ranges", "bytes")
                    if status == 206: self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(payload)
                except (ValueError, OSError) as exc:
                    self._send(404, {"error": str(exc)})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self) -> None:
            if not self._authorized():
                return
            route = urlparse(self.path).path
            try:
                body = self._body()
                if route == "/api/3d-assets/generate":
                    from production.asset_generation_executor import execute_asset_generation
                    result = execute_asset_generation(root, body, approved=body.get("approved") is True)
                    report_dir = _safe_relative(root, "build/3d-asset-generation")
                    report_dir.mkdir(parents=True, exist_ok=True)
                    asset_id = str(body.get("asset", {}).get("asset_id", "candidate"))
                    safe_id = re.sub(r"[^A-Za-z0-9_-]", "-", asset_id)[:64] or "candidate"
                    report_path = report_dir / (safe_id + ".json")
                    report_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
                    result["report_file"] = str(report_path.relative_to(root))
                elif route == "/api/comfyui/inspect/save":
                    server = str(body.get("server", "http://127.0.0.1:8188"))
                    try:
                        report = inspect_comfyui(server)
                    except (ValueError, OSError, RuntimeError) as exc:
                        report = {
                            "status": "inspection_failed",
                            "server": server,
                            "error": str(exc),
                            "runtime_verified": False,
                            "reference_conditioning": None,
                            "limitations": ["Inspection failed before runtime capabilities could be verified."],
                        }
                    report["inspected_at"] = datetime.now(timezone.utc).isoformat()
                    report["generation_started"] = False
                    report["workflow_submitted"] = False
                    report["weights_downloaded"] = False
                    report["nodes_installed"] = False
                    report_path = _safe_relative(root, "build/runtime-inspection/comfyui-runtime-report.json")
                    report_path.parent.mkdir(parents=True, exist_ok=True)
                    report["report_path"] = "build/runtime-inspection/comfyui-runtime-report.json"
                    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                    result = {
                        "status": report["status"],
                        "report_path": report["report_path"],
                        "runtime_verified": report["runtime_verified"],
                        "message": ("Runtime inspection saved." if report["runtime_verified"]
                                    else "Inspection failure report saved; ComfyUI capabilities remain unverified."),
                        "report": report,
                    }
                elif route == "/api/project":
                    result = save_project(root, body)
                elif route == "/api/offline-demo":
                    from production.demo import run_demo
                    report = run_demo(root, root / "build" / "offline-demo")
                    result = {"message": "Offline simulation completed.", "report": report,
                              "report_file": "build/offline-demo/offline_demo_report.md",
                              "json_report_file": "build/offline-demo/offline_demo_report.json"}
                elif route == "/api/approve":
                    result = approve_stage(root, str(body.get("stage_id", "")),
                                           str(body.get("reviewer", "Project owner")),
                                           str(body.get("notes", "")))
                elif route == "/api/run":
                    result = run_project(root, bool(body.get("retry_failed", False)))
                elif route == "/api/regeneration/approve":
                    result = prepare_regeneration(root, str(body.get("asset_id", "")),
                        str(body.get("reviewer", "Project owner")), str(body.get("notes", "")))
                elif route == "/api/media-correction/approve":
                    result = create_media_correction_approval(root, body)
                elif route == "/api/media-correction/execute":
                    result = execute_media_correction(root, str(body.get("approval_file", "")),
                                                       str(body.get("ffmpeg", "ffmpeg")), str(body.get("ffprobe", "ffprobe")))
                elif route == "/api/routed-media-correction/approve":
                    result = prepare_routed_media_correction_approval(root, str(body.get("asset_id", "")), body.get("approval", {}))
                elif route == "/api/image-correction/prepare":
                    result = prepare_image_correction_approval(root, str(body.get("asset_id", "")),
                        str(body.get("reviewer", "")), str(body.get("notes", "")))
                elif route == "/api/video-correction/prepare":
                    result = prepare_video_correction_approval(root, str(body.get("asset_id", "")),
                        str(body.get("reviewer", "")), str(body.get("approval_id", "")),
                        str(body.get("approved_keyframe_file", "")), str(body.get("workflow_template_file", "")),
                        str(body.get("reference_image_filename", "")), str(body.get("revised_prompt", "")))
                elif route == "/api/video-regeneration/approve":
                    result = create_video_regeneration_approval(root, body)
                elif route == "/api/video-regeneration/execute":
                    result = execute_approved_video_regeneration(root,
                        str(body.get("approval_file", "")), str(body.get("server", "http://127.0.0.1:8188")),
                        str(body.get("ffprobe", "ffprobe")), float(body.get("timeout", 1800)),
                        float(body.get("poll_interval", 2)))
                elif route == "/api/technical-image-repair/approve":
                    from quality.technical_file_repair import prepare_technical_image_repair
                    result = prepare_technical_image_repair(root, str(body.get("source_file", "")),
                        str(body.get("output_file", "")), str(body.get("reviewer", "")),
                        str(body.get("approval_id", "")))
                elif route == "/api/technical-image-repair/execute":
                    from quality.technical_file_repair import execute_technical_image_repair
                    result = execute_technical_image_repair(root, str(body.get("approval_file", "")))
                elif route == "/api/manual-review/record":
                    from quality.manual_review import record_manual_review
                    result = record_manual_review(root, str(body.get("plan_file", "build/shot_correction_plan.json")),
                        str(body.get("asset_id", "")), str(body.get("reviewer", "")),
                        str(body.get("decision", "")), str(body.get("notes", "")))
                elif route == "/api/delivery-config":
                    result = save_delivery_config(root, body)
                elif route == "/api/cloud/control/config":
                    from production.cloud_control_plane import save_cloud_config
                    result = save_cloud_config(root, body)
                elif route == "/api/cloud/storage/initialize":
                    from production.cloud_runtime import initialize_persistent_storage
                    result = initialize_persistent_storage(root, confirm=body.get("confirm") is True)
                elif route == "/api/cloud/storage/replicate":
                    from production.storage_replication import replicate_object
                    result = replicate_object(root, str(body.get("object_id", "")),
                                              str(body.get("provider", "")) or None)
                elif route == "/api/cloud/storage/restore":
                    from production.storage_replication import restore_from_verified_replica
                    result = restore_from_verified_replica(root, str(body.get("object_id", "")),
                        str(body.get("provider", "")), str(body.get("destination", "")) or None)
                elif route == "/api/cloud/runpod/volume/verify":
                    from production.runpod_v2 import verify_volume_attachment, RunpodReadOnlyError
                    result = verify_volume_attachment(str(body.get("volume_id", "")))
                elif route == "/api/cloud/jobs/dispatch":
                    from production.cloud_job_dispatch import prepare_remote_dispatch
                    result = prepare_remote_dispatch(root, body)
                elif route == "/api/resources/config":
                    result = save_resource_config(root, body)
                elif route == "/api/resources/scan":
                    result = {"status": "completed", "report": run_resource_scan(root)}
                elif route == "/api/resources/smoke-test":
                    result = run_piper_smoke_test(root, str(body.get("model_path", "")),
                                                  str(body.get("text", "")))
                elif route == "/api/script-writing/continuity/load":
                    from production.story_continuity import load_continuity
                    result = load_continuity(root, str(body.get("project_id", "my-first-film")))
                elif route == "/api/script-writing/continuity/save":
                    from production.story_continuity import save_continuity
                    result = save_continuity(root, str(body.get("project_id", "my-first-film")), body.get("continuity", {}))
                elif route == "/api/script-writing/continuity/check":
                    from production.story_continuity import load_continuity, validate_script_continuity
                    data = body.get("continuity") or load_continuity(root, str(body.get("project_id", "my-first-film")))["continuity"]
                    result = validate_script_continuity(str(body.get("script", "")), data)
                elif route == "/api/script-writing/continuity/record-episode":
                    from production.story_continuity import record_episode
                    result = record_episode(root, str(body.get("project_id", "my-first-film")),
                        str(body.get("episode", "")), str(body.get("summary", "")),
                        body.get("open_threads", []), body.get("closed_threads", []))
                elif route == "/api/script-writing/generate":
                    from production.script_writer import generate_script, save_script_output
                    from production.story_continuity import load_continuity, build_continuity_context
                    project_id = str(body.get("project_id", "my-first-film"))
                    saved_continuity = load_continuity(root, project_id)["continuity"]
                    continuity_context = build_continuity_context(saved_continuity)
                    manual_context = str(body.get("context", ""))
                    has_continuity = any(saved_continuity.get(key) for key in (
                        "series_title", "premise", "world_rules", "continuity_rules",
                        "characters", "relationships", "episode_history",
                        "open_plot_threads", "closed_plot_threads"))
                    merged_context = (manual_context + "\n\n" + continuity_context).strip() if has_continuity else manual_context
                    if len(merged_context) > 30000:
                        raise ValueError("Manual context plus saved continuity memory exceeds the 30,000-character limit. Shorten one of them and retry.")
                    profile_id = str(body.get("profile_id", "")).strip()
                    profile_config = load_project_preset(root, profile_id)["config"] if profile_id else None
                    result = generate_script(
                        str(body.get("task", "idea")), str(body.get("brief", "")),
                        model=str(body.get("model", "qwen2.5:7b")),
                        endpoint=str(body.get("endpoint", "http://127.0.0.1:11434")),
                        genre=str(body.get("genre", "Drama")),
                        format_name=str(body.get("format", "Feature film")),
                        length=str(body.get("length", "Short")),
                        audience=str(body.get("audience", "General")),
                        context=merged_context, production_profile=profile_config)
                    result["continuity_memory_loaded"] = has_continuity
                    saved = save_script_output(root, project_id,
                                               str(body.get("task", "idea")), result)
                    result.update(saved)
                elif route == "/api/script-writing/save":
                    from production.script_writer import save_script_output
                    task = str(body.get("task", "screenplay"))
                    result = save_script_output(root, str(body.get("project_id", "my-first-film")),
                        task, {"content": str(body.get("content", "")), "status": "edited",
                               "engine": "manual_edit", "task": task,
                               "model_inference_performed": False})
                elif route == "/api/script-writing/handoff":
                    from production.scene_to_shot_pipeline import build_scene_to_shot_plan
                    screenplay_text = str(body.get("screenplay_text", "")).strip()
                    if not screenplay_text:
                        raise ValueError("Edit or generate a screenplay before sending it to production.")
                    result = build_scene_to_shot_plan(root, {
                        "project_id": body.get("project_id", "my-first-film"),
                        "title": body.get("title", "Untitled Film"),
                        "screenplay_text": screenplay_text,
                        "visual_style": body.get("visual_style", "balanced_hybrid"),
                        "aspect_ratio": body.get("aspect_ratio", "16:9"),
                        "fps": body.get("fps", 24),
                        "shots_per_scene": body.get("shots_per_scene", 3)})
                    result.pop("package", None)
                elif route == "/api/scene-to-shot/3d-render/prepare":
                    result = prepare_blender_render(root, body)
                elif route == "/api/scene-to-shot/3d-render/execute":
                    result = run_approved_blender_render(root, body)
                elif route == "/api/scene-to-shot/3d-assets/register":
                    result = register_three_d_asset(root, body)
                elif route == "/api/scene-to-shot/3d-manifest":
                    result = build_three_d_scene_manifest(root, body)
                    result.pop("manifest", None)
                elif route == "/api/scene-to-shot/plan":
                    result = build_scene_to_shot_plan(root, body)
                    result.pop("package", None)
                elif route == "/api/changji/import":
                    from production.changji_import_service import import_changji_project
                    result = import_changji_project(root, body)
                elif route == "/api/openvideostudio/import":
                    from production.openvideostudio_import_service import import_openvideostudio_bundle
                    result = import_openvideostudio_bundle(root, body)
                elif route == "/api/openvideostudio/prepare-workers":
                    result = prepare_scene_generation_jobs(root, body)
                elif route == "/api/openvideostudio/prepare-voice-inputs":
                    from production.openvideostudio_voice_bridge import prepare_openvideostudio_voice_inputs
                    result = prepare_openvideostudio_voice_inputs(root, str(body.get("project_id", "")))
                elif route == "/api/scene-to-shot/prepare-jobs":
                    result = prepare_scene_generation_jobs(root, body)
                elif route == "/api/scene-to-shot/review/save":
                    from quality.final_film_review import save_final_film_review
                    result = save_final_film_review(root, str(body.get("project_id", "")),
                        str(body.get("reviewer", "")), body.get("reviews", []), str(body.get("notes", "")),
                        str(body.get("revision_id")) if body.get("revision_id") else None)
                elif route == "/api/scene-to-shot/corrections/build":
                    from quality.final_film_corrections import build_final_film_correction_handoff
                    result = build_final_film_correction_handoff(root, str(body.get("project_id", "")))
                elif route == "/api/scene-to-shot/corrections/prepare":
                    from quality.final_film_corrections import prepare_final_film_correction_jobs
                    result = prepare_final_film_correction_jobs(root, str(body.get("project_id", "")), body)
                elif route == "/api/scene-to-shot/corrections/verify":
                    from quality.final_film_correction_verification import verify_final_film_correction_jobs
                    result = verify_final_film_correction_jobs(root, str(body.get("project_id", "")),
                        str(body.get("ffprobe", "ffprobe")), str(body.get("observations_file", "")))
                elif route == "/api/scene-to-shot/corrections/decisions":
                    from quality.final_film_correction_verification import record_final_film_correction_decisions
                    result = record_final_film_correction_decisions(root, str(body.get("project_id", "")),
                        str(body.get("reviewer", "")), body.get("decisions", []))
                elif route == "/api/scene-to-shot/revisions/prepare":
                    from production.shot_replacement import prepare_shot_replacement_revision
                    result = prepare_shot_replacement_revision(root, str(body.get("project_id", "")),
                        str(body.get("revision_id", "")), str(body.get("reviewer", "")),
                        body.get("accepted_job_ids", []))
                elif route == "/api/scene-to-shot/revisions/approve":
                    from production.shot_replacement import prepare_revision_render_approval
                    result = prepare_revision_render_approval(root, str(body.get("project_id", "")),
                        str(body.get("revision_id", "")), str(body.get("reviewer", "")),
                        str(body.get("approval_id", "")))
                elif route == "/api/scene-to-shot/revisions/render":
                    from production.shot_replacement import render_approved_revision
                    result = render_approved_revision(root, str(body.get("project_id", "")),
                        str(body.get("revision_id", "")), str(body.get("approval_file", "")),
                        str(body.get("reviewer", "")), str(body.get("ffmpeg", "ffmpeg")),
                        str(body.get("ffprobe", "ffprobe")))
                elif route == "/api/audio/readiness":
                    from production.audio_readiness import assess_audio_readiness
                    result = assess_audio_readiness(root,
                        str(body.get("piper_executable", "piper")),
                        str(body.get("voice_catalog_file", "")),
                        str(body.get("moss_python", "")),
                        str(body.get("acestep_server", "http://127.0.0.1:8001")))
                elif route == "/api/scene-to-shot/audio/prepare":
                    from production.audio_package import prepare_audio_package
                    result = prepare_audio_package(root, str(body.get("project_id", "")),
                        str(body.get("catalog_file", "audio/audio_catalog.json")),
                        str(body.get("dialogue_manifest_file", "")) or None)
                elif route == "/api/scene-to-shot/audio/synthesize-dialogue":
                    from production.audio_package import synthesize_dialogue_package
                    result = synthesize_dialogue_package(root, str(body.get("project_id", "")),
                        str(body.get("scenes_file", "build/scenes.json")),
                        str(body.get("voice_cast_file", "build/approved_voice_cast.json")),
                        str(body.get("piper_executable", ".venvs/piper/bin/piper")),
                        str(body.get("output_dir", "")) or None,
                        str(body.get("manifest_file", "")) or None,
                        str(body.get("reviewer", "")), body.get("confirmed") is True)
                elif route == "/api/scene-to-shot/audio/render":
                    from production.audio_package import render_audio_package
                    result = render_audio_package(root, str(body.get("project_id", "")),
                        str(body.get("output_file", "")) or None,
                        str(body.get("ffmpeg", "ffmpeg")),
                        body.get("duck_music", True) is True)
                elif route == "/api/scene-to-shot/audio/generate":
                    from production.audio_package import generate_audio_package
                    result = generate_audio_package(root, str(body.get("project_id", "")),
                        str(body.get("sound_design_plan_file", "")),
                        str(body.get("backend", "mock")),
                        str(body.get("music_backend", "none")),
                        str(body.get("output_dir", "")) or None,
                        str(body.get("acestep_server", "http://127.0.0.1:8001")),
                        int(body["seed"]) if body.get("seed") is not None else None,
                        str(body.get("dialogue_manifest_file", "")) or None)
                elif route == "/api/scene-to-shot/assembly/plan":
                    result = build_scene_assembly_plan(root, body, str(body.get("ffprobe", "ffprobe")))
                elif route == "/api/scene-to-shot/assembly/approve":
                    result = prepare_assembly_approval(root, str(body.get("project_id", "")),
                        str(body.get("reviewer", "")), str(body.get("approval_id", "")))
                elif route == "/api/scene-to-shot/assembly/render":
                    result = render_approved_assembly(root, str(body.get("project_id", "")),
                        str(body.get("approval_file", "")), str(body.get("reviewer", "")),
                        str(body.get("ffmpeg", "ffmpeg")), str(body.get("ffprobe", "ffprobe")))
                elif route == "/api/generation/transfer-shot-references":
                    exported = export_shot_job_manifest(root, "build/shot_keyframe_manifest.json",
                        str(body.get("project_id", "")) or None)
                    manifest = exported["manifest"]
                    if not manifest.get("verified_image_count"):
                        raise ValueError("No locally verified shot images are available to transfer")
                    server = str(body.get("server", "http://127.0.0.1:8188"))
                    result = transfer_references(manifest, server, root / "build/shot_reference_images")
                    map_path = root / "build/shot_reference_map.json"
                    map_path.parent.mkdir(parents=True, exist_ok=True)
                    map_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                    result["output_map"] = "build/shot_reference_map.json"
                elif route == "/api/generation/prepare-shot-video-manifest":
                    result = prepare_shot_video_jobs(root, body)
                elif route == "/api/generation/qc-video-jobs":
                    # Prefer the newly imported Wan 2.1 two-shot manifest. The
                    # SVD XT fallback remains available for earlier projects.
                    wan21_manifest_paths = sorted((root / "build" / "scene-to-shot").glob("*/video_manifest_wan21.json"))
                    svd_manifest_paths = sorted((root / "build" / "scene-to-shot").glob("*/video_manifest_svd_xt.json"))
                    if wan21_manifest_paths:
                        selected_manifest_path = wan21_manifest_paths[0]
                        manifest = json.loads(selected_manifest_path.read_text(encoding="utf-8"))
                        manifest_path_value = selected_manifest_path.relative_to(root).as_posix()
                    elif not svd_manifest_paths:
                        recovered_report = root / "build" / "recovered" / "svd_xt_pilot_report.json"
                        recovered_bundle = root / "build" / "recovered" / "svd_xt_reference_pilot_bundle.zip"
                        if recovered_report.is_file() and recovered_bundle.is_file():
                            project_config_path = root / "studio-project.json"
                            project_config = {}
                            if project_config_path.is_file():
                                try:
                                    project_config = json.loads(project_config_path.read_text(encoding="utf-8"))
                                except (OSError, json.JSONDecodeError):
                                    project_config = {}
                            project_id = str(body.get("project_id") or project_config.get("project_id") or "my-first-film")
                            from production.svd_xt_import import import_svd_xt_result
                            import_svd_xt_result(root, "build/recovered/svd_xt_reference_pilot_bundle.zip",
                                "build/recovered/svd_xt_pilot_report.json", project_id,
                                str(body.get("scene_id") or "scene-001"),
                                str(body.get("shot_id") or "shot-001"))
                            svd_manifest_paths = sorted((root / "build" / "scene-to-shot").glob("*/video_manifest_svd_xt.json"))
                    elif svd_manifest_paths:
                        selected_manifest_path = svd_manifest_paths[0]
                        manifest = json.loads(selected_manifest_path.read_text(encoding="utf-8"))
                        manifest_path_value = selected_manifest_path.relative_to(root).as_posix()
                    else:
                        local_manifest_path = root / "video_manifest_local.json"
                        if local_manifest_path.is_file():
                            manifest = json.loads(local_manifest_path.read_text(encoding="utf-8"))
                            manifest_path_value = "video_manifest_local.json"
                        else:
                            exported = export_video_job_manifest(root, "build/video_manifest.json", str(body.get("project_id", "")) or None)
                            manifest = exported["manifest"]
                            manifest_path_value = exported["output_path"]
                    report = build_video_qc_report(manifest, str(body.get("ffprobe", "ffprobe")), root)
                    report_path = root / "build/video_qc_report.json"
                    report_path.parent.mkdir(parents=True, exist_ok=True)
                    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                    result = {"manifest_path": manifest_path_value, "report_path": "build/video_qc_report.json",
                              "manifest": manifest, "report": report}
                elif route == "/api/generation/localize-video-manifest":
                    manifest_path = _safe_relative(root, str(body.get("manifest_path", "build/video_manifest.json")))
                    if not manifest_path.is_file():
                        raise FileNotFoundError("Video manifest not found; export completed video clips first")
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                    output_dir = _safe_relative(root, str(body.get("output_dir", "build/video_assets")))
                    output_manifest = _safe_relative(root, str(body.get("output_manifest", "build/video_manifest_local.json")))
                    result = localize_video_manifest(manifest, str(body.get("server", "http://127.0.0.1:8188")), output_dir, float(body.get("timeout", 300)))
                    output_manifest.parent.mkdir(parents=True, exist_ok=True)
                    output_manifest.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                    result["output_manifest"] = output_manifest.relative_to(root).as_posix()
                    result["asset_localization"]["output_dir"] = output_dir.relative_to(root).as_posix()
                elif route == "/api/generation/import-latest-svd-xt":
                    result = import_latest_svd_xt_artifact(root, body)
                elif route == "/api/generation/import-svd-xt-upload":
                    encoded = body.get("artifact_base64")
                    if not isinstance(encoded, str) or len(encoded) > 11 * 1024 * 1024:
                        raise ValueError("Upload must be a base64-encoded GitHub evidence ZIP under 8 MB.")
                    try:
                        archive_bytes = base64.b64decode(encoded, validate=True)
                    except Exception as exc:
                        raise ValueError("Artifact upload is not valid base64 data.") from exc
                    if not archive_bytes or len(archive_bytes) > 8 * 1024 * 1024:
                        raise ValueError("Evidence ZIP must be between 1 byte and 8 MB.")
                    required = {"svd_xt_pilot_report.json", "svd_xt_reference_pilot_bundle.zip"}
                    recovered = root / "build" / "recovered"
                    recovered.mkdir(parents=True, exist_ok=True)
                    with zipfile.ZipFile(io.BytesIO(archive_bytes), "r") as archive:
                        found = {}
                        for entry in archive.infolist():
                            name = entry.filename
                            mode = entry.external_attr >> 16
                            if (name.startswith("/") or ".." in Path(name).parts or "\\" in name
                                    or entry.flag_bits & 0x1 or (mode and (mode & 0o170000) == 0o120000)):
                                raise ValueError("Evidence ZIP contains an unsafe, encrypted or linked entry.")
                            if name in required:
                                if name in found or entry.file_size > 8 * 1024 * 1024:
                                    raise ValueError("Evidence ZIP contains duplicate or oversized required files.")
                                found[name] = archive.read(entry)
                    if set(found) != required:
                        raise ValueError("Evidence ZIP must contain both the SVD XT report and video bundle.")
                    report_out = recovered / "svd_xt_pilot_report.json"
                    bundle_out = recovered / "svd_xt_reference_pilot_bundle.zip"
                    if report_out.exists() or bundle_out.exists():
                        raise FileExistsError("A recovered SVD XT upload already exists. Move or rename the previous files before uploading again.")
                    try:
                        with report_out.open("xb") as stream:
                            stream.write(found["svd_xt_pilot_report.json"])
                        with bundle_out.open("xb") as stream:
                            stream.write(found["svd_xt_reference_pilot_bundle.zip"])
                    except Exception:
                        report_out.unlink(missing_ok=True)
                        bundle_out.unlink(missing_ok=True)
                        raise
                    from production.svd_xt_import import import_svd_xt_result
                    result = import_svd_xt_result(root, "build/recovered/svd_xt_reference_pilot_bundle.zip",
                        "build/recovered/svd_xt_pilot_report.json", str(body.get("project_id", "")),
                        str(body.get("scene_id", "")), str(body.get("shot_id", "")))
                elif route == "/api/generation/import-wan21-two-shot-upload":
                    encoded = body.get("artifact_base64")
                    if not isinstance(encoded, str) or len(encoded) > 11 * 1024 * 1024:
                        raise ValueError("Wan 2.1 evidence upload must be a base64-encoded ZIP under 8 MB.")
                    try:
                        archive_bytes = base64.b64decode(encoded, validate=True)
                    except Exception as exc:
                        raise ValueError("Wan 2.1 evidence upload is not valid base64 data.") from exc
                    if not archive_bytes or len(archive_bytes) > 8 * 1024 * 1024:
                        raise ValueError("Wan 2.1 evidence ZIP must be between 1 byte and 8 MB.")
                    required = {"studio_wan21_two_shot_film_report.json", "studio_wan21_two_shot_film_bundle.zip"}
                    found = {}
                    with zipfile.ZipFile(io.BytesIO(archive_bytes), "r") as archive:
                        for entry in archive.infolist():
                            name = entry.filename
                            mode = entry.external_attr >> 16
                            if (name.startswith("/") or ".." in Path(name).parts or "\\" in name
                                    or entry.flag_bits & 0x1 or (mode and (mode & 0o170000) == 0o120000)):
                                raise ValueError("Wan 2.1 evidence ZIP contains an unsafe archive entry.")
                            if name in required:
                                if name in found or entry.file_size > 1024 * 1024 * 1024:
                                    raise ValueError("Wan 2.1 evidence ZIP contains duplicate or oversized evidence.")
                                found[name] = archive.read(entry)
                    if set(found) != required:
                        raise ValueError("Wan 2.1 evidence ZIP must contain the generation report and shot bundle.")
                    recovered = root / "build" / "recovered"
                    recovered.mkdir(parents=True, exist_ok=True)
                    report_out = recovered / "studio_wan21_two_shot_film_report.json"
                    bundle_out = recovered / "studio_wan21_two_shot_film_bundle.zip"
                    if report_out.exists() or bundle_out.exists():
                        raise FileExistsError("A recovered Wan 2.1 evidence upload already exists; refusing to overwrite it.")
                    try:
                        with report_out.open("xb") as stream:
                            stream.write(found["studio_wan21_two_shot_film_report.json"])
                        with bundle_out.open("xb") as stream:
                            stream.write(found["studio_wan21_two_shot_film_bundle.zip"])
                        from production.wan21_two_shot_import import import_wan21_two_shot_result
                        result = import_wan21_two_shot_result(
                            root, "build/recovered/studio_wan21_two_shot_film_bundle.zip",
                            "build/recovered/studio_wan21_two_shot_film_report.json",
                            str(body.get("project_id", "")), str(body.get("scene_id", "scene-001")))
                    except Exception:
                        report_out.unlink(missing_ok=True)
                        bundle_out.unlink(missing_ok=True)
                        raise
                elif route == "/api/generation/import-wan21-two-shot-result":
                    from production.wan21_two_shot_import import import_wan21_two_shot_result
                    result = import_wan21_two_shot_result(
                        root, str(body.get("bundle_file", "")), str(body.get("report_file", "")),
                        str(body.get("project_id", "")), str(body.get("scene_id", "scene-001")))
                elif route == "/api/generation/import-svd-xt-result":
                    from production.svd_xt_import import import_svd_xt_result
                    result = import_svd_xt_result(root,
                        str(body.get("bundle_file", "")), str(body.get("report_file", "")),
                        str(body.get("project_id", "")), str(body.get("scene_id", "")),
                        str(body.get("shot_id", "")))
                elif route == "/api/generation/export-video-manifest":
                    result = export_video_job_manifest(root, str(body.get("output_path", "build/video_manifest.json")), str(body.get("project_id", "")) or None)
                elif route == "/api/generation/export-kaggle-video-batch":
                    result = export_kaggle_video_batch(root, str(body.get("project_id", "")),
                        str(body.get("output_path", "build/kaggle-batch/video-batch.zip")))
                elif route == "/api/generation/export-shot-manifest":
                    result = export_shot_job_manifest(root, str(body.get("output_path", "build/shot_keyframe_manifest.json")), str(body.get("project_id", "")) or None)
                elif route == "/api/generation/prepare-shot-manifest":
                    result = prepare_shot_manifest_jobs(root, body)
                elif route == "/api/generation/upload-reference-image":
                    encoded = body.get("image_base64")
                    filename = str(body.get("filename", "reference.png"))
                    if not isinstance(encoded, str) or len(encoded) > 36 * 1024 * 1024:
                        raise ValueError("Reference image upload must be base64 data no larger than 25 MiB.")
                    try:
                        image_bytes = base64.b64decode(encoded, validate=True)
                    except Exception as exc:
                        raise ValueError("Reference image upload is not valid base64 data.") from exc
                    suffix = Path(filename).suffix.lower()
                    if suffix not in {".png", ".jpg", ".jpeg", ".webp"} or not image_bytes or len(image_bytes) > 25 * 1024 * 1024:
                        raise ValueError("Reference image must be a non-empty PNG/JPG/JPEG/WebP file no larger than 25 MiB.")
                    signatures = {".png": image_bytes.startswith(b"\x89PNG\r\n\x1a\n"),
                                  ".jpg": image_bytes.startswith(b"\xff\xd8\xff"),
                                  ".jpeg": image_bytes.startswith(b"\xff\xd8\xff"),
                                  ".webp": len(image_bytes) >= 12 and image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP"}
                    if not signatures[suffix]:
                        raise ValueError("Reference image bytes do not match the filename extension.")
                    safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(filename).stem).strip("-_")[:48] or "reference"
                    digest = hashlib.sha256(image_bytes).hexdigest()[:12]
                    destination = root / "assets" / "reference_uploads" / f"{safe_stem}-{digest}{suffix}"
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    if not destination.exists():
                        destination.write_bytes(image_bytes)
                    result = {"status": "uploaded", "path": destination.relative_to(root).as_posix(),
                              "size_bytes": len(image_bytes), "message": "Reference image saved inside the Studio project."}
                elif route == "/api/generation/quality-profile":
                    template_rel = str(body.get("workflow_template_path", "")).strip()
                    template_path = _safe_relative(root, template_rel)
                    if not template_path.is_file():
                        raise ValueError("workflow template does not exist")
                    template = json.loads(template_path.read_text(encoding="utf-8"))
                    if not isinstance(template, dict):
                        raise ValueError("workflow template must contain a JSON object")
                    mode = str(body.get("quality_mode", "balanced"))
                    from production.video_quality import get_video_quality_profile
                    generic = get_video_quality_profile(mode)
                    profiles = template.get("quality_profiles")
                    profile = profiles.get(mode, {}) if isinstance(profiles, dict) else {}
                    if not isinstance(profile, dict):
                        raise ValueError("workflow quality profile must be an object")
                    fps = profile.get("fps", profile.get("max_fps", generic["fps"]))
                    width = profile.get("width", profile.get("max_width", generic["width"]))
                    height = profile.get("height", profile.get("max_height", generic["height"]))
                    max_frames = profile.get("max_frames")
                    if not isinstance(fps, int) or fps < 1:
                        raise ValueError("workflow quality profile has an invalid FPS value")
                    if max_frames is not None and (not isinstance(max_frames, int) or max_frames < 1):
                        raise ValueError("workflow quality profile has an invalid frame limit")
                    result = {
                        "workflow_template_path": template_rel,
                        "quality_mode": mode,
                        "width": width,
                        "height": height,
                        "fps": fps,
                        "steps": profile.get("steps", generic["inference_steps"]),
                        "max_frames": max_frames,
                        "max_seconds": max_frames / fps if max_frames is not None else None,
                        "description": profile.get("description", generic["description"]),
                    }
                elif route == "/api/generation/svd-xt-readiness":
                    result = assess_svd_xt_readiness()
                elif route == "/api/generation/prepare":
                    result = prepare_generation_job(root, body)
                elif route == "/api/generation/approve":
                    result = approve_generation_job(root, str(body.get("job_id", "")),
                        str(body.get("reviewer", "")), str(body.get("approval_id", "")))
                elif route == "/api/generation/execute":
                    result = execute_approved_generation_job(root, str(body.get("job_id", "")))
                elif route == "/api/comfyui/image-readiness":
                    result = assess_image_readiness(root, str(body.get("model_path", "")),
                        str(body.get("server", "http://127.0.0.1:8188")))
                elif route == "/api/comfyui/pre-generation-readiness":
                    result = assess_pre_generation_readiness(root, str(body.get("workflow_template_path", "")),
                        str(body.get("server", "http://127.0.0.1:8188")))
                elif route == "/api/comfyui/vace-runtime-preflight":
                    server_url = str(body.get("server", "http://127.0.0.1:8188")).strip()
                    parsed_server = urlparse(server_url)
                    if (parsed_server.scheme != "http" or parsed_server.hostname not in {"127.0.0.1", "localhost", "::1"}
                            or parsed_server.username or parsed_server.password
                            or parsed_server.port not in {None, 8188} or parsed_server.path not in {"", "/"}
                            or parsed_server.query or parsed_server.fragment):
                        raise ValueError("VACE preflight accepts only the local ComfyUI endpoint on 127.0.0.1:8188.")
                    template_rel = str(body.get("workflow_template_path", "workflows/wan2.1_vace_1.3b_control_api.json")).strip()
                    template_path = _safe_relative(root, template_rel)
                    if not template_path.is_file():
                        raise FileNotFoundError("VACE workflow template does not exist inside the Studio project.")
                    template = json.loads(template_path.read_text(encoding="utf-8"))
                    result = inspect_vace_runtime(server_url, template)
                    result["workflow_template_path"] = template_rel
                elif route == "/api/comfyui/recommend-workflow-settings":
                    result = recommend_workflow_settings(root, str(body.get("workflow_template_path", "")))
                elif route == "/api/comfyui/match-workflow-models":
                    result = match_workflow_models(root, str(body.get("workflow_template_path", "")),
                        str(body.get("server", "http://127.0.0.1:8188")))
                elif route == "/api/comfyui/validate-workflow":
                    result = validate_comfyui_workflow(root, str(body.get("workflow_template_path", "")),
                        str(body.get("server", "http://127.0.0.1:8188")))
                elif route == "/api/comfyui/build-workflow-template":
                    result = build_model_workflow_template(root, body)
                elif route == "/api/comfyui/image-smoke-test":
                    result = run_comfyui_image_smoke_test(root, str(body.get("model_path", "")),
                        str(body.get("prompt", "")), str(body.get("server", "http://127.0.0.1:8188")),
                        int(body.get("width", 512)), int(body.get("height", 512)))
                elif route == "/api/comfyui/video-smoke-test":
                    result = run_comfyui_video_smoke_test(root, str(body.get("model_path", "")),
                        str(body.get("workflow_template_path", "")), str(body.get("prompt", "")),
                        str(body.get("server", "http://127.0.0.1:8188")))
                elif route == "/api/delivery/run":
                    result = delivery_controller_snapshot(root, run=True,
                        config_file=str(body.get("config_file", "build/delivery-controller.json")),
                        ffmpeg=str(body.get("ffmpeg", "ffmpeg")),
                        ffprobe=str(body.get("ffprobe", "ffprobe")),
                        plan_only=bool(body.get("plan_only", False)))
                elif route == "/api/release-gate/prepare":
                    result = prepare_release_approval(root, str(body.get("reviewer", "")),
                        str(body.get("approval_id", "")))
                elif route == "/api/release-gate/confirm":
                    result = confirm_release(root, str(body.get("approval_file", "")),
                        str(body.get("reviewer", "")))
                elif route == "/api/release-qc/run":
                    result = release_qc_snapshot(root, run=True,
                        ffprobe=str(body.get("ffprobe", "ffprobe")),
                        ffmpeg=str(body.get("ffmpeg", "ffmpeg")))
                elif route == "/api/diagnostics/run":
                    diagnostics = run_available_diagnostics(root)
                    corrections = build_shot_corrections(root) if (root / "build/visual_review_package.json").is_file() or (root / "visual_review_package.json").is_file() or (root / "video_review_package.json").is_file() else None
                    result = {"diagnostics": diagnostics, "corrections": corrections,
                              "message": diagnostics["message"] + (" " + corrections["message"] if corrections else " Run video review to create correction briefs.")}
                elif route == "/api/shot-repair/execute":
                    # This endpoint is called only by the explicit dashboard confirmation.
                    from production.shot_repair_executor import execute_approved_repairs
                    config_path = _safe_relative(root, "studio-project.json")
                    config = json.loads(config_path.read_text(encoding="utf-8")) if config_path.is_file() else {}
                    output_root = str(config.get("output_dir", "build")).strip() or "build"
                    plan_rel = str(Path(output_root) / "shot_repair_plan.json")
                    plan_file = _safe_relative(root, plan_rel)
                    if not plan_file.is_file():
                        raise ValueError("Build the latest shot repair plan before approving repairs.")
                    plan = json.loads(plan_file.read_text(encoding="utf-8"))
                    fingerprint = str(body.get("repair_plan_fingerprint", ""))
                    if not fingerprint or fingerprint != plan.get("repair_plan_fingerprint"):
                        raise ValueError("The repair plan changed. Reload the dashboard and review the latest plan.")
                    shot_ids = body.get("approved_shot_ids")
                    if not isinstance(shot_ids, list) or not shot_ids or any(not isinstance(x, str) for x in shot_ids):
                        raise ValueError("Select at least one repairable shot.")
                    reviewer = str(body.get("reviewer", "")).strip()
                    if not reviewer:
                        raise ValueError("Reviewer name is required.")
                    approval_id = secrets.token_hex(8)
                    approval_rel = f"approvals/shot-repairs/{approval_id}.json"
                    approval_file = _safe_relative(root, approval_rel)
                    approval_file.parent.mkdir(parents=True, exist_ok=True)
                    approval_file.write_text(json.dumps({
                        "approved": True, "reviewer": reviewer,
                        "approved_at": datetime.now(timezone.utc).isoformat(),
                        "repair_plan_fingerprint": fingerprint,
                        "approved_shot_ids": shot_ids,
                        "approval_source": "studio_dashboard_explicit_user_action"
                    }, indent=2) + chr(10), encoding="utf-8")
                    project_id = str(plan.get("project_id") or config.get("project_id") or "project")
                    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", project_id):
                        raise ValueError("Project ID is not safe for repair output paths.")
                    version_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + secrets.token_hex(3)
                    output_rel = str(Path(output_root) / "shot-repairs" / version_id / "clips")
                    manifest_rel = str(Path(output_root) / "shot-repairs" / version_id / "video_manifest.json")
                    blender_rel = str(Path(output_root) / "three-d" / project_id / "scene_manifest.json")
                    blender_path = _safe_relative(root, blender_rel)
                    backend = str((config.get("backends") or {}).get("video", "comfyui-workflow"))
                    workflow_value = config.get("video_workflow_template")
                    workflow_path = _safe_relative(root, workflow_value) if isinstance(workflow_value, str) and workflow_value else None
                    result = execute_approved_repairs(
                        root, plan_path=Path(plan_rel),
                        approval_path=Path(approval_rel), storyboard_path=Path(output_root) / "storyboard" / "shots.json",
                        resource_plan_path=Path(output_root) / "resource_plan.json",
                        source_manifest_path=Path(output_root) / "video_manifest_local.json",
                        blender_manifest_path=Path(blender_rel) if blender_path.is_file() else None,
                        output_dir=Path(output_rel), replacement_manifest_path=Path(manifest_rel),
                        repair_history_path=Path(output_root) / "shot_repair_history.json",
                        backend=backend, workflow_template=workflow_path,
                    )
                    result.update({"approval_file": approval_rel, "reviewer": reviewer,
                                   "message": "Approved shot repair completed. Original clips and manifest remain preserved."})
                elif route == "/api/shot-corrections/build":
                    result = build_shot_corrections(root)
                elif route == "/api/shot-correction/approve":
                    result = approve_shot_correction(root, str(body.get("asset_id", "")),
                        str(body.get("reviewer", "")), str(body.get("revised_prompt", "")),
                        str(body.get("notes", "")))
                elif route == "/api/regeneration/execute":
                    result = execute_approved_regeneration(root, str(body.get("asset_id", "")),
                        str(body.get("server", "")), str(body.get("checkpoint", "")),
                        int(body.get("steps", 24)), float(body.get("cfg", 7.0)),
                        float(body.get("timeout", 600)))
                else:
                    self._send(404, {"error": "not found"})
                    return
                self._send(200, result)
            except (ValueError, OSError, RuntimeError, zipfile.BadZipFile, json.JSONDecodeError) as exc:
                self._send(400, {"error": str(exc)})

        def log_message(self, fmt: str, *args: Any) -> None:
            print("[studio-ui] " + fmt % args)

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="Open the AI Video Production Studio browser control panel.")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="studio repository/project directory")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--token", default="", help="bearer token; generated automatically for non-loopback hosts")
    args = parser.parse_args()
    token = args.token
    if args.host not in {"127.0.0.1", "localhost", "::1"} and not token:
        token = secrets.token_urlsafe(24)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(args.root.resolve(), token))
    print(f"AI Video Production Studio: http://{args.host}:{args.port}")
    if token:
        print(f"Studio access token: {token}")
    print("Keep this process running while using the browser panel. Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping studio UI.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
