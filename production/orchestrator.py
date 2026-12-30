"""Dependency-aware production workflow planning and safe stage execution."""
from __future__ import annotations
import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validated_project_path(root: Path, value: str, field: str, allow_absolute: bool = False) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty relative path")
    candidate = Path(value)
    if candidate.is_absolute():
        if not allow_absolute:
            raise ValueError(f"{field} must be relative to the project root")
        return candidate.resolve()
    resolved = (root.resolve() / candidate).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"{field} escapes the project root")
    return resolved


def _approval_fingerprints(root: Path, inputs: list[str]) -> dict[str, str] | None:
    fingerprints: dict[str, str] = {}
    for value in inputs:
        path = _validated_project_path(root, value, "approval_fingerprint_input", allow_absolute=True)
        if not path.is_file():
            return None
        fingerprints[value] = hashlib.sha256(path.read_bytes()).hexdigest()
    return fingerprints


def _approval_is_valid(root: Path, approval_file: str, fingerprint_inputs: list[str] | None = None) -> bool:
    path = _validated_project_path(root, approval_file, "approval_file", allow_absolute=True)
    if not path.is_file():
        return False
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(record, dict) or record.get("approved") is not True:
        return False
    if fingerprint_inputs:
        current = _approval_fingerprints(root, fingerprint_inputs)
        return current is not None and record.get("input_fingerprints") == current
    return True


def load_config(path: Path) -> dict[str, Any]:
    config = json.loads(path.read_text(encoding="utf-8"))
    stages = config.get("stages")
    if not isinstance(stages, list) or not stages:
        raise ValueError("config must contain a non-empty stages list")
    ids = [s.get("id") for s in stages]
    if any(not isinstance(x, str) or not x.strip() for x in ids) or len(set(ids)) != len(ids):
        raise ValueError("stage IDs must be non-empty and unique")
    known = set(ids)
    for stage in stages:
        if not isinstance(stage.get("depends_on", []), list):
            raise ValueError(f"{stage['id']}: depends_on must be a list")
        if not isinstance(stage.get("inputs", []), list) or not isinstance(stage.get("outputs", []), list):
            raise ValueError(f"{stage['id']}: inputs and outputs must be lists")
        timeout_seconds = stage.get("timeout_seconds", 1800)
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int) or not 1 <= timeout_seconds <= 86400:
            raise ValueError(f"{stage['id']}: timeout_seconds must be an integer from 1 to 86400")
        cmd = stage.get("command")
        if cmd is not None and (not isinstance(cmd, list) or not cmd or not all(isinstance(x, str) for x in cmd)):
            raise ValueError(f"{stage['id']}: command must be a non-empty argv list")
        unknown = set(stage.get("depends_on", [])) - known
        if unknown:
            raise ValueError(f"{stage['id']}: unknown dependencies: {sorted(unknown)}")
        for field in ("inputs", "outputs"):
            for value in stage.get(field, []):
                _validated_project_path(path.parent, value, f"{stage['id']}.{field}")
        approval = stage.get("approval_file")
        if approval is not None:
            _validated_project_path(path.parent, approval, f"{stage['id']}.approval_file")
        fingerprint_inputs = stage.get("approval_fingerprint_inputs", [])
        if not isinstance(fingerprint_inputs, list) or not all(isinstance(value, str) for value in fingerprint_inputs):
            raise ValueError(f"{stage['id']}: approval_fingerprint_inputs must be a list of paths")
        if fingerprint_inputs and approval is None:
            raise ValueError(f"{stage['id']}: approval_fingerprint_inputs requires approval_file")
        for value in fingerprint_inputs:
            _validated_project_path(path.parent, value, f"{stage['id']}.approval_fingerprint_input")
    _assert_acyclic(stages)
    return config


def _topological_stages(stages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return a stable dependency-first ordering without changing display order."""
    by_id = {stage["id"]: stage for stage in stages}
    ordered: list[dict[str, Any]] = []
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(stage_id: str) -> None:
        if stage_id in visiting:
            raise ValueError(f"dependency cycle includes {stage_id}")
        if stage_id in visited:
            return
        if stage_id not in by_id:
            raise ValueError(f"unknown dependency: {stage_id}")
        visiting.add(stage_id)
        for dependency in by_id[stage_id].get("depends_on", []):
            visit(dependency)
        visiting.remove(stage_id)
        visited.add(stage_id)
        ordered.append(by_id[stage_id])

    for stage in stages:
        visit(stage["id"])
    return ordered


def _assert_acyclic(stages: list[dict[str, Any]]) -> None:
    _topological_stages(stages)


def assess_stages(config: dict[str, Any], root: Path = Path(".")) -> list[dict[str, Any]]:
    records_by_id: dict[str, dict[str, Any]] = {}
    statuses: dict[str, str] = {}
    for stage in _topological_stages(config["stages"]):
        sid = stage["id"]
        missing_deps = [d for d in stage.get("depends_on", []) if statuses.get(d) != "completed"]
        missing_inputs = [p for p in stage.get("inputs", [])
                          if not _validated_project_path(root, p, f"{sid}.input", allow_absolute=True).is_file()]
        outputs_exist = bool(stage.get("outputs")) and all(
            _validated_project_path(root, p, f"{sid}.output", allow_absolute=True).is_file() for p in stage["outputs"])
        approval_file = stage.get("approval_file")
        approval_missing = bool(approval_file and not _approval_is_valid(
            root, approval_file, stage.get("approval_fingerprint_inputs")
        ))
        if missing_deps or missing_inputs:
            status = "blocked"
        elif approval_missing:
            status = "awaiting_approval"
        elif outputs_exist:
            status = "completed"
        elif stage.get("command"):
            status = "ready"
        elif approval_file:
            status = "completed"
        else:
            status = "needs_configuration"
        statuses[sid] = status
        records_by_id[sid] = {
            "id": sid, "name": stage.get("name", sid), "status": status,
            "depends_on": stage.get("depends_on", []), "missing_dependencies": missing_deps,
            "missing_inputs": missing_inputs, "outputs": stage.get("outputs", []),
            "has_command": bool(stage.get("command")), "approval_file": approval_file,
            "approval_missing": approval_missing,
        }
    return [records_by_id[stage["id"]] for stage in config["stages"]]


def create_state(config: dict[str, Any], root: Path = Path(".")) -> dict[str, Any]:
    return {"schema_version": "1.0.0", "project_id": config.get("project_id", "untitled"),
            "created_at": _now(), "updated_at": _now(),
            "stages": {r["id"]: {"status": r["status"], "attempts": 0,
                "last_started_at": None, "last_finished_at": None,
                "exit_code": None, "error": None} for r in assess_stages(config, root)}}


def run_ready_stages(config: dict[str, Any], state: dict[str, Any], root: Path = Path("."),
                     retry_failed: bool = False, force: bool = False) -> dict[str, Any]:
    """Run ready argv commands in dependency order without a shell."""
    for stage in _topological_stages(config["stages"]):
        sid = stage["id"]
        record = state["stages"].setdefault(sid, {"attempts": 0})
        assessment = next(x for x in assess_stages(config, root) if x["id"] == sid)
        if record.get("status") == "failed" and not retry_failed:
            continue
        if assessment["status"] == "completed":
            record["status"] = "completed"
            continue
        if assessment["status"] != "ready":
            record["status"] = assessment["status"]
            continue
        if not stage.get("command"):
            record["status"] = "needs_configuration"
            continue
        record.update(status="running", attempts=record.get("attempts", 0) + 1,
                      last_started_at=_now(), last_finished_at=None, error=None, exit_code=None)
        try:
            timeout_seconds = stage.get("timeout_seconds", 1800)
            result = subprocess.run(stage["command"], cwd=root, capture_output=True,
                                    text=True, check=False, timeout=timeout_seconds)
            missing_outputs = [
                value for value in stage.get("outputs", [])
                if not _validated_project_path(root, value, f"{sid}.output", allow_absolute=True).is_file()
            ] if result.returncode == 0 else []
            output_error = (
                "Command exited successfully but did not create expected output(s): "
                + ", ".join(missing_outputs)
            ) if missing_outputs else None
            succeeded = result.returncode == 0 and not missing_outputs
            record.update(status="completed" if succeeded else "failed",
                          exit_code=result.returncode, last_finished_at=_now(),
                          stdout=result.stdout[-4000:],
                          error=(result.stderr[-4000:] if result.returncode != 0 else output_error))
        except subprocess.TimeoutExpired as exc:
            def _tail(value: Any) -> str:
                if value is None:
                    return ""
                if isinstance(value, bytes):
                    return value.decode("utf-8", errors="replace")[-2000:]
                return str(value)[-2000:]
            detail = f"Stage exceeded its {stage.get('timeout_seconds', 1800)}-second timeout."
            partial = _tail(exc.stderr)
            if partial:
                detail += "\nPartial stderr: " + partial
            record.update(status="failed", exit_code=None, last_finished_at=_now(), error=detail,
                          stdout=_tail(exc.stdout))
        except OSError as exc:
            record.update(status="failed", exit_code=None, last_finished_at=_now(), error=str(exc))
        state["updated_at"] = _now()
    for item in assess_stages(config, root):
        record = state["stages"].setdefault(item["id"], {})
        if item["status"] == "completed":
            record["status"] = "completed"
        elif record.get("status") not in {"failed", "running"}:
            record["status"] = item["status"]
    state["updated_at"] = _now()
    return state


def main() -> None:
    parser = argparse.ArgumentParser(description="Plan, inspect and run configured film-production stages.")
    parser.add_argument("config", type=Path)
    parser.add_argument("--state", type=Path, default=Path("build/production_state.json"))
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--force", action="store_true", help="Deprecated; approvals and dependencies are never bypassed.")
    args = parser.parse_args()
    config = load_config(args.config)
    state = json.loads(args.state.read_text(encoding="utf-8")) if args.state.exists() else create_state(config, args.root)
    if args.run:
        state = run_ready_stages(config, state, args.root, args.retry_failed, args.force)
    else:
        for item in assess_stages(config, args.root):
            state["stages"].setdefault(item["id"], {}).update(status=item["status"])
    args.state.parent.mkdir(parents=True, exist_ok=True)
    args.state.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    for item in assess_stages(config, args.root):
        print(f"{item['status']:20} {item['id']}: {item['name']}")
    print(f"State saved to {args.state}")


if __name__ == "__main__":
    main()
