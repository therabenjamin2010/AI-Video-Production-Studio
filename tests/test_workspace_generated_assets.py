import json
import tempfile
import unittest
from pathlib import Path

from studio_ui.workspace import build_workspace


class GeneratedAssetWorkspaceTests(unittest.TestCase):
    def test_generation_manifest_images_appear_in_asset_workspace(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            image = root / "build" / "generated_images" / "mara.png"
            image.parent.mkdir(parents=True)
            image.write_bytes(b"test-image")
            manifest = {
                "project_id": "film-01",
                "requests": [{
                    "job_id": "image-ref-character-mara",
                    "asset_id": "ref-character-mara",
                    "subject_type": "character",
                    "subject_id": "mara",
                    "subject_name": "Mara"
                }],
                "results": [{
                    "job_id": "image-ref-character-mara",
                    "asset_id": "ref-character-mara",
                    "status": "succeeded",
                    "output_path": str(image)
                }]
            }
            manifest_path = root / "build" / "generation_manifest.json"
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            workspace = build_workspace(root)

            self.assertEqual(workspace["asset_count"], 1)
            asset = workspace["assets"][0]
            self.assertEqual(asset["asset_id"], "ref-character-mara")
            self.assertEqual(asset["category"], "character")
            self.assertEqual(asset["subject_id"], "mara")
            self.assertEqual(asset["label"], "Mara")
            self.assertEqual(asset["path"], "build/generated_images/mara.png")


    def test_browser_generation_job_output_appears_in_asset_workspace(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            image = root / "build" / "generated_images" / "job-01.png"
            image.parent.mkdir(parents=True)
            image.write_bytes(b"test-image")
            job_dir = root / "build" / "generation-jobs"
            job_dir.mkdir(parents=True)
            job = {
                "job_id": "job-01",
                "engine": "image",
                "shot_id": "scene-01-shot-02",
                "status": "succeeded",
                "result": {"local_output": {"path": "build/generated_images/job-01.png"}}
            }
            (job_dir / "job-01.json").write_text(json.dumps(job), encoding="utf-8")

            workspace = build_workspace(root)

            self.assertEqual(workspace["asset_count"], 1)
            asset = workspace["assets"][0]
            self.assertEqual(asset["asset_id"], "job-01")
            self.assertEqual(asset["kind"], "keyframe")
            self.assertEqual(asset["label"], "scene-01-shot-02")
            self.assertEqual(asset["path"], "build/generated_images/job-01.png")


if __name__ == "__main__":
    unittest.main()
