"""Scene-by-scene final film review, bound to the rendered film and QC report."""
from __future__ import annotations
import hashlib, json, re
from datetime import datetime, timezone
from pathlib import Path

def _safe_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value):
        raise ValueError("project_id must use 1-64 safe letters, numbers, underscores or hyphens")
    return value

def _inside(root, value):
    path = (root / value).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("review path escapes the project root")
    return path

def _hash(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024), b""): h.update(chunk)
    return h.hexdigest()

def _paths(root, project_id, revision_id=None):
    folder=f"build/scene-to-shot/{project_id}"
    if revision_id is not None:
        if not isinstance(revision_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", revision_id):
            raise ValueError("revision_id must be a safe identifier")
        folder += f"/assembly-revisions/{revision_id}"
    return (_inside(root, folder+"/assembly-plan.json"),
            _inside(root, folder+"/final_film.mp4"),
            _inside(root, folder+"/assembly-quality-report.json"),
            _inside(root, folder+"/final-film-review.json"))

def _subtitle_cues(path):
    if not path.is_file(): return []
    content=path.read_text(encoding="utf-8-sig")
    blocks=re.split(r"\r?\n\s*\r?\n",content.strip())
    cues=[]
    for block in blocks:
        lines=block.splitlines()
        if len(lines)<2: continue
        timing=next((line for line in lines if "-->" in line),None)
        if not timing: continue
        match=re.match(r"\s*(\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2},\d{3})",timing)
        if not match: continue
        def seconds(value):
            hh,mm,tail=value.split(":"); ss,ms=tail.split(",")
            return int(hh)*3600+int(mm)*60+int(ss)+int(ms)/1000
        text_lines=lines[lines.index(timing)+1:]
        cues.append({"start_seconds":seconds(match.group(1)),"end_seconds":seconds(match.group(2)),
            "text":" ".join(x.strip() for x in text_lines if x.strip())})
    return cues

def build_review_workspace(root, project_id, revision_id=None):
    root=Path(root).resolve(); project_id=_safe_id(project_id)
    plan_path, film, qc, review=_paths(root, project_id, revision_id)
    if not plan_path.is_file() or not film.is_file() or not qc.is_file():
        raise ValueError("rendered film, assembly plan and post-render quality report are required")
    plan=json.loads(plan_path.read_text(encoding="utf-8")); quality=json.loads(qc.read_text(encoding="utf-8"))
    cursor=0.0; shots=[]
    for segment in plan.get("segments", []):
        start=cursor; duration=float(segment.get("duration_seconds",0)); cursor+=duration
        shots.append({"shot_id":segment.get("shot_id"),"scene_id":segment.get("scene_id"),
            "order":segment.get("order"),"kind":segment.get("kind"),"start_seconds":round(start,3),
            "end_seconds":round(cursor,3),"duration_seconds":duration,
            "source_media":segment.get("media_file"),"media_url":"/api/media?path="+
                __import__("urllib.parse",fromlist=["quote"]).quote(segment.get("media_file",""),safe=""),
            "probe":segment.get("probe",{})})
    subtitle_relative=plan.get("subtitle_file") or f"build/scene-to-shot/{project_id}/final_film.srt"
    subtitle_path=_inside(root,subtitle_relative)
    subtitles=_subtitle_cues(subtitle_path)
    timeline=plan.get("audio_timeline") or {}
    events=[{"event_id":e.get("event_id"),"kind":e.get("kind"),"character_id":e.get("character_id"),
        "text":e.get("text"),"start_seconds":e.get("start_seconds"),"end_seconds":e.get("end_seconds"),
        "audio_file":e.get("audio_file")} for e in timeline.get("events",[])]
    return {"project_id":project_id,"revision_id":revision_id,"film_file":str(film.relative_to(root)),
        "film_url":"/api/media?path="+__import__("urllib.parse",fromlist=["quote"]).quote(str(film.relative_to(root)),safe=""),
        "duration_seconds":plan.get("duration_seconds"),"canvas":plan.get("canvas"),
        "shots":shots,"audio_events":events,"subtitle_cues":subtitles,"continuity":quality.get("continuity"),"quality_issues":quality.get("issues",[]),"quality":quality,
        "review":json.loads(review.read_text(encoding="utf-8")) if review.is_file() else None,
        "review_required":True}

def save_final_film_review(root, project_id, reviewer, reviews, overall_notes='', revision_id=None):
    root=Path(root).resolve(); project_id=_safe_id(project_id)
    if not isinstance(reviewer,str) or not reviewer.strip(): raise ValueError("a named human reviewer is required")
    if not isinstance(reviews,list): raise ValueError("reviews must be a list")
    if not isinstance(overall_notes,str) or len(overall_notes)>8000: raise ValueError("overall_notes must be text up to 8000 characters")
    plan_path, film, qc, report_path=_paths(root,project_id,revision_id)
    workspace=build_review_workspace(root,project_id,revision_id)
    shot_ids=[s["shot_id"] for s in workspace["shots"]]
    normalized={}
    for item in reviews:
        if not isinstance(item,dict): raise ValueError("each shot review must be an object")
        sid=item.get("shot_id"); decision=item.get("decision")
        if sid not in shot_ids or sid in normalized: raise ValueError("review contains an unknown or duplicate shot_id")
        if decision not in {"approved","needs_correction"}: raise ValueError("each shot decision must be approved or needs_correction")
        notes=item.get("notes","")
        if not isinstance(notes,str) or len(notes)>4000: raise ValueError("review notes must be text up to 4000 characters")
        finding_code=item.get("finding_code","")
        if finding_code:
            from quality.final_film_corrections import ISSUES
            if finding_code not in ISSUES: raise ValueError("unsupported correction finding code")
            if decision!="needs_correction": raise ValueError("a correction finding requires needs_correction decision")
        revised_prompt=item.get("revised_prompt","")
        prompt_approved=item.get("prompt_approved",False)
        if not isinstance(revised_prompt,str) or len(revised_prompt)>5000: raise ValueError("revised_prompt must be text up to 5000 characters")
        if not isinstance(prompt_approved,bool): raise ValueError("prompt_approved must be boolean")
        if prompt_approved and (not revised_prompt.strip() or not finding_code or decision!="needs_correction"):
            raise ValueError("an approved revised prompt requires a correction finding, non-empty prompt and needs_correction decision")
        normalized[sid]={"shot_id":sid,"decision":decision,"notes":notes.strip(),"finding_code":finding_code,
            "revised_prompt":revised_prompt.strip(),"prompt_approved":prompt_approved}
    missing=sorted(set(shot_ids)-set(normalized))
    if missing: raise ValueError("every shot must be reviewed; missing: "+", ".join(missing))
    rejected=[sid for sid,item in normalized.items() if item["decision"]!="approved"]
    status="needs_correction" if rejected else "approved"
    report={"schema_version":"1.0.0","project_id":project_id,"revision_id":revision_id,"status":status,
        "reviewer":reviewer.strip(),"reviewed_at":datetime.now(timezone.utc).isoformat(),
        "overall_notes":overall_notes.strip(),
        "film_file":str(film.relative_to(root)),"film_sha256":_hash(film),
        "quality_report_file":str(qc.relative_to(root)),"quality_report_sha256":_hash(qc),
        "assembly_plan_sha256":_hash(plan_path),"shot_count":len(shot_ids),
        "approved_shot_count":len(shot_ids)-len(rejected),"shots":[normalized[sid] for sid in shot_ids],
        "blockers":["shot_needs_correction:"+sid for sid in rejected],
        "note":"Human visual/audio review record only; it does not alter media or publish the film."}
    report_path.parent.mkdir(parents=True,exist_ok=True)
    report_path.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return {"status":status,"report_file":str(report_path.relative_to(root)),
        "shot_count":len(shot_ids),"approved_shot_count":report["approved_shot_count"],
        "blockers":report["blockers"],"message":"Final film review saved. "+("Review corrections before release." if rejected else "All shots have been signed off by the named reviewer.")}

def validate_final_film_review(root, project_id, revision_id=None):
    root=Path(root).resolve(); project_id=_safe_id(project_id)
    plan,film,qc,review=_paths(root,project_id,revision_id)
    if not review.is_file(): return {"ready":False,"blocker":"final_film_review_missing"}
    try: data=json.loads(review.read_text(encoding="utf-8"))
    except (OSError,json.JSONDecodeError): return {"ready":False,"blocker":"final_film_review_invalid"}
    if data.get("status")!="approved" or not str(data.get("reviewer","")).strip():
        return {"ready":False,"blocker":"final_film_review_not_approved"}
    if not all(p.is_file() for p in (plan,film,qc)):
        return {"ready":False,"blocker":"final_film_review_source_missing"}
    try:
        plan_data=json.loads(plan.read_text(encoding="utf-8"))
        expected=[x.get("shot_id") for x in plan_data.get("segments",[])]
        shot_reviews=data.get("shots")
        if (data.get("project_id")!=project_id or data.get("revision_id")!=revision_id or not expected or not isinstance(shot_reviews,list)
                or data.get("shot_count")!=len(expected) or data.get("approved_shot_count")!=len(expected)
                or [x.get("shot_id") for x in shot_reviews if isinstance(x,dict)]!=expected
                or any(not isinstance(x,dict) or x.get("decision")!="approved" for x in shot_reviews)
                or data.get("blockers")):
            return {"ready":False,"blocker":"final_film_review_incomplete"}
    except (OSError,json.JSONDecodeError,AttributeError):
        return {"ready":False,"blocker":"final_film_review_invalid"}
    if data.get("film_sha256")!=_hash(film) or data.get("quality_report_sha256")!=_hash(qc) or data.get("assembly_plan_sha256")!=_hash(plan):
        return {"ready":False,"blocker":"final_film_review_source_changed"}
    return {"ready":True,"report_file":str(review.relative_to(root)),"report_sha256":_hash(review),
        "reviewer":data["reviewer"],"film_sha256":data["film_sha256"],
        "quality_report_sha256":data["quality_report_sha256"]}
