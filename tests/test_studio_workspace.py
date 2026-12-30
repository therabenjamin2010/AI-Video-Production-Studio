import json
import tempfile
import unittest
from pathlib import Path

from studio_ui.workspace import build_workspace, resolve_media


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "reference_images").mkdir()
        (self.root / "reference_images" / "hero.png").write_bytes(b"fake-png")
        (self.root / "reference_image_manifest.json").write_text(json.dumps({
            "requests": [{"job_id": "job-1", "subject_id": "character-hero",
                          "subject_type": "character"}],
            "results": [{"job_id": "job-1", "asset_id": "asset-1",
                         "status": "succeeded", "output_uri": "reference_images/hero.png"}]
        }))
        (self.root / "approved_voice_cast.json").write_text(json.dumps({
            "assignments": [{"character_id": "character-hero",
                "candidate_voice_id": "voice-7", "approval_status": "approved",
                "voice_profile": {"voice_id": "voice-7", "status": "approved"}}]
        }))
        (self.root / "video_review_package.json").write_text(json.dumps({
            "regeneration_queue": [{"asset_id": "clip-1", "status": "queued_for_human_approval",
                                    "attempts_remaining": 1, "reason_codes": ["technical_qc_warning"]}]
        }))

    def tearDown(self):
        self.temp.cleanup()

    def test_workspace_aggregates_local_assets_voice_and_review(self):
        data = build_workspace(self.root)
        self.assertEqual(data["asset_count"], 1)
        self.assertEqual(data["assets"][0]["subject_id"], "character-hero")
        self.assertEqual(data["voice_cast"][0]["voice_id"], "voice-7")
        self.assertEqual(data["review"]["regeneration_queue"][0]["asset_id"], "clip-1")

    def test_workspace_shows_regenerated_media_pending_human_review(self):
        (self.root / "build").mkdir()
        (self.root / "build" / "retry.png").write_bytes(b"retry-image")
        (self.root / "build" / "regeneration_results.json").write_text(json.dumps({
            "results": [{"asset_id": "shot-1", "subject_id": "shot-1",
                "job_id": "retry-job", "status": "succeeded",
                "local_path": "build/retry.png", "human_review_status": "pending",
                "technical_qc": {"status": "review"}}]
        }))
        data = build_workspace(self.root)
        retry = next(item for item in data["assets"] if item["asset_id"] == "shot-1")
        self.assertEqual(retry["kind"], "keyframe")
        self.assertEqual(retry["status"], "pending_human_review")
        self.assertTrue(retry["review_required"])

    def test_workspace_marks_consumed_retry_as_pending_review_not_retryable(self):
        (self.root / "build").mkdir()
        (self.root / "build" / "approved_regeneration_requests.json").write_text(json.dumps({
            "approved_requests": [{
                "approval": {"asset_id": "clip-1"},
                "execution_status": "executed"
            }]
        }))
        data = build_workspace(self.root)
        queued = data["review"]["regeneration_queue"][0]
        self.assertEqual(queued["status"], "retry_executed_pending_review")
        self.assertEqual(queued["execution_status"], "executed")
        self.assertEqual(queued["attempts_remaining"], 0)

    def test_workspace_exposes_unified_visual_consistency_report(self):
        (self.root / "build").mkdir()
        (self.root / "build" / "visual_consistency_report.json").write_text(json.dumps({
            "summary": {"asset_count": 1, "pass_count": 0, "review_count": 1, "blocked_count": 0},
            "assets": [{"asset_id": "asset-1", "decision": "review",
                        "reason_codes": ["regions_review"],
                        "checks": {"regions": {"status": "review"}}}]
        }))
        data = build_workspace(self.root)
        self.assertEqual(data["visual_consistency"]["summary"]["review_count"], 1)
        self.assertEqual(data["assets"][0]["visual_consistency"]["decision"], "review")

    def test_workspace_handles_absent_visual_consistency_report(self):
        data = build_workspace(self.root)
        self.assertIsNone(data["visual_consistency"])
        self.assertNotIn("visual_consistency", data["assets"][0])

    def test_workspace_exposes_unified_character_review_package(self):
        (self.root / "build").mkdir()
        (self.root / "build" / "character_review_package.json").write_text(json.dumps({
            "summary": {"shot_count": 1, "review_count": 1, "pass_count": 0},
            "shots": [{"shot_id": "shot-1", "review_decision": "review",
                       "reason_codes": ["film_continuity_result_missing"],
                       "appearance_candidates": [], "tracking": []}]
        }))
        data = build_workspace(self.root)
        self.assertEqual(data["character_review"]["summary"]["review_count"], 1)
        self.assertEqual(data["character_review"]["shots"][0]["shot_id"], "shot-1")

    def test_workspace_handles_absent_character_review_package(self):
        data = build_workspace(self.root)
        self.assertIsNone(data["character_review"])

    def test_media_resolution_allows_supported_local_media(self):
        path, mime = resolve_media(self.root, "reference_images/hero.png")
        self.assertTrue(path.is_file())
        self.assertEqual(mime, "image/png")

    def test_media_resolution_serves_glb_models_for_three_js(self):
        model = self.root / "assets" / "3d" / "subject.glb"
        model.parent.mkdir(parents=True)
        model.write_bytes(b"glTF" + (2).to_bytes(4, "little") + (12).to_bytes(4, "little"))
        path, mime = resolve_media(self.root, "assets/3d/subject.glb")
        self.assertEqual(path, model)
        self.assertEqual(mime, "model/gltf-binary")

    def test_media_resolution_rejects_path_traversal(self):
        with self.assertRaisesRegex(ValueError, "escapes"):
            resolve_media(self.root, "../secret.png")

    def test_media_resolution_rejects_unsupported_extensions(self):
        (self.root / "notes.txt").write_text("not media")
        with self.assertRaisesRegex(FileNotFoundError, "unsupported"):
            resolve_media(self.root, "notes.txt")


    def test_regenerated_video_is_added_as_pending_review_asset(self):
        from studio_ui.workspace import build_workspace
        (self.root / "build").mkdir(exist_ok=True)
        clip = self.root / "build/retry.mp4"
        clip.write_bytes(b"fake clip")
        (self.root / "build/video_regeneration_results.json").write_text(json.dumps({
            "results": [{"approval_id": "approval-1", "job_id": "retry-video-1",
                "shot_id": "shot-1", "local_path": str(clip),
                "human_review_status": "pending", "execution_status": "executed_pending_human_review",
                "technical_qc": {"status": "inspected"}}]}))
        workspace = build_workspace(self.root)
        asset = next(x for x in workspace["assets"] if x["asset_id"] == "approval-1")
        self.assertEqual(asset["kind"], "video")
        self.assertEqual(asset["status"], "pending_human_review")
        self.assertTrue(asset["review_required"])


if __name__ == "__main__":
    unittest.main()
