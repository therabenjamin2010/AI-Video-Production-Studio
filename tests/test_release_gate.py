import json
import tempfile
import unittest
from pathlib import Path

from production.release_gate import (
    confirm_release, evaluate_release_readiness, prepare_release_approval,
)


class FinalReleaseGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "build").mkdir()
        (self.root / "build/master.mp4").write_bytes(b"master-video")
        (self.root / "build/qc_report.json").write_text(json.dumps({
            "release_qc_status": "passed", "summary": {"failed_count": 0}}))
        import hashlib
        asset = self.root / "build/master.mp4"
        self.manifest = {
            "release_status": "ready_for_human_release_approval",
            "project": {"project_id": "film"},
            "summary": {"missing_count": 0, "missing_required_roles": [], "required_role_count": 1},
            "issues": [],
            "assets": [{
                "asset_id": "master", "role": "film_master", "path": "build/master.mp4",
                "path_valid": True, "exists": True,
                "sha256": hashlib.sha256(asset.read_bytes()).hexdigest(),
            }],
        }
        self.write_manifest()

    def tearDown(self):
        self.temp.cleanup()

    def write_manifest(self):
        (self.root / "build/delivery_manifest.json").write_text(
            json.dumps(self.manifest, indent=2) + "\n", encoding="utf-8")

    def test_ready_requires_complete_manifest_and_passed_qc(self):
        result = evaluate_release_readiness(self.root)
        self.assertTrue(result["ready"])
        self.assertEqual(result["status"], "ready_for_human_approval")

    def test_malformed_manifest_sections_block_without_crashing(self):
        for section, value, blocker in (
            ("summary", [], "delivery_manifest_summary_invalid"),
            ("issues", {}, "delivery_manifest_issues_invalid"),
            ("project", None, "delivery_manifest_project_invalid"),
        ):
            original = self.manifest.get(section)
            self.manifest[section] = value
            self.write_manifest()
            result = evaluate_release_readiness(self.root)
            self.assertFalse(result["ready"])
            self.assertIn(blocker, result["blockers"])
            if original is None:
                self.manifest.pop(section, None)
            else:
                self.manifest[section] = original

    def test_missing_manifest_and_qc_block(self):
        (self.root / "build/delivery_manifest.json").unlink()
        (self.root / "build/qc_report.json").unlink()
        result = evaluate_release_readiness(self.root)
        self.assertFalse(result["ready"])
        self.assertIn("delivery_manifest_missing", result["blockers"])
        self.assertIn("release_qc_report_missing", result["blockers"])

    def test_failed_or_review_qc_blocks(self):
        for status in ("failed", "review"):
            (self.root / "build/qc_report.json").write_text(json.dumps({"release_qc_status": status}))
            self.assertFalse(evaluate_release_readiness(self.root)["ready"])

    def test_present_asset_without_sha256_is_blocked(self):
        self.manifest["assets"][0].pop("sha256")
        self.write_manifest()
        result = evaluate_release_readiness(self.root)
        self.assertFalse(result["ready"])
        self.assertTrue(any("delivery_asset_hash_missing_or_invalid" in x
                            for x in result["blockers"]))

    def test_malformed_asset_sha256_is_blocked(self):
        self.manifest["assets"][0]["sha256"] = "not-a-sha256"
        self.write_manifest()
        result = evaluate_release_readiness(self.root)
        self.assertFalse(result["ready"])
        self.assertTrue(any("delivery_asset_hash_missing_or_invalid" in x
                            for x in result["blockers"]))

    def test_changed_asset_hash_blocks_even_if_manifest_is_unchanged(self):
        (self.root / "build/master.mp4").write_bytes(b"changed video")
        result = evaluate_release_readiness(self.root)
        self.assertFalse(result["ready"])
        self.assertTrue(any("delivery_asset_hash_changed" in x for x in result["blockers"]))

    def test_manifest_and_qc_are_hash_bound_and_approval_is_one_use(self):
        prepared = prepare_release_approval(self.root, "Film Director", "release-001")
        self.assertEqual(prepared["status"], "approved_not_confirmed")
        confirmed = confirm_release(self.root, prepared["approval_file"], "Film Director")
        self.assertEqual(confirmed["status"], "human_approved_ready")
        release = json.loads((self.root / "build/release_record.json").read_text())
        self.assertFalse(release["publishing_performed"])
        self.assertTrue((self.root / "approvals/releases/consumed/release-001.json").is_file())
        with self.assertRaisesRegex(ValueError, "does not exist or was already consumed"):
            confirm_release(self.root, prepared["approval_file"], "Film Director")

    def test_qc_tampering_after_approval_blocks_confirmation(self):
        prepared = prepare_release_approval(self.root, "Director", "qc-tamper")
        (self.root / "build/qc_report.json").write_text(json.dumps({"release_qc_status": "passed", "changed": True}))
        with self.assertRaisesRegex(ValueError, "changed after approval"):
            confirm_release(self.root, prepared["approval_file"], "Director")

    def test_manifest_tampering_after_approval_blocks_confirmation(self):
        prepared = prepare_release_approval(self.root, "Director", "manifest-tamper")
        self.manifest["project"]["project_id"] = "changed"
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, "changed after approval"):
            confirm_release(self.root, prepared["approval_file"], "Director")

    def test_reviewer_is_required_and_must_match(self):
        with self.assertRaisesRegex(ValueError, "named human reviewer"):
            prepare_release_approval(self.root, "", "no-reviewer")
        prepared = prepare_release_approval(self.root, "Director", "reviewer-check")
        with self.assertRaisesRegex(ValueError, "must match"):
            confirm_release(self.root, prepared["approval_file"], "Someone Else")

    def test_external_asset_path_is_blocked(self):
        with tempfile.TemporaryDirectory() as outside:
            path = Path(outside) / "secret.mp4"
            path.write_bytes(b"not in project")
            self.manifest["assets"][0].update({"path": str(path), "sha256": "x"})
            self.write_manifest()
            result = evaluate_release_readiness(self.root)
        self.assertFalse(result["ready"])
        self.assertTrue(any("delivery_asset_path_invalid" in x for x in result["blockers"]))

    def test_scene_assembly_quality_must_pass_when_scene_film_exists(self):
        film_dir = self.root / "build/scene-to-shot/film"
        film_dir.mkdir(parents=True)
        (film_dir / "final_film.mp4").write_bytes(b"assembled")
        report = film_dir / "assembly-quality-report.json"
        report.write_text(json.dumps({"status": "review_required"}))
        result = evaluate_release_readiness(self.root)
        self.assertFalse(result["ready"])
        self.assertIn("assembly_quality_not_passed", result["blockers"])
        report.write_text(json.dumps({"status": "passed"}))
        self.assertIn("final_film_review_missing", evaluate_release_readiness(self.root)["blockers"])
        plan = film_dir / "assembly-plan.json"
        plan.write_text(json.dumps({"segments": [{"shot_id": "shot-1", "duration_seconds": 4}]}))
        from quality.final_film_review import save_final_film_review
        save_final_film_review(self.root, "film", "Director",
            [{"shot_id": "shot-1", "decision": "approved"}])
        self.assertTrue(evaluate_release_readiness(self.root)["ready"])

    def test_assembly_quality_report_is_hash_bound_to_release_approval(self):
        film_dir = self.root / "build/scene-to-shot/film"
        film_dir.mkdir(parents=True)
        (film_dir / "final_film.mp4").write_bytes(b"assembled")
        report = film_dir / "assembly-quality-report.json"
        report.write_text(json.dumps({"status": "passed"}))
        plan = film_dir / "assembly-plan.json"
        plan.write_text(json.dumps({"segments": [{"shot_id": "shot-1", "duration_seconds": 4}]}))
        from quality.final_film_review import save_final_film_review
        save_final_film_review(self.root, "film", "Director",
            [{"shot_id": "shot-1", "decision": "approved"}])
        prepared = prepare_release_approval(self.root, "Director", "assembly-qc-tamper")
        report.write_text(json.dumps({"status": "passed", "reviewed_again": True}))
        with self.assertRaisesRegex(ValueError, "changed after approval"):
            confirm_release(self.root, prepared["approval_file"], "Director")


    def test_selected_revision_must_be_reviewed_and_manifest_must_point_to_it(self):
        import hashlib
        revision = self.root / "build/scene-to-shot/film/assembly-revisions/rev-2"
        revision.mkdir(parents=True)
        film = revision / "final_film.mp4"
        film.write_bytes(b"revised master")
        (revision / "assembly-quality-report.json").write_text(json.dumps({"status":"passed"}))
        (revision / "assembly-plan.json").write_text(json.dumps({"segments":[{"shot_id":"shot-1","duration_seconds":2}]}))
        self.manifest["project"]["assembly_revision_id"] = "rev-2"
        self.manifest["assets"][0].update({"path":"build/scene-to-shot/film/assembly-revisions/rev-2/final_film.mp4",
            "sha256":hashlib.sha256(film.read_bytes()).hexdigest()})
        self.write_manifest()
        result = evaluate_release_readiness(self.root)
        self.assertIn("final_film_review_missing", result["blockers"])
        from quality.final_film_review import save_final_film_review
        save_final_film_review(self.root,"film","Director",[{"shot_id":"shot-1","decision":"approved"}],revision_id="rev-2")
        self.assertTrue(evaluate_release_readiness(self.root)["ready"])
        approval = prepare_release_approval(self.root,"Director","revision-release")
        record = json.loads((self.root/approval["approval_file"]).read_text())
        self.assertEqual(record["assembly_revision_id"],"rev-2")
        (revision/"assembly-quality-report.json").write_text(json.dumps({"status":"passed","tampered":True}))
        with self.assertRaisesRegex(ValueError,"changed after approval"):
            confirm_release(self.root,approval["approval_file"],"Director")

    def test_selected_revision_requires_manifest_master_to_match(self):
        revision = self.root / "build/scene-to-shot/film/assembly-revisions/rev-3"
        revision.mkdir(parents=True)
        (revision/"final_film.mp4").write_bytes(b"revision")
        (revision/"assembly-quality-report.json").write_text(json.dumps({"status":"passed"}))
        (revision/"assembly-plan.json").write_text(json.dumps({"segments":[{"shot_id":"shot-1","duration_seconds":2}]}))
        self.manifest["project"]["assembly_revision_id"]="rev-3"
        self.write_manifest()
        result=evaluate_release_readiness(self.root)
        self.assertIn("delivery_manifest_not_pointing_to_selected_revision",result["blockers"])

    def test_manifest_review_status_blocks_warnings(self):
        self.manifest["release_status"] = "review"
        self.manifest["issues"] = [{"severity": "warning", "code": "license_metadata_missing"}]
        self.write_manifest()
        self.assertFalse(evaluate_release_readiness(self.root)["ready"])

    def test_final_film_review_is_hash_bound_to_release_approval(self):
        film_dir = self.root / "build/scene-to-shot/film"
        film_dir.mkdir(parents=True)
        (film_dir / "final_film.mp4").write_bytes(b"assembled")
        (film_dir / "assembly-quality-report.json").write_text(json.dumps({"status": "passed"}))
        (film_dir / "assembly-plan.json").write_text(json.dumps({"segments": [{"shot_id": "shot-1", "duration_seconds": 4}]}))
        from quality.final_film_review import save_final_film_review
        save_final_film_review(self.root, "film", "Director",
            [{"shot_id": "shot-1", "decision": "approved"}])
        prepared = prepare_release_approval(self.root, "Director", "review-hash-tamper")
        review = film_dir / "final-film-review.json"
        data = json.loads(review.read_text())
        data["reviewer"] = "Changed"
        review.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "changed after approval"):
            confirm_release(self.root, prepared["approval_file"], "Director")


if __name__ == "__main__":
    unittest.main()
