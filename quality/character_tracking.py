"""Character detection association and identity-label continuity auditing.

Consumes per-frame bounding-box detections from a local detector/recognizer adapter.
IoU associates boxes into short-term tracks; subject_id labels are supplied by the
upstream detector/recognizer or operator and are never inferred by this module.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any, Protocol


class DetectionProvider(Protocol):
    """Adapter contract for a local detector/recognizer that emits frame detections."""
    name: str
    def detect(self, image_path: Path) -> list[dict[str, Any]]: ...


def intersection_over_union(left: list[float], right: list[float]) -> float:
    if len(left) != 4 or len(right) != 4:
        raise ValueError("bounding boxes must contain x1, y1, x2, y2")
    lx1, ly1, lx2, ly2 = map(float, left)
    rx1, ry1, rx2, ry2 = map(float, right)
    if lx2 <= lx1 or ly2 <= ly1 or rx2 <= rx1 or ry2 <= ry1:
        raise ValueError("bounding boxes must have positive width and height")
    ix1, iy1, ix2, iy2 = max(lx1, rx1), max(ly1, ry1), min(lx2, rx2), min(ly2, ry2)
    intersection = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    area_left = (lx2 - lx1) * (ly2 - ly1)
    area_right = (rx2 - rx1) * (ry2 - ry1)
    return intersection / (area_left + area_right - intersection)


def _validate_detection(detection: dict[str, Any]) -> None:
    if not isinstance(detection, dict) or not isinstance(detection.get("bbox"), list):
        raise ValueError("each detection needs a bbox [x1, y1, x2, y2]")
    intersection_over_union(detection["bbox"], detection["bbox"])
    confidence = detection.get("confidence")
    if confidence is not None and not 0 <= float(confidence) <= 1:
        raise ValueError("detection confidence must be between 0 and 1")
    if detection.get("subject_id") is not None and not str(detection["subject_id"]).strip():
        raise ValueError("subject_id must be non-empty when provided")


def associate_detections(frames: list[dict[str, Any]], iou_threshold: float = 0.3,
                         max_gap_frames: int = 1,
                         expected_subjects: list[str] | None = None) -> dict[str, Any]:
    """Greedy IoU association; identity labels remain explicit upstream metadata."""
    if not 0 <= iou_threshold <= 1:
        raise ValueError("iou_threshold must be between 0 and 1")
    if max_gap_frames < 0:
        raise ValueError("max_gap_frames cannot be negative")
    ordered = sorted(frames, key=lambda item: float(item["timestamp_seconds"]))
    tracks: dict[str, dict[str, Any]] = {}
    next_track = 1
    frame_reports = []
    issues = []
    for frame_index, frame in enumerate(ordered):
        detections = frame.get("detections", [])
        if not isinstance(detections, list):
            raise ValueError("frame detections must be a list")
        for detection in detections:
            _validate_detection(detection)
        candidates = []
        label_conflicts = []
        for detection_index, detection in enumerate(detections):
            for track_id, track in tracks.items():
                gap = frame_index - track["last_frame_index"]
                if gap < 1 or gap > max_gap_frames + 1:
                    continue
                # Do not silently merge detections carrying contradictory explicit labels.
                old_label = track.get("subject_id")
                new_label = detection.get("subject_id")
                score = intersection_over_union(track["last_bbox"], detection["bbox"])
                if score >= iou_threshold and old_label and new_label and old_label != new_label:
                    label_conflicts.append({"code": "possible_identity_label_switch",
                        "severity": "warning", "timestamp_seconds": float(frame["timestamp_seconds"]),
                        "previous_subject_id": old_label, "new_subject_id": new_label,
                        "previous_track_id": track_id, "iou": round(score, 5)})
                    continue
                if score >= iou_threshold:
                    candidates.append((score, detection_index, track_id))
        issues.extend(label_conflicts)
        candidates.sort(reverse=True)
        matched_detections, matched_tracks = set(), set()
        assignments = {}
        for score, detection_index, track_id in candidates:
            if detection_index in matched_detections or track_id in matched_tracks:
                continue
            matched_detections.add(detection_index)
            matched_tracks.add(track_id)
            assignments[detection_index] = (track_id, score)
        current_labels = {}
        frame_subjects = []
        for detection_index, detection in enumerate(detections):
            if detection_index in assignments:
                track_id, score = assignments[detection_index]
                track = tracks[track_id]
                if not track.get("subject_id") and detection.get("subject_id"):
                    track["subject_id"] = detection["subject_id"]
                track["last_bbox"] = list(map(float, detection["bbox"]))
                track["last_frame_index"] = frame_index
                track["last_timestamp_seconds"] = float(frame["timestamp_seconds"])
                track["observations"].append({"frame_index": frame_index,
                    "timestamp_seconds": float(frame["timestamp_seconds"]),
                    "bbox": list(map(float, detection["bbox"])), "iou": round(score, 5)})
            else:
                track_id = f"track-{next_track:04d}"
                next_track += 1
                track = {"track_id": track_id, "subject_id": detection.get("subject_id"),
                         "first_frame_index": frame_index,
                         "first_timestamp_seconds": float(frame["timestamp_seconds"]),
                         "last_bbox": list(map(float, detection["bbox"])),
                         "last_frame_index": frame_index,
                         "last_timestamp_seconds": float(frame["timestamp_seconds"]),
                         "observations": [{"frame_index": frame_index,
                             "timestamp_seconds": float(frame["timestamp_seconds"]),
                             "bbox": list(map(float, detection["bbox"])), "iou": None}]}
                tracks[track_id] = track
            subject_id = detection.get("subject_id") or tracks[track_id].get("subject_id")
            if subject_id:
                current_labels.setdefault(subject_id, []).append(track_id)
            frame_subjects.append({"detection_index": detection_index,
                                   "track_id": track_id, "subject_id": subject_id,
                                   "confidence": detection.get("confidence")})
        for subject_id, track_ids in current_labels.items():
            if len(track_ids) > 1:
                issues.append({"code": "duplicate_subject_detections_in_frame",
                    "severity": "review", "timestamp_seconds": float(frame["timestamp_seconds"]),
                    "subject_id": subject_id, "track_ids": track_ids})
        frame_reports.append({"frame_index": frame_index,
            "timestamp_seconds": float(frame["timestamp_seconds"]),
            "detections": frame_subjects})
    expected = sorted(set(expected_subjects or []))
    observed = {track.get("subject_id") for track in tracks.values() if track.get("subject_id")}
    missing = [subject for subject in expected if subject not in observed]
    for subject in missing:
        issues.append({"code": "expected_subject_not_detected", "severity": "warning",
                       "subject_id": subject})
    track_records = []
    for track in tracks.values():
        track_records.append({key: value for key, value in track.items() if key != "last_bbox"
                              and key != "last_frame_index"})
    return {"status": "review" if issues else ("pass" if track_records else "not_compared"),
            "association_method": "greedy_intersection_over_union",
            "iou_threshold": iou_threshold, "max_gap_frames": max_gap_frames,
            "expected_subjects": expected, "observed_subjects": sorted(observed),
            "tracks": track_records, "frames": frame_reports, "issues": issues,
            "identity_labels_source": "explicit_detection_metadata",
            "identity_recognition_performed": False,
            "interpretation": "Track IDs represent short-term bounding-box associations. A subject_id is trusted input metadata, not a recognition result from this module."}


def analyze_manifest(document: dict[str, Any], iou_threshold: float = 0.3,
                     max_gap_frames: int = 1) -> dict[str, Any]:
    clips = document.get("clips")
    if not isinstance(clips, list):
        raise ValueError("input must contain a clips list")
    results = []
    for clip in clips:
        if not isinstance(clip, dict) or not clip.get("asset_id"):
            raise ValueError("each clip needs asset_id")
        results.append({"asset_id": clip["asset_id"],
            **associate_detections(clip.get("frames", []), iou_threshold,
                                   max_gap_frames, clip.get("expected_subjects", []))})
    return {"schema_version": "1.0.0", "engine": "character_detection_track_association",
            "summary": {"clip_count": len(results),
                        "pass_count": sum(x["status"] == "pass" for x in results),
                        "review_count": sum(x["status"] == "review" for x in results),
                        "not_compared_count": sum(x["status"] == "not_compared" for x in results)},
            "results": results,
            "limitations": ["No face recognition or character identity inference is performed.",
                            "IoU tracking can fragment tracks during occlusion, camera cuts or large movement.",
                            "Identity labels must come from a separately configured detector/recognizer or operator.",
                            "Bounding-box association does not verify wardrobe, props, appearance or action continuity.",
                            "Human review remains required."]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Associate explicit character detections across sampled frames.")
    parser.add_argument("input", type=Path, help="JSON containing clips, frames and bounding-box detections")
    parser.add_argument("--iou-threshold", type=float, default=0.3)
    parser.add_argument("--max-gap-frames", type=int, default=1)
    parser.add_argument("--output", type=Path, default=Path("build/character_tracking_report.json"))
    args = parser.parse_args()
    document = json.loads(args.input.read_text(encoding="utf-8"))
    report = analyze_manifest(document, args.iou_threshold, args.max_gap_frames)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Tracked detections in {report['summary']['clip_count']} clips: "
          f"{report['summary']['pass_count']} pass, {report['summary']['review_count']} review.")


if __name__ == "__main__":
    main()
