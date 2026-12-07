import json, tempfile, unittest
from pathlib import Path
from quality.final_film_review import build_review_workspace, save_final_film_review, validate_final_film_review

class FinalFilmReviewTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name); self.folder=self.root/"build/scene-to-shot/film"; self.folder.mkdir(parents=True)
  (self.folder/"assembly-plan.json").write_text(json.dumps({"duration_seconds":5,"canvas":{"width":1280,"height":720,"fps":24},"segments":[{"shot_id":"s1","scene_id":"sc1","order":1,"kind":"video","media_file":"build/clip.mp4","duration_seconds":2},{"shot_id":"s2","scene_id":"sc1","order":2,"kind":"video","media_file":"build/clip2.mp4","duration_seconds":3}],"audio_timeline":{"events":[{"event_id":"d1","kind":"dialogue","text":"Hello","start_seconds":0,"end_seconds":1}]}}))
  (self.folder/"final_film.mp4").write_bytes(b"film"); (self.folder/"assembly-quality-report.json").write_text(json.dumps({"status":"passed"}))
 def tearDown(self): self.tmp.cleanup()
 def test_workspace_orders_shots_and_times(self):
  d=build_review_workspace(self.root,"film"); self.assertEqual([x["shot_id"] for x in d["shots"]],["s1","s2"]); self.assertEqual(d["shots"][1]["start_seconds"],2)
 def test_every_shot_required_and_review_hash_bound(self):
  with self.assertRaisesRegex(ValueError,"every shot"): save_final_film_review(self.root,"film","Director",[{"shot_id":"s1","decision":"approved"}])
  reviews=[{"shot_id":x,"decision":"approved"} for x in ("s1","s2")]
  self.assertEqual(save_final_film_review(self.root,"film","Director",reviews)["status"],"approved")
  self.assertTrue(validate_final_film_review(self.root,"film")["ready"])
  (self.folder/"final_film.mp4").write_bytes(b"changed")
  self.assertEqual(validate_final_film_review(self.root,"film")["blocker"],"final_film_review_source_changed")

 def test_workspace_parses_subtitle_cues(self):
  (self.folder/"final_film.srt").write_text("1\n00:00:01,000 --> 00:00:02,500\nHello there\n",encoding="utf-8")
  d=build_review_workspace(self.root,"film")
  self.assertEqual(d["subtitle_cues"][0]["text"],"Hello there")
  self.assertEqual(d["subtitle_cues"][0]["start_seconds"],1.0)
 def test_needs_correction_blocks(self):
  reviews=[{"shot_id":"s1","decision":"approved"},{"shot_id":"s2","decision":"needs_correction"}]
  self.assertEqual(save_final_film_review(self.root,"film","Director",reviews)["status"],"needs_correction")
  self.assertFalse(validate_final_film_review(self.root,"film")["ready"])

 def test_release_validation_requires_every_shot_signed(self):
  reviews=[{"shot_id":"s1","decision":"approved"},{"shot_id":"s2","decision":"approved"}]
  save_final_film_review(self.root,"film","Director",reviews)
  report=self.folder/"final-film-review.json"
  data=json.loads(report.read_text())
  data["shots"]=data["shots"][:1]
  report.write_text(json.dumps(data))
  self.assertEqual(validate_final_film_review(self.root,"film")["blocker"],"final_film_review_incomplete")

 def test_correction_finding_is_saved_with_needs_correction(self):
  reviews=[{"shot_id":"s1","decision":"needs_correction","finding_code":"face_appearance_mismatch"},{"shot_id":"s2","decision":"approved"}]
  save_final_film_review(self.root,"film","Director",reviews)
  data=json.loads((self.folder/"final-film-review.json").read_text())
  self.assertEqual(data["shots"][0]["finding_code"],"face_appearance_mismatch")
  with self.assertRaisesRegex(ValueError,"requires needs_correction"):
   save_final_film_review(self.root,"film","Director",[{"shot_id":"s1","decision":"approved","finding_code":"voice_mismatch"},{"shot_id":"s2","decision":"approved"}])

 def test_revised_prompt_requires_explicit_approval_and_correction(self):
  with self.assertRaisesRegex(ValueError,"requires a correction finding"):
   save_final_film_review(self.root,"film","Director",[{"shot_id":"s1","decision":"needs_correction","revised_prompt":"fix face","prompt_approved":True},{"shot_id":"s2","decision":"approved"}])
  reviews=[{"shot_id":"s1","decision":"needs_correction","finding_code":"face_appearance_mismatch","revised_prompt":"Fix face, preserve wardrobe","prompt_approved":True},{"shot_id":"s2","decision":"approved"}]
  result=save_final_film_review(self.root,"film","Director",reviews)
  data=json.loads((self.folder/"final-film-review.json").read_text())
  self.assertTrue(data["shots"][0]["prompt_approved"])
  self.assertEqual(data["shots"][0]["revised_prompt"],"Fix face, preserve wardrobe")

 def test_revision_has_independent_review_and_hash_binding(self):
  revision=self.folder/"assembly-revisions"/"rev-1"; revision.mkdir(parents=True)
  (revision/"assembly-plan.json").write_text(json.dumps({"duration_seconds":2,"canvas":{"width":1280,"height":720,"fps":24},"segments":[{"shot_id":"s1","scene_id":"sc1","order":1,"kind":"video","media_file":"build/clip.mp4","duration_seconds":2}]}))
  (revision/"final_film.mp4").write_bytes(b"revised-film")
  (revision/"assembly-quality-report.json").write_text(json.dumps({"status":"passed"}))
  reviews=[{"shot_id":"s1","decision":"approved"}]
  saved=save_final_film_review(self.root,"film","Director",reviews,revision_id="rev-1")
  self.assertEqual(saved["status"],"approved")
  self.assertTrue(validate_final_film_review(self.root,"film","rev-1")["ready"])
  self.assertEqual(validate_final_film_review(self.root,"film")["blocker"],"final_film_review_missing")
  (revision/"final_film.mp4").write_bytes(b"tampered")
  self.assertEqual(validate_final_film_review(self.root,"film","rev-1")["blocker"],"final_film_review_source_changed")

 def test_path_traversal_project_id_rejected(self):
  with self.assertRaises(ValueError): build_review_workspace(self.root,"../secret")

if __name__=="__main__": unittest.main()
