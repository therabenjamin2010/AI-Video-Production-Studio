"""Merge technical and visual/audio continuity reports into one explainable review."""
from __future__ import annotations
from typing import Any

CHECKS = ("technical", "semantic", "face", "regions", "temporal", "video", "audio", "film_continuity")


def build_visual_consistency_report(manifest: dict[str, Any], **reports: dict[str, Any] | None) -> dict[str, Any]:
    results = manifest.get("results")
    if not isinstance(results, list):
        raise ValueError("manifest must contain a results list")
    enabled = {name: reports.get(name) is not None for name in CHECKS}
    maps: dict[str, dict[str, dict[str, Any]]] = {}
    for name in CHECKS:
        report = reports.get(name)
        if report is None:
            maps[name] = {}
            continue
        if not isinstance(report, dict) or not isinstance(report.get("results", report.get("assets")), list):
            raise ValueError(f"{name} report must contain results or assets list")
        entries = report.get("results", report.get("assets"))
        maps[name] = {str(x.get("asset_id") or x.get("job_id")): x
                      for x in entries if isinstance(x, dict) and (x.get("asset_id") or x.get("job_id"))}
    assets = []
    for item in results:
        if not isinstance(item, dict):
            raise ValueError("each manifest result must be an object")
        asset_id = str(item.get("asset_id") or item.get("job_id") or "")
        if not asset_id:
            raise ValueError("each manifest result needs asset_id or job_id")
        checks, reasons = {}, []
        for name in CHECKS:
            if not enabled[name]:
                checks[name] = {"status": "not_enabled"}
                continue
            found = maps[name].get(asset_id)
            if found is None:
                checks[name] = {"status": "missing", "reason": "report_entry_missing"}
                reasons.append(f"{name}_result_missing")
                continue
            status = str(found.get("status", "unknown"))
            checks[name] = {"status": status, "reason": found.get("reason"),
                            "issues": found.get("issues", [])}
            if status not in {"pass", "technical_pass", "inspected", "success", "succeeded"}:
                reasons.append(f"{name}_{status}")
        if item.get("status") not in {"success", "succeeded"}:
            reasons.append("generation_not_successful")
        statuses = [v["status"] for v in checks.values()]
        if item.get("status") not in {"success", "succeeded"} or any(s in {"failed", "blocked"} for s in statuses):
            decision = "blocked"
        elif reasons:
            decision = "review"
        else:
            decision = "pass"
        assets.append({"asset_id": asset_id, "decision": decision,
                       "checks": checks, "reason_codes": sorted(set(reasons))})
    return {"schema_version": "1.0.0", "engine": "unified_visual_consistency",
            "decision_policy": "all_enabled_checks_must_pass; human_review_required",
            "enabled_checks": enabled,
            "summary": {"asset_count": len(assets),
                        "pass_count": sum(x["decision"] == "pass" for x in assets),
                        "review_count": sum(x["decision"] == "review" for x in assets),
                        "blocked_count": sum(x["decision"] == "blocked" for x in assets)},
            "assets": assets,
            "limitations": ["Only supplied reports are combined; this module performs no image, video, face, audio or model inference.",
                            "Missing entries from an enabled check are sent to review.",
                            "A pass means configured checks passed their own thresholds, not that creative continuity is guaranteed."]}

def main() -> None:
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Build one shot-level report from supplied QC and continuity reports.")
    parser.add_argument("manifest", type=Path, help="Generation manifest with a results array")
    for name in CHECKS:
        parser.add_argument("--" + name.replace("_", "-") + "-report", type=Path,
                            help="Optional " + name + " report JSON")
    parser.add_argument("--output", type=Path, default=Path("build/visual_consistency_report.json"))
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    reports = {}
    for name in CHECKS:
        path = getattr(args, name + "_report")
        reports[name] = json.loads(path.read_text(encoding="utf-8")) if path else None
    report = build_visual_consistency_report(manifest, **reports)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    summary = report["summary"]
    print(f"Reviewed {summary['asset_count']} assets: {summary['pass_count']} passed, "
          f"{summary['review_count']} need review, {summary['blocked_count']} blocked.")


if __name__ == "__main__":
    main()
