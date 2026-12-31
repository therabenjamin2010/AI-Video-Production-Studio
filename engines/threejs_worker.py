"""Guarded Three.js browser-WebGL final-shot renderer.

Uses the repository's pinned Three.js browser modules and existing project GLB assets.
No model downloads or AI inference are performed by this engine.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import quote


def _inside(root: Path, value: str, label: str) -> Path:
    candidate = Path(value)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError(f"{label} must be a project-relative path")
    resolved = (root / candidate).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"{label} escapes the project root")
    return resolved


def _validate_glb(path: Path, asset_id: str) -> None:
    if not path.is_file() or path.suffix.lower() != ".glb" or path.stat().st_size > 512 * 1024 * 1024:
        raise ValueError(f"Three.js asset {asset_id} must be an existing GLB no larger than 512 MiB")
    with path.open("rb") as stream:
        header = stream.read(12)
    if len(header) < 12 or header[:4] != b"glTF" or int.from_bytes(header[4:8], "little") != 2:
        raise ValueError(f"Three.js asset {asset_id} is not a GLB 2.0 file")


def inspect_threejs_runtime() -> dict[str, Any]:
    """Check host prerequisites without launching a browser or downloading anything."""
    import importlib.util
    playwright_available = importlib.util.find_spec("playwright") is not None
    chromium_path = None
    chromium_available = False
    if playwright_available:
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as playwright:
                chromium_path = playwright.chromium.executable_path
                chromium_available = Path(chromium_path).is_file()
        except Exception:
            chromium_available = False
    ffmpeg_path = shutil.which("ffmpeg")
    h264_encoder = False
    if ffmpeg_path:
        try:
            encoders = subprocess.run([ffmpeg_path, "-hide_banner", "-encoders"],
                                      capture_output=True, text=True, timeout=20, check=False)
            h264_encoder = encoders.returncode == 0 and "libx264" in encoders.stdout
        except (OSError, subprocess.TimeoutExpired):
            h264_encoder = False
    return {
        "playwright_python": playwright_available,
        "chromium_browser": chromium_available,
        "chromium_executable": chromium_path,
        "ffmpeg": bool(ffmpeg_path),
        "ffmpeg_executable": ffmpeg_path,
        "h264_encoder": h264_encoder,
        "ready": bool(playwright_available and chromium_available and ffmpeg_path and h264_encoder),
        "downloads_started": False,
    }


def prepare_threejs_render(root: Path, request: dict[str, Any]) -> dict[str, Any]:
    root = root.resolve()
    project_id = request.get("project_id")
    if not isinstance(project_id, str) or not project_id.strip():
        raise ValueError("project_id is required")
    manifest_path = _inside(root, request.get("manifest_file", ""), "manifest_file")
    if not manifest_path.is_file():
        raise FileNotFoundError("Three.js rendering requires a project-local scene manifest")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("project_id") != project_id:
        raise ValueError("scene manifest project_id does not match")
    selected = request.get("shot_ids")
    if not isinstance(selected, list) or not selected or any(not isinstance(x, str) or not x for x in selected):
        raise ValueError("Three.js final rendering requires explicit non-empty shot_ids")
    shot_map = {item.get("shot_id"): item for item in manifest.get("shots", []) if isinstance(item, dict)}
    if len(set(selected)) != len(selected) or not set(selected) <= set(shot_map):
        raise ValueError("selected Three.js shot IDs must be unique and present in the scene manifest")
    registry = {item.get("asset_id"): item for item in manifest.get("assets", []) if isinstance(item, dict)}
    prepared = []
    for shot_id in selected:
        shot = shot_map[shot_id]
        duration = shot.get("duration_seconds", 5)
        width, height, fps = shot.get("width", 1280), shot.get("height", 720), shot.get("fps", 24)
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not 0.1 <= duration <= 60:
            raise ValueError(f"shot {shot_id} duration must be between 0.1 and 120 seconds")
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (width, height, fps)):
            raise ValueError(f"shot {shot_id} width, height and fps must be integers")
        if not 64 <= width <= 1920 or not 64 <= height <= 1080 or not 1 <= fps <= 30:
            raise ValueError(f"shot {shot_id} exceeds the supported Three.js render profile")
        asset_ids = shot.get("reusable_3d_asset_ids", [])
        if not isinstance(asset_ids, list):
            raise ValueError(f"shot {shot_id} reusable_3d_asset_ids must be an array")
        if asset_ids:
            selected_records = [registry.get(asset_id) for asset_id in asset_ids]
            if any(record is None for record in selected_records):
                raise ValueError(f"shot {shot_id} references an unregistered Three.js asset")
        else:
            scene_id = shot.get("scene_id")
            selected_records = [record for record in registry.values()
                                if record.get("shot_id") == shot_id
                                or (record.get("shot_id") is None and record.get("scene_id") == scene_id)
                                or (record.get("shot_id") is None and record.get("scene_id") is None)]
        assets = []
        for record in selected_records:
            asset_id = record.get("asset_id")
            if record.get("project_id") not in {None, project_id}:
                raise ValueError(f"Three.js asset {asset_id} belongs to a different project")
            if record.get("status") not in {"available", "approved"}:
                raise ValueError(f"shot {shot_id} references unavailable Three.js asset {asset_id}")
            asset_path = _inside(root, record.get("uri", ""), f"asset {asset_id} uri")
            _validate_glb(asset_path, asset_id)
            assets.append({"asset_id": asset_id, "uri": str(asset_path.relative_to(root))})
        requirements = shot.get("production_requirements", {})
        if not isinstance(requirements, dict):
            raise ValueError(f"shot {shot_id} production_requirements must be an object")
        blender_only = ("requires_precise_3d_geometry", "requires_physical_interaction",
                        "requires_rigged_character_motion")
        if any(requirements.get(key) is True for key in blender_only):
            raise ValueError(f"shot {shot_id} declares a Blender-only requirement and cannot be rendered by Three.js")
        if any(record.get("preferred_engine", "blender") != "threejs" for record in selected_records):
            raise ValueError(f"shot {shot_id} contains a GLB asset not approved for the Three.js renderer")
        if requirements.get("requires_realtime_environment") and not assets:
            raise ValueError(f"shot {shot_id} requires a registered GLB environment asset for Three.js rendering")
        camera = shot.get("camera") if isinstance(shot.get("camera"), dict) else {}
        movement = camera.get("movement", "static")
        if movement not in {"static", "dolly", "orbit"}:
            raise ValueError(f"shot {shot_id} uses unsupported Three.js camera movement: {movement}")
        for vector_name in ("position", "target"):
            vector = camera.get(vector_name)
            if vector is not None and (not isinstance(vector, list) or len(vector) != 3
                                       or any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in vector)):
                raise ValueError(f"shot {shot_id} camera {vector_name} must be a numeric 3D vector")
        prepared.append({
            "shot_id": shot_id, "scene_id": shot.get("scene_id"),
            "duration_seconds": float(duration), "width": width, "height": height, "fps": fps,
            "camera": shot.get("camera") if isinstance(shot.get("camera"), dict) else {},
            "background_color": shot.get("background_color", "#172235"),
            "assets": assets,
        })
    output_dir = _inside(root, request.get("output_dir", f"build/threejs/{project_id}"), "output_dir")
    return {
        "status": "ready_for_approval", "project_id": project_id,
        "manifest_file": str(manifest_path.relative_to(root)),
        "shot_ids": selected, "shots": prepared,
        "output_dir": str(output_dir.relative_to(root)),
        "renderer": "threejs-0.170.0-browser-webgl",
        "execution_started": False,
        "requirements": ["Playwright Python package", "Playwright Chromium browser", "ffmpeg on PATH", "WebGL-enabled browser"],
        "runtime_preflight": inspect_threejs_runtime(),
    }


def _make_handler(root: Path):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(root), **kwargs)
        def log_message(self, *_args):
            pass
    return Handler


def execute_threejs_render(root: Path, plan: dict[str, Any], *, approved: bool, execute: bool) -> dict[str, Any]:
    if approved is not True or execute is not True:
        raise ValueError("Three.js rendering requires approved=true and execute=true")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("Three.js rendering requires the Playwright Python package; install it on the rendering host before approval") from exc
    runtime = inspect_threejs_runtime()
    if not runtime["ready"]:
        missing = [name for name in ("playwright_python", "chromium_browser", "ffmpeg", "h264_encoder") if not runtime[name]]
        raise RuntimeError("Three.js rendering host is not ready; missing: " + ", ".join(missing) + ". No dependencies were downloaded.")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("Three.js rendering requires ffmpeg on PATH to create assembly-compatible MP4")
    root = root.resolve()
    output_dir = _inside(root, plan["output_dir"], "output_dir")
    output_dir.mkdir(parents=True, exist_ok=True)
    handler = _make_handler(root)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    results = []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, args=["--enable-webgl", "--use-gl=angle", "--use-angle=swiftshader"])
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 720})
                page.goto(f"http://127.0.0.1:{server.server_port}/studio_ui/static/threejs_render_worker.html", wait_until="networkidle", timeout=120000)
                for shot in plan["shots"]:
                    payload = page.evaluate("config => window.renderThreeShot(config)", shot)
                    webm_data = base64.b64decode(payload["webm_base64"], validate=True)
                    if len(webm_data) > 512 * 1024 * 1024:
                        raise RuntimeError(f"Three.js WebM output for {shot['shot_id']} exceeds the 512 MiB safety limit")
                    stem = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in shot["shot_id"])
                    webm = output_dir / f"{stem}.webm"
                    mp4 = output_dir / f"{stem}.mp4"
                    webm.write_bytes(webm_data)
                    command = [ffmpeg, "-y", "-i", str(webm), "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                               "-movflags", "+faststart", "-r", str(shot["fps"]), str(mp4)]
                    completed = subprocess.run(command, capture_output=True, text=True, timeout=1800, check=False)
                    if completed.returncode or not mp4.is_file() or mp4.stat().st_size <= 12:
                        raise RuntimeError(f"ffmpeg MP4 encoding failed for {shot['shot_id']}: {completed.stderr[-2000:]}")
                    webm.unlink(missing_ok=True)
                    with mp4.open("rb") as stream:
                        if stream.read(12)[4:8] != b"ftyp":
                            raise RuntimeError(f"Three.js output is not a valid MP4: {mp4}")
                    results.append({
                        "shot_id": shot["shot_id"], "status": "rendered",
                        "output": str(mp4.relative_to(root)), "duration_seconds": payload["duration_seconds"],
                        "fps": shot["fps"], "width": shot["width"], "height": shot["height"],
                    })
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
    report = {
        "schema_version": "1.0.0", "project_id": plan["project_id"],
        "renderer": plan["renderer"], "results": results, "execution_started": True,
    }
    report_path = output_dir / "render_manifest.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare or execute approved Three.js final-shot renders.")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--manifest-file", required=True)
    parser.add_argument("--shot-ids", required=True)
    parser.add_argument("--output-dir", default="build/threejs")
    parser.add_argument("--approve", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    plan = prepare_threejs_render(args.root, {
        "project_id": args.project_id, "manifest_file": args.manifest_file,
        "shot_ids": [item for item in args.shot_ids.split(",") if item],
        "output_dir": args.output_dir,
    })
    if args.prepare_only or not (args.approve and args.execute):
        print(json.dumps(plan, indent=2, ensure_ascii=False))
        return 0
    report = execute_threejs_render(args.root, plan, approved=args.approve, execute=args.execute)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
