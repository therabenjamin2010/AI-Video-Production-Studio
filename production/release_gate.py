"""Explicit, one-use human release approval bound to current delivery and QC files."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _inside(root: Path, value: str) -> Path:
    supplied = Path(value)
    candidate = supplied if supplied.is_absolute() else root / supplied
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"path escapes project root: {value}")
    return resolved


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def evaluate_release_readiness(root: str | Path = ".",
                               manifest_file: str = "build/delivery_manifest.json",
                               qc_file: str = "build/qc_report.json") -> dict[str, Any]:
    """Require a clean, current manifest and a passed technical QC report."""
    base = Path(root).resolve()
    blockers: list[str] = []
    try:
        manifest_path = _inside(base, manifest_file)
        qc_path = _inside(base, qc_file)
    except ValueError as exc:
        return {"ready": False, "status": "blocked", "blockers": [str(exc)]}
    if not manifest_path.is_file():
        blockers.append("delivery_manifest_missing")
        manifest = None
    else:
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if not isinstance(manifest, dict):
                raise ValueError("manifest must be a JSON object")
        except (OSError, json.JSONDecodeError, ValueError):
            manifest = None
            blockers.append("delivery_manifest_invalid")
    if manifest is not None:
        if manifest.get("release_status") != "ready_for_human_release_approval":
            blockers.append("delivery_manifest_not_ready")
        summary = manifest.get("summary", {})
        if not isinstance(summary, dict):
            blockers.append("delivery_manifest_summary_invalid")
            summary = {}
        if summary.get("missing_required_roles") or summary.get("missing_count", 0):
            blockers.append("required_delivery_assets_missing")
        issues = manifest.get("issues", [])
        if not isinstance(issues, list):
            blockers.append("delivery_manifest_issues_invalid")
            issues = []
        if any(issue.get("severity") == "error" for issue in issues
               if isinstance(issue, dict)):
            blockers.append("delivery_manifest_has_errors")
        project_data = manifest.get("project", {})
        if not isinstance(project_data, dict):
            blockers.append("delivery_manifest_project_invalid")
            project_data = {}
            manifest["project"] = project_data
        assets = manifest.get("assets", [])
        if not isinstance(assets, list):
            blockers.append("delivery_manifest_assets_invalid")
        else:
            roles = set()
            for asset in assets:
                if not isinstance(asset, dict):
                    blockers.append("delivery_asset_record_invalid")
                    continue
                role = asset.get("role")
                if role:
                    roles.add(role)
                if asset.get("path_valid") is not True or asset.get("exists") is not True:
                    blockers.append(f"delivery_asset_unavailable:{asset.get('asset_id', 'unknown')}")
                    continue
                try:
                    asset_path = _inside(base, str(asset.get("path", "")))
                    if not asset_path.is_file():
                        blockers.append(f"delivery_asset_missing:{asset.get('asset_id', 'unknown')}")
                    else:
                        expected_hash = asset.get("sha256")
                        if not isinstance(expected_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
                            blockers.append(f"delivery_asset_hash_missing_or_invalid:{asset.get('asset_id', 'unknown')}")
                        elif _hash(asset_path) != expected_hash:
                            blockers.append(f"delivery_asset_hash_changed:{asset.get('asset_id', 'unknown')}")
                except (ValueError, OSError):
                    blockers.append(f"delivery_asset_path_invalid:{asset.get('asset_id', 'unknown')}")
            required = manifest.get("project", {}).get("required_roles", [])
            if isinstance(required, list):
                for role in required:
                    if role not in roles:
                        blockers.append(f"required_role_not_in_manifest:{role}")
    if not qc_path.is_file():
        blockers.append("release_qc_report_missing")
        qc = None
    else:
        try:
            qc = json.loads(qc_path.read_text(encoding="utf-8"))
            if not isinstance(qc, dict):
                raise ValueError("QC report must be a JSON object")
        except (OSError, json.JSONDecodeError, ValueError):
            qc = None
            blockers.append("release_qc_report_invalid")
    assembly_quality_path = None
    assembly_quality_hash = None
    final_film_review = None
    if manifest is not None:
        project_id = manifest.get("project", {}).get("project_id")
        revision_id = manifest.get("project", {}).get("assembly_revision_id")
        if isinstance(project_id, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", project_id):
            if revision_id is not None and (not isinstance(revision_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", revision_id)):
                blockers.append("assembly_revision_id_invalid")
                revision_id = None
            revision_folder = f"build/scene-to-shot/{project_id}"
            if revision_id:
                revision_folder += f"/assembly-revisions/{revision_id}"
            candidate = _inside(base, revision_folder + "/assembly-quality-report.json")
            assembled_film = _inside(base, revision_folder + "/final_film.mp4")
            if candidate.exists() or assembled_film.exists() or revision_id:
                assembly_quality_path = candidate
                if revision_id:
                    selected_master = f"{revision_folder}/final_film.mp4"
                    master_records = [a for a in manifest.get("assets", [])
                                      if isinstance(a, dict) and a.get("role") == "film_master"]
                    if not assembled_film.is_file():
                        blockers.append("selected_assembly_revision_film_missing")
                    if not any(a.get("path") == selected_master for a in master_records):
                        blockers.append("delivery_manifest_not_pointing_to_selected_revision")
                if not candidate.is_file():
                    blockers.append("assembly_quality_report_missing")
                else:
                    try:
                        assembly_quality = json.loads(candidate.read_text(encoding="utf-8"))
                        if not isinstance(assembly_quality, dict):
                            raise ValueError("assembly quality report must be an object")
                        if assembly_quality.get("status") != "passed":
                            blockers.append("assembly_quality_not_passed")
                        assembly_quality_hash = _hash(candidate)
                    except (OSError, json.JSONDecodeError, ValueError):
                        blockers.append("assembly_quality_report_invalid")
                from quality.final_film_review import validate_final_film_review
                final_film_review = validate_final_film_review(base, project_id, revision_id)
                if not final_film_review.get("ready"):
                    blockers.append(final_film_review.get("blocker", "final_film_review_not_approved"))
    if qc is not None and qc.get("release_qc_status") != "passed":
        blockers.append("release_qc_not_passed")
    return {
        "ready": not blockers,
        "status": "ready_for_human_approval" if not blockers else "blocked",
        "blockers": list(dict.fromkeys(blockers)),
        "manifest_sha256": _hash(manifest_path) if manifest_path.is_file() else None,
        "qc_report_sha256": _hash(qc_path) if qc_path.is_file() else None,
        "assembly_revision_id": manifest.get("project", {}).get("assembly_revision_id") if manifest else None,
        "assembly_quality_file": str(assembly_quality_path.relative_to(base)) if assembly_quality_path else None,
        "assembly_quality_sha256": assembly_quality_hash,
        "final_film_review_file": final_film_review.get("report_file") if final_film_review and final_film_review.get("ready") else None,
        "final_film_review_sha256": final_film_review.get("report_sha256") if final_film_review and final_film_review.get("ready") else None,
        "manifest_file": str(manifest_path.relative_to(base)) if manifest_path.is_relative_to(base) else None,
        "qc_report_file": str(qc_path.relative_to(base)) if qc_path.is_relative_to(base) else None,
    }


def prepare_release_approval(root: str | Path, reviewer: str, approval_id: str,
                             manifest_file: str = "build/delivery_manifest.json",
                             qc_file: str = "build/qc_report.json") -> dict[str, Any]:
    base = Path(root).resolve()
    reviewer = str(reviewer).strip()
    approval_id = str(approval_id).strip()
    if not reviewer:
        raise ValueError("a named human reviewer is required")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", approval_id):
        raise ValueError("approval_id must be 1-64 safe letters, numbers, underscores or hyphens")
    readiness = evaluate_release_readiness(base, manifest_file, qc_file)
    if not readiness["ready"]:
        raise ValueError("release is not ready: " + ", ".join(readiness["blockers"]))
    approval_path = _inside(base, f"approvals/releases/{approval_id}.json")
    if approval_path.exists():
        raise ValueError("approval_id already exists; use a new ID after a fresh review")
    record = {
        "schema_version": "1.0.0", "approval_id": approval_id,
        "approval_kind": "explicit_final_release", "approved": True,
        "reviewer": reviewer, "approved_at": datetime.now(timezone.utc).isoformat(),
        "execution_status": "approved_not_confirmed",
        "manifest_file": readiness["manifest_file"], "qc_report_file": readiness["qc_report_file"],
        "manifest_sha256": readiness["manifest_sha256"],
        "qc_report_sha256": readiness["qc_report_sha256"],
        "assembly_revision_id": readiness.get("assembly_revision_id"),
        "assembly_quality_file": readiness["assembly_quality_file"],
        "assembly_quality_sha256": readiness["assembly_quality_sha256"],
        "final_film_review_file": readiness["final_film_review_file"],
        "final_film_review_sha256": readiness["final_film_review_sha256"],
        "note": "Approval authorizes recording release readiness only; it does not publish or distribute media.",
    }
    approval_path.parent.mkdir(parents=True, exist_ok=True)
    approval_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return {"approval_file": str(approval_path.relative_to(base)),
            "status": record["execution_status"], "reviewer": reviewer,
            "message": "Human release approval prepared. Confirm separately to consume this one-use approval and write the release record."}


def confirm_release(root: str | Path, approval_file: str, reviewer: str) -> dict[str, Any]:
    """Consume an approval before writing a release record; never publishes media."""
    base = Path(root).resolve()
    approval_path = _inside(base, approval_file)
    reviewer = str(reviewer).strip()
    if not reviewer:
        raise ValueError("the confirming reviewer name is required")
    if not approval_path.is_file():
        raise ValueError("release approval file does not exist or was already consumed")
    record = json.loads(approval_path.read_text(encoding="utf-8"))
    if record.get("approval_kind") != "explicit_final_release" or record.get("approved") is not True:
        raise ValueError("file is not a valid explicit release approval")
    if record.get("execution_status") != "approved_not_confirmed":
        raise ValueError("release approval has already been consumed")
    if reviewer.casefold() != str(record.get("reviewer", "")).casefold():
        raise ValueError("confirming reviewer must match the named approving reviewer")
    readiness = evaluate_release_readiness(base, record["manifest_file"], record["qc_report_file"])
    if (readiness["manifest_sha256"] != record.get("manifest_sha256") or
            readiness["qc_report_sha256"] != record.get("qc_report_sha256") or
            readiness["assembly_quality_sha256"] != record.get("assembly_quality_sha256") or
            readiness.get("assembly_revision_id") != record.get("assembly_revision_id") or
            readiness["final_film_review_sha256"] != record.get("final_film_review_sha256")):
        raise ValueError("delivery, QC, assembly or final-film review changed after approval; prepare a fresh approval")
    if not readiness["ready"]:
        raise ValueError("release readiness changed: " + ", ".join(readiness["blockers"]))
    consumed_dir = _inside(base, "approvals/releases/consumed")
    consumed_dir.mkdir(parents=True, exist_ok=True)
    consumed_path = consumed_dir / (approval_path.stem + ".json")
    if consumed_path.exists():
        raise ValueError("approval has already been consumed")
    # Rename is the one-use consumption step and happens before the release record is created.
    approval_path.replace(consumed_path)
    record.update({"execution_status": "confirmed", "confirmed_by": reviewer,
                   "confirmed_at": datetime.now(timezone.utc).isoformat(),
                   "release_status": "human_approved_ready",
                   "publishing_performed": False})
    release_path = _inside(base, "build/release_record.json")
    release_path.parent.mkdir(parents=True, exist_ok=True)
    release_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return {"status": "human_approved_ready", "release_record": "build/release_record.json",
            "consumed_approval": str(consumed_path.relative_to(base)),
            "message": "Release approval confirmed and recorded. No media was uploaded, published or distributed."}


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the final release gate.")
    parser.add_argument("--base-dir", type=Path, default=Path("."))
    args = parser.parse_args()
    result = evaluate_release_readiness(args.base_dir)
    print(json.dumps(result, indent=2))
    if not result["ready"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
