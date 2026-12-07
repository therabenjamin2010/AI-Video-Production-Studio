"""Persistent human decision records for correction briefs routed to manual review."""
from __future__ import annotations
import json
import re
from pathlib import Path
from typing import Any


def record_manual_review(root: Path, plan_file: str, asset_id: str,
                         reviewer: str, decision: str, notes: str = "") -> dict[str, Any]:
    root = root.resolve()
    plan_path = Path(plan_file)
    if plan_path.is_absolute() or not plan_file.strip():
        raise ValueError("plan path must be relative")
    plan_path = (root / plan_path).resolve()
    if not plan_path.is_relative_to(root) or not plan_path.is_file():
        raise ValueError("review plan is unavailable or outside the project")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    item = next((x for x in plan.get("corrections", []) if x.get("asset_id") == asset_id), None)
    if not item:
        raise ValueError("asset is not present in the correction plan")
    route = item.get("correction_route", {})
    if route.get("action") != "manual_review":
        raise ValueError("asset is not routed to manual review")
    reviewer = reviewer.strip()
    if not reviewer or decision not in {"accept_for_manual_work", "dismiss", "needs_more_evidence"}:
        raise ValueError("reviewer and a supported review decision are required")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", asset_id):
        raise ValueError("asset_id contains unsupported characters")
    folder = root / "reviews" / "manual"
    folder.mkdir(parents=True, exist_ok=True)
    record = {"asset_id": asset_id, "reviewer": reviewer, "decision": decision,
              "notes": notes.strip(), "route": "manual_review",
              "status": "decision_recorded_no_automatic_action",
              "automatic_generation_performed": False,
              "automatic_edit_performed": False}
    path = folder / f"{asset_id}.json"
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"review_file": path.relative_to(root).as_posix(),
            "message": "Manual review decision recorded. No media, prompt, timeline or approval was changed."}
