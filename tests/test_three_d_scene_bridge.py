import json
import tempfile
import unittest
from pathlib import Path

from production.three_d_scene_bridge import build_three_d_scene_manifest, register_three_d_asset


class ThreeDSceneBridgeTests(unittest.TestCase):
    def _package(self, root):
        output = root / "build/scene-to-shot/demo"
        output.mkdir(parents=True)
        package = {
            "project": {"project_id": "demo", "fps": 24, "aspect_ratio": "16:9",
                        "canvas": {"video": {"width": 1280, "height": 720}}},
            "visual_style": {"name": "cinematic_realism"},
            "scenes": [{"scene_id": "scene-001", "scene_number": 1,
                        "slugline": "INT. WORKSHOP - DAY", "summary": "A mechanic works.",
                        "character_ids": ["mechanic-01"], "continuity_notes": ["Blue shirt"]}],
            "shots": [{"shot_id": "shot-001", "scene_id": "scene-001", "order": 1,
                       "duration_seconds": 4, "generation": {
                           "video_width": 1280, "video_height": 720, "fps": 24,
                           "video_prompt": "A mechanic tightens a bolt.",
                           "negative_prompt": "flicker", "reference_asset_ids": ["mechanic-ref"]
                       }}],
            "shot_timeline": [{"shot_id": "shot-001", "scene_id": "scene-001",
                               "order": 1, "start_seconds": 0, "duration_seconds": 4}]
        }
        (output / "production_package.json").write_text(json.dumps(package), encoding="utf-8")

    def test_manifest_derives_from_existing_production_package_without_starting_jobs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._package(root)
            result = build_three_d_scene_manifest(root, {"project_id": "demo"})
            manifest = result["manifest"]
            self.assertEqual(result["scene_count"], 1)
            self.assertEqual(result["shot_count"], 1)
            self.assertEqual(manifest["shots"][0]["reference_asset_ids"], ["mechanic-ref"])
            self.assertEqual(manifest["shots"][0]["width"], 1280)
            self.assertEqual(manifest["engine_handoff"]["source_of_truth"],
                             "existing_scene_to_shot_production_package")
            self.assertFalse(result["generation_started"])
            self.assertFalse(result["render_started"])
            saved = root / result["manifest_file"]
            self.assertTrue(saved.is_file())

    def test_includes_only_available_valid_glb_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._package(root)
            asset_dir = root / "assets/3d"
            asset_dir.mkdir(parents=True)
            (asset_dir / "mechanic.glb").write_bytes(
                b"glTF" + (2).to_bytes(4, "little") + (12).to_bytes(4, "little")
            )
            registry = root / "build/three-d/demo/assets.json"
            registry.parent.mkdir(parents=True, exist_ok=True)
            registry.write_text(json.dumps({"assets": [
                {"asset_id": "mechanic-model", "project_id": "demo",
                 "asset_type": "3d_scene", "status": "approved",
                 "uri": "assets/3d/mechanic.glb", "scene_id": "scene-001"},
                {"asset_id": "pending-model", "project_id": "demo",
                 "asset_type": "3d_scene", "status": "queued",
                 "uri": "assets/3d/pending.glb"}
            ]}), encoding="utf-8")
            result = build_three_d_scene_manifest(root, {"project_id": "demo"})
            self.assertEqual(result["asset_count"], 1)
            self.assertEqual(result["manifest"]["assets"][0]["asset_id"], "mechanic-model")

    def test_rejects_glb_asset_path_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._package(root)
            registry = root / "build/three-d/demo/assets.json"
            registry.parent.mkdir(parents=True, exist_ok=True)
            registry.write_text(json.dumps({"assets": [
                {"asset_id": "escape-model", "project_id": "demo",
                 "asset_type": "3d_scene", "status": "approved",
                 "uri": "../outside.glb"}
            ]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "escapes"):
                build_three_d_scene_manifest(root, {"project_id": "demo"})

    def test_registers_existing_glb_against_scene_to_shot_package(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._package(root)
            asset = root / "assets/3d/mechanic.glb"
            asset.parent.mkdir(parents=True)
            asset.write_bytes(b"glTF" + (2).to_bytes(4, "little") + (12).to_bytes(4, "little"))
            result = register_three_d_asset(root, {
                "project_id": "demo", "asset_id": "mechanic-model",
                "uri": "assets/3d/mechanic.glb", "shot_id": "shot-001",
                "preferred_engine": "threejs"
            })
            self.assertEqual(result["status"], "registered")
            self.assertEqual(result["asset"]["scene_id"], "scene-001")
            self.assertEqual(result["asset"]["preferred_engine"], "threejs")
            manifest = build_three_d_scene_manifest(root, {"project_id": "demo"})
            self.assertEqual(manifest["asset_count"], 1)

    def test_registration_rejects_duplicate_ids_and_invalid_glb(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._package(root)
            asset = root / "assets/3d/mechanic.glb"
            asset.parent.mkdir(parents=True)
            asset.write_bytes(b"not-a-glb")
            with self.assertRaisesRegex(ValueError, "valid GLB 2.0"):
                register_three_d_asset(root, {
                    "project_id": "demo", "asset_id": "mechanic-model",
                    "uri": "assets/3d/mechanic.glb"
                })

    def test_rejects_project_id_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._package(root)
            with self.assertRaisesRegex(ValueError, "does not match"):
                build_three_d_scene_manifest(root, {"project_id": "other", "production_package_file": "build/scene-to-shot/demo/production_package.json"})

    def test_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "escapes"):
                build_three_d_scene_manifest(root, {
                    "project_id": "demo", "production_package_file": "../outside.json"
                })

    def test_rejects_shot_with_unknown_scene(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._package(root)
            package_file = root / "build/scene-to-shot/demo/production_package.json"
            package = json.loads(package_file.read_text(encoding="utf-8"))
            package["shots"][0]["scene_id"] = "missing-scene"
            package_file.write_text(json.dumps(package), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unknown scene_id"):
                build_three_d_scene_manifest(root, {"project_id": "demo"})


if __name__ == "__main__":
    unittest.main()
