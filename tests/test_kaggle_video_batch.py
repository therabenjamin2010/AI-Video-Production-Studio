import json
import tempfile
import unittest
import hashlib
from pathlib import Path

from production.kaggle_video_batch import export_kaggle_video_batch, _fingerprint


class KaggleVideoBatchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "build/generation-jobs").mkdir(parents=True)
        (self.root / "approvals/generation").mkdir(parents=True)
        (self.root / "workflows").mkdir()
        (self.root / "references").mkdir()
        (self.root / "workflows/video.json").write_text(json.dumps({
            "workflow": {"1": {"class_type": "LoadImage", "inputs": {"image": "ref.png"}}},
            "bindings": {"reference_image_filename": "1.inputs.image"}
        }))
        (self.root / "references/ref.png").write_bytes(b"png-test")
        template_hash = hashlib.sha256((self.root / "workflows/video.json").read_bytes()).hexdigest()
        self.job = {
            "job_id": "film-shot-01", "engine": "video", "project_id": "film",
            "status": "approved", "server": "http://127.0.0.1:8188",
            "model_path": "models/video/model.safetensors", "prompt": "A tracking shot",
            "scene_id": "scene-01", "shot_id": "shot-01",
            "workflow_template_path": "workflows/video.json",
            "workflow_template_sha256": template_hash,
            "request": {"width": 832, "height": 480, "fps": 16, "duration_seconds": 4},
            "shot_metadata": {"reference_image_filename": "ref.png", "reference_local_path": "references/ref.png"},
            "approval": {"approval_file": "approvals/generation/approve-01.json"}
        }
        approval = {"approved": True, "job_id": self.job["job_id"], "job_sha256": _fingerprint(self.job)}
        (self.root / "approvals/generation/approve-01.json").write_text(json.dumps(approval))
        (self.root / "build/generation-jobs/film-shot-01.json").write_text(json.dumps(self.job))

    def tearDown(self):
        self.temp.cleanup()

    def test_exports_approved_job_workflow_and_reference(self):
        result = export_kaggle_video_batch(self.root, "film")
        self.assertTrue(result["package_created"])
        self.assertEqual(result["job_count"], 1)
        self.assertEqual(result["reference_count"], 1)
        import zipfile
        with zipfile.ZipFile(self.root / result["output_path"]) as archive:
            self.assertIn("batch_manifest.json", archive.namelist())
            self.assertIn("workflows/film-shot-01.json", archive.namelist())
            self.assertIn("references/film-shot-01.png", archive.namelist())
            manifest = json.loads(archive.read("batch_manifest.json"))
            self.assertEqual(manifest["jobs"][0]["prompt"], "A tracking shot")
            self.assertEqual(manifest["jobs"][0]["required_node_classes"], ["LoadImage"])
            self.assertEqual(manifest["jobs"][0]["model_requirements"], [])

    def test_rejects_changed_job_after_approval(self):
        self.job["prompt"] = "Changed after approval"
        (self.root / "build/generation-jobs/film-shot-01.json").write_text(json.dumps(self.job))
        with self.assertRaisesRegex(ValueError, "approval is invalid"):
            export_kaggle_video_batch(self.root, "film")

    def test_rejects_missing_local_reference(self):
        self.job["shot_metadata"].pop("reference_local_path")
        self.job["shot_metadata"].pop("reference_asset_path", None)
        (self.root / "build/generation-jobs/film-shot-01.json").write_text(json.dumps(self.job))
        # Recreate matching approval to isolate the missing-reference validation.
        approval = {"approved": True, "job_id": self.job["job_id"], "job_sha256": _fingerprint(self.job)}
        (self.root / "approvals/generation/approve-01.json").write_text(json.dumps(approval))
        with self.assertRaisesRegex(ValueError, "not localized"):
            export_kaggle_video_batch(self.root, "film")

    def test_resolves_reference_from_existing_shot_transfer_directory(self):
        image_dir = self.root / "build/shot_reference_images"
        image_dir.mkdir(parents=True)
        (image_dir / "ref.png").write_bytes(b"png-test")
        self.job["shot_metadata"].pop("reference_local_path")
        self.job["shot_metadata"].pop("reference_asset_path", None)
        (self.root / "build/generation-jobs/film-shot-01.json").write_text(json.dumps(self.job))
        # The job fingerprint is approval-bound; refresh the fixture approval
        # after changing metadata so this test isolates reference resolution.
        approval = {"approved": True, "job_id": self.job["job_id"], "job_sha256": _fingerprint(self.job)}
        (self.root / "approvals/generation/approve-01.json").write_text(json.dumps(approval))
        result = export_kaggle_video_batch(self.root, "film")
        import zipfile
        with zipfile.ZipFile(self.root / result["output_path"]) as archive:
            self.assertIn("references/film-shot-01.png", archive.namelist())


    def test_rejects_workflow_with_invalid_studio_binding_path(self):
        template_path = self.root / "workflows/video.json"
        template = json.loads(template_path.read_text())
        template["bindings"]["reference_image_filename"] = "1.inputs.missing"
        template_path.write_text(json.dumps(template))
        self.job["workflow_template_sha256"] = hashlib.sha256(template_path.read_bytes()).hexdigest()
        (self.root / "build/generation-jobs/film-shot-01.json").write_text(json.dumps(self.job))
        approval = {"approved": True, "job_id": self.job["job_id"], "job_sha256": _fingerprint(self.job)}
        (self.root / "approvals/generation/approve-01.json").write_text(json.dumps(approval))
        with self.assertRaisesRegex(ValueError, "workflow bindings are incompatible"):
            export_kaggle_video_batch(self.root, "film")


    def test_rejects_unsafe_job_identifier(self):
        self.job["job_id"] = "../escape"
        (self.root / "build/generation-jobs/film-shot-01.json").write_text(json.dumps(self.job))
        approval = {"approved": True, "job_id": self.job["job_id"], "job_sha256": _fingerprint(self.job)}
        (self.root / "approvals/generation/approve-01.json").write_text(json.dumps(approval))
        with self.assertRaisesRegex(ValueError, "safe filename segment"):
            export_kaggle_video_batch(self.root, "film")

    def test_rejects_path_traversal(self):
        with self.assertRaisesRegex(ValueError, "safe project-relative"):
            export_kaggle_video_batch(self.root, "film", "../escape.zip")


if __name__ == "__main__":
    unittest.main()
