"""Safely reclaim disposable caches and calculate MOSS checkpoint disk headroom.

The cleanup allowlist intentionally excludes source checkouts, virtual environments,
model weights, user media, and project files. Run without --apply to audit.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

MIN_FREE_GIB = 12.5
RECOMMENDED_FREE_GIB = 14.0
CHECKPOINT_ESTIMATED_BYTES = 11_200_000_000  # upstream checkpoint estimate: 11.2 GB
SCRATCH_RESERVE_GIB = 2.0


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
    """Return only disposable caches and temporary download artifacts."""
    return [
        home / ".cache" / "pip",
        home / ".cache" / "uv",
        home / ".cache" / "huggingface",
        working / ".cache" / "pip",
        working / ".cache" / "uv",
        working / ".cache" / "huggingface",
        working / "pip-wheel-cache",
        working / "comfyui_source.tar.gz",
    ]


def run(working: Path, home: Path, apply: bool = False) -> dict:
    working = working.resolve()
    home = home.resolve()
    candidates = []
    deleted_paths = []
    cleanup_errors = []
    working_device = working.stat().st_dev
    reclaimed_on_working_filesystem = 0
    for path in cleanup_candidates(working, home):
        exists = path.exists()
        size = _size(path)
        try:
            candidate_device = path.stat().st_dev if exists else None
        except OSError:
            candidate_device = None
        same_filesystem = candidate_device == working_device
        record = {
            "path": str(path), "bytes": size, "exists": exists,
            "same_filesystem_as_working": same_filesystem,
            "reclaimable_for_working_filesystem_bytes": size if same_filesystem else 0,
        }
        candidates.append(record)
        if apply and exists and size and same_filesystem:
            try:
                if path.is_symlink():
                    path.unlink()
                elif path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink()
                deleted_paths.append(str(path))
                reclaimed_on_working_filesystem += size
            except OSError as exc:
                cleanup_errors.append({"path": str(path), "error": str(exc)})

    usage = shutil.disk_usage(working)
    free_gib = usage.free / 1024**3
    checkpoint_gib = CHECKPOINT_ESTIMATED_BYTES / 1024**3
    budget_required_gib = max(MIN_FREE_GIB, checkpoint_gib + SCRATCH_RESERVE_GIB)
    shortfall_gib = max(0.0, budget_required_gib - free_gib)
    try:
        filesystem_device = working.stat().st_dev
    except OSError:
        filesystem_device = None
    return {
        "status": "SUCCESS" if free_gib >= budget_required_gib else "INSUFFICIENT_HEADROOM",
        "mode": "apply" if apply else "audit",
        "working_directory": str(working),
        "filesystem_device_id": filesystem_device,
        "disk_total_bytes": usage.total,
        "disk_used_bytes": usage.used,
        "free_disk_bytes_after": usage.free,
        "reclaimed_on_working_filesystem_bytes": reclaimed_on_working_filesystem,
        "free_disk_gib_after": round(free_gib, 3),
        "checkpoint_estimated_bytes": CHECKPOINT_ESTIMATED_BYTES,
        "checkpoint_estimated_gib": round(checkpoint_gib, 3),
        "scratch_reserve_gib": SCRATCH_RESERVE_GIB,
        "minimum_free_gib": MIN_FREE_GIB,
        "recommended_free_gib": RECOMMENDED_FREE_GIB,
        "required_free_gib": round(budget_required_gib, 3),
        "shortfall_gib": round(shortfall_gib, 3),
        "recommended_headroom_met": free_gib >= RECOMMENDED_FREE_GIB,
        "checkpoint_download_allowed": free_gib >= budget_required_gib and not cleanup_errors,
        "candidates": candidates,
        "deleted_paths": deleted_paths,
        "cleanup_errors": cleanup_errors,
        "safety": (
            "Only explicit disposable cache/archive paths are removable. "
            "Git metadata, source checkouts, virtual environments, model weights, "
            "user media and project files are preserved."
        ),
    }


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
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    if not report["checkpoint_download_allowed"]:
        print(
            f"STOP: free space is short by {report['shortfall_gib']:.3f} GiB; "
            f"required {report['required_free_gib']:.3f} GiB."
        )
        return 2
    if not report["recommended_headroom_met"]:
        print("WARNING: minimum gate passes, but recommended 14 GiB headroom is not met.")
    print("Disk headroom meets the MOSS checkpoint safety gate.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
