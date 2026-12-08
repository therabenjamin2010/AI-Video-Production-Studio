"""Download successful ComfyUI image assets and re-upload them as reusable input references."""
from __future__ import annotations
import argparse
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


def _safe(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", value).strip("-").lower() or "reference"


def _validated_image_extension(payload: bytes) -> str:
    """Reject empty/non-image responses before they enter the asset library."""
    if not payload:
        raise RuntimeError("ComfyUI returned an empty image response")
    if payload.startswith(b"\\x89PNG\\r\\n\\x1a\\n"):
        extension = ".png"
    elif payload.startswith(b"\\xff\\xd8\\xff"):
        extension = ".jpg"
    elif len(payload) >= 12 and payload[:4] == b"RIFF" and payload[8:12] == b"WEBP":
        extension = ".webp"
    else:
        raise RuntimeError("ComfyUI response is not a recognized PNG, JPEG or WebP image")
    try:
        from PIL import Image
        import io
        with Image.open(io.BytesIO(payload)) as image:
            image.verify()
    except ImportError:
        pass
    except Exception as exc:
        raise RuntimeError("ComfyUI returned an image file that failed decoding") from exc
    return extension


def build_reference_records(manifest: dict[str, Any]) -> list[dict[str, str]]:
    requests = {item.get("job_id"): item for item in manifest.get("requests", [])}
    records = []
    for result in manifest.get("results", []):
        if result.get("status") != "succeeded" or not result.get("output_uri"):
            continue
        request = requests.get(result.get("job_id"), {})
        subject_id = request.get("subject_id") or request.get("shot_id") or request.get("asset_id")
        if not subject_id:
            continue
        records.append({"subject_id": str(subject_id), "asset_id": str(request.get("asset_id") or subject_id),
                        "subject_type": str(request.get("subject_type") or "unknown"),
                        "job_id": str(result.get("job_id")), "output_uri": str(result["output_uri"])})
    return records


def transfer_references(manifest: dict[str, Any], server: str, output_dir: Path,
                        timeout: float = 60.0, subfolder: str = "") -> dict[str, Any]:
    server = server.rstrip("/")
    records = build_reference_records(manifest)
    output_dir.mkdir(parents=True, exist_ok=True)
    mapping: dict[str, str] = {}
    transferred = []
    server_parts = urllib.parse.urlsplit(server)
    for item in records:
        uri = urllib.parse.urlsplit(item["output_uri"])
        if (uri.scheme, uri.netloc) != (server_parts.scheme, server_parts.netloc):
            raise ValueError("image output URL must use the configured ComfyUI server origin")
        with urllib.request.urlopen(item["output_uri"], timeout=timeout) as response:
            payload = response.read()
        extension = _validated_image_extension(payload)
        filename = _safe(item["subject_id"]) + extension
        local_path = output_dir / filename
        local_path.write_bytes(payload)
        boundary = "----AIStudioBoundary7MA4YWxkTrZu0gW"
        fields = [
            ("image", filename, "image/" + extension.lstrip("."), payload),
            ("type", None, None, b"input"),
            ("subfolder", None, None, subfolder.encode("utf-8")),
            ("overwrite", None, None, b"true"),
        ]
        if extension == ".jpg":
            fields[0] = ("image", filename, "image/jpeg", payload)
        chunks = []
        for name, field_filename, content_type, value in fields:
            chunks.append(f"--{boundary}\\r\\n".encode())
            disposition = f'Content-Disposition: form-data; name="{name}"'
            if field_filename:
                disposition += f'; filename="{field_filename}"'
            chunks.append((disposition + "\\r\\n").encode())
            if content_type:
                chunks.append((f"Content-Type: {content_type}\\r\\n").encode())
            chunks.append(b"\\r\\n" + value + b"\\r\\n")
        chunks.append(f"--{boundary}--\\r\\n".encode())
        request = urllib.request.Request(server + "/upload/image", data=b"".join(chunks),
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            upload_result = json.loads(response.read().decode("utf-8"))
        returned_name = upload_result.get("name", filename)
        returned_folder = upload_result.get("subfolder", subfolder)
        comfy_filename = f"{returned_folder}/{returned_name}" if returned_folder else returned_name
        if item["subject_id"] in mapping:
            raise ValueError(f"duplicate subject reference: {item['subject_id']}")
        mapping[item["subject_id"]] = comfy_filename
        transferred.append({"subject_id": item["subject_id"], "local_path": str(local_path),
                            "comfyui_filename": comfy_filename, "job_id": item["job_id"],
                            "format": extension.lstrip(".")})
    return {"schema_version": "1.0.0", "project_id": manifest.get("project_id"), "server": server,
            "reference_map": mapping, "transferred_count": len(transferred),
            "assets": transferred,
            "results": [{"asset_id": item["subject_id"], "job_id": item["job_id"],
                         "status": "success", "output_uri": item["local_path"]} for item in transferred],
            "notes": ["Only successful generated images are transferred.",
                      "Image signatures and decoding are checked before local storage or upload.",
                      "Images are uploaded to the configured ComfyUI input folder.",
                      "Human review is required before treating a reference as an approved identity baseline."]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Transfer generated ComfyUI images into reusable input references.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--server", default="http://127.0.0.1:8188")
    parser.add_argument("--output-dir", type=Path, default=Path("build/reference_images"))
    parser.add_argument("--subfolder", default="")
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--output-map", type=Path, default=Path("build/reference_map.json"))
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    result = transfer_references(manifest, args.server, args.output_dir, args.timeout, args.subfolder)
    args.output_map.parent.mkdir(parents=True, exist_ok=True)
    args.output_map.write_text(json.dumps(result, indent=2) + "\\n", encoding="utf-8")
    print(f"Transferred {result['transferred_count']} reusable reference image(s).")


if __name__ == "__main__":
    main()
