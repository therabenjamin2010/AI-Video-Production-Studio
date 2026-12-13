"""Safely reclaim only disposable MOSS-preflight caches and re-measure disk headroom.

This script never deletes model weights, user media, ComfyUI nodes, or project files.
Run without --apply to audit; use --apply only inside the disposable Kaggle runtime.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

MIN_FREE_GIB = 12.5


def _size(path: Path) -> int:
    if path.is_symlink():
        return 0
    if path.is_file():
        return path.stat().st_size
    if not path.is_dir():
        return 0
    total = 0
    for item in path.rglob("*"):
        try:
            if item.is_file() and not item.is_symlink():
                total += item.stat().st_size
        except OSError:
            continue
    return total


def cleanup_candidates(working: Path, home: Path) -> list[Path]:
    """Return a strict allowlist of reproducible caches/metadata only."""
    return [
        home / ".cache" / "pip",
        home / ".cache" / "uv",
        working / "pip-wheel-cache",
        working / "comfyui_source.tar.gz",
        working / "ComfyUI" / ".git",
        working / "AI-Video-Production-Studio" / ".git",
        working / "AI-Video-Production-Studio" / ".external" / "MOSS-TTS" / ".git",
    ]


def run(working: Path, home: Path, apply: bool = False) -> dict:
    working = working.resolve()
    candidates = []
    deleted_paths = []
    cleanup_errors = []
    for path in cleanup_candidates(working, home.resolve()):
        size = _size(path)
        record = {"path": str(path), "bytes": size, "exists": path.exists()}
        candidates.append(record)
        if apply and path.exists() and size:
            # The allowlist above is the only set of paths this script can remove.
            try:
                if path.is_symlink():
                    path.unlink()
                elif path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink()
                deleted_paths.append(str(path))
            except OSError as exc:
                cleanup_errors.append({"path": str(path), "error": str(exc)})
    free = shutil.disk_usage(working).free
    report = {
        "status": "SUCCESS" if free >= MIN_FREE_GIB * 1024**3 else "INSUFFICIENT_HEADROOM",
        "mode": "apply" if apply else "audit",
        "working_directory": str(working),
        "minimum_free_gib": MIN_FREE_GIB,
        "free_disk_bytes_after": free,
        "free_disk_gib_after": round(free / 1024**3, 3),
        "checkpoint_download_allowed": free >= MIN_FREE_GIB * 1024**3,
        "candidates": candidates,
        "deleted_paths": deleted_paths,
        "cleanup_errors": cleanup_errors,
        "safety": "No model weights, user media, project source, or ComfyUI runtime files are deleted.",
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--working-dir", type=Path, default=Path("/kaggle/working"))
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--apply", action="store_true",
                        help="Delete only the explicit disposable-cache allowlist.")
    parser.add_argument("--report", type=Path, default=Path("moss_safe_disk_preflight.json"))
    args = parser.parse_args()
    if not args.working_dir.is_dir():
        parser.error(f"working directory does not exist: {args.working_dir}")
    report = run(args.working_dir, args.home, args.apply)
    args.report.write_text(json.dumps(report, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    if not report["checkpoint_download_allowed"]:
        print("STOP: checkpoint download remains blocked by the 12.5 GiB safety gate.")
        return 2
    print("Disk headroom meets the 12.5 GiB safety gate.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
