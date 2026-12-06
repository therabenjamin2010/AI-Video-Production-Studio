# Video Clip Quality Control

The video QC stage uses the locally installed `ffprobe` executable to inspect actual generated clip metadata.

## Run

```bash
python -m quality.video_qc build/video_manifest.json --base-dir . --output build/video_qc_report.json
```

It accepts the video runner's `succeeded` status as well as `success`, and identifies clips by `asset_id` or `job_id`. Mock `simulated` outputs are never treated as real media.

## Checks

- Video stream exists and can be probed.
- Duration is above the configured minimum.
- Resolution meets the configured minimum (warning, not automatic failure).
- Video codec, frame-rate metadata, container and audio-stream presence are recorded.

## Limits

This is technical stream validation, not AI video understanding. It does not inspect sampled frames, identify characters, detect flicker, assess camera motion, compare wardrobe or environments, check lip-sync, or judge audio quality. Those require separate visual/audio models and explicit validation workflows. No video model inference is performed by this module.
