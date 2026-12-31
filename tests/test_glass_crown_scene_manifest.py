import json
import tempfile
import unittest
from pathlib import Path

import importlib.util

MODULE_PATH = Path(__file__).resolve().parents[1] / "projects" / "glass-crown" / "generate_3d_scene_manifest.py"
MODULE_SPEC = importlib.util.spec_from_file_location("glass_crown_scene_manifest", MODULE_PATH)
MODULE = importlib.util.module_from_spec(MODULE_SPEC)
MODULE_SPEC.loader.exec_module(MODULE)
generate = MODULE.generate


class GlassCrownSceneManifestTests(unittest.TestCase):
    def test_generates_project_local_manifest_without_assets_or_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "projects/glass-crown"
            (project / "scenes").mkdir(parents=True)
            (project / "shots").mkdir()
            (project / "project.json").write_text(json.dumps({
                "project_id": "glass-crown", "title": "Glass Crown",
                "scene_ids": ["scene-001"], "production": {"frame_rate": 24}
            }), encoding="utf-8")
            (project / "scenes/scene-001.json").write_text(json.dumps({
                "project_id": "glass-crown", "scene_id": "scene-001",
                "scene_number": 1, "slugline": "EXT. SKYLINE - NIGHT",
                "shot_ids": ["shot-001"]
            }), encoding="utf-8")
            (project / "shots/shot-001.json").write_text(json.dumps({
                "project_id": "glass-crown", "scene_id": "scene-001",
                "shot_id": "shot-001", "order": 1, "duration_seconds": 4
            }), encoding="utf-8")
            manifest = generate(root)
        self.assertEqual(manifest["project_id"], "glass-crown")
        self.assertEqual(len(manifest["scenes"]), 1)
        self.assertEqual(len(manifest["shots"]), 1)
        self.assertEqual(manifest["shots"][0]["width"], 1280)
        self.assertEqual(manifest["assets"], [])
        self.assertFalse(manifest["engine_handoff"]["render_started"])

    def test_rejects_scene_shot_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "projects/glass-crown"
            (project / "scenes").mkdir(parents=True)
            (project / "shots").mkdir()
            (project / "project.json").write_text(json.dumps({
                "project_id": "glass-crown", "scene_ids": ["scene-001"]
            }), encoding="utf-8")
            (project / "scenes/scene-001.json").write_text(json.dumps({
                "project_id": "glass-crown", "scene_id": "scene-001",
                "shot_ids": ["shot-001"]
            }), encoding="utf-8")
            (project / "shots/shot-001.json").write_text(json.dumps({
                "project_id": "glass-crown", "scene_id": "other",
                "shot_id": "shot-001"
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "identity mismatch"):
                generate(root)


if __name__ == "__main__":
    unittest.main()
