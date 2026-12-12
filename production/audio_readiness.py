"""Read-only readiness checks for local dialogue, SFX and music engines.

This module never installs packages, downloads weights, or starts inference.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import urlopen


def _voice_catalog(root: Path, catalog_file: str) -> dict[str, Any]:
    if not catalog_file:
        return {"status": "not_configured", "voice_count": 0, "usable_count": 0,
                "notes": ["Set a project-relative Piper voice catalog to validate character models."]}
    candidate = Path(catalog_file)
    if candidate.is_absolute() or not catalog_file.strip():
        return {"status": "blocked", "error": "Voice catalog path must be project-relative."}
    path = (root / candidate).resolve()
    if not path.is_relative_to(root.resolve()):
        return {"status": "blocked", "error": "Voice catalog path escapes the studio root."}
    if not path.is_file():
        return {"status": "blocked", "error": f"Voice catalog does not exist: {catalog_file}"}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return {"status": "blocked", "error": f"Could not read voice catalog: {exc}"}
    voices = data.get("voices", data.get("models", [])) if isinstance(data, dict) else data
    if not isinstance(voices, list):
        return {"status": "blocked", "error": "Voice catalog must be a list or contain a voices/models list."}
    usable, problems = 0, []
    for item in voices:
        if not isinstance(item, dict):
            problems.append("Catalog contains a non-object voice entry.")
            continue
        model_value = item.get("model_name") or item.get("model_path") or item.get("path")
        if not model_value:
            problems.append(f"{item.get('voice_id', 'unnamed voice')}: no model path.")
            continue
        model = Path(str(model_value))
        model = model.resolve() if model.is_absolute() else (root / model).resolve()
        if not model.is_relative_to(root.resolve()):
            problems.append(f"{item.get('voice_id', model.name)}: model path escapes studio root.")
            continue
        if not model.is_file() or model.suffix.lower() != ".onnx":
            problems.append(f"{item.get('voice_id', model.name)}: Piper ONNX model is missing.")
            continue
        if not Path(str(model) + ".json").is_file():
            problems.append(f"{item.get('voice_id', model.name)}: companion .onnx.json config is missing.")
            continue
        usable += 1
    status = "ready" if voices and usable == len(voices) else ("partial" if usable else "blocked")
    return {"status": status, "catalog_file": str(path.relative_to(root)),
            "voice_count": len(voices), "usable_count": usable, "problems": problems}


def _inspect_moss(python_executable: str) -> dict[str, Any]:
    try:
        result = subprocess.run(
            [python_executable, "-c",
             "import importlib.util, json; import torch; "
             "print(json.dumps({'package': importlib.util.find_spec('moss_soundeffect_v2') is not None, "
             "'torch': torch.__version__, 'cuda': torch.cuda.is_available()}))"],
            capture_output=True, text=True, timeout=12, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "blocked", "error": f"Could not inspect MOSS Python environment: {exc}"}
    if result.returncode != 0:
        return {"status": "blocked", "error": (result.stderr or result.stdout or "Python inspection failed").strip()[-800:]}
    try:
        data = json.loads(result.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return {"status": "blocked", "error": "MOSS environment returned an unreadable inspection result."}
    if not data.get("package"):
        return {"status": "blocked", "error": "moss_soundeffect_v2 package is not installed in this Python environment."}
    if not data.get("cuda"):
        return {"status": "limited", "error": "MOSS package is installed but CUDA is unavailable; CPU inference may be impractically slow."}
    return {"status": "ready", "torch_version": data.get("torch"), "cuda_available": True}


def _inspect_acestep(server: str) -> dict[str, Any]:
    parsed = urlsplit(server)
    if parsed.scheme != "http" or not parsed.hostname or parsed.username or parsed.password:
        return {"status": "blocked", "error": "ACE-Step server must be a plain HTTP localhost URL."}
    host = parsed.hostname.lower()
    if host != "localhost":
        import ipaddress
        try:
            if not ipaddress.ip_address(host).is_loopback:
                return {"status": "blocked", "error": "For safety, readiness checks only contact a localhost/loopback ACE-Step server."}
        except ValueError:
            return {"status": "blocked", "error": "For safety, readiness checks only contact a localhost/loopback ACE-Step server."}
    try:
        with urlopen(server.rstrip("/") + "/openapi.json", timeout=4) as response:
            spec = json.loads(response.read(2 * 1024 * 1024).decode("utf-8"))
    except Exception as exc:
        return {"status": "blocked", "error": f"ACE-Step API is not responding at {server}: {exc}"}
    paths = spec.get("paths", {}) if isinstance(spec, dict) else {}
    required = {"/release_task", "/query_result"}
    missing = sorted(required - set(paths))
    if missing:
        return {"status": "partial", "error": "OpenAPI responded but required ACE-Step endpoints were not found: " + ", ".join(missing)}
    return {"status": "ready", "server": server, "required_endpoints_verified": True}


def assess_audio_readiness(root: str | Path, piper_executable: str = "piper",
                           voice_catalog_file: str = "", moss_python: str = "",
                           acestep_server: str = "http://127.0.0.1:8001") -> dict[str, Any]:
    """Inspect audio engine prerequisites without running media generation."""
    root = Path(root).resolve()
    piper_path = shutil.which(piper_executable)
    if not piper_path and Path(piper_executable).is_file():
        piper_path = str(Path(piper_executable).resolve())
    piper = {"status": "ready", "executable": piper_path} if piper_path else {
        "status": "blocked", "error": f"Piper executable not found: {piper_executable}"}
    catalog = _voice_catalog(root, voice_catalog_file)
    moss = _inspect_moss(moss_python or shutil.which("python") or "python")
    music = _inspect_acestep(acestep_server)
    checks = {"piper": piper, "piper_voice_catalog": catalog,
              "moss_sound_effects": moss, "ace_step_music": music}
    blockers = [f"{name}: {item.get('error') or item.get('status')}"
                for name, item in checks.items() if item.get("status") in {"blocked", "partial", "limited"}]
    configured = [item for item in checks.values() if item.get("status") != "not_configured"]
    ready_count = sum(item.get("status") == "ready" for item in configured)
    return {
        "status": "ready" if configured and ready_count == len(configured) else
                  ("partially_ready" if ready_count else "blocked"),
        "checks": checks, "blockers": blockers,
        "generation_started": False, "real_audio_generated": False,
        "notes": [
            "Inspection only: no voice, sound effect or music was generated.",
            "Piper needs a local executable plus an approved voice cast whose ONNX models and companion configs exist.",
            "MOSS-SoundEffect and ACE-Step require their separately installed local runtimes and model weights.",
            "A successful readiness check does not replace a real audio smoke test or listening approval.",
        ],
    }
