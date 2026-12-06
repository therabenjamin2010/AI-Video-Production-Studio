# Temporal Motion Consistency Diagnostics

The optional `quality.temporal_consistency` stage samples frames through FFmpeg and compares adjacent frames with OpenCV. It reports two review signals:

- **Abrupt visual change:** unusually large normalized pixel difference between adjacent samples, which may indicate a hard cut, flash, sudden composition change or generation glitch.
- **Low visual change stretch:** several adjacent sample pairs whose pixel difference remains below a configurable threshold. This can indicate a frozen/near-static clip, but may also be an intentional locked-off shot.

OpenCV Farneback optical flow is also measured and recorded as a broad motion magnitude signal. It is not used as proof that movement is natural.

## Run

Input JSON:

```json
{
  "clips": [
    {"asset_id": "shot-001", "video_path": "build/video/shot-001.mp4"}
  ]
}
```

Command:

```bash
python -m quality.temporal_consistency temporal_manifest.json \
  --base-dir . --samples 15 --cut-threshold 0.38 \
  --freeze-threshold 0.008 --freeze-window 3 \
  --output build/temporal_consistency_report.json
```

Install FFmpeg/FFprobe and OpenCV locally (`python -m pip install opencv-python`). No model weights or paid APIs are used. The Python API accepts an injected `MotionAnalyzer` for deterministic testing or alternative local implementations.

## Limits

This is frame-difference and optical-flow triage, not character/face detection, object tracking, wardrobe verification, action understanding or proof of temporal identity consistency. Sparse sampling can miss events between frames. A deliberately static shot may be flagged. Thresholds must be calibrated to the clip's frame rate, shot type and intended visual style. Human review remains required.
