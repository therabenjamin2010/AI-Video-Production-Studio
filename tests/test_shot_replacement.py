import hashlib, json, tempfile, unittest
from pathlib import Path
from production.shot_replacement import (prepare_shot_replacement_revision, prepare_revision_render_approval, render_approved_revision)
from unittest.mock import patch, Mock


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ShotReplacementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project = "film"
        self.folder = self.root / "build/scene-to-shot/film"
        self.folder.mkdir(parents=True)
        (self.folder / "final-film-review.json").write_text("{}")
        (self.folder / "final_film.mp4").write_bytes(b"original-film")
        (self.folder / "assembly-quality-report.json").write_text('{"status":"passed"}')
        (self.folder / "production_package.json").write_text('{"project_id":"film"}')
        self.old = self.root / "build/generated_video/old.mp4"
        self.old.parent.mkdir(parents=True)
        self.old.write_bytes(b"old-video")
        self.new = self.root / "build/generated_video/new.mp4"
        self.new.write_bytes(b"new-video")
        self.plan = {"project_id":"film","status":"ready_for_review","canvas":{"width":640,"height":360,"fps":24},"duration_seconds":3,"segments":[
            {"shot_id":"shot-1","kind":"video","media_file":"build/generated_video/old.mp4","duration_seconds":3}],
            "asset_fingerprints":{"build/generated_video/old.mp4":digest(self.old)}}
        (self.folder / "assembly-plan.json").write_text(json.dumps(self.plan))
        handoff = {"project_id":"film","source_hashes":{
            "review":digest(self.folder/"final-film-review.json"),
            "assembly_plan":digest(self.folder/"assembly-plan.json"),
            "film":digest(self.folder/"final_film.mp4"),
            "quality_report":digest(self.folder/"assembly-quality-report.json"),
            "production_package":digest(self.folder/"production_package.json")}}
        (self.folder/"final-film-correction-handoff.json").write_text(json.dumps(handoff))
        (self.folder/"final-film-correction-jobs.json").write_text(json.dumps({"project_id":"film","items":[
            {"job_id":"retry-1","shot_id":"shot-1","engine":"video","status":"awaiting_approval"}]}))
        job = self.root/"build/generation-jobs/retry-1.json"
        job.parent.mkdir(parents=True)
        job.write_text('{"status":"succeeded"}')
        verification = {"project_id":"film",
            "source_handoff_sha256":digest(self.folder/"final-film-correction-handoff.json"),
            "source_jobs_sha256":digest(self.folder/"final-film-correction-jobs.json"),
            "results":[{"job_id":"retry-1","shot_id":"shot-1","verification_status":"review_required",
                "output_file":"build/generated_video/new.mp4","output_sha256":digest(self.new),
                "generation_job_sha256":digest(job)}]}
        (self.folder/"correction-verification-report.json").write_text(json.dumps(verification))
        decisions = {"project_id":"film","verification_report_sha256":digest(self.folder/"correction-verification-report.json"),
            "decisions":[{"job_id":"retry-1","decision":"accept","output_sha256":digest(self.new)}]}
        (self.folder/"correction-human-decisions.json").write_text(json.dumps(decisions))

    def tearDown(self):
        self.temp.cleanup()

    def test_creates_immutable_revision_and_one_use_render_approval(self):
        original_hash = digest(self.folder/"assembly-plan.json")
        result = prepare_shot_replacement_revision(self.root,"film","rev-1","Director",["retry-1"])
        self.assertEqual(result["status"],"revision_ready_for_review")
        self.assertTrue(result["original_plan_unchanged"])
        revision = self.root/result["plan_file"]
        plan = json.loads(revision.read_text())
        self.assertEqual(plan["segments"][0]["media_file"],"build/generated_video/new.mp4")
        self.assertEqual(digest(self.folder/"assembly-plan.json"),original_hash)
        approval = prepare_revision_render_approval(self.root,"film","rev-1","Director","approve-1")
        self.assertEqual(approval["status"],"approved_for_revision_render")
        with self.assertRaisesRegex(ValueError,"already been used"):
            prepare_revision_render_approval(self.root,"film","rev-1","Director","approve-1")


    @patch("quality.assembly_quality.audit_assembled_film", return_value={"status":"review_required","summary":{},"issues":[]})
    def test_revision_render_is_separate_and_preserves_original(self, audit):
        original = self.folder/"final_film.mp4"
        original_hash = digest(original)
        result = prepare_shot_replacement_revision(self.root,"film","rev-render","Director",["retry-1"])
        approval = prepare_revision_render_approval(self.root,"film","rev-render","Director","approve-render")
        output = self.root/result["plan_file"].replace("assembly-plan.json","final_film.mp4")
        def fake_run(*args, **kwargs):
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"revision-film")
            return Mock(returncode=0, stderr="")
        with patch("subprocess.run", side_effect=fake_run):
            rendered = render_approved_revision(self.root,"film","rev-render",approval["approval_file"],"Director")
        self.assertEqual(rendered["status"],"rendered")
        self.assertTrue(rendered["original_film_preserved"])
        self.assertEqual(digest(original),original_hash)
        self.assertEqual(rendered["quality_report_file"], result["plan_file"].replace("assembly-plan.json","assembly-quality-report.json"))


    def test_end_to_end_revision_review_and_release_gate(self):
        from quality.final_film_review import save_final_film_review
        from production.release_gate import evaluate_release_readiness, prepare_release_approval, confirm_release
        result = prepare_shot_replacement_revision(self.root,"film","rev-e2e","Director",["retry-1"])
        approval = prepare_revision_render_approval(self.root,"film","rev-e2e","Director","approve-e2e")
        output = self.root/result["plan_file"].replace("assembly-plan.json","final_film.mp4")
        def fake_run(*args, **kwargs):
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"completed-revision-film")
            return Mock(returncode=0, stderr="")
        def fake_audit(root, project_id, plan, output_file, ffprobe, ffmpeg, continuity_observations_file, report_file):
            report_path = Path(root) / report_file
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps({"status":"passed","issues":[],"summary":{}}))
            return {"status":"passed","summary":{},"issues":[],"report_file":report_file}
        with patch("subprocess.run", side_effect=fake_run), patch("quality.assembly_quality.audit_assembled_film", side_effect=fake_audit):
            rendered = render_approved_revision(self.root,"film","rev-e2e",approval["approval_file"],"Director")
        self.assertEqual(rendered["quality_status"],"passed")
        save_final_film_review(self.root,"film","Director",[{"shot_id":"shot-1","decision":"approved"}],revision_id="rev-e2e")
        relative = str(output.relative_to(self.root))
        manifest = {"release_status":"ready_for_human_release_approval",
            "project":{"project_id":"film","assembly_revision_id":"rev-e2e","required_roles":["film_master"]},
            "summary":{"missing_count":0,"missing_required_roles":[]},
            "issues":[],"assets":[{"asset_id":"master","role":"film_master","path":relative,
                "path_valid":True,"exists":True,"sha256":digest(output)}]}
        build = self.root/"build"
        (build/"delivery_manifest.json").write_text(json.dumps(manifest))
        (build/"qc_report.json").write_text(json.dumps({"release_qc_status":"passed"}))
        readiness = evaluate_release_readiness(self.root)
        self.assertTrue(readiness["ready"],readiness["blockers"])
        release = prepare_release_approval(self.root,"Director","revision-e2e-release")
        confirmed = confirm_release(self.root,release["approval_file"],"Director")
        self.assertEqual(confirmed["status"],"human_approved_ready")
        record = json.loads((build/"release_record.json").read_text())
        self.assertEqual(record["assembly_revision_id"],"rev-e2e")
        self.assertFalse(record["publishing_performed"])

    def test_rejects_unaccepted_candidate(self):
        decisions_path = self.folder/"correction-human-decisions.json"
        data = json.loads(decisions_path.read_text())
        data["decisions"][0]["decision"] = "reject"
        decisions_path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError,"only explicitly accepted"):
            prepare_shot_replacement_revision(self.root,"film","rev-2","Director",["retry-1"])

    def test_rejects_tampered_candidate_and_preserves_original(self):
        self.new.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError,"changed after human acceptance"):
            prepare_shot_replacement_revision(self.root,"film","rev-3","Director",["retry-1"])
        self.assertEqual(json.loads((self.folder/"assembly-plan.json").read_text())["segments"][0]["media_file"],
            "build/generated_video/old.mp4")

    def test_rejects_revision_asset_tampering_before_approval(self):
        result = prepare_shot_replacement_revision(self.root,"film","rev-4","Director",["retry-1"])
        self.new.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError,"revision input changed"):
            prepare_revision_render_approval(self.root,"film","rev-4","Director","approve-4")


if __name__ == "__main__":
    unittest.main()
