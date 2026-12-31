"""Non-installing preflight for projects routed to the Three.js final-shot renderer."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from engines.threejs_worker import inspect_threejs_runtime


def build_preflight(resource_plan: dict) -> dict:
    decisions = resource_plan.get("route_decisions", [])
    if not isinstance(decisions, list):
        raise ValueError("resource plan route_decisions must be an array")
    shot_ids = [item.get("shot_id") for item in decisions
                if isinstance(item, dict) and item.get("execution_engine") == "threejs"]
    if resource_plan.get("backend") == "mock" or not shot_ids:
        return {
            "status": "skipped", "reason": "no real Three.js shot execution is planned",
            "threejs_shot_ids": shot_ids, "runtime": None, "execution_started": False,
        }
    runtime = inspect_threejs_runtime()
    return {
        "status": "ready" if runtime["ready"] else "blocked",
        "reason": "Three.js runtime prerequisites verified" if runtime["ready"]
                  else "Three.js runtime prerequisites are missing",
        "threejs_shot_ids": shot_ids, "runtime": runtime, "execution_started": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Check Three.js runtime without installing or launching anything.")
    parser.add_argument("resource_plan", type=Path)
    parser.add_argument("--output", type=Path, default=Path("build/threejs_preflight.json"))
    args = parser.parse_args()
    plan = json.loads(args.resource_plan.read_text(encoding="utf-8"))
    result = build_preflight(plan)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["status"] in {"ready", "skipped"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
