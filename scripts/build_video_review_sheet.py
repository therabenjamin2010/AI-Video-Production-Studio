"""Create a browser-based visual review sheet from a video generation manifest."""
from __future__ import annotations
import argparse, html, json, re, shutil, subprocess
from pathlib import Path
from typing import Any

def _safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_")[:80] or "clip"

def build_video_review_sheet(manifest: dict[str, Any], base_dir: str | Path,
                             output_dir: str | Path, ffmpeg: str = "ffmpeg",
                             timeout: float = 60.0) -> dict[str, Any]:
    root = Path(base_dir).resolve()
    target = Path(output_dir)
    target = target.resolve() if target.is_absolute() else (root / target).resolve()
    if not target.is_relative_to(root):
        raise ValueError("review output directory must stay inside base_dir")
    results = manifest.get("results")
    if not isinstance(results, list):
        raise ValueError("manifest must contain a results list")
    if not shutil.which(ffmpeg):
        raise RuntimeError(f"FFmpeg executable not found: {ffmpeg}")
    target.mkdir(parents=True, exist_ok=True)
    cards, seen = [], set()
    for index, item in enumerate(results, start=1):
        if not isinstance(item, dict):
            raise ValueError("each manifest result must be an object")
        asset_id = str(item.get("asset_id") or item.get("job_id") or f"clip-{index}")
        if asset_id in seen:
            raise ValueError(f"duplicate asset identifier: {asset_id}")
        seen.add(asset_id)
        uri = item.get("output_uri")
        if item.get("status") not in {"success", "succeeded"} or not isinstance(uri, str):
            cards.append({"asset_id": asset_id, "status": "not_generated", "reason": "No successful output URI"})
            continue
        if uri.startswith(("http://", "https://")):
            cards.append({"asset_id": asset_id, "status": "not_reviewable", "reason": "Remote URL must be downloaded locally first"})
            continue
        source = Path(uri)
        source = source.resolve() if source.is_absolute() else (root / source).resolve()
        if not source.is_relative_to(root):
            raise ValueError(f"media path escapes base_dir for {asset_id}")
        if not source.is_file() or source.stat().st_size == 0:
            cards.append({"asset_id": asset_id, "status": "missing_file", "reason": "Local media file is missing or empty"})
            continue
        try:
            seconds = max(0.0, float(item.get("duration_seconds", 2.0)) * 0.5)
        except (TypeError, ValueError):
            seconds = 1.0
        filename = f"{index:03d}_{_safe_name(asset_id)}.jpg"
        frame = target / filename
        command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{seconds:.3f}",
                   "-i", str(source), "-frames:v", "1", "-vf", "scale=480:-2",
                   "-q:v", "3", "-y", str(frame)]
        completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
        if completed.returncode != 0 or not frame.is_file() or frame.stat().st_size == 0:
            frame.unlink(missing_ok=True)
            cards.append({"asset_id": asset_id, "status": "frame_extraction_failed",
                          "reason": (completed.stderr or "FFmpeg did not create a frame")[-500:]})
            continue
        cards.append({"asset_id": asset_id, "status": "frame_ready",
                      "frame_file": filename, "source_file": str(source.relative_to(root)),
                      "sample_time_seconds": seconds})
    sections = []
    for card in cards:
        label, status = html.escape(card["asset_id"]), html.escape(card["status"])
        if card["status"] == "frame_ready":
            sections.append(f'<article><h2>{label}</h2><p>{status} · {card["sample_time_seconds"]:.2f}s</p><img src="{html.escape(card["frame_file"], quote=True)}" alt="Review frame for {label}"></article>')
        else:
            sections.append(f'<article><h2>{label}</h2><p>{status}</p><p>{html.escape(card.get("reason", ""))}</p></article>')
    page = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Video shot review</title><style>body{font:16px system-ui;margin:20px;background:#111;color:#eee}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px}article{background:#222;padding:12px;border-radius:8px;overflow:hidden}img{width:100%;height:auto;display:block}p{color:#bbb;overflow-wrap:anywhere}</style><h1>Generated shot review</h1><p>Representative midpoint frames only. Review motion, character identity, wardrobe, scene continuity and composition in the full clips before approval.</p><main>""" + "".join(sections) + "</main></html>"
    (target / "index.html").write_text(page, encoding="utf-8")
    report = {"schema_version": "1.0.0", "project_id": manifest.get("project_id"),
              "engine": "human_visual_review_sheet", "automated_visual_quality_scoring": False,
              "summary": {"asset_count": len(cards), "frame_ready": sum(x["status"] == "frame_ready" for x in cards),
                          "needs_attention": sum(x["status"] != "frame_ready" for x in cards)},
              "review_page": str((target / "index.html").relative_to(root)), "assets": cards,
              "limitations": ["One midpoint frame cannot evaluate motion or the full shot.",
                              "This tool does not identify characters or judge visual quality.",
                              "Human review of full-resolution clips remains required."]}
    (target / "review-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--base-dir", type=Path, default=Path("."))
    parser.add_argument("--output-dir", default="build/video-review")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()
    manifest_path = args.manifest if args.manifest.is_absolute() else args.base_dir / args.manifest
    report = build_video_review_sheet(json.loads(manifest_path.read_text(encoding="utf-8")),
                                      args.base_dir, args.output_dir, args.ffmpeg)
    print(f"Review sheet: {report['review_page']} ({report['summary']['frame_ready']} frames ready)")

if __name__ == "__main__":
    main()
