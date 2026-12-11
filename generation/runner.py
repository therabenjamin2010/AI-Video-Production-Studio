"""Turn visual-reference plans into adapter requests and execution manifests."""
from __future__ import annotations
import argparse
import json
import re
from pathlib import Path
from typing import Any
from generation.image import ImageGenerationAdapter, ImageGenerationRequest
from generation.mock_image import MockImageAdapter
from generation.comfyui import ComfyUIImageAdapter
from generation.consistency import apply_consistency_profile

def _safe_id(value: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", value.lower()).strip("-") or "asset"

def build_image_requests(reference_plan: dict[str, Any], width: int = 1024, height: int = 1024) -> list[ImageGenerationRequest]:
    project_id = reference_plan.get("project_id")
    if not isinstance(project_id, str) or not project_id.strip():
        raise ValueError("reference plan must contain a non-empty project_id")
    assets = reference_plan.get("assets")
    if not isinstance(assets, list):
        raise ValueError("reference plan assets must be a list")
    profiles = reference_plan.get("consistency_profiles", [])
    if not isinstance(profiles, list):
        raise ValueError("consistency_profiles must be a list")
    profile_map = {}
    for profile in profiles:
        if not isinstance(profile, dict) or not isinstance(profile.get("profile_id"), str):
            raise ValueError("each consistency profile must have a profile_id")
        if profile["profile_id"] in profile_map:
            raise ValueError(f"duplicate consistency profile: {profile['profile_id']}")
        profile_map[profile["profile_id"]] = profile
    requests, seen = [], set()
    for asset in assets:
        if not isinstance(asset, dict):
            raise ValueError("each reference asset must be an object")
        asset_id = asset.get("asset_id")
        if not isinstance(asset_id, str) or not asset_id.strip():
            raise ValueError("every reference asset must have an asset_id")
        if asset_id in seen:
            raise ValueError(f"duplicate asset_id: {asset_id}")
        seen.add(asset_id)
        request = ImageGenerationRequest(
            job_id=f"image-{_safe_id(asset_id)}", project_id=project_id, asset_id=asset_id,
            subject_type=asset.get("subject_type", "unknown"), subject_id=asset.get("subject_id", asset_id),
            prompt=asset.get("prompt", ""), negative_prompt=asset.get("negative_prompt", ""),
            width=width, height=height, reference_asset_ids=tuple(asset.get("input_reference_asset_ids", [])),
            reference_image_filename=asset.get("reference_image_filename"),
            reference_strength=asset.get("reference_strength", 0.65), lora_name=asset.get("lora_name"),
            lora_model_strength=asset.get("lora_model_strength", 1.0),
            lora_clip_strength=asset.get("lora_clip_strength", 1.0),
            consistency_profile_id=asset.get("consistency_profile_id"))
        if request.consistency_profile_id:
            profile = profile_map.get(request.consistency_profile_id)
            if profile is None:
                raise ValueError(f"unknown consistency_profile_id: {request.consistency_profile_id}")
            request = apply_consistency_profile(request, profile)
        request.validate()
        requests.append(request)
    return requests

def run_image_generation(reference_plan: dict[str, Any], adapter: ImageGenerationAdapter,
                          width: int = 1024, height: int = 1024) -> dict[str, Any]:
    requests = build_image_requests(reference_plan, width, height)
    results = [adapter.generate(request).to_dict() for request in requests]
    simulated = all(item["status"] == "simulated" for item in results)
    return {"schema_version": "1.0.0", "project_id": reference_plan["project_id"],
        "backend": adapter.name, "request_count": len(requests), "result_count": len(results),
        "execution_mode": "simulation" if simulated else "adapter_execution",
        "requests": [request.to_dict() for request in requests], "results": results,
        "notes": "Mock execution validates requests only; no image files are produced." if simulated
                 else "Inspect adapter results before approving assets."}

def main() -> None:
    parser = argparse.ArgumentParser(description="Execute visual-reference requests with an image adapter.")
    parser.add_argument("reference_plan", type=Path)
    parser.add_argument("--output", type=Path, default=Path("build/generation_manifest.json"))
    parser.add_argument("--backend", choices=("mock", "comfyui"), default="mock")
    parser.add_argument("--width", type=int, default=1024)
    parser.add_argument("--height", type=int, default=1024)
    parser.add_argument("--server", default="http://127.0.0.1:8188")
    parser.add_argument("--checkpoint", default="")
    parser.add_argument("--steps", type=int, default=24)
    parser.add_argument("--cfg", type=float, default=7.0)
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--poll-interval", type=float, default=2.0)
    parser.add_argument("--image-output-dir", type=Path, default=None,
                        help="Optional directory where real ComfyUI images are downloaded")
    args = parser.parse_args()
    plan = json.loads(args.reference_plan.read_text(encoding="utf-8"))
    image_output_dir = args.image_output_dir or Path("build/generated_images")
    adapter: ImageGenerationAdapter = MockImageAdapter() if args.backend == "mock" else ComfyUIImageAdapter(
        server=args.server, checkpoint=args.checkpoint, steps=args.steps, cfg=args.cfg,
        timeout=args.timeout, poll_interval=args.poll_interval,
        output_dir=image_output_dir)
    manifest = run_image_generation(plan, adapter, args.width, args.height)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Processed {manifest['request_count']} image request(s) using {adapter.name}.")

if __name__ == "__main__":
    main()
