"""Human-approved, bounded repair for technical image-file faults.

Only raster images are accepted. Repair writes a new output file; it never
overwrites the source and never invokes a generative model.
"""
from __future__ import annotations
import json
import re
from pathlib import Path
from typing import Any


def _safe(root: Path, value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or not value.strip():
        raise ValueError("media paths must be non-empty and relative")
    resolved = (root / path).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError("media path escapes the project root")
    return resolved


def prepare_technical_image_repair(root: Path, source_file: str, output_file: str,
                                   reviewer: str, approval_id: str) -> dict[str, Any]:
    root = root.resolve()
    source, output = _safe(root, source_file), _safe(root, output_file)
    if not source.is_file():
        raise ValueError("source image does not exist")
    if source == output or output.exists():
        raise ValueError("repair output must be a new path and must not overwrite the source")
    if source.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}:
        raise ValueError("only supported raster image files can be repaired")
    reviewer = reviewer.strip()
    if not reviewer or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", approval_id):
        raise ValueError("a reviewer and safe approval_id are required")
    approval = root / "approvals" / "technical-repairs" / f"{approval_id}.json"
    if approval.exists():
        raise ValueError("approval_id already exists")
    import hashlib
    record = {"approval_id": approval_id, "approved": True, "reviewer": reviewer,
              "approval_kind": "technical_image_repair", "execution_status": "approved_not_executed",
              "source_file": source_file, "output_file": output_file,
              "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
    approval.parent.mkdir(parents=True, exist_ok=True)
    approval.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return {"approval_file": approval.relative_to(root).as_posix(),
            "message": "Technical image repair approved. Source is fingerprinted; no file has been changed."}


def execute_technical_image_repair(root: Path, approval_file: str) -> dict[str, Any]:
    root = root.resolve()
    approval_path = _safe(root, approval_file)
    if not approval_path.is_file():
        raise ValueError("technical repair approval does not exist")
    record = json.loads(approval_path.read_text(encoding="utf-8"))
    if record.get("approved") is not True or record.get("execution_status") != "approved_not_executed":
        raise ValueError("approval is invalid, already used, or already executed")
    source, output = _safe(root, record["source_file"]), _safe(root, record["output_file"])
    if not source.is_file() or output.exists():
        raise ValueError("source is missing or output already exists")
    import hashlib
    if hashlib.sha256(source.read_bytes()).hexdigest() != record.get("source_sha256"):
        raise ValueError("source changed after approval; prepare a fresh approval")
    try:
        from PIL import Image, ImageFile
    except ImportError as exc:
        raise RuntimeError("Pillow is required for technical image repair; install the optional Pillow dependency and retry with a fresh approval") from exc
    # Consume approval before touching the output; a failed attempt cannot be replayed.
    record["execution_status"] = "execution_started"
    approval_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    try:
        ImageFile.LOAD_TRUNCATED_IMAGES = False
        with Image.open(source) as image:
            image.load()
            fmt = image.format
            if fmt not in {"PNG", "JPEG", "WEBP", "BMP", "TIFF"}:
                raise ValueError("unsupported raster format")
            output.parent.mkdir(parents=True, exist_ok=True)
            save_format = "JPEG" if output.suffix.lower() in {".jpg", ".jpeg"} else fmt
            if save_format == "JPEG" and image.mode not in {"RGB", "L"}:
                image = image.convert("RGB")
            image.save(output, format=save_format)
        with Image.open(output) as check:
            check.load()
            dimensions = list(check.size)
        record["execution_status"] = "completed_pending_review"
        record["output_sha256"] = hashlib.sha256(output.read_bytes()).hexdigest()
        record["output_dimensions"] = dimensions
        approval_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        return {"output_file": record["output_file"], "execution_status": record["execution_status"],
                "dimensions": dimensions, "message": "A repaired copy was written. The original remains unchanged; review the output before using it."}
    except Exception as exc:
        record["execution_status"] = "failed_consumed"
        record["error"] = str(exc)
        approval_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        raise
