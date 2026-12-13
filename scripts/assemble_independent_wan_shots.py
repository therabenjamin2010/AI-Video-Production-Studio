#!/usr/bin/env python3
"""Assemble independently generated Wan clips into a multi-shot video."""
from __future__ import annotations
import argparse, hashlib, json, subprocess
from pathlib import Path

def sha256(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024), b""): h.update(block)
    return h.hexdigest()

def main() -> int:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--shot", action="append", required=True, help="Input clip; repeat for each independent shot.")
    p.add_argument("--duration", type=float, default=3.0)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--allow-duplicate-content", action="store_true")
    a=p.parse_args()
    clips=[Path(x).resolve() for x in a.shot]
    if len(clips)<2: p.error("Multi-shot assembly requires at least two independent clips.")
    if a.duration<=0: p.error("--duration must be positive.")
    for c in clips:
        if not c.is_file() or c.stat().st_size<10000: raise SystemExit(f"Missing/undersized source clip: {c}")
    hashes=[sha256(c) for c in clips]
    if len(set(hashes)) != len(hashes) and not a.allow_duplicate_content:
        raise SystemExit("Duplicate source content detected; provide independently generated shots.")
    a.output.parent.mkdir(parents=True,exist_ok=True)
    cmd=["ffmpeg","-y"]
    for c in clips: cmd += ["-stream_loop","-1","-i",str(c)]
    filters=[]
    for i in range(len(clips)):
        filters.append(f"[{i}:v]trim=duration={a.duration},setpts=PTS-STARTPTS,scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,fps=16,setsar=1[v{i}]")
    concat="".join(f"[v{i}]" for i in range(len(clips)))+f"concat=n={len(clips)}:v=1:a=0[outv]"
    cmd += ["-filter_complex",";".join(filters+[concat]),"-map","[outv]","-an","-c:v","libx264","-preset","veryfast","-pix_fmt","yuv420p","-movflags","+faststart",str(a.output)]
    subprocess.run(cmd,check=True)
    probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration:stream=codec_name,width,height","-of","json",str(a.output)],capture_output=True,text=True,check=True)
    data=json.loads(probe.stdout)
    if not data.get("streams") or float(data.get("format",{}).get("duration",0)) < a.duration*len(clips)*0.95:
        raise SystemExit("Output failed duration/stream validation.")
    report={"status":"MULTI_SHOT_ASSEMBLY_PASSED","shot_count":len(clips),"independent_source_hashes":len(set(hashes)),"shots":[{"file":c.name,"bytes":c.stat().st_size,"sha256":h} for c,h in zip(clips,hashes)],"output":str(a.output),"output_probe":data}
    a.output.with_suffix(a.output.suffix+".report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2))
    return 0
if __name__=="__main__": raise SystemExit(main())
