"""Download generated ComfyUI video clips into project-local storage."""
from __future__ import annotations
import argparse
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


def _safe(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", value).strip("-").lower() or "clip"


def localize_video_manifest(manifest: dict[str, Any], server: str, output_dir: Path,
                            timeout: float = 300.0) -> dict[str, Any]:
    server = server.rstrip("/")
    server_parts = urllib.parse.urlsplit(server)
    output_dir.mkdir(parents=True, exist_ok=True)
    results = []
    assets = []
    for original in manifest.get("results", []):
        item = dict(original)
        if item.get("status") == "succeeded" and item.get("output_uri"):
            uri = str(item["output_uri"])
            parsed = urllib.parse.urlsplit(uri)
            if parsed.scheme in {"http", "https"}:
                if (parsed.scheme, parsed.netloc) != (server_parts.scheme, server_parts.netloc):
                    raise ValueError("video output URL must use the configured ComfyUI server origin")
                query = urllib.parse.parse_qs(parsed.query)
                source_name = query.get("filename", [""])[0]
                suffix = Path(source_name).suffix.lower()
                if suffix not in {".mp4", ".webm", ".mov", ".mkv", ".gif"}:
                    suffix = ".mp4"
                target = output_dir / (_safe(item.get("job_id", "clip")) + suffix)
                with urllib.request.urlopen(uri, timeout=timeout) as response:
                    payload = response.read()
                if not payload:
                    raise RuntimeError(f"empty video response for {item.get('job_id')}")
                target.write_bytes(payload)
                item["source_uri"] = uri
                item["output_uri"] = str(target)
                item["downloaded_locally"] = True
                assets.append({"job_id": item.get("job_id"), "path": str(target),
                               "source_uri": uri, "size_bytes": len(payload)})
            else:
                local = Path(uri)
                if not local.is_file():
                    raise FileNotFoundError(f"video output is neither a local file nor HTTP URL: {uri}")
                item["downloaded_locally"] = True
                assets.append({"job_id": item.get("job_id"), "path": str(local),
                               "source_uri": None, "size_bytes": local.stat().st_size})
        results.append(item)
    output = dict(manifest)
    output["results"] = results
    output["asset_localization"] = {"server": server, "downloaded_count": len(assets),
                                    "assets": assets}
    output["notes"] = list(output.get("notes", [])) + [
        "Successful remote clips are downloaded to local project storage for reliable QC and FFmpeg assembly."
    ]
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description="Download ComfyUI video outputs to local project storage.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--server", default="http://127.0.0.1:8188")
    parser.add_argument("--output-dir", type=Path, default=Path("build/video_assets"))
    parser.add_argument("--output-manifest", type=Path, default=Path("build/video_manifest_local.json"))
    parser.add_argument("--timeout", type=float, default=300)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    result = localize_video_manifest(manifest, args.server, args.output_dir, args.timeout)
    args.output_manifest.parent.mkdir(parents=True, exist_ok=True)
    args.output_manifest.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Localized {result['asset_localization']['downloaded_count']} video asset(s).")


if __name__ == "__main__":
    main()
