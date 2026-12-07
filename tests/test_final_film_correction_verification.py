import json, tempfile, unittest
from pathlib import Path
from quality.final_film_correction_verification import verify_final_film_correction_jobs, record_final_film_correction_decisions

class CorrectionVerificationTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
  self.folder=self.root/"build/scene-to-shot/film"; self.folder.mkdir(parents=True)
  for name,body in [("final-film-correction-handoff.json",{"project_id":"film","source_hashes":{}}),
                    ("final-film-correction-jobs.json",{"project_id":"film","items":[{"job_id":"retry-s1-video","shot_id":"s1","engine":"video","status":"awaiting_approval"}]}),
                    ("production_package.json",{"generation_jobs":[{"shot_id":"s1","engine":"video","width":640,"height":360,"fps":24}]})]:
   (self.folder/name).write_text(json.dumps(body))
  (self.folder/"final-film-review.json").write_text("{}")
  (self.folder/"assembly-plan.json").write_text("{}")
  (self.folder/"final_film.mp4").write_bytes(b"original")
  (self.folder/"assembly-quality-report.json").write_text("{}")
  from quality.final_film_corrections import _hash
  handoff=json.loads((self.folder/"final-film-correction-handoff.json").read_text())
  handoff["source_hashes"]={"review":_hash(self.folder/"final-film-review.json"),"assembly_plan":_hash(self.folder/"assembly-plan.json"),
   "film":_hash(self.folder/"final_film.mp4"),"quality_report":_hash(self.folder/"assembly-quality-report.json"),
   "production_package":_hash(self.folder/"production_package.json")}
  (self.folder/"final-film-correction-handoff.json").write_text(json.dumps(handoff))
  self.output=self.root/"build/generated_video/retry-s1.mp4"; self.output.parent.mkdir(parents=True); self.output.write_bytes(b"candidate-video")
  job={"job_id":"retry-s1-video","engine":"video","shot_id":"s1","status":"succeeded",
   "result":{"local_output":str(self.output)}}
  (self.root/"build/generation-jobs").mkdir(parents=True)
  (self.root/"build/generation-jobs/retry-s1-video.json").write_text(json.dumps(job))
 def tearDown(self): self.tmp.cleanup()
 def test_technical_pass_still_requires_human_review(self):
  from unittest.mock import patch
  with patch("quality.final_film_correction_verification.inspect_video",return_value={"status":"inspected","width":640,"height":360,"frame_rate":"24/1","duration_seconds":4,"issues":[]}):
   result=verify_final_film_correction_jobs(self.root,"film")
  self.assertEqual(result["results"][0]["verification_status"],"review_required")
  self.assertFalse(result["results"][0]["replacement_accepted"])
 def test_human_acceptance_is_hash_bound_and_does_not_replace_original(self):
  from unittest.mock import patch
  with patch("quality.final_film_correction_verification.inspect_video",return_value={"status":"inspected","width":640,"height":360,"frame_rate":"24/1","duration_seconds":4,"issues":[]}):
   verify_final_film_correction_jobs(self.root,"film")
  result=record_final_film_correction_decisions(self.root,"film","Director",[{"job_id":"retry-s1-video","decision":"accept","notes":"Compared with approved references"}])
  self.assertEqual(result["accepted_count"],1)
  self.assertEqual((self.folder/"final_film.mp4").read_bytes(),b"original")
  with self.assertRaisesRegex(ValueError,"already recorded"):
   record_final_film_correction_decisions(self.root,"film","Director",[{"job_id":"retry-s1-video","decision":"reject"}])
 def test_tampered_candidate_cannot_be_accepted(self):
  from unittest.mock import patch
  with patch("quality.final_film_correction_verification.inspect_video",return_value={"status":"inspected","width":640,"height":360,"frame_rate":"24/1","duration_seconds":4,"issues":[]}):
   verify_final_film_correction_jobs(self.root,"film")
  self.output.write_bytes(b"tampered")
  with self.assertRaisesRegex(ValueError,"changed after verification"):
   record_final_film_correction_decisions(self.root,"film","Director",[{"job_id":"retry-s1-video","decision":"accept"}])
 def test_frame_rate_mismatch_requires_technical_review(self):
  from unittest.mock import patch
  with patch("quality.final_film_correction_verification.inspect_video",return_value={"status":"inspected","width":640,"height":360,"frame_rate":"30/1","duration_seconds":4,"issues":[]}):
   result=verify_final_film_correction_jobs(self.root,"film")
  self.assertIn("output_frame_rate_mismatch",result["results"][0]["issues"])

 def test_missing_ffprobe_blocks_human_acceptance(self):
  from unittest.mock import patch
  with patch("quality.final_film_correction_verification.inspect_video",return_value={"status":"not_inspected","issues":[{"code":"ffprobe_unavailable","severity":"warning"}]}):
   result=verify_final_film_correction_jobs(self.root,"film")
  self.assertEqual(result["results"][0]["verification_status"],"failed")
  with self.assertRaisesRegex(ValueError,"only technically valid"):
   record_final_film_correction_decisions(self.root,"film","Director",[{"job_id":"retry-s1-video","decision":"accept"}])
\n def test_invalid_project_id_rejected(self):
  with self.assertRaises(ValueError): verify_final_film_correction_jobs(self.root,"../bad")

if __name__=="__main__": unittest.main()
