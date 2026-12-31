import json
import tempfile
import unittest
from pathlib import Path

from engines.threejs_worker import prepare_threejs_render


class ThreeJsWorkerTests(unittest.TestCase):
    def test_prepares_selected_shot_and_validates_registered_glb_without_rendering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets").mkdir()
            (root / "assets" / "environment.glb").write_bytes(
                b"glTF" + (2).to_bytes(4, "little") + (12).to_bytes(4, "little")
            )
            manifest = {
                "project_id": "film-1",
                "assets": [{"asset_id": "environment", "project_id": "film-1",
                            "uri": "assets/environment.glb", "status": "approved",
                            "preferred_engine": "threejs"}],
                "shots": [{"shot_id": "shot-001", "scene_id": "scene-001",
                           "duration_seconds": 2, "width": 640, "height": 360, "fps": 24,
                           "reusable_3d_asset_ids": ["environment"],
                           "camera": {"movement": "dolly"}}],
            }
            (root / "scene_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            plan = prepare_threejs_render(root, {
                "project_id": "film-1", "manifest_file": "scene_manifest.json",
                "shot_ids": ["shot-001"], "output_dir": "build/threejs/test",
            })
            self.assertEqual(plan["status"], "ready_for_approval")
            self.assertEqual(plan["renderer"], "threejs-0.170.0-browser-webgl")
            self.assertEqual(plan["shots"][0]["assets"][0]["asset_id"], "environment")
            self.assertFalse(plan["execution_started"])
            self.assertIn("runtime_preflight", plan)
            self.assertFalse(plan["runtime_preflight"]["downloads_started"])
            self.assertFalse((root / "build").exists())

    def test_realtime_environment_requires_registered_glb_asset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scene_manifest.json").write_text(json.dumps({
                "project_id": "film-1", "assets": [],
                "shots": [{"shot_id": "shot-001", "scene_id": "scene-001",
                           "production_requirements": {"requires_realtime_environment": True}}],
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "registered GLB environment"):
                prepare_threejs_render(root, {
                    "project_id": "film-1", "manifest_file": "scene_manifest.json",
                    "shot_ids": ["shot-001"],
                })

    def test_rejects_manifest_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "project-relative"):
                prepare_threejs_render(Path(tmp), {
                    "project_id": "film-1", "manifest_file": "../outside.json",
                    "shot_ids": ["shot-001"],
                })

    def test_requires_explicit_existing_shot_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scene_manifest.json").write_text(
                json.dumps({"project_id": "film-1", "assets": [], "shots": []}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "shot_ids"):
                prepare_threejs_render(root, {
                    "project_id": "film-1", "manifest_file": "scene_manifest.json",
                    "shot_ids": [],
                })


if __name__ == "__main__":
    unittest.main()
