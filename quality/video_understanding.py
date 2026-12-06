"""Sample generated video frames and compare them with approved visual references.

Uses FFmpeg for deterministic frame extraction and an injected local image embedder
(e.g. OpenCLIP) for broad image-feature similarity. This is not identity recognition.
"""
from __future__ import annotations
import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from quality.semantic_consistency import ImageEmbedder, OpenCLIPImageEmbedder, cosine_similarity

def probe_duration(video_path: str | Path, ffprobe: str = "ffprobe",
                   timeout: float = 30.0) -> float:
    if not shutil.which(ffprobe):
        raise RuntimeError(f"ffprobe executable not found: {ffprobe}")
    command=[ffprobe,"-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(video_path)]
    result=subprocess.run(command,capture_output=True,text=True,timeout=timeout,check=False)
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {result.stderr[-1000:]}")
    try:
        duration=float(result.stdout.strip())
    except ValueError as exc:
        raise RuntimeError("ffprobe did not return a valid duration") from exc
    if duration <= 0:
        raise RuntimeError("video duration must be positive")
    return duration

def extract_sampled_frames(video_path: str | Path, output_dir: str | Path,
                           sample_count: int = 5, ffmpeg: str = "ffmpeg",
                           ffprobe: str = "ffprobe", timeout: float = 60.0) -> list[dict[str, Any]]:
    if not 1 <= sample_count <= 100:
        raise ValueError("sample_count must be between 1 and 100")
    if not shutil.which(ffmpeg):
        raise RuntimeError(f"ffmpeg executable not found: {ffmpeg}")
    duration=probe_duration(video_path,ffprobe,timeout)
    root=Path(output_dir)
    root.mkdir(parents=True,exist_ok=True)
    frames=[]
    for index in range(sample_count):
        timestamp=duration*(index+1)/(sample_count+1)
        target=root/f"frame-{index+1:03d}.jpg"
        command=[ffmpeg,"-hide_banner","-loglevel","error","-ss",f"{timestamp:.4f}",
                 "-i",str(video_path),"-frames:v","1","-q:v","2","-y",str(target)]
        result=subprocess.run(command,capture_output=True,text=True,timeout=timeout,check=False)
        if result.returncode != 0 or not target.is_file() or target.stat().st_size == 0:
            raise RuntimeError(f"frame extraction failed at {timestamp:.3f}s: {result.stderr[-1000:]}")
        frames.append({"frame_index":index+1,"timestamp_seconds":round(timestamp,3),"path":target})
    return frames

def analyze_video_clip(video_path: str | Path, asset_id: str,
                       expected_subjects: list[dict[str, Any]], embedder: ImageEmbedder,
                       base_dir: str | Path = ".", sample_count: int = 5,
                       threshold: float = 0.72, ffmpeg: str = "ffmpeg",
                       ffprobe: str = "ffprobe", timeout: float = 60.0) -> dict[str, Any]:
    if not asset_id:
        raise ValueError("asset_id must be non-empty")
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1")
    if not expected_subjects:
        return {"asset_id":asset_id,"status":"not_compared","reason":"no_expected_subject_references"}
    root=Path(base_dir)
    prepared=[]
    for subject in expected_subjects:
        if not isinstance(subject,dict) or not subject.get("subject_id") or not subject.get("category") or not isinstance(subject.get("reference_paths"),list) or not subject["reference_paths"]:
            raise ValueError("each expected subject needs subject_id, category and non-empty reference_paths")
        vectors=[]
        for ref in subject["reference_paths"]:
            path=Path(ref)
            if not path.is_absolute(): path=root/path
            if not path.is_file(): raise FileNotFoundError(f"approved reference not found: {path}")
            vectors.append({"path":str(path),"vector":embedder.embed(path)})
        prepared.append({"subject_id":subject["subject_id"],"category":subject["category"],"references":vectors})
    with tempfile.TemporaryDirectory(prefix="avps-video-frames-") as tmp:
        frames=extract_sampled_frames(video_path,tmp,sample_count,ffmpeg,ffprobe,timeout)
        frame_results=[]
        for frame in frames:
            vector=embedder.embed(frame["path"])
            subject_results=[]
            for subject in prepared:
                scores=[{"reference_path":ref["path"],"similarity":round(cosine_similarity(vector,ref["vector"]),5)}
                        for ref in subject["references"]]
                best=max(scores,key=lambda item:item["similarity"])
                subject_results.append({"subject_id":subject["subject_id"],"category":subject["category"],
                                        "best_similarity":best["similarity"],"best_reference":best["reference_path"],
                                        "status":"pass" if best["similarity"]>=threshold else "review"})
            frame_results.append({"frame_index":frame["frame_index"],"timestamp_seconds":frame["timestamp_seconds"],
                                  "subjects":subject_results,
                                  "status":"pass" if all(x["status"]=="pass" for x in subject_results) else "review"})
    compared_count=sum(1 for frame in frame_results for subject in frame["subjects"] if subject["status"] in ("pass","review"))
    failed_count=sum(1 for frame in frame_results for subject in frame["subjects"] if subject["status"]=="review")
    status="pass" if compared_count and failed_count==0 else ("review" if compared_count else "not_compared")
    return {"asset_id":asset_id,"status":status,"sample_count":len(frame_results),
            "subjects_checked":[{"subject_id":x["subject_id"],"category":x["category"]} for x in prepared],
            "threshold":threshold,"frames":frame_results,
            "summary":{"subject_frame_comparisons":compared_count,"below_threshold":failed_count},
            "interpretation":"Sampled-frame embedding similarity is a broad visual signal, not proof of identity, wardrobe correctness, or continuous temporal consistency."}

def analyze_video_manifest(document: dict[str, Any], embedder: ImageEmbedder,
                           base_dir: str | Path = ".", sample_count: int = 5,
                           threshold: float = 0.72, ffmpeg: str = "ffmpeg",
                           ffprobe: str = "ffprobe", timeout: float = 60.0) -> dict[str, Any]:
    clips=document.get("clips")
    if not isinstance(clips,list):
        raise ValueError("input must contain a clips list")
    results=[]
    for clip in clips:
        if not isinstance(clip,dict) or not clip.get("asset_id") or not clip.get("video_path"):
            raise ValueError("each clip needs asset_id and video_path")
        path=Path(clip["video_path"])
        if not path.is_absolute(): path=Path(base_dir)/path
        if not path.is_file():
            results.append({"asset_id":clip["asset_id"],"status":"not_compared","reason":"video_file_missing"})
            continue
        results.append(analyze_video_clip(path,clip["asset_id"],clip.get("expected_subjects",[]),
                        embedder,base_dir,sample_count,threshold,ffmpeg,ffprobe,timeout))
    return {"schema_version":"1.0.0","engine":"sampled_video_frame_reference_similarity",
            "embedder":embedder.name,"semantic_video_analysis_performed":True,
            "identity_verification_performed":False,
            "summary":{"clip_count":len(results),"pass_count":sum(x["status"]=="pass" for x in results),
                       "review_count":sum(x["status"]=="review" for x in results),
                       "not_compared_count":sum(x["status"]=="not_compared" for x in results)},
            "results":results,
            "limitations":["Only evenly spaced sampled frames are compared; events between samples can be missed.",
                           "Image embeddings do not verify identity, exact wardrobe, props, motion quality, lip-sync, or temporal continuity.",
                           "Similarity thresholds must be calibrated for the chosen model and production style.",
                           "Human review remains required."]}

def main() -> None:
    parser=argparse.ArgumentParser(description="Compare sampled generated-video frames with approved local references.")
    parser.add_argument("input",type=Path,help="JSON containing clips and expected_subjects")
    parser.add_argument("--base-dir",type=Path,default=Path("."))
    parser.add_argument("--model",default="ViT-B-32")
    parser.add_argument("--checkpoint",required=True,type=Path)
    parser.add_argument("--device",default="cpu")
    parser.add_argument("--samples",type=int,default=5)
    parser.add_argument("--threshold",type=float,default=0.72)
    parser.add_argument("--ffmpeg",default="ffmpeg")
    parser.add_argument("--ffprobe",default="ffprobe")
    parser.add_argument("--timeout",type=float,default=60)
    parser.add_argument("--output",type=Path,default=Path("build/video_understanding_report.json"))
    args=parser.parse_args()
    document=json.loads(args.input.read_text(encoding="utf-8"))
    embedder=OpenCLIPImageEmbedder(args.model,args.checkpoint,args.device)
    report=analyze_video_manifest(document,embedder,args.base_dir,args.samples,args.threshold,args.ffmpeg,args.ffprobe,args.timeout)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(f"Compared {report['summary']['clip_count']} clips: {report['summary']['pass_count']} pass, "
          f"{report['summary']['review_count']} review, {report['summary']['not_compared_count']} not compared.")

if __name__=="__main__":
    main()
