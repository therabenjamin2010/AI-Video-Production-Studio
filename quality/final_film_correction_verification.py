"""Verify completed final-film correction jobs before any replacement is accepted.

Technical checks are automatic; character/wardrobe continuity requires structured
observations from a configured adapter or a human reviewer. This module never
replaces the original shot, edits a timeline, or approves a generation job.
"""
from __future__ import annotations
import hashlib, json, re, shutil, subprocess
from datetime import datetime, timezone
from pathlib import Path
from quality.video_qc import inspect_video
from quality.film_continuity import audit_film_continuity

def _safe(root, rel):
 p=(root/rel).resolve()
 if not p.is_relative_to(root.resolve()): raise ValueError("verification path escapes project root")
 return p
def _hash(path):
 h=hashlib.sha256()
 with path.open("rb") as f:
  for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
 return h.hexdigest()
def _image_qc(path, ffprobe):
 if not shutil.which(ffprobe):
  return {"status":"not_inspected","issues":[{"code":"ffprobe_unavailable","severity":"warning"}]}
 try:
  result=subprocess.run([ffprobe,"-v","error","-select_streams","v:0","-show_entries","stream=codec_name,width,height","-of","json",str(path)],capture_output=True,text=True,timeout=30,check=False)
 except (OSError,subprocess.TimeoutExpired) as exc:
  return {"status":"failed","issues":[{"code":"image_probe_failed","severity":"error","message":type(exc).__name__}]}
 if result.returncode:
  return {"status":"failed","issues":[{"code":"image_decode_failed","severity":"error","message":result.stderr[-800:]}]}
 try: streams=json.loads(result.stdout).get("streams",[])
 except json.JSONDecodeError: streams=[]
 stream=next((x for x in streams if x.get("width") and x.get("height")),None)
 if not stream: return {"status":"failed","issues":[{"code":"image_stream_missing","severity":"error"}]}
 return {"status":"passed","width":int(stream["width"]),"height":int(stream["height"]),"codec":stream.get("codec_name"),"issues":[]}
def verify_final_film_correction_jobs(root, project_id, ffprobe="ffprobe", observations_file=""):
 root=Path(root).resolve()
 if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}",str(project_id)): raise ValueError("invalid project_id")
 folder=f"build/scene-to-shot/{project_id}"
 jobs_file=_safe(root,folder+"/final-film-correction-jobs.json")
 handoff_file=_safe(root,folder+"/final-film-correction-handoff.json")
 package_file=_safe(root,folder+"/production_package.json")
 if not all(x.is_file() for x in (jobs_file,handoff_file,package_file)): raise ValueError("correction jobs, handoff and production package are required")
 jobs=json.loads(jobs_file.read_text()); handoff=json.loads(handoff_file.read_text()); package=json.loads(package_file.read_text())
 if jobs.get("project_id")!=project_id or handoff.get("project_id")!=project_id: raise ValueError("correction reports belong to another project")
 source_hashes=handoff.get("source_hashes",{})
 for name,rel in (("review",folder+"/final-film-review.json"),("assembly_plan",folder+"/assembly-plan.json"),("film",folder+"/final_film.mp4"),("quality_report",folder+"/assembly-quality-report.json"),("production_package",folder+"/production_package.json")):
  path=_safe(root,rel)
  if not path.is_file() or _hash(path)!=source_hashes.get(name): raise ValueError("original film/review inputs changed; rebuild correction handoff and jobs")
 observations=None
 if observations_file:
  obs_path=_safe(root,observations_file)
  if not obs_path.is_file(): raise ValueError("continuity observations file does not exist")
  observations=json.loads(obs_path.read_text(encoding="utf-8"))
  if not isinstance(observations,dict): raise ValueError("continuity observations must be a JSON object")
  continuity=audit_film_continuity(observations)
  continuity_by_shot={str(x.get("shot_id")):x for x in continuity.get("results",[])}
 else: continuity_by_shot={}
 package_jobs={(str(x.get("shot_id")),str(x.get("engine"))):x for x in package.get("generation_jobs",[]) if isinstance(x,dict)}
 verified=[]
 for entry in jobs.get("items",[]):
  if not isinstance(entry,dict): continue
  job_id=str(entry.get("job_id",""))
  base={"job_id":job_id,"shot_id":entry.get("shot_id"),"engine":entry.get("engine"),"generation_status":entry.get("status")}
  if entry.get("status")!="awaiting_approval":
   verified.append({**base,"verification_status":"not_ready","issues":["retry_job_not_prepared_or_blocked"]}); continue
  job_path=_safe(root,"build/generation-jobs/"+job_id+".json")
  if not job_path.is_file():
   verified.append({**base,"verification_status":"not_ready","issues":["generation_job_record_missing"]}); continue
  record=json.loads(job_path.read_text(encoding="utf-8"))
  if record.get("status")!="succeeded":
   verified.append({**base,"generation_status":record.get("status"),"verification_status":"not_ready","progress":record.get("progress"),"issues":["generation_not_succeeded"]}); continue
  result=record.get("result",{})
  local=result.get("local_output")
  raw_path=local.get("path") if isinstance(local,dict) else local
  if not isinstance(raw_path,str) or not raw_path.strip():
   verified.append({**base,"generation_status":"succeeded","verification_status":"failed","issues":["localized_output_path_missing"]}); continue
  candidate=Path(raw_path)
  output=(candidate if candidate.is_absolute() else root/candidate).resolve()
  if not output.is_relative_to(root) or not output.is_file():
   verified.append({**base,"generation_status":"succeeded","verification_status":"failed","issues":["output_missing_or_outside_project"]}); continue
  if output.stat().st_size<=0:
   verified.append({**base,"generation_status":"succeeded","verification_status":"failed","issues":["output_empty"]}); continue
  plan=package_jobs.get((str(entry.get("shot_id")),str(entry.get("engine"))),{})
  if entry.get("engine")=="video":
   technical=inspect_video(output,ffprobe=ffprobe,min_width=1,min_height=1,min_duration=0.1)
   if technical.get("status")=="inspected": technical["status"]="passed"
  else:
   technical=_image_qc(output,ffprobe)
  issues=[]
  if technical.get("status")!="passed": issues.extend(x.get("code","technical_qc_issue") for x in technical.get("issues",[]))
  expected_width=plan.get("width"); expected_height=plan.get("height")
  if technical.get("width") and expected_width and int(technical["width"])!=int(expected_width): issues.append("output_width_mismatch")
  if technical.get("height") and expected_height and int(technical["height"])!=int(expected_height): issues.append("output_height_mismatch")
  expected_fps=plan.get("fps")
  if entry.get("engine")=="video" and expected_fps and technical.get("frame_rate"):
   try:
    numerator,denominator=str(technical["frame_rate"]).split("/",1)
    actual_fps=float(numerator)/float(denominator)
    if abs(actual_fps-float(expected_fps))>0.1: issues.append("output_frame_rate_mismatch")
   except (ValueError,ZeroDivisionError): issues.append("output_frame_rate_unreadable")
  continuity=continuity_by_shot.get(str(entry.get("shot_id")))
  if continuity is None:
   continuity_result={"status":"review_required","reason":"no_structured_observations_for_shot"}
  else:
   continuity_result={"status":"passed" if continuity.get("status")=="pass" else "review_required","issues":continuity.get("issues",[])}
   if continuity.get("status")!="pass": issues.append("continuity_observation_requires_review")
  verified.append({**base,"generation_status":"succeeded","verification_status":"failed" if technical.get("status")!="passed" or any(x in issues for x in ("image_decode_failed","video_probe_failed","video_stream_missing","duration_below_minimum","output_width_mismatch","output_height_mismatch","output_frame_rate_mismatch","output_empty","output_missing_or_outside_project")) else "review_required",
   "output_file":str(output.relative_to(root)),"output_sha256":_hash(output),"output_size_bytes":output.stat().st_size,"generation_job_sha256":_hash(job_path),
   "technical_qc":technical,"continuity":continuity_result,"issues":issues,
   "replacement_accepted":False,"next_step":"Human must compare the candidate against approved character/environment references and the original shot, then explicitly accept or reject it."})
 summary={"candidate_count":len(verified),"ready_for_human_review":sum(x["verification_status"]=="review_required" for x in verified),
  "technical_failures":sum(x["verification_status"]=="failed" for x in verified),"not_ready":sum(x["verification_status"]=="not_ready" for x in verified)}
 report={"schema_version":"1.0.0","project_id":project_id,"created_at":datetime.now(timezone.utc).isoformat(),
  "source_handoff_sha256":_hash(handoff_file),"source_jobs_sha256":_hash(jobs_file),
  "observations_file":observations_file or None,"observations_sha256":_hash(_safe(root,observations_file)) if observations_file else None,"summary":summary,"results":verified,
  "safety":{"replacement_accepted":False,"original_media_modified":False,"timeline_modified":False,"release_approval_performed":False},
  "limitations":["Technical inspection checks decoding, streams and planned dimensions/frame rate only.",
   "Continuity observations are structured labels from a configured adapter or human reviewer, not independent pixel understanding.",
   "Visual similarity, performance, lip-sync, natural motion and creative quality still require human comparison."]}
 out=_safe(root,folder+"/correction-verification-report.json")
 out.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
 return {"status":"verification_complete","report_file":str(out.relative_to(root)),"summary":summary,"results":verified}


def record_final_film_correction_decisions(root, project_id, reviewer, decisions):
 """Record one-time human accept/reject decisions bound to the verified candidate bytes."""
 root=Path(root).resolve()
 if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}",str(project_id)): raise ValueError("invalid project_id")
 reviewer=str(reviewer).strip()
 if not reviewer: raise ValueError("named reviewer is required")
 folder=f"build/scene-to-shot/{project_id}"
 report_path=_safe(root,folder+"/correction-verification-report.json")
 handoff_path=_safe(root,folder+"/final-film-correction-handoff.json")
 jobs_path=_safe(root,folder+"/final-film-correction-jobs.json")
 out=_safe(root,folder+"/correction-human-decisions.json")
 if out.exists(): raise ValueError("human correction decisions already recorded; create a new correction cycle")
 if not all(x.is_file() for x in (report_path,handoff_path,jobs_path)): raise ValueError("verification report, handoff and jobs are required")
 report=json.loads(report_path.read_text())
 if report.get("project_id")!=project_id or report.get("source_handoff_sha256")!=_hash(handoff_path) or report.get("source_jobs_sha256")!=_hash(jobs_path):
  raise ValueError("verification report is stale; rerun verification")
 if report.get("observations_file"):
  obs=_safe(root,report["observations_file"])
  if not obs.is_file() or _hash(obs)!=report.get("observations_sha256"): raise ValueError("continuity observations changed; rerun verification")
 if not isinstance(decisions,list) or not decisions: raise ValueError("one or more candidate decisions are required")
 by_job={x.get("job_id"):x for x in report.get("results",[]) if isinstance(x,dict)}
 normalized=[]
 for item in decisions:
  if not isinstance(item,dict): raise ValueError("each decision must be an object")
  job_id=str(item.get("job_id","")); decision=item.get("decision")
  if decision not in {"accept","reject"}: raise ValueError("decision must be accept or reject")
  candidate=by_job.get(job_id)
  if not candidate or candidate.get("verification_status")!="review_required":
   raise ValueError("only technically valid candidates awaiting human review can be decided")
  candidate_path=_safe(root,candidate["output_file"])
  job_record_path=_safe(root,"build/generation-jobs/"+job_id+".json")
  if (not candidate_path.is_file() or _hash(candidate_path)!=candidate.get("output_sha256")
      or not job_record_path.is_file() or _hash(job_record_path)!=candidate.get("generation_job_sha256")):
   raise ValueError("candidate output or generation record changed after verification; rerun verification")
  notes=item.get("notes","")
  if not isinstance(notes,str) or len(notes)>4000: raise ValueError("decision notes must be text up to 4000 characters")
  normalized.append({"job_id":job_id,"shot_id":candidate["shot_id"],"decision":decision,
   "output_file":candidate["output_file"],"output_sha256":candidate["output_sha256"],
   "notes":notes.strip(),"decided_at":datetime.now(timezone.utc).isoformat()})
 if len({x["job_id"] for x in normalized})!=len(normalized): raise ValueError("duplicate candidate decisions")
 data={"schema_version":"1.0.0","project_id":project_id,"reviewer":reviewer,
  "created_at":datetime.now(timezone.utc).isoformat(),"verification_report_sha256":_hash(report_path),
  "decisions":normalized,"accepted_count":sum(x["decision"]=="accept" for x in normalized),
  "rejected_count":sum(x["decision"]=="reject" for x in normalized),
  "safety":{"original_media_replaced":False,"timeline_modified":False,"release_approved":False}}
 out.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
 return {"status":"human_decisions_recorded","report_file":str(out.relative_to(root)),
  "accepted_count":data["accepted_count"],"rejected_count":data["rejected_count"],
  "message":"Decisions recorded. Accepted files remain separate candidate assets; no original media or timeline was replaced."}
