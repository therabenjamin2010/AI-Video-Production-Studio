"""Create an auditable film delivery manifest with hashes and provenance."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()



STANDARD_DELIVERY_ASSETS = {
    "film_master": ("film-master", "build/final_film.mp4", "video/mp4"),
    "landscape_export": ("landscape-export", "build/exports/landscape_1080p.mp4", "video/mp4"),
    "vertical_export": ("vertical-export", "build/exports/vertical_1080p.mp4", "video/mp4"),
    "square_export": ("square-export", "build/exports/square_1080p.mp4", "video/mp4"),
    "final_audio_mix": ("final-audio-mix", "build/final_audio.wav", "audio/wav"),
    "subtitle_file": ("subtitles", "build/final_film.srt", "application/x-subrip"),
    "provenance_record": ("provenance", "build/provenance.json", "application/json"),
    "qc_report": ("qc-report", "build/qc_report.json", "application/json"),
}


def standard_delivery_assets(base_dir: str | Path = ".",
                             overrides: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Create the conventional release inventory; absent files remain visible as missing."""
    root = Path(base_dir)
    paths = {role: spec[1] for role, spec in STANDARD_DELIVERY_ASSETS.items()}
    for role, path in (overrides or {}).items():
        if role not in paths:
            raise ValueError(f"unknown standard delivery role: {role}")
        if not isinstance(path, str) or not path.strip():
            raise ValueError(f"delivery path for {role} must be a non-empty string")
        paths[role] = path
    return [{"asset_id": spec[0], "role": role, "path": paths[role],
             "media_type": spec[2], "source": "standard production output"}
            for role, spec in STANDARD_DELIVERY_ASSETS.items()]


def build_delivery_manifest(project: dict[str, Any], assets: list[dict[str, Any]],
                            base_dir: str | Path = ".") -> dict[str, Any]:
    if not isinstance(assets, list) or not assets:
        raise ValueError("assets must be a non-empty list")
    root = Path(base_dir).resolve()
    required_roles = project.get("required_roles", [])
    if not isinstance(required_roles, list) or any(not isinstance(role, str) or not role.strip() for role in required_roles):
        raise ValueError("project.required_roles must be a list of non-empty role strings")
    required_roles = list(dict.fromkeys(role.strip() for role in required_roles))
    seen = set()
    records, issues = [], []
    for item in assets:
        if not isinstance(item, dict) or not item.get("asset_id") or not item.get("path"):
            raise ValueError("each delivery asset needs asset_id and path")
        asset_id = str(item["asset_id"])
        if asset_id in seen:
            raise ValueError(f"duplicate asset_id: {asset_id}")
        seen.add(asset_id)
        supplied_path = Path(item["path"])
        candidate = supplied_path if supplied_path.is_absolute() else root / supplied_path
        path = candidate.resolve()
        try:
            path.relative_to(root)
            path_is_safe = True
        except ValueError:
            path_is_safe = False
        record = {"asset_id": asset_id, "role": item.get("role", "unspecified"),
                  "path": str(item["path"]), "path_valid": path_is_safe,
                  "exists": path_is_safe and path.is_file(),
                  "media_type": item.get("media_type"),
                  "license": item.get("license"),
                  "source": item.get("source"),
                  "model": item.get("model")}
        if not path_is_safe:
            issues.append({"asset_id": asset_id, "code": "asset_path_outside_project", "severity": "error"})
        elif path.is_file():
            stat = path.stat()
            record.update({"size_bytes": stat.st_size, "sha256": sha256_file(path)})
            if stat.st_size == 0:
                issues.append({"asset_id": asset_id, "code": "empty_asset", "severity": "error"})
            if not item.get("license"):
                issues.append({"asset_id": asset_id, "code": "license_metadata_missing", "severity": "warning"})
        elif path_is_safe:
            issues.append({"asset_id": asset_id, "code": "asset_file_missing", "severity": "error"})
        records.append(record)
    present_roles = {record["role"] for record in records if record["exists"]}
    missing_required_roles = sorted(set(required_roles) - present_roles)
    for role in missing_required_roles:
        issues.append({"asset_id": None, "role": role,
                       "code": "required_delivery_role_missing", "severity": "error"})
    return {"schema_version": "1.1.0", "engine": "reproducible_delivery_manifest",
            "project": {"project_id": project.get("project_id"),
                        "title": project.get("title"),
                        "version": project.get("version"),
                        "created_at": project.get("created_at"),
                        "required_roles": required_roles},
            "summary": {"asset_count": len(records),
                        "present_count": sum(x["exists"] for x in records),
                        "missing_count": sum(not x["exists"] for x in records),
                        "issue_count": len(issues),
                        "required_role_count": len(required_roles),
                        "missing_required_roles": missing_required_roles},
            "assets": records, "issues": issues,
            "release_status": "blocked" if any(x["severity"] == "error" for x in issues)
                              else ("review" if issues else "ready_for_human_release_approval"),
            "release_approval_performed": False,
            "limitations": ["Hashes establish file integrity, not ownership or license validity.",
                "License and source metadata are supplied by the operator and are not independently verified.",
                "No files are uploaded, published or distributed by this manifest builder."]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build an auditable film delivery manifest.")
    parser.add_argument("input", type=Path, help="JSON with project and assets")
    parser.add_argument("--base-dir", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, default=Path("build/delivery_manifest.json"))
    parser.add_argument("--standard-inventory", action="store_true",
                        help="Inventory conventional master/export/audio/subtitle/provenance/QC paths")
    args = parser.parse_args()
    document = json.loads(args.input.read_text(encoding="utf-8"))
    assets = standard_delivery_assets(args.base_dir) if args.standard_inventory else document.get("assets", [])
    report = build_delivery_manifest(document.get("project", {}), assets, args.base_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Delivery manifest: {report['summary']['present_count']}/{report['summary']['asset_count']} files present; "
          f"release status: {report['release_status']}.")


if __name__ == "__main__":
    main()
