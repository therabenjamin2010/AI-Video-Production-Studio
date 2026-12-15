import tempfile
import unittest
from pathlib import Path

from production.story_continuity import (
    build_continuity_context, load_continuity, normalize_continuity,
    record_episode, save_continuity, validate_script_continuity,
)


class StoryContinuityTests(unittest.TestCase):
    def setUp(self):
        self.data = {
            "series_title": "The Hidden City",
            "premise": "A cartographer discovers a city beneath her town.",
            "characters": [{
                "name": "MAYA", "personality": "Cautious but determined",
                "motivation": "Protect her brother", "goal": "Find the city map",
                "fear": "Being abandoned", "arc": "Learns to trust",
                "visual_description": "Short curls, green jacket",
                "voice": "Measured, low register", "status": "Alive",
                "known_facts": ["Has a brass compass"],
            }],
            "relationships": [{"from": "MAYA", "to": "JON", "dynamic": "Estranged siblings"}],
            "episode_history": [],
            "open_plot_threads": ["Who sent the anonymous letter?"],
        }

    def test_round_trip_project_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            saved = save_continuity(tmp, "demo-series", self.data)
            loaded = load_continuity(tmp, "demo-series")
            self.assertTrue(saved["saved"])
            self.assertTrue(loaded["exists"])
            self.assertEqual(loaded["continuity"]["characters"][0]["visual_description"], "Short curls, green jacket")

    def test_duplicate_characters_are_rejected_case_insensitively(self):
        bad = {**self.data, "characters": [{"name": "Maya"}, {"name": "MAYA"}]}
        with self.assertRaises(ValueError):
            normalize_continuity(bad, "demo")

    def test_context_is_serialized_for_generation(self):
        text = build_continuity_context(normalize_continuity(self.data, "demo"))
        self.assertIn("Estranged siblings", text)
        self.assertIn("Who sent the anonymous letter?", text)

    def test_episode_history_updates_open_and_closed_threads(self):
        with tempfile.TemporaryDirectory() as tmp:
            save_continuity(tmp, "demo", self.data)
            record_episode(tmp, "demo", "S1E1", "Maya finds the map.", ["Where is Jon?"], ["Who sent the anonymous letter?"])
            result = load_continuity(tmp, "demo")["continuity"]
            self.assertEqual(len(result["episode_history"]), 1)
            self.assertIn("Where is Jon?", result["open_plot_threads"])
            self.assertNotIn("Who sent the anonymous letter?", result["open_plot_threads"])
            self.assertIn("Who sent the anonymous letter?", result["closed_plot_threads"])

    def test_structural_script_check_reports_unregistered_character_cues(self):
        data = normalize_continuity(self.data, "demo")
        script = "INT. ROOM - NIGHT\n\nMAYA\nI found the compass.\n\nUNKNOWN MAN\nGive it to me."
        report = validate_script_continuity(script, data)
        self.assertIn("UNKNOWN MAN", report["unregistered_character_cues"])
        self.assertEqual(report["scene_heading_count"], 1)
        self.assertEqual(report["status"], "review_required")

    def test_project_path_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                save_continuity(tmp, "../escape", self.data)


if __name__ == "__main__":
    unittest.main()
