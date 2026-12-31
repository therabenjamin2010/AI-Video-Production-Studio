import unittest
from production.asset_generation_router import generator_readiness, plan_asset_generation
from production.asset_generation_executor import execute_asset_generation

class AssetGenerationRouterTests(unittest.TestCase):
    def test_high_detail_object_selects_hunyuan_shape(self):
        plan = plan_asset_generation({"asset_id": "car", "category": "vehicle"},
                                     available_vram_gb=14.56, preferred_quality="maximum")
        self.assertEqual(plan["selected_generator"], "hunyuan3d_2_1_shape")
        self.assertFalse(plan["execution_started"])

    def test_low_vram_uses_fast_generator(self):
        plan = plan_asset_generation({"asset_id": "cup", "category": "prop"},
                                     available_vram_gb=8, preferred_quality="maximum")
        self.assertEqual(plan["selected_generator"], "stable_fast_3d")

    def test_speed_prefers_stable_fast_3d(self):
        plan = plan_asset_generation({"asset_id": "chair", "category": "object"},
                                     available_vram_gb=14.56, preferred_quality="speed")
        self.assertEqual(plan["selected_generator"], "stable_fast_3d")

    def test_nature_uses_procedural_route_without_gpu(self):
        plan = plan_asset_generation({"asset_id": "forest", "category": "vegetation"})
        self.assertEqual(plan["selected_generator"], "blender_procedural_nature")

    def test_insufficient_gpu_blocks_fast_generator(self):
        plan = plan_asset_generation({"asset_id": "prop", "category": "object"},
                                     available_vram_gb=4, preferred_quality="speed")
        self.assertEqual(plan["status"], "blocked_hardware")

    def test_executor_refuses_unapproved_generation(self):
        with self.assertRaises(PermissionError):
            execute_asset_generation(__import__("pathlib").Path("."),
                {"asset": {"asset_id": "tree", "category": "tree"}}, approved=False)

    def test_trellis_is_not_reported_as_installed(self):
        rows = {row["generator"]: row for row in generator_readiness(available_vram_gb=14.56)}
        self.assertEqual(rows["trellis2"]["state"], "disabled_pending_hardware_or_adapter")

if __name__ == "__main__":
    unittest.main()
