import unittest

from production.ipadapter_workflow_gate import assess_ipadapter_candidate


class IPAdapterWorkflowGateTests(unittest.TestCase):
    def setUp(self):
        self.nodes = {
            "IPAdapterUnifiedLoader": {"input": {"required": {"preset": [["STANDARD", "PLUS"]]}}},
            "IPAdapterAdvanced": {"input": {"required": {"model": ["MODEL"], "ipadapter": ["IPADAPTER"], "image": ["IMAGE"]}}},
        }
        self.inventory = {
            "checkpoints": {"status": "listed", "files": ["sdxl.safetensors"]},
            "ipadapter": {"status": "listed", "files": ["ip-adapter-plus.safetensors"]},
            "clip_vision": {"status": "listed", "files": ["clip-vit-h.safetensors"]},
        }
        self.workflow = {
            "1": {"class_type": "IPAdapterUnifiedLoader", "inputs": {}},
            "2": {"class_type": "IPAdapterAdvanced", "inputs": {}},
        }
        self.review = {
            "checkpoint_file": "sdxl.safetensors",
            "ipadapter_file": "ip-adapter-plus.safetensors",
            "clip_vision_file": "clip-vit-h.safetensors",
            "checkpoint_adapter_pairing_verified": True,
            "clip_vision_pairing_verified": True,
            "multi_image_batch_semantics_verified": True,
            "reviewed_by_operator": True,
        }

    def test_unreviewed_candidate_is_blocked(self):
        result = assess_ipadapter_candidate(self.workflow, self.nodes, self.inventory)
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("multi-image batch semantics" in item for item in result["blockers"]))
        self.assertFalse(result["workflow_submitted"])

    def test_exact_operator_review_only_makes_it_eligible_for_manual_smoke_test(self):
        result = assess_ipadapter_candidate(self.workflow, self.nodes, self.inventory, self.review)
        self.assertEqual(result["status"], "eligible_for_manual_smoke_test")
        self.assertEqual(result["blockers"], [])
        self.assertFalse(result["generation_started"])

    def test_missing_weight_blocks_candidate(self):
        inventory = dict(self.inventory)
        inventory["ipadapter"] = {"status": "listed", "files": []}
        result = assess_ipadapter_candidate(self.workflow, self.nodes, inventory, self.review)
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("No candidate ipadapter file" in item for item in result["blockers"]))

    def test_missing_installed_node_schema_blocks_candidate(self):
        nodes = dict(self.nodes)
        nodes.pop("IPAdapterAdvanced")
        result = assess_ipadapter_candidate(self.workflow, nodes, self.inventory, self.review)
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("does not expose IPAdapterAdvanced" in item for item in result["blockers"]))


if __name__ == "__main__":
    unittest.main()
