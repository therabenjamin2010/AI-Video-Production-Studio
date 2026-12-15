import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production.changji_import_service import import_changji_project


class FakeChangJiClient:
    def __init__(self):
        pass

    def health(self):
        return {"ready": True}

    def get_project(self, _path):
        return {
            "episodes": [{"episode_id": "ep01", "title": "Arrival"}],
            "characters": [{"char_id": "c_ada", "name": "Ada"}],
            "locations": [{"location_id": "loc_station", "name": "Station"}],
        }

    def get_story(self, _path):
        return {
            "premise": "Ada returns home.",
            "characters": [{"char_id": "c_ada", "name": "Ada"}],
            "locations": [{"name": "Station"}],
            "chapters": [{"chapter_id": "ch01", "title": "Arrival"}],
        }

    def get_shots(self, _path, _episode_id):
        return {"shots": [{
            "shot_id": "ep01_sh001", "scene_id": "s1", "order": 0,
            "location_id": "loc_station", "char_ids": ["c_ada"],
            "shot_size": "MS", "camera_angle": "eye_level",
            "camera_move": "push_in", "first_frame_prompt": "Ada waits.",
            "motion_prompt": "Camera slowly moves closer.", "negative_prompt": "",
            "duration_s": 5.0, "visual_desc": "Ada waits at the station.",
            "dialogue": [{"char_id": "c_ada", "text": "I'm home.", "duration_s": None}],
            "beat": "reunion", "continuity_notes": "Keep her suitcase beside her.",
        }]}

    def get_script(self, _path, _episode_id):
        return {"script": "ADA: I'm home."}


class ChangJiImportServiceTests(unittest.TestCase):
    @patch("production.changji_import_service.ChangJiClient", FakeChangJiClient)
    def test_import_saves_reviewable_package_without_starting_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = import_changji_project(Path(tmp), {
                "project_id": "ada-film", "title": "Ada Returns",
                "changji_project_path": "/tmp/changji/ada",
                "aspect_ratio": "16:9", "fps": 24,
            })
            self.assertEqual(result["status"], "imported_review_required")
            self.assertEqual(result["scene_count"], 1)
            self.assertEqual(result["shot_count"], 1)
            package_path = Path(tmp) / "build/scene-to-shot/ada-film/production_package.json"
            package = json.loads(package_path.read_text(encoding="utf-8"))
            self.assertFalse(package["automatic_generation_performed"])
            self.assertFalse(package["automatic_voice_synthesis_performed"])
            self.assertEqual(package["screenplay_text"], " # Arrival\n\nADA: I'm home.".strip())
            self.assertEqual(package["generation_jobs"][0]["status"], "planned_not_submitted")
            self.assertTrue((package_path.parent / "shots.json").is_file())

    @patch("production.changji_import_service.ChangJiClient", FakeChangJiClient)
    def test_refuses_to_overwrite_existing_package_without_explicit_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = {
                "project_id": "ada-film", "title": "Ada Returns",
                "changji_project_path": "/tmp/changji/ada",
            }
            import_changji_project(Path(tmp), payload)
            with self.assertRaises(FileExistsError):
                import_changji_project(Path(tmp), payload)


if __name__ == "__main__":
    unittest.main()
