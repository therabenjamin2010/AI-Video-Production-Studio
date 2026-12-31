import unittest
import json
import tempfile
from pathlib import Path

from production.scene_continuity import apply_scene_continuity, build_scene_continuity
from generation.video_runner import build_video_requests
from production.hybrid_executor import execute_hybrid
from production.resource_planner import build_resource_plan


class SceneContinuityTests(unittest.TestCase):
    def setUp(self):
        self.document = {
            "project_id": "demo",
            "visual_style": "cinematic_realism",
            "scenes": [{"scene_id": "s1", "location_id": "penthouse",
                        "lighting": {"time_of_day": "night", "key_direction": "left"},
                        "color_palette": ["amber", "navy"]}],
            "shots": [
                {"project_id": "demo", "scene_id": "s1", "shot_id": "a",
                 "duration_seconds": 6, "continuity": {"character_ids": ["hero"]},
                 "camera": {"movement": "dolly"}},
                {"project_id": "demo", "scene_id": "s1", "shot_id": "b",
                 "duration_seconds": 10, "continuity": {"character_ids": ["hero", "guard"]},
                 "camera": {"movement": "static"}},
                {"project_id": "demo", "scene_id": "s1", "shot_id": "c",
                 "duration_seconds": 8, "continuity": {"character_ids": ["hero"]}},
            ],
        }

    def test_builds_shared_scene_lock_and_ordered_boundary_links(self):
        manifest = build_scene_continuity(self.document, width=1280, height=720, fps=24)
        scene = manifest["scenes"][0]
        self.assertEqual(scene["character_ids"], ["hero", "guard"])
        self.assertEqual(scene["environment_id"], "penthouse")
        self.assertEqual(scene["duration_seconds"], 24)
        self.assertEqual(scene["shot_ids"], ["a", "b", "c"])
        self.assertEqual(manifest["shots"]["a"]["next_shot_id"], "b")
        self.assertEqual(manifest["shots"]["b"]["previous_shot_id"], "a")
        self.assertEqual(manifest["shots"]["b"]["next_shot_id"], "c")
        self.assertIsNone(manifest["shots"]["c"]["next_shot_id"])
        self.assertEqual(manifest["shots"]["a"]["fps"], 24)

    def test_apply_enriches_copies_without_mutating_storyboard(self):
        enriched, manifest = apply_scene_continuity(self.document, width=1280, height=720, fps=24)
        self.assertNotIn("continuity_context", self.document["shots"][0])
        self.assertEqual(enriched["shots"][1]["continuity_context"]["shot_id"], "b")
        self.assertEqual(manifest["shot_count"], 3)

    def test_rejects_conflicting_environment_identity_inside_scene(self):
        doc = {"shots": [
            {"shot_id": "a", "scene_id": "s1", "continuity": {"location_id": "room-a"}},
            {"shot_id": "b", "scene_id": "s1", "continuity": {"location_id": "room-b"}},
        ]}
        with self.assertRaisesRegex(ValueError, "conflicting environment/location"):
            build_scene_continuity(doc)

    def test_rejects_conflicting_visual_style_inside_scene(self):
        doc = {"shots": [
            {"shot_id": "a", "scene_id": "s1", "visual_style": "film"},
            {"shot_id": "b", "scene_id": "s1", "visual_style": "anime"},
        ]}
        with self.assertRaisesRegex(ValueError, "conflicting visual styles"):
            build_scene_continuity(doc)

    def test_hybrid_executor_rejects_stale_or_modified_approved_continuity_manifest(self):
        enriched, manifest = apply_scene_continuity(self.document, width=1280, height=720, fps=24)
        manifest["scenes"][0]["continuity_fingerprint"] = "stale-fingerprint"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            continuity_path = root / "approved-continuity.json"
            continuity_path.write_text(json.dumps(manifest), encoding="utf-8")
            plan = build_resource_plan(enriched)
            with self.assertRaisesRegex(ValueError, "does not match"):
                execute_hybrid(
                    root, enriched, plan, project_id="demo",
                    blender_manifest=Path("unused.json"), output_dir=root / "build" / "hybrid",
                    backend="mock", workflow_template=None, server="http://127.0.0.1:8188",
                    width=1280, height=720, fps=24, quality_mode="balanced",
                    continuity_manifest=continuity_path,
                )

    def test_wan_prompt_receives_same_scene_lock_and_adjacent_shot_context(self):
        enriched, _ = apply_scene_continuity(self.document)
        requests = build_video_requests({"shots": [enriched["shots"][1]]})
        prompt = requests[0].prompt
        self.assertIn("Maintain the same scene identity", prompt)
        self.assertIn('"environment": "penthouse"', prompt)
        self.assertIn('"previous_shot": "a"', prompt)
        self.assertIn('"next_shot": "c"', prompt)


if __name__ == "__main__":
    unittest.main()
