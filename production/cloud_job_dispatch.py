"""Persistent remote-job dispatch planner with an enforced zero-budget lock."""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from production.cloud_control_plane import load_cloud_config


class CloudDispatchBlocked(RuntimeError):
    pass


def prepare_remote_dispatch(root: Path, payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("dispatch payload must be an object")
    project_id = str(payload.get("project_id", "")).strip()
    job_id = str(payload.get("job_id", "")).strip()
    if not project_id or not job_id or len(project_id) > 100 or len(job_id) > 100:
        raise ValueError("project_id and job_id are required")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", project_id + "_" + job_id):
        raise ValueError("project_id and job_id may contain only letters, numbers, dots, underscores and hyphens")
    config = load_cloud_config(root)["config"]
    record = {
        "schema_version": 1, "dispatch_id": uuid.uuid4().hex,
        "project_id": project_id, "job_id": job_id,
        "engine": str(payload.get("engine", "unspecified"))[:80],
        "input_manifest": str(payload.get("input_manifest", ""))[:500],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "state": "waiting_for_budget",
        "provider": config["provider"]["preferred"],
        "execution_submitted": False,
        "reason": "Monthly compute budget is USD 0 and paid GPU execution is disabled.",
        "safety": {"provider_api_called": False, "worker_started": False,
                   "volume_attached": False, "gpu_job_submitted": False},
    }
    target_dir = (root / "build" / "cloud-jobs").resolve()
    if not target_dir.is_relative_to(root.resolve()):
        raise ValueError("cloud job directory escapes Studio root")
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / (record["dispatch_id"] + ".json")
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    temporary.replace(target)
    return {"status": "blocked_by_zero_budget", "job": record,
            "manifest": str(target.relative_to(root)),
            "message": "Remote dispatch request recorded locally. No provider request or GPU execution was performed."}


def dispatch_remote_job(*args: Any, **kwargs: Any) -> None:
    raise CloudDispatchBlocked(
        "Remote GPU dispatch is locked: monthly compute budget is USD 0 and paid execution has not been authorized."
    )
