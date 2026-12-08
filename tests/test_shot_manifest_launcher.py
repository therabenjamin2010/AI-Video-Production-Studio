import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production.shot_manifest_launcher import prepare_shot_manifest_jobs


class ShotManifestLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "build").mkdir()
        (self.root / "build/character_reference_map.json").write_text(json.dumps({
            "reference_map": {"hero": "hero-reference.png"}
        }))
        (self.root / "build/shot_prompt_manifest.json").write_text(json.dumps({
            "project_id": "demo-film", "aspect_ratio": "16:9",
            "image_dimensions": {"width": 1280, "height": 720},
            "generation_started": False,
            "shots": [
                {"shot_id": "shot-01", "scene_id": "scene-01", "order": 1,
                 "prompt": "A cinematic opening shot", "negative_prompt": "blur",
                 "camera": {"angle": "wide"}, "continuity": {"character_ids": ["hero"]},
                 "reference_asset_ids": ["hero-ref"], "seed": 42},
                {"shot_id": "shot-02", "scene_id": "scene-01", "order": 2,
                 "prompt": "A close-up", "negative_prompt": "", "seed": None}
            ]
        }))

    def tearDown(self):
        self.temp.cleanup()

    @patch("production.shot_manifest_launcher.prepare_generation_job")
    def test_prepares_each_shot_without_execution_and_preserves_metadata(self, prepare):
        prepare.side_effect = lambda root, payload: {"job": {
            "job_id": payload["job_id"], "status": "awaiting_approval"}}
        result = prepare_shot_manifest_jobs(self.root, {
            "model_path": "ComfyUI/models/checkpoints/model.safetensors",
            "server": "http://127.0.0.1:8188", "job_prefix": "film"})
        self.assertEqual(result["prepared_count"], 2)
        self.assertFalse(result["generation_started"])
        first = prepare.call_args_list[0].args[1]
        self.assertEqual(first["width"], 1280)
        self.assertEqual(first["height"], 720)
        self.assertEqual(first["seed"], 42)
        self.assertEqual(first["shot_metadata"]["camera"]["angle"], "wide")
        self.assertEqual(first["shot_metadata"]["reference_asset_ids"], ["hero-ref"])
        self.assertEqual(first["shot_metadata"]["reference_image_filename"], "hero-reference.png")
        self.assertIn("Camera composition: wide.", first["prompt"])
        self.assertEqual(first["negative_prompt"], "blur")

    def test_requires_existing_manifest(self):
        (self.root / "build/shot_prompt_manifest.json").unlink()
        with self.assertRaisesRegex(FileNotFoundError, "Run the production workflow"):
            prepare_shot_manifest_jobs(self.root, {"model_path": "model.safetensors"})

    def test_rejects_manifest_already_marked_started(self):
        path = self.root / "build/shot_prompt_manifest.json"
        data = json.loads(path.read_text())
        data["generation_started"] = True
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "unexecuted prompt export"):
            prepare_shot_manifest_jobs(self.root, {"model_path": "model.safetensors"})


if __name__ == "__main__":
    unittest.main()
