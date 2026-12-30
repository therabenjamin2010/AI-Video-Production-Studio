import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engines.blender_worker import prepare_blender_render, run_approved_blender_render


class BlenderWorkerTests(unittest.TestCase):
    def _fixture(self, root):
        manifest_dir = root / "build/three-d/demo"
        manifest_dir.mkdir(parents=True)
        asset_dir = root / "assets/3d"
        asset_dir.mkdir(parents=True)
        (asset_dir / "subject.glb").write_bytes(
            b"glTF" + (2).to_bytes(4, "little") + (12).to_bytes(4, "little")
        )
        manifest = {
            "project_id": "demo",
            "scenes": [{"scene_id": "scene-001"}],
            "shots": [{"shot_id": "shot-001", "scene_id": "scene-001"}],
            "assets": [{"asset_id": "subject", "uri": "assets/3d/subject.glb",
                        "scene_id": "scene-001", "status": "available"}]
        }
        (manifest_dir / "scene_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        script = root / "engines/blender_render_references.py"
        script.parent.mkdir(parents=True)
        script.write_text("# test renderer", encoding="utf-8")

    def test_blender_renderer_script_has_valid_python_syntax(self):
        script = Path(__file__).resolve().parents[1] / "engines" / "blender_render_references.py"
        compile(script.read_text(encoding="utf-8"), str(script), "exec")

    def test_prepares_command_without_starting_render(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._fixture(root)
            with patch("engines.blender_worker.shutil.which", return_value="/usr/bin/blender"):
                result = prepare_blender_render(root, {"project_id": "demo"})
        self.assertEqual(result["status"], "ready_for_approval")
        self.assertFalse(result["render_started"])
        self.assertEqual(result["render_type"], "3d_reference_stills")
        self.assertIn("--background", result["command"])

    def test_opt_in_motion_previews_adds_flag_without_starting_render(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._fixture(root)
            with patch("engines.blender_worker.shutil.which", return_value="/usr/bin/blender"):
                result = prepare_blender_render(root, {
                    "project_id": "demo", "render_camera_motion_previews": True
                })
        self.assertIn("--motion-previews", result["command"])
        self.assertTrue(result["camera_motion_previews_enabled"])
        self.assertFalse(result["render_started"])

    def test_rejects_non_boolean_motion_preview_option(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._fixture(root)
            with patch("engines.blender_worker.shutil.which", return_value="/usr/bin/blender"):
                with self.assertRaisesRegex(ValueError, "must be a boolean"):
                    prepare_blender_render(root, {
                        "project_id": "demo", "render_camera_motion_previews": "yes"
                    })


    def test_opt_in_camera_animation_adds_flag_without_starting_render(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._fixture(root)
            with patch("engines.blender_worker.shutil.which", return_value="/usr/bin/blender"):
                result = prepare_blender_render(root, {
                    "project_id": "demo", "render_camera_animation_preview": True
                })
        self.assertIn("--camera-animation", result["command"])
        self.assertTrue(result["camera_animation_preview_enabled"])
        self.assertFalse(result["render_started"])

    def test_rejects_non_boolean_camera_animation_option(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._fixture(root)
            with patch("engines.blender_worker.shutil.which", return_value="/usr/bin/blender"):
                with self.assertRaisesRegex(ValueError, "must be a boolean"):
                    prepare_blender_render(root, {
                        "project_id": "demo", "render_camera_animation_preview": "yes"
                    })


    def test_opt_in_character_animation_adds_flag_without_starting_render(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._fixture(root)
            with patch("engines.blender_worker.shutil.which", return_value="/usr/bin/blender"):
                result = prepare_blender_render(root, {
                    "project_id": "demo", "render_character_animation_preview": True
                })
        self.assertIn("--character-animation", result["command"])
        self.assertTrue(result["character_animation_preview_enabled"])
        self.assertFalse(result["render_started"])

    def test_rejects_non_boolean_character_animation_option(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._fixture(root)
            with patch("engines.blender_worker.shutil.which", return_value="/usr/bin/blender"):
                with self.assertRaisesRegex(ValueError, "must be a boolean"):
                    prepare_blender_render(root, {
                        "project_id": "demo", "render_character_animation_preview": "yes"
                    })

    def test_reports_missing_blender_without_installing_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._fixture(root)
            with patch("engines.blender_worker.shutil.which", return_value=None):
                result = prepare_blender_render(root, {"project_id": "demo"})
        self.assertEqual(result["status"], "blocked_blender_not_installed")
        self.assertFalse(result["render_started"])

    def test_requires_explicit_approval_and_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "approved=true"):
                run_approved_blender_render(Path(directory), {"project_id": "demo"})

    def test_rejects_manifest_path_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "escapes"):
                prepare_blender_render(Path(directory), {
                    "project_id": "demo", "manifest_file": "../outside.json"
                })


if __name__ == "__main__":
    unittest.main()
