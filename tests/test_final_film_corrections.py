import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from quality.final_film_corrections import build_final_film_correction_handoff, prepare_final_film_correction_jobs

class FinalFilmCorrectionTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
  self.folder=self.root/"build/scene-to-shot/film"; self.folder.mkdir(parents=True)
  (self.folder/"assembly-plan.json").write_text(json.dumps({"segments":[{"shot_id":"s1"}]}))
  (self.folder/"final_film.mp4").write_bytes(b"film")
  (self.folder/"assembly-quality-report.json").write_text(json.dumps({"status":"passed"}))
  package={"project":{"project_id":"film"},"shots":[{"shot_id":"s1","scene_id":"sc1"}],
   "generation_jobs":[{"shot_id":"s1","engine":"image","prompt":"Original image prompt","negative_prompt":"bad","width":1024,"height":576},
    {"shot_id":"s1","engine":"video","prompt":"Original video prompt","negative_prompt":"bad","width":1024,"height":576,"fps":24,"duration_seconds":4}]}
  (self.folder/"production_package.json").write_text(json.dumps(package))
  review={"project_id":"film","reviewer":"Director","status":"needs_correction","shots":[
   {"shot_id":"s1","decision":"needs_correction","finding_code":"face_appearance_mismatch","notes":"Face differs"}]}
  (self.folder/"final-film-review.json").write_text(json.dumps(review))
 def tearDown(self): self.tmp.cleanup()
 def test_handoff_routes_visual_finding_to_image_candidate(self):
  result=build_final_film_correction_handoff(self.root,"film")
  self.assertEqual(result["corrections"][0]["route"]["action"],"image_keyframe_regeneration_candidate")
  self.assertEqual(result["corrections"][0]["generation_candidate"]["original_prompt"],"Original image prompt")
  self.assertFalse(json.loads((self.folder/"final-film-correction-handoff.json").read_text())["safety"]["generation_executed"])
 def test_audio_finding_is_advisory_not_generation(self):
  data=json.loads((self.folder/"final-film-review.json").read_text()); data["shots"][0]["finding_code"]="voice_mismatch"
  (self.folder/"final-film-review.json").write_text(json.dumps(data))
  result=build_final_film_correction_handoff(self.root,"film")
  self.assertEqual(result["corrections"][0]["route"]["action"],"audio_correction")
  self.assertIsNone(result["corrections"][0]["generation_candidate"])
 def test_source_tampering_invalidates_handoff(self):
  build_final_film_correction_handoff(self.root,"film")
  (self.folder/"final_film.mp4").write_bytes(b"changed")
  with self.assertRaisesRegex(ValueError,"source changed"):
   prepare_final_film_correction_jobs(self.root,"film",{"reviewer":"Director","shot_ids":["s1"]})
 def test_retry_preparation_is_awaiting_approval_only(self):
  build_final_film_correction_handoff(self.root,"film")
  with patch("production.generation_launcher.prepare_generation_job",return_value={"message":"Prepared only"}) as prepare:
   result=prepare_final_film_correction_jobs(self.root,"film",{"reviewer":"Director","shot_ids":["s1"],"image_model_path":"models/test.safetensors","job_id_prefix":"retry"})
  self.assertEqual(result["items"][0]["status"],"awaiting_approval")
  self.assertFalse(prepare.call_args.args[1].get("auto_approve",False))
  self.assertFalse(json.loads((self.folder/"final-film-correction-jobs.json").read_text())["automatic_execution_performed"])

 def test_only_explicitly_approved_revised_prompt_is_used(self):
  data=json.loads((self.folder/"final-film-review.json").read_text())
  data["shots"][0]["revised_prompt"]="Correct the face while preserving approved wardrobe."
  data["shots"][0]["prompt_approved"]=True
  (self.folder/"final-film-review.json").write_text(json.dumps(data))
  build_final_film_correction_handoff(self.root,"film")
  captured={}
  def prepare(root,body):
   captured.update(body); return {"message":"Prepared only"}
  with patch("production.generation_launcher.prepare_generation_job",side_effect=prepare):
   prepare_final_film_correction_jobs(self.root,"film",{"reviewer":"Director","shot_ids":["s1"],"image_model_path":"models/test.safetensors"})
  self.assertEqual(captured["prompt"],"Correct the face while preserving approved wardrobe.")
\n def test_unknown_project_and_issue_rejected(self):
  with self.assertRaises(ValueError): build_final_film_correction_handoff(self.root,"../bad")
  data=json.loads((self.folder/"final-film-review.json").read_text()); data["shots"][0]["finding_code"]="run_shell"
  (self.folder/"final-film-review.json").write_text(json.dumps(data))
  with self.assertRaisesRegex(ValueError,"unsupported"):
   build_final_film_correction_handoff(self.root,"film")

if __name__=="__main__": unittest.main()
