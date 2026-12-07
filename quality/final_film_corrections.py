"""Hash-bound correction handoff from human final-film review to controlled generation."""
from __future__ import annotations
import hashlib, json, re
from datetime import datetime, timezone
from pathlib import Path
from quality.correction_router import route_correction

ISSUES = {
 "expected_entity_not_detected", "unexpected_entity_detected",
 "duplicate_entity_detection_in_frame", "face_appearance_mismatch",
 "region_appearance_mismatch", "low_visual_change_stretch", "motion_artifact",
 "wrong_camera_motion", "abrupt_visual_change_suspected", "clip_duration_mismatch",
 "shot_order_mismatch", "pacing_issue", "transition_issue", "audio_sync_offset",
 "technical_video_issue", "missing_dialogue_audio", "dialogue_quality_issue",
 "voice_mismatch", "tts_failure", "missing_sound_effect", "sound_effect_mismatch",
 "music_issue", "ambience_issue", "audio_mix_issue", "audio_clipping",
 "technical_image_issue", "image_decode_failure", "semantic_visual_review",
 "face_appearance_requires_review", "region_appearance_requires_review",
 "unassigned_detection_requires_human_mapping", "no_frames_supplied"
}
def _safe(root, rel):
 p=(root/rel).resolve()
 if not p.is_relative_to(root.resolve()): raise ValueError("correction path escapes project root")
 return p
def _hash(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
 return h.hexdigest()
def build_final_film_correction_handoff(root, project_id):
 root=Path(root).resolve()
 if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}",str(project_id)): raise ValueError("invalid project_id")
 folder=f"build/scene-to-shot/{project_id}"
 review=_safe(root,folder+"/final-film-review.json")
 plan=_safe(root,folder+"/assembly-plan.json")
 film=_safe(root,folder+"/final_film.mp4")
 qc=_safe(root,folder+"/assembly-quality-report.json")
 package=_safe(root,folder+"/production_package.json")
 if not all(p.is_file() for p in (review,plan,film,qc,package)): raise ValueError("review, assembly plan, film, QC report and production package are required")
 r=json.loads(review.read_text()); p=json.loads(plan.read_text()); pkg=json.loads(package.read_text())
 if r.get("project_id")!=project_id: raise ValueError("review project does not match")
 shot_index={x.get("shot_id"):x for x in pkg.get("shots",[]) if isinstance(x,dict)}
 planned={(x.get("shot_id"),x.get("engine")):x for x in pkg.get("generation_jobs",[]) if isinstance(x,dict)}
 items=[]
 for shot_review in r.get("shots",[]):
  code=shot_review.get("finding_code")
  if not code: continue
  if code not in ISSUES: raise ValueError("unsupported correction finding code: "+str(code))
  shot_id=shot_review.get("shot_id")
  shot=shot_index.get(shot_id,{})
  route=route_correction([{"issue":code}],[])
  engine={"image_keyframe_regeneration_candidate":"image","video_regeneration_candidate":"video"}.get(route["action"])
  planned_job=planned.get((shot_id,engine)) if engine else None
  items.append({"shot_id":shot_id,"scene_id":shot.get("scene_id"),"issue":code,
   "reviewer_notes":shot_review.get("notes",""),"route":route,
   "generation_candidate":({"engine":engine,"original_prompt":planned_job.get("prompt"),
      "revised_prompt":shot_review.get("revised_prompt",""),"prompt_approved":shot_review.get("prompt_approved") is True,
      "negative_prompt":planned_job.get("negative_prompt",""),"width":planned_job.get("width"),
      "height":planned_job.get("height"),"fps":planned_job.get("fps"),
      "duration_seconds":planned_job.get("duration_seconds"),"reference_asset_ids":planned_job.get("reference_asset_ids",[])}
      if planned_job else None),
   "status":"awaiting_human_configuration" if engine else "advisory_only",
   "next_step":("Prepare a new controlled "+engine+" generation job; then separately approve and execute it."
       if engine else "Use the existing audio, timeline, technical-repair or manual-review workflow; no media change was made.")})
 handoff={"schema_version":"1.0.0","project_id":project_id,"created_at":datetime.now(timezone.utc).isoformat(),
  "reviewer":r.get("reviewer"),"review_status":r.get("status"),
  "source_hashes":{"review":_hash(review),"assembly_plan":_hash(plan),"film":_hash(film),"quality_report":_hash(qc),"production_package":_hash(package)},
  "corrections":items,"summary":{"findings":len(items),"image_candidates":sum(x["route"]["action"]=="image_keyframe_regeneration_candidate" for x in items),
   "video_candidates":sum(x["route"]["action"]=="video_regeneration_candidate" for x in items),
   "non_generation_routes":sum(x["generation_candidate"] is None for x in items)},
  "safety":{"prompts_rewritten":False,"generation_prepared":False,"generation_executed":False,"human_approval_required":True}}
 out=_safe(root,folder+"/final-film-correction-handoff.json")
 out.write_text(json.dumps(handoff,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
 return {"status":"handoff_created","report_file":str(out.relative_to(root)),"summary":handoff["summary"],"corrections":items}
def prepare_final_film_correction_jobs(root, project_id, payload):
 from production.generation_launcher import prepare_generation_job
 root=Path(root).resolve()
 if not isinstance(payload,dict): raise ValueError("payload must be an object")
 folder=f"build/scene-to-shot/{project_id}"
 handoff_path=_safe(root,folder+"/final-film-correction-handoff.json")
 package_path=_safe(root,folder+"/production_package.json")
 if not handoff_path.is_file() or not package_path.is_file(): raise ValueError("build a correction handoff first")
 handoff=json.loads(handoff_path.read_text()); package=json.loads(package_path.read_text())
 for name,rel in (("review",folder+"/final-film-review.json"),("assembly_plan",folder+"/assembly-plan.json"),("film",folder+"/final_film.mp4"),("quality_report",folder+"/assembly-quality-report.json"),("production_package",folder+"/production_package.json")):
  if _hash(_safe(root,rel))!=handoff["source_hashes"][name]: raise ValueError("source changed after correction handoff; rebuild the handoff")
 reviewer=str(payload.get("reviewer","")).strip()
 if not reviewer: raise ValueError("named reviewer required to prepare correction jobs")
 selected=payload.get("shot_ids")
 if not isinstance(selected,list) or not selected or len(set(selected))!=len(selected): raise ValueError("select one or more correction shot IDs")
 prefix=str(payload.get("job_id_prefix","film-fix"))
 if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,35}",prefix): raise ValueError("invalid job_id_prefix")
 prepared=[]
 for item in handoff["corrections"]:
  if item["shot_id"] not in selected or not item.get("generation_candidate"): continue
  candidate=item["generation_candidate"]; engine=candidate["engine"]
  model=str(payload.get("image_model_path" if engine=="image" else "video_model_path","")).strip()
  if not model: raise ValueError(engine+" model path required")
  job_id=prefix+"-"+re.sub(r"[^A-Za-z0-9_-]","-",item["shot_id"])+"-"+engine
  body={"engine":engine,"job_id":job_id,"server":payload.get("server","http://127.0.0.1:8188"),
   "model_path":model,"workflow_template_path":payload.get("workflow_template_path","") if engine=="video" else "",
   "prompt":candidate["revised_prompt"].strip() if candidate.get("prompt_approved") else candidate["original_prompt"],"negative_prompt":candidate["negative_prompt"],
   "width":candidate["width"],"height":candidate["height"],"fps":candidate.get("fps"),
   "duration_seconds":candidate.get("duration_seconds"),"project_id":project_id,"scene_id":item.get("scene_id"),
   "shot_id":item["shot_id"]}
  try:
   result=prepare_generation_job(root,body)
   prepared.append({"shot_id":item["shot_id"],"engine":engine,"job_id":job_id,"status":"awaiting_approval","message":result["message"]})
  except Exception as exc:
   prepared.append({"shot_id":item["shot_id"],"engine":engine,"job_id":job_id,"status":"blocked","error":str(exc)[:1500]})
 out=_safe(root,folder+"/final-film-correction-jobs.json")
 report={"schema_version":"1.0.0","project_id":project_id,"reviewer":reviewer,
  "created_at":datetime.now(timezone.utc).isoformat(),"items":prepared,
  "automatic_approval_performed":False,"automatic_execution_performed":False}
 out.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
 return {"status":"prepared_review_required" if any(x["status"]=="awaiting_approval" for x in prepared) else "no_jobs_prepared",
  "report_file":str(out.relative_to(root)),"items":prepared,
  "message":"Correction jobs prepared only. Approve and execute each job separately in the unified generation launcher."}
