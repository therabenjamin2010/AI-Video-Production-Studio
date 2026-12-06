"""Temporal motion diagnostics for generated video clips.

Uses adjacent sampled frames and optional OpenCV optical flow. It flags abrupt
visual changes and low-change stretches; it does not identify people or objects.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any, Protocol

from quality.video_understanding import extract_sampled_frames


class MotionAnalyzer(Protocol):
    name: str
    def compare(self, previous: Path, current: Path) -> dict[str, float]: ...


class OpenCVMotionAnalyzer:
    """OpenCV frame-difference and Farneback optical-flow measurements."""
    name = "opencv_farneback"

    def __init__(self):
        try:
            import cv2
        except ImportError as exc:
            raise RuntimeError("Install opencv-python to use temporal motion analysis.") from exc
        self.cv2 = cv2

    def compare(self, previous: Path, current: Path) -> dict[str, float]:
        cv2 = self.cv2
        left = cv2.imread(str(previous), cv2.IMREAD_GRAYSCALE)
        right = cv2.imread(str(current), cv2.IMREAD_GRAYSCALE)
        if left is None or right is None:
            raise ValueError("could not decode sampled frame")
        if left.shape != right.shape:
            right = cv2.resize(right, (left.shape[1], left.shape[0]))
        delta = cv2.absdiff(left, right)
        difference = float(delta.mean()) / 255.0
        flow = cv2.calcOpticalFlowFarneback(left, right, None, 0.5, 3, 15, 3, 5, 1.2, 0)
        magnitude = cv2.magnitude(flow[..., 0], flow[..., 1])
        return {"mean_frame_difference": difference,
                "mean_optical_flow_magnitude": float(magnitude.mean())}


def analyze_frame_sequence(frames: list[dict[str, Any]], analyzer: MotionAnalyzer,
                           cut_threshold: float = 0.38,
                           freeze_threshold: float = 0.008,
                           freeze_window: int = 3) -> dict[str, Any]:
    if not 0 <= cut_threshold <= 1 or not 0 <= freeze_threshold <= 1:
        raise ValueError("motion thresholds must be between 0 and 1")
    if freeze_window < 2:
        raise ValueError("freeze_window must be at least 2")
    ordered = sorted(frames, key=lambda item: float(item["timestamp_seconds"]))
    if len(ordered) < 2:
        return {"status": "not_compared", "reason": "fewer_than_two_frames",
                "transitions": [], "issues": []}
    transitions = []
    issues = []
    quiet_run = []
    for index in range(1, len(ordered)):
        previous, current = ordered[index - 1], ordered[index]
        metrics = analyzer.compare(Path(previous["path"]), Path(current["path"]))
        difference = float(metrics["mean_frame_difference"])
        if not 0 <= difference <= 1:
            raise ValueError("mean_frame_difference must be between 0 and 1")
        record = {"from_timestamp_seconds": float(previous["timestamp_seconds"]),
                  "to_timestamp_seconds": float(current["timestamp_seconds"]),
                  "mean_frame_difference": round(difference, 6),
                  "mean_optical_flow_magnitude": round(float(metrics.get("mean_optical_flow_magnitude", 0)), 6),
                  "status": "cut_suspected" if difference >= cut_threshold else "normal"}
        transitions.append(record)
        if difference >= cut_threshold:
            issues.append({"code": "abrupt_visual_change_suspected",
                           "timestamp_seconds": record["to_timestamp_seconds"],
                           "severity": "warning", "measurement": difference})
            quiet_run = []
        elif difference <= freeze_threshold:
            quiet_run.append(record)
            if len(quiet_run) == freeze_window:
                issues.append({"code": "low_visual_change_stretch",
                               "start_seconds": quiet_run[0]["from_timestamp_seconds"],
                               "end_seconds": quiet_run[-1]["to_timestamp_seconds"],
                               "severity": "review",
                               "measurement_count": len(quiet_run)})
                quiet_run = []
        else:
            quiet_run = []
    return {"status": "review" if issues else "pass", "analyzer": analyzer.name,
            "sampled_frame_count": len(ordered), "transition_count": len(transitions),
            "transitions": transitions, "issues": issues,
            "interpretation": "Motion heuristics flag possible cuts or static stretches; they do not judge natural motion, identify subjects, or prove continuity."}


def analyze_video_clip(video_path: str | Path, asset_id: str, analyzer: MotionAnalyzer,
                       sample_count: int = 15, ffmpeg: str = "ffmpeg",
                       ffprobe: str = "ffprobe", timeout: float = 60.0,
                       cut_threshold: float = 0.38, freeze_threshold: float = 0.008,
                       freeze_window: int = 3) -> dict[str, Any]:
    with __import__("tempfile").TemporaryDirectory(prefix="avps-motion-") as tmp:
        frames = extract_sampled_frames(video_path, tmp, sample_count, ffmpeg, ffprobe, timeout)
        report = analyze_frame_sequence(frames, analyzer, cut_threshold, freeze_threshold, freeze_window)
    report["asset_id"] = asset_id
    return report


def analyze_manifest(document: dict[str, Any], analyzer: MotionAnalyzer,
                     base_dir: str | Path = ".", sample_count: int = 15,
                     ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe",
                     timeout: float = 60.0, cut_threshold: float = 0.38,
                     freeze_threshold: float = 0.008, freeze_window: int = 3) -> dict[str, Any]:
    clips = document.get("clips")
    if not isinstance(clips, list):
        raise ValueError("input must contain a clips list")
    results = []
    root = Path(base_dir)
    for clip in clips:
        if not isinstance(clip, dict) or not clip.get("asset_id") or not clip.get("video_path"):
            raise ValueError("each clip needs asset_id and video_path")
        path = Path(clip["video_path"])
        if not path.is_absolute():
            path = root / path
        if not path.is_file():
            results.append({"asset_id": clip["asset_id"], "status": "not_compared",
                            "reason": "video_file_missing"})
            continue
        results.append(analyze_video_clip(path, clip["asset_id"], analyzer, sample_count,
                        ffmpeg, ffprobe, timeout, cut_threshold, freeze_threshold, freeze_window))
    return {"schema_version": "1.0.0", "engine": "sampled_temporal_motion_diagnostics",
            "summary": {"clip_count": len(results),
                        "pass_count": sum(x["status"] == "pass" for x in results),
                        "review_count": sum(x["status"] == "review" for x in results),
                        "not_compared_count": sum(x["status"] == "not_compared" for x in results)},
            "results": results,
            "limitations": ["Motion heuristics are not character/object tracking or identity recognition.",
                            "Sparse sampling can miss brief events; thresholds depend on frame rate and shot style.",
                            "Intentional still shots may be flagged as low-change stretches.",
                            "Human review is required."]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Flag abrupt visual changes and static stretches in generated clips.")
    parser.add_argument("input", type=Path, help="JSON containing clips with asset_id and video_path")
    parser.add_argument("--base-dir", type=Path, default=Path("."))
    parser.add_argument("--samples", type=int, default=15)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--cut-threshold", type=float, default=0.38)
    parser.add_argument("--freeze-threshold", type=float, default=0.008)
    parser.add_argument("--freeze-window", type=int, default=3)
    parser.add_argument("--output", type=Path, default=Path("build/temporal_consistency_report.json"))
    args = parser.parse_args()
    analyzer = OpenCVMotionAnalyzer()
    document = json.loads(args.input.read_text(encoding="utf-8"))
    report = analyze_manifest(document, analyzer, args.base_dir, args.samples, args.ffmpeg,
                              args.ffprobe, args.timeout, args.cut_threshold,
                              args.freeze_threshold, args.freeze_window)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Analyzed {report['summary']['clip_count']} clips: "
          f"{report['summary']['pass_count']} pass, {report['summary']['review_count']} review.")


if __name__ == "__main__":
    main()
