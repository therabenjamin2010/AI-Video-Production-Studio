"""Human-approved, retry-limited visual regeneration request preparation."""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any

def prepare_regeneration(root: Path, asset_id: str, reviewer: str, notes: str,
                         review_path: str = "build/visual_review_package.json",
                         output_path: str = "build/approved_regeneration_requests.json") -> dict[str, Any]:
    review_file = (root / review_path).resolve()
    if not review_file.is_relative_to(root.resolve()) or not review_file.is_file():
        raise ValueError("visual review package is unavailable")
    review = json.loads(review_file.read_text(encoding="utf-8"))
    if review.get("automatic_regeneration_performed") is not False:
        raise ValueError("review package does not satisfy the human-gated policy")
    entry = next((x for x in review.get("regeneration_queue", [])
                  if x.get("asset_id") == asset_id), None)
    if entry is None:
        raise ValueError("asset is not present in the regeneration queue")
    if entry.get("status") != "queued_for_human_approval":
        raise ValueError("asset is not eligible for approval or has reached its retry limit")
    if int(entry.get("attempts_remaining", 0)) < 1:
        raise ValueError("no regeneration attempts remain")
    request = entry.get("regeneration_request")
    if not isinstance(request, dict):
        raise ValueError("original generation request is missing; cannot preserve settings")
    if request.get("subject_type") != "shot":
        raise ValueError("this controlled retry currently supports shot keyframes only")
    if not request.get("prompt"):
        raise ValueError("original generation prompt is missing")
    output = (root / output_path).resolve()
    if not output.is_relative_to(root.resolve()):
        raise ValueError("regeneration output path escapes the studio directory")
    prior = {}
    if output.is_file():
        prior_doc = json.loads(output.read_text(encoding="utf-8"))
        prior = {x.get("approval", {}).get("asset_id"): x for x in prior_doc.get("approved_requests", []) if isinstance(x, dict) and isinstance(x.get("approval"), dict)}
    if asset_id in prior:
        raise ValueError("this asset already has an approved retry request; run or resolve it before approving another")
    approval = {"asset_id": asset_id, "approved": True,
                "reviewer": reviewer.strip() or "Project owner",
                "notes": notes.strip(), "attempt_number": int(entry.get("attempts_used", 0)) + 1,
                "attempts_remaining_after_this": int(entry.get("attempts_remaining", 0)) - 1}
    item = {"approval": approval, "original_request": request,
            "preserved_fields": ["prompt", "negative_prompt", "width", "height", "seed",
                                 "reference_asset_ids", "reference_image_filename",
                                 "reference_strength", "lora_name", "lora_model_strength",
                                 "lora_clip_strength", "consistency_profile_id"],
            "execution_status": "approved_not_executed"}
    doc = {"schema_version": "1.0.0", "human_approval_required": True,
           "automatic_generation_performed": False,
           "approved_requests": list(prior.values()) + [item]}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"asset_id": asset_id, "approval": approval, "output_path": output_path,
            "message": "Retry approved and safely prepared. No generation has been executed."}
