# MOSS runtime decision — latest recovered measurement

Latest recovered measurement artifact: GitHub Actions run 49083844237,
artifact `moss-lean-cleanup-measurement` (created 2026-12-13 UTC).

The recovered report confirms:
- MOSS Python imports succeeded.
- PyTorch 2.9.0+cu128 and TorchAudio 2.9.0+cu128 imported.
- **CUDA was unavailable and GPU_COUNT was 0** in this measurement kernel.
- Free disk after safe cleanup was 12.17 GiB.
- The checkpoint estimate was 11.2 GiB; the safety gate requires at least
  12.5 GiB and recommends 14 GiB.
- Checkpoint download was refused; no audio was generated.

Decision: MOSS inference is **blocked** in this recovered environment for two
independent reasons: insufficient disk headroom and no visible CUDA GPU. Do
not bypass either guard, start repeated checkpoint downloads, or describe the
MOSS engine as tested. Keep the procedural audio backend available as a
clearly labelled non-AI fallback. Reconsider MOSS only in a fresh GPU session
that independently verifies CUDA and at least 12.5 GiB free after cleanup
(preferably 14 GiB), before any checkpoint download.

This measurement is a point-in-time observation of that Kaggle kernel; it
does not prove all Kaggle sessions lack GPUs. It does prove this particular
recovered run cannot be used for MOSS inference.


## Follow-up investigation and cleanup hardening (2026-12-14)

The previous 12.17 GiB post-cleanup measurement was 0.33 GiB below the hard 12.5 GiB gate. The checkpoint estimate is 11.2 GB (about 10.43 GiB); the preflight now reports this budget explicitly and retains a 2 GiB scratch/output reserve. The 14 GiB value remains the preferred headroom, not a reason to bypass the hard gate.

Two cleanup issues have been corrected in the versioned scripts:

- The MOSS smoke notebook sets `HF_HOME` under `/kaggle/working/.cache/huggingface`, but the setup cleanup previously targeted only `Path.home()/.cache/huggingface`. The setup script now removes the configured `HF_HOME` before any checkpoint download, and the safe preflight allowlist includes the working-directory Hugging Face cache.
- The previous safe-cleanup helper included Git metadata directories in its deletion allowlist. Removing `.git` can break the notebook's later `git pull --ff-only`; the updated helper preserves all Git metadata, source checkouts and virtual environments.

The CPU-only preflight notebook already invokes the safe helper and records its structured budget report. A fresh measurement is still required to establish whether the corrected cache cleanup raises free space above 12.5 GiB. No MOSS checkpoint download or audio inference is authorized by this cleanup measurement. If the new result remains below the gate, do not download the checkpoint; the remaining shortfall must be addressed by reducing the isolated runtime footprint or using a fresh Kaggle disk allocation, not by lowering the safety threshold.


The disk preflight now also compares each candidate cache's filesystem device ID with `/kaggle/working`. It only deletes candidates on the filesystem whose free space is being measured and reports how many bytes were reclaimed there. The measurement-recovery workflow is serialized and scheduled every 15 minutes so concurrent commits cannot launch overlapping recovery polls. These are safeguards; they do not prove the new free-space measurement until the CPU-only Kaggle run completes.


## Recovered cleanup measurement — 2026-12-14 11:52 UTC

The new CPU-only preflight report was recovered from GitHub Actions run [49279692657](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/49279692657), artifact `moss-lean-cleanup-measurement` (artifact ID `16747363815`). It records repository commit `540f6b5` and confirms:

- Free space before repository clone: **19.50 GiB**.
- Free space after package setup and cleanup: **12.16 GiB**.
- The safe cleanup helper found no non-empty allowlisted cache/archive candidates on the measured filesystem; no paths were deleted and no cleanup errors were reported.
- The working filesystem was 19.56 GB total. The measured shortfall against the hard 12.5 GiB gate is **0.339 GiB**.
- MOSS imports succeeded in the isolated Python 3.12 environment with PyTorch/TorchAudio 2.9.0+cu128, but this preflight was deliberately CPU-only: CUDA false, GPU count zero.
- The 11.2 GB checkpoint was not downloaded and no audio was generated.

This closes the measurement uncertainty: the corrected cache allowlist did not create the missing headroom because the candidate caches were already empty after setup's own cache purge. The roughly 7.34 GiB drop occurred during repository/environment setup, not from disposable caches left for the helper to delete. Do not delete source checkouts or the venv to reclaim it; that would invalidate the setup. The next valid options are to reduce the installed runtime footprint with a measured, dependency-safe redesign or use a genuinely larger fresh Kaggle disk allocation. Do not lower the disk guard. Also remember that the CPU-only preflight does not establish GPU readiness, and the previously identified Tesla T4 bfloat16 limitation remains a separate MOSS inference compatibility blocker.


## Runtime continuation — 2026-12-14 12:18 UTC

The existing MOSS FP16 audio kernel was still queued in bounded recovery run [49284329865](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/49284329865). No audio output was requested and no second inference job was submitted.

To isolate the 7.34 GiB disk drop during setup, the CPU-only setup notebook now records read-only `du -x -h -d 1` inventories for the project checkout, its virtual environment, the upstream MOSS checkout, caches, temporary files, and the working filesystem. Kaggle accepted notebook version 7 in [run 49284474758](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/49284474758). The previous 12.16 GiB measurement and 12.5 GiB hard gate remain in force until the new report is recovered. This diagnostic does not remove any additional files, download the checkpoint, or enable inference.


## Follow-up polling — 2026-12-14 12:23 UTC

The latest recovered CPU-only disk report is still version 6 and remains at 12.16 GiB free, below the 12.5 GiB hard gate. Notebook version 7, which adds a read-only directory-level `du` inventory, was accepted by Kaggle, but its report has not yet been recovered. Do not infer the directory breakdown from the previous report, and do not download the checkpoint until the updated report is recovered and the hard gate is satisfied.

The MOSS FP16 audio kernel was still queued in [recovery run 49284625859](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/49284625859); no output files were requested. The Wan shot-002 kernel also remained queued in [monitor run 49285268810](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/49285268810).


## Version-7 submission timing clarification — 2026-12-14 12:24 UTC

The recovery run [49284474735](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/49284474735) completed its Kaggle status check at 12:18:39 UTC and explicitly reported **current version v6**. The separate submission run [49284474758](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/49284474758) pushed **version 7 successfully at 12:18:40 UTC**. Therefore, the earlier recovery queried the kernel just before version 7 was pushed. The v7 notebook is confirmed to contain the read-only directory inventory, but its output has not yet been recovered. The 12.16 GiB v6 result remains the only verified disk measurement, and the 12.5 GiB checkpoint gate remains closed.

A fresh status/recovery poll is required after the v7 submission. Do not interpret the successful GitHub recovery workflow as evidence that Kaggle executed v7; that workflow only recovered v6. No checkpoint download or MOSS audio inference is permitted until the new report is recovered and passes the existing storage gate.


## Recovered version-7 directory inventory — 2026-12-14 12:27 UTC

The fresh version-7 report was recovered from GitHub Actions run [49286081961](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/49286081961), artifact `moss-lean-cleanup-measurement` (artifact ID `16751386654`). It confirms the same **12.16 GiB free** and **0.339 GiB shortfall**; checkpoint download and audio generation remain false. The new directory breakdown identifies the main consumer:

- `/kaggle/working/AI-Video-Production-Studio/.venvs/moss`: **7.4 GiB**.
- Entire repository checkout: **7.4 GiB**, almost entirely the MOSS virtual environment.
- Upstream MOSS source checkout: **27 MiB**.
- Git metadata: **916 KiB**.
- Root cache: **65 MiB** (mostly node-gyp, on a different filesystem); allowlisted working-filesystem caches are empty.
- `/tmp`: **16 KiB**.

This pinpoints the storage pressure in the duplicated isolated Python environment, not in source files or disposable caches. The preflight itself ran on Python 3.13.18 and confirmed PyTorch/TorchAudio 2.9.0+cu128 imports, but it was deliberately CPU-only (CUDA false, GPU count zero). That is not a test of GPU availability in a GPU-enabled session.

Next diagnostic: the CPU-only MOSS setup notebook now records the preinstalled Kaggle base Python package versions and availability before creating the isolated venv. If the base environment already provides compatible PyTorch/TorchAudio and the MOSS inference dependencies, we can design a system-site-packages or minimal-overlay environment to avoid duplicating large CUDA libraries. Do not delete the existing venv or change the checkpoint gate until compatibility is measured. The new base-runtime probe is read-only; no model download or audio generation is enabled.
