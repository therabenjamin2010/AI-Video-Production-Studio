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
