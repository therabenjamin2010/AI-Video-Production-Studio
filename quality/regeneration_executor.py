"""Execute only explicitly approved, retry-limited shot keyframe regenerations."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from generation.comfyui import ComfyUIImageAdapter
from generation.image import ImageGenerationRequest
from generation.asset_bridge import transfer_references
from quality.visual_qc import inspect_image


def execute_approved_regeneration(root: Path, asset_id: str, server: str,
                                  checkpoint: str, steps: int = 24,
                                  cfg: float = 7.0, timeout: float = 600,
                                  adapter: Any | None = None,
                                  localizer: Any | None = None) -> dict[str, Any]:
    """Execute one approved retry and persist its result; never runs mock inference."""
    if not server.strip() or not checkpoint.strip():
        raise ValueError("a ComfyUI server and installed checkpoint are required")
    approval_path = (root / "build/approved_regeneration_requests.json").resolve()
    if not approval_path.is_relative_to(root.resolve()) or not approval_path.is_file():
        raise ValueError("no approved regeneration request file is available")
    doc = json.loads(approval_path.read_text(encoding="utf-8"))
    if doc.get("automatic_generation_performed") is not False:
        raise ValueError("approved request file failed the human-gated safety check")
    item = next((x for x in doc.get("approved_requests", [])
                 if isinstance(x, dict) and x.get("approval", {}).get("asset_id") == asset_id), None)
    if item is None:
        raise ValueError("asset has no approved regeneration request")
    if item.get("execution_status") != "approved_not_executed":
        raise ValueError("approved retry has already been executed or resolved")
    original = item.get("original_request")
    if not isinstance(original, dict):
        raise ValueError("original generation request is missing")
    required = ("job_id", "project_id", "asset_id", "subject_type", "subject_id", "prompt")
    missing = [key for key in required if not original.get(key)]
    if missing:
        raise ValueError("original request is incomplete: " + ", ".join(missing))
    correction_doc = None
    correction_item = None
    correction_path = (root / "build/approved_shot_corrections.json").resolve()
    if correction_path.is_file():
        correction_doc = json.loads(correction_path.read_text(encoding="utf-8"))
        if correction_doc.get("automatic_generation_performed") is not False:
            raise ValueError("approved shot correction file failed the human-gated safety check")
        correction_item = next((x for x in correction_doc.get("approved_corrections", [])
            if isinstance(x, dict) and x.get("approval", {}).get("asset_id") == asset_id), None)
        if correction_item is not None:
            if correction_item.get("execution_status") != "approved_not_executed":
                raise ValueError("approved shot correction has already been executed or resolved")
            if correction_item.get("original_request") != original:
                raise ValueError("approved shot correction no longer matches the approved original request")
            if not isinstance(correction_item.get("revised_prompt"), str) or not correction_item["revised_prompt"].strip():
                raise ValueError("approved revised prompt is missing")
    request = ImageGenerationRequest(
        job_id=f"retry-{original['job_id']}", project_id=original["project_id"],
        asset_id=original["asset_id"], subject_type=original["subject_type"],
        subject_id=original["subject_id"], prompt=(correction_item["revised_prompt"] if correction_item else original["prompt"]),
        negative_prompt=original.get("negative_prompt", ""),
        width=int(original.get("width", 1024)), height=int(original.get("height", 1024)),
        seed=original.get("seed"),
        reference_asset_ids=tuple(original.get("reference_asset_ids", [])),
        reference_image_filename=original.get("reference_image_filename"),
        reference_strength=float(original.get("reference_strength", 0.65)),
        lora_name=original.get("lora_name"),
        lora_model_strength=float(original.get("lora_model_strength", 1.0)),
        lora_clip_strength=float(original.get("lora_clip_strength", 1.0)),
        consistency_profile_id=original.get("consistency_profile_id"))
    request.validate()
    engine = adapter or ComfyUIImageAdapter(server=server, checkpoint=checkpoint,
                                             steps=steps, cfg=cfg, timeout=timeout)
    if getattr(engine, "name", None) != "comfyui":
        raise ValueError("controlled regeneration requires the real ComfyUI adapter")
    # Consume a human-approved correction before starting inference. A crash or
    # GPU failure must not make the same one-time approval replayable.
    if correction_item is not None:
        correction_item["execution_status"] = "attempt_started"
        correction_item["execution_job_id"] = request.job_id
        correction_path.write_text(json.dumps(correction_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        result = engine.generate(request).to_dict()
    except Exception as exc:
        result = {"job_id": request.job_id, "backend": "comfyui", "status": "failed",
                  "output_uri": None, "message": str(exc)}
    succeeded = result.get("status") in {"succeeded", "success"} and bool(result.get("output_uri"))
    local_path = None
    qc_result = None
    localization_error = None
    # Consume the approved attempt immediately after inference, before any
    # localization/QC work that could fail and otherwise permit accidental replay.
    item["execution_status"] = "generated_localization_pending" if succeeded else "attempt_failed"
    if correction_item is not None:
        correction_item["execution_status"] = "generated_localization_pending" if succeeded else "attempt_failed"
        correction_item["execution_result"] = result
    item["execution_result"] = result
    item["execution_settings"] = {"server": server.rstrip("/"), "checkpoint": checkpoint,
                                  "steps": steps, "cfg": cfg}
    approval_path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if correction_item is not None:
        correction_path.write_text(json.dumps(correction_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if succeeded:
        try:
            bridge_manifest = {"project_id": original["project_id"],
                "requests": [{"job_id": request.job_id, "asset_id": original["asset_id"],
                              "subject_id": original["subject_id"], "subject_type": "shot"}],
                "results": [result]}
            localize = localizer or transfer_references
            bridge = localize(bridge_manifest, server,
                root / "build/regenerated_keyframes", timeout=min(timeout, 120),
                subfolder="ai_video_studio/regenerated")
            if bridge.get("transferred_count") != 1:
                raise RuntimeError("ComfyUI output could not be localized")
            local_path = bridge["assets"][0]["local_path"]
            qc_result = inspect_image(Path(local_path))
            item["execution_status"] = "executed"
            if correction_item is not None:
                correction_item["execution_status"] = "executed"
        except Exception as exc:
            localization_error = str(exc)
            item["execution_status"] = "generated_localization_failed"
            if correction_item is not None:
                correction_item["execution_status"] = "generated_localization_failed"
        item["local_path"] = local_path
        item["technical_qc"] = qc_result
    approval_path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if correction_item is not None:
        correction_path.write_text(json.dumps(correction_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    results_path = root / "build/regeneration_results.json"
    previous = json.loads(results_path.read_text(encoding="utf-8")) if results_path.is_file() else {
        "schema_version": "1.0.0", "project_id": original["project_id"], "results": []}
    previous["results"] = [x for x in previous.get("results", [])
                           if x.get("asset_id") != asset_id] + [{
        "asset_id": asset_id, "subject_id": original["subject_id"],
        "attempt_number": item["approval"].get("attempt_number", 1),
        "prompt_source": "human_approved_shot_correction" if correction_item is not None else "original_approved_request",
        **result, "execution_status": item["execution_status"],
        "local_path": local_path, "technical_qc": qc_result,
        "localization_error": localization_error,
        "review_required": True, "human_review_status": "pending"}]
    results_path.parent.mkdir(parents=True, exist_ok=True)
    results_path.write_text(json.dumps(previous, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if not succeeded:
        raise RuntimeError("The approved ComfyUI attempt failed and has been recorded; it cannot be replayed. " + str(result.get("message", "")))
    if localization_error:
        raise RuntimeError("Image generation succeeded, but localization/QC failed. The attempt is consumed and cannot be replayed: " + localization_error)
    return {"asset_id": asset_id, "execution_status": "executed",
            "result_path": "build/regeneration_results.json",
            "output_uri": result["output_uri"], "local_path": local_path,
            "technical_qc": qc_result,
            "message": "Approved retry generated, localized and technically inspected. Human review is still required."}
