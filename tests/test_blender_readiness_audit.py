import json
import tempfile
import unittest
from pathlib import Path

from production.blender_readiness_audit import audit_blender_readiness


class BlenderReadinessAuditTests(unittest.TestCase):
    def _project(self, root):
        project = root / "projects/demo"
        (project / "scenes").mkdir(parents=True)
        (project / "shots").mkdir()
        (project / "characters").mkdir()
        (project / "locations").mkdir()
        (project / "assets/3d").mkdir(parents=True)
        (project / "project.json").write_text(json.dumps({
            "project_id": "demo", "title": "Demo",
            "scene_ids": ["scene-001"], "character_ids": ["hero"],
            "location_ids": ["office"]
        }), encoding="utf-8")
        (project / "scenes/scene-001.json").write_text(json.dumps({
            "project_id": "demo", "scene_id": "scene-001",
            "character_ids": ["hero"], "location_id": "office",
            "shot_ids": ["shot-001"]
        }), encoding="utf-8")
        (project / "shots/shot-001.json").write_text(json.dumps({
            "project_id": "demo", "scene_id": "scene-001", "shot_id": "shot-001",
            "production_requirements": {"requires_3d": True}
        }), encoding="utf-8")
        (project / "characters/hero.json").write_text("{}", encoding="utf-8")
        (project / "locations/office.json").write_text("{}", encoding="utf-8")

    def test_reports_missing_assets_without_starting_render(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._project(root)
            report = audit_blender_readiness(root, "demo", "/not/a/blender")
        self.assertFalse(report["ready_for_blender_final_shots"])
        self.assertIn("no_valid_approved_glb_assets", report["blockers"])
        self.assertEqual(report["counts"]["explicit_blender_shots"], 1)
        self.assertFalse(report["render_started"])
        self.assertFalse(report["downloads_started"])
        self.assertFalse(report["ai_generation_started"])

    def test_accepts_valid_approved_glb_and_explicit_blender_binary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._project(root)
            asset = root / "projects/demo/assets/3d/hero.glb"
            asset.write_bytes(b"glTF" + (2).to_bytes(4, "little") + (12).to_bytes(4, "little"))
            (root / "projects/demo/assets/3d/asset_registry.json").write_text(json.dumps({
                "assets": [{"asset_id": "hero", "uri": "projects/demo/assets/3d/hero.glb",
                            "status": "approved"}]
            }), encoding="utf-8")
            report = audit_blender_readiness(root, "demo", "/bin/true")
        self.assertTrue(report["ready_for_blender_final_shots"])
        self.assertEqual(report["blender_runtime"]["status"], "available_on_audit_host")

    def test_rejects_shot_identity_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._project(root)
            shot = root / "projects/demo/shots/shot-001.json"
            data = json.loads(shot.read_text(encoding="utf-8"))
            data["scene_id"] = "scene-other"
            shot.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "identity mismatch"):
                audit_blender_readiness(root, "demo")

    def test_rejects_project_path_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "project_id"):
                audit_blender_readiness(root, "../outside")


if __name__ == "__main__":
    unittest.main()
