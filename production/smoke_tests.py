"""Explicit, bounded local inference smoke tests for discovered Piper voices.

Only a model present in the latest local inventory can be selected. No downloads,
package installs, shell commands, or network requests are performed.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

INVENTORY_FILE = "build/resource-inventory.json"
OUTPUT_DIR = "build/smoke-tests"
MAX_TEXT_LENGTH = 500
TIMEOUT_SECONDS = 120


def run_piper_smoke_test(root: str | Path, model_path: str, text: str) -> dict[str, Any]:
    project = Path(root).resolve()
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_LENGTH:
        raise ValueError(f"test text must contain 1-{MAX_TEXT_LENGTH} characters")
    inventory_path = project / INVENTORY_FILE
    if not inventory_path.is_file():
        raise ValueError("Run a local resource scan before testing a model.")
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    matches = [item for item in inventory.get("models", []) if item.get("path") == model_path]
    if len(matches) != 1:
        raise ValueError("Selected model is not present exactly once in the latest inventory.")
    model = matches[0]
    if model.get("format") != ".onnx" or model.get("kind") != "piper_voice":
        raise ValueError("This smoke-test runner currently supports discovered Piper ONNX voices only.")
    supplied = Path(model_path)
    voice = supplied.resolve() if supplied.is_absolute() else (project / supplied).resolve()
    if not voice.is_file() or voice.suffix.lower() != ".onnx":
        raise ValueError("Selected voice model is unavailable.")
    try:
        voice.relative_to(project)
        output_relative = True
    except ValueError:
        # Absolute external paths are accepted only when explicitly present in inventory.
        output_relative = False
    companion = Path(str(voice) + ".json")
    if not companion.is_file():
        raise ValueError("Matching Piper voice config is missing; expected <model>.onnx.json.")
    executable = shutil.which("piper")
    if not executable:
        raise RuntimeError("Piper executable was not found on PATH. No model was run.")
    digest = hashlib.sha256(str(voice).encode("utf-8")).hexdigest()[:12]
    output_dir = project / OUTPUT_DIR
    output_dir.mkdir(parents=True, exist_ok=True)
    output = output_dir / f"piper-{digest}.wav"
    if not output.resolve().is_relative_to(project):
        raise ValueError("Smoke-test output path escapes the project directory.")
    output.unlink(missing_ok=True)
    command = [executable, "--model", str(voice), "--output_file", str(output)]
    started = datetime.now(timezone.utc)
    try:
        proc = subprocess.run(command, input=text.strip() + "\n", capture_output=True,
                              text=True, timeout=TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired as exc:
        output.unlink(missing_ok=True)
        raise RuntimeError(f"Piper smoke test timed out after {TIMEOUT_SECONDS} seconds.") from exc
    if proc.returncode != 0:
        output.unlink(missing_ok=True)
        detail = (proc.stderr or proc.stdout or "Piper exited unsuccessfully").strip()[-1200:]
        raise RuntimeError(f"Piper smoke test failed: {detail}")
    if not output.is_file() or output.stat().st_size < 44:
        raise RuntimeError("Piper returned success but did not create a valid-sized WAV output.")
    try:
        with wave.open(str(output), "rb") as wav:
            frames, rate = wav.getnframes(), wav.getframerate()
            channels = wav.getnchannels()
            duration = frames / rate if rate else 0
            if frames <= 0 or rate <= 0:
                raise ValueError("WAV contains no audio frames.")
    except (wave.Error, OSError) as exc:
        output.unlink(missing_ok=True)
        raise RuntimeError(f"Piper output is not a readable WAV file: {exc}") from exc
    report = {
        "status": "smoke_test_passed",
        "engine": "piper",
        "model_path": model_path,
        "output_path": str(output.relative_to(project)),
        "output_size_bytes": output.stat().st_size,
        "duration_seconds": round(duration, 3),
        "sample_rate_hz": rate,
        "channels": channels,
        "started_at": started.isoformat(),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "runtime_verified": True,
        "limitations": [
            "This confirms only that this Piper invocation produced readable audio.",
            "It does not assess pronunciation, intelligibility, emotional delivery, voice identity or production mix quality.",
            "The voice should be listened to and approved before assigning it to a character.",
        ],
    }
    report_path = project / OUTPUT_DIR / f"piper-{digest}.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report
