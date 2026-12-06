"""Dependency-light quality checks for generated still images.

This stage inspects local image files only. It does not claim semantic identity,
wardrobe, prop, or style recognition; those require a separately configured
vision model and approved reference assets.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

SUPPORTED = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}

def _issue(code: str, severity: str, message: str) -> dict[str, str]:
    return {"code": code, "severity": severity, "message": message}

def inspect_image(path: Path, min_width: int = 512, min_height: int = 288) -> dict[str, Any]:
    issues: list[dict[str, str]] = []
    result: dict[str, Any] = {"path": str(path), "status": "inspected", "issues": issues}
    if path.suffix.lower() not in SUPPORTED:
        issues.append(_issue("unsupported_format", "error", "File extension is not a supported still-image format."))
        result["status"] = "failed"
        return result
    if not path.is_file():
        issues.append(_issue("file_missing", "error", "Image file does not exist or is not a regular file."))
        result["status"] = "failed"
        return result
    data = path.read_bytes()
    result["file_size_bytes"] = len(data)
    result["sha256"] = hashlib.sha256(data).hexdigest()
    if not data:
        issues.append(_issue("empty_file", "error", "Image file is empty."))
        result["status"] = "failed"
        return result
    try:
        from PIL import Image, ImageStat
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            image.load()
            width, height = image.size
            result.update({"width": width, "height": height, "format": image.format,
                           "mode": image.mode, "aspect_ratio": round(width / height, 4)})
            if width < min_width or height < min_height:
                issues.append(_issue("low_resolution", "warning",
                    f"Image is {width}x{height}; recommended minimum is {min_width}x{min_height}."))
            if width / height < 0.5 or width / height > 2.4:
                issues.append(_issue("unusual_aspect_ratio", "warning", "Aspect ratio is outside the broad 0.5–2.4 review range."))
            sample = image.convert("RGB").resize((64, 64))
            stats = ImageStat.Stat(sample)
            variance = sum(stats.var) / 3
            result["mean_channel_variance"] = round(variance, 3)
            if variance < 2.0:
                issues.append(_issue("near_blank_image", "warning", "Very low pixel variation; image may be blank or nearly uniform."))
    except ImportError:
        issues.append(_issue("pillow_unavailable", "warning", "Install Pillow to enable image decoding, dimensions and blank-image checks."))
    except Exception as exc:
        issues.append(_issue("image_decode_failed", "error", f"Image could not be decoded: {type(exc).__name__}."))
        result["status"] = "failed"
    if result["status"] != "failed" and any(x["severity"] == "error" for x in issues):
        result["status"] = "failed"
    elif result["status"] != "failed" and issues:
        result["status"] = "review"
    return result

def build_visual_qc_report(manifest: dict[str, Any], base_dir: str | Path = ".",
                           min_width: int = 512, min_height: int = 288) -> dict[str, Any]:
    if not isinstance(manifest, dict) or not isinstance(manifest.get("results"), list):
        raise ValueError("generation manifest must contain a results list")
    root = Path(base_dir)
    records, seen_hashes = [], {}
    for item in manifest["results"]:
        if not isinstance(item, dict):
            raise ValueError("each generation result must be an object")
        asset_id = item.get("asset_id") or item.get("job_id") or f"asset-{len(records)+1}"
        status = item.get("status")
        uri = item.get("output_uri")
        if status == "simulated":
            records.append({"asset_id": asset_id, "status": "not_inspected",
                            "issues": [_issue("simulated_output", "warning", "Mock output has no real image to inspect.")]})
            continue
        if status != "success" or not uri:
            records.append({"asset_id": asset_id, "status": "not_inspected",
                            "issues": [_issue("generation_not_successful", "error", "No successful image output is available.")]})
            continue
        if str(uri).startswith(("http://", "https://")):
            records.append({"asset_id": asset_id, "status": "not_inspected",
                            "output_uri": uri,
                            "issues": [_issue("remote_asset_not_downloaded", "warning", "Remote output must be downloaded to a local file before inspection.")]})
            continue
        path = Path(uri)
        if not path.is_absolute():
            path = root / path
        inspected = inspect_image(path, min_width, min_height)
        inspected["asset_id"] = asset_id
        if inspected.get("sha256"):
            prior = seen_hashes.get(inspected["sha256"])
            if prior:
                inspected["issues"].append(_issue("exact_duplicate", "warning", f"Byte-identical to asset {prior}."))
                if inspected["status"] == "inspected":
                    inspected["status"] = "review"
            else:
                seen_hashes[inspected["sha256"]] = asset_id
        records.append(inspected)
    errors = sum(i["severity"] == "error" for r in records for i in r.get("issues", []))
    warnings = sum(i["severity"] == "warning" for r in records for i in r.get("issues", []))
    inspected_count = sum(r["status"] in ("inspected", "review", "failed") for r in records)
    return {"schema_version": "1.0.0", "project_id": manifest.get("project_id"),
            "engine": "local_file_integrity_and_image_quality",
            "semantic_visual_analysis_performed": False,
            "summary": {"asset_count": len(records), "inspected_count": inspected_count,
                        "error_count": errors, "warning_count": warnings,
                        "ready_for_human_review": errors == 0 and all(r["status"] != "not_inspected" for r in records)},
            "assets": records,
            "limitations": ["No face or character identity recognition.",
                "No wardrobe, prop, environment, composition or style semantic comparison.",
                "No aesthetic or cinematic-quality judgement.",
                "Remote URLs are not downloaded; only local files are inspected."]}

def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect generated still-image files for basic quality issues.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--base-dir", type=Path, default=Path("."))
    parser.add_argument("--min-width", type=int, default=512)
    parser.add_argument("--min-height", type=int, default=288)
    parser.add_argument("--output", type=Path, default=Path("build/visual_qc_report.json"))
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    report = build_visual_qc_report(manifest, args.base_dir, args.min_width, args.min_height)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Inspected {report['summary']['inspected_count']}/{report['summary']['asset_count']} assets; "
          f"{report['summary']['error_count']} errors, {report['summary']['warning_count']} warnings.")

if __name__ == "__main__":
    main()
