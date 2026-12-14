"""Download known Kaggle notebook output files through the direct output-file RPC.

Used by Wan, Piper, and MOSS recovery workflows; MOSS reports are fetched only after a completed CPU preflight.

This deliberately avoids ListKernelSessionOutput, which can be rate-limited
independently. It requires Kaggle API credentials and can recover a complete historical version even if a newer version is still queued.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import tempfile
from pathlib import Path


def download_files(owner: str, kernel: str, files: list[str], output_dir: Path,
                   username: str, api_key: str, retries: int = 3) -> list[Path]:
    for relative in files:
        rel = Path(relative)
        if rel.is_absolute() or ".." in rel.parts or not relative.strip():
            raise ValueError(f"Unsafe output file path: {relative}")
    try:
        from kagglesdk import KaggleClient
        from kagglesdk.kernels.types.kernels_api_service import (
            ApiDownloadKernelOutputRequest, ApiGetKernelRequest
        )
    except ImportError as exc:
        raise RuntimeError("Install the official kagglesdk package before recovery.") from exc

    output_dir.mkdir(parents=True, exist_ok=True)
    client = KaggleClient(username=username, password=api_key)
    saved: list[Path] = []
    try:
        info_request = ApiGetKernelRequest()
        info_request.user_name = owner
        info_request.kernel_slug = kernel
        info = client.kernels.kernels_api_client.get_kernel(info_request)
        version_number = int(info.metadata.current_version_number)
        if version_number <= 0:
            raise RuntimeError("Kaggle did not report a valid current kernel version.")
        print(f"Kernel {owner}/{kernel}: current version v{version_number}")
        # A kernel can have a newer queued version while an earlier version
        # already has completed outputs. Probe versions newest-to-oldest and
        # accept only a version containing every requested file; never mix
        # artifacts from different versions.
        version_errors = []
        for candidate_version in range(version_number, 0, -1):
            version_saved: list[Path] = []
            version_error = None
            with tempfile.TemporaryDirectory(prefix=f".kaggle-v{candidate_version}-", dir=output_dir) as temp_name:
                temp_root = Path(temp_name)
                for relative in files:
                    rel = Path(relative)
                    if rel.is_absolute() or ".." in rel.parts or not relative.strip():
                        raise ValueError(f"Unsafe output file path: {relative}")
                    target = (temp_root / rel).resolve()
                    if not target.is_relative_to(temp_root.resolve()):
                        raise ValueError(f"Output path escapes destination: {relative}")
                    target.parent.mkdir(parents=True, exist_ok=True)

                    last_error = None
                    for attempt in range(1, retries + 1):
                        request = ApiDownloadKernelOutputRequest()
                        request.owner_slug = owner
                        request.kernel_slug = kernel
                        request.file_path = relative
                        request.version_number = candidate_version
                        response = None
                        try:
                            response = client.kernels.kernels_api_client.download_kernel_output(request)
                            response.raise_for_status()
                            count = 0
                            with target.open("wb") as handle:
                                for chunk in response.iter_content(chunk_size=1024 * 1024):
                                    if chunk:
                                        handle.write(chunk)
                                        count += len(chunk)
                            if count <= 0:
                                target.unlink(missing_ok=True)
                                raise RuntimeError(f"Kaggle returned an empty file for {relative}")
                            print(f"VERSION {candidate_version}: downloaded {relative} ({count} bytes)")
                            version_saved.append(target)
                            last_error = None
                            break
                        except Exception as exc:
                            last_error = exc
                            status = getattr(getattr(exc, "response", None), "status_code", None)
                            message = str(exc)
                            is_rate_limit = status == 429 or "429" in message or "Too Many Requests" in message
                            if is_rate_limit and attempt < retries:
                                delay = attempt * 30
                                print(f"Direct output RPC rate-limited for {relative}; retry {attempt + 1}/{retries} in {delay}s.")
                                time.sleep(delay)
                                continue
                            break
                        finally:
                            if response is not None:
                                response.close()
                    if last_error is not None:
                        version_error = f"v{candidate_version} missing {relative}: {last_error}"
                        break

                if version_error is None and len(version_saved) == len(files):
                    for relative, source in zip(files, version_saved):
                        destination = (output_dir / relative).resolve()
                        if not destination.is_relative_to(output_dir.resolve()):
                            raise ValueError(f"Output path escapes destination: {relative}")
                        if destination.exists():
                            raise FileExistsError(f"Refusing to overwrite existing recovery file: {destination}")
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        source.replace(destination)
                        saved.append(destination)
                    print(f"RECOVERY_VERSION_SELECTED v{candidate_version}: {len(saved)}/{len(files)} files")
                    break
                version_errors.append(version_error or f"v{candidate_version}: incomplete file set")

        if len(saved) != len(files):
            raise RuntimeError(
                "No single Kaggle kernel version contained the complete requested output set. "
                + " | ".join(version_errors)
            )
    finally:
        client.http_client()._session.close() if getattr(client.http_client(), "_session", None) else None
    return saved


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", required=True, help="Kaggle kernel slug, without owner.")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--file", action="append", dest="files", required=True)
    args = parser.parse_args()
    owner = os.environ.get("KAGGLE_USERNAME", "").strip()
    api_key = os.environ.get("KAGGLE_KEY", "").strip()
    if not owner or not api_key:
        parser.error("KAGGLE_USERNAME and KAGGLE_KEY are required.")
    try:
        paths = download_files(owner, args.kernel, args.files, args.output_dir, owner, api_key)
        print(f"Verified direct downloads: {len(paths)}/{len(args.files)}")
        return 0
    except Exception as exc:
        print(f"Direct output RPC failed: {exc}", file=sys.stderr)
        # Kaggle's CLI uses its kernel-output download route and can succeed
        # when a per-file output URL is stale or missing.
        import subprocess
        command = [
            sys.executable, "-m", "kaggle", "kernels", "output",
            f"{owner}/{args.kernel}", "-p", str(args.output_dir)
        ]
        print("Trying official Kaggle CLI output download as a read-only fallback.")
        result = subprocess.run(command, text=True, capture_output=True)
        if result.stdout:
            print(result.stdout)
        if result.stderr:
            print(result.stderr, file=sys.stderr)
        missing = [name for name in args.files if not (args.output_dir / name).is_file()
                   or (args.output_dir / name).stat().st_size <= 0]
        if result.returncode == 0 and not missing:
            for name in args.files:
                print(f"RECOVERED via Kaggle CLI: {name} ({(args.output_dir / name).stat().st_size} bytes)")
            return 0
        print(f"Kaggle CLI fallback incomplete; missing/empty files: {missing}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

# Recovery callers intentionally bound output requests to avoid repeated Kaggle API rate-limit hits.
