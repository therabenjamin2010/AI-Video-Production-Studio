# Independent multi-shot Wan assembly

The integration smoke currently proves one real Wan clip can be combined with
Piper narration and procedural audio. It must not be described as a multi-shot
film because its source picture is looped.

## Assemble two or more genuinely different clips

After generating and recovering at least two Wan MP4 files, run:

```bash
python scripts/assemble_independent_wan_shots.py \
  --shot build/shot-001.mp4 \
  --shot build/shot-002.mp4 \
  --duration 3 \
  --output build/multi-shot-video.mp4
```

The assembler:
- requires at least two source clips;
- rejects identical source-file SHA-256 hashes by default;
- normalizes picture dimensions, frame rate and sample aspect ratio;
- concatenates the clips in the supplied order;
- checks the output with FFprobe; and
- writes a JSON report containing every source hash and output probe.

This is a deterministic assembly utility, not a video-generation engine. It
cannot create missing shots. A genuine multi-shot acceptance run still requires
two or more separately generated Wan outputs, visual inspection for character
and environment continuity, and a full audio/mix review.

## Artifact persistence

The Wan recovery workflow now writes SHA-256 checksums immediately after
recovering and validating the report, MP4 and log, then uploads those files and
the checksum manifest together as a GitHub Actions artifact. This improves
traceability and makes corruption or mismatched files detectable. The artifact
remains subject to GitHub's configured retention period; it is not permanent
archival storage. The workflow recovers an existing completed Kaggle kernel and
does not submit a new GPU job.
