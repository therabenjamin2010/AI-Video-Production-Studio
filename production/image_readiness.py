"""Inspection-only readiness check for local ComfyUI image generation."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from production.smoke_tests import _inventory_model, inspect_comfyui


def assess_image_readiness(root: str | Path, model_path: str,
                           server: str = "http://127.0.0.1:8188") -> dict[str, Any]:
    """Check server, checkpoint inventory and loader selection; never starts inference."""
    project = Path(root).resolve()
    checks: dict[str, Any] = {}
    blockers: list[str] = []
    next_actions: list[str] = []
    try:
        inspection = inspect_comfyui(server)
        checks["server"] = {
            "status": "connected",
            "version": inspection.get("comfyui_version"),
            "devices": inspection.get("devices", []),
            "checkpoint_loader_available": inspection.get("checkpoint_loader_available", False),
        }
        if not inspection.get("checkpoint_loader_available"):
            blockers.append("ComfyUI does not expose CheckpointLoaderSimple.")
            next_actions.append("Enable or repair the standard checkpoint loader in ComfyUI.")
    except (ValueError, OSError, RuntimeError) as exc:
        checks["server"] = {"status": "unavailable", "error": str(exc)}
        blockers.append("The configured ComfyUI server is not reachable.")
        next_actions.append("Start ComfyUI on the same machine as the Studio server, then inspect it again.")

    try:
        model = _inventory_model(project, model_path, {"image_checkpoint", "checkpoint"})
        resolved: Path = model["_resolved_path"]
        checkpoint_root = next((parent for parent in resolved.parents if parent.name.lower() == "checkpoints"), None)
        if checkpoint_root is None:
            raise ValueError("Selected image model must be inside a ComfyUI checkpoints folder.")
        checkpoint_name = resolved.relative_to(checkpoint_root).as_posix()
        checks["model"] = {"status": "found_in_inventory", "path": model_path,
                           "checkpoint_name": checkpoint_name, "size_bytes": resolved.stat().st_size}
        installed = checks.get("server", {}).get("installed_checkpoints", [])
        if checks["server"]["status"] == "connected":
            # Re-read the exact installed list from the inspection result without assuming model compatibility.
            installed = inspection.get("installed_checkpoints", [])
            checks["model"]["advertised_by_comfyui"] = checkpoint_name in installed
            if checkpoint_name not in installed:
                blockers.append("The selected checkpoint is not listed by the connected ComfyUI instance.")
                next_actions.append("Place the checkpoint in ComfyUI/models/checkpoints, refresh ComfyUI, and rescan resources.")
    except (ValueError, OSError, RuntimeError) as exc:
        checks["model"] = {"status": "unavailable", "error": str(exc)}
        blockers.append("The selected checkpoint is missing or not present in the latest resource inventory.")
        next_actions.append("Run a resource scan and select the exact image checkpoint path from its inventory.")

    status = "blocked" if blockers else "ready_for_image_smoke_test"
    if not blockers:
        next_actions.append("Run the explicit short image smoke test; this check has not loaded the model or generated an image.")
    return {
        "status": status, "checks": checks, "blockers": blockers,
        "next_actions": list(dict.fromkeys(next_actions)),
        "generation_started": False, "model_loaded": False, "image_generated": False,
        "limitations": [
            "This check confirms server and checkpoint discovery only; it does not prove the checkpoint can load, fit in VRAM, or produce acceptable images.",
            "A successful image smoke test is still required before production generation.",
        ],
    }
