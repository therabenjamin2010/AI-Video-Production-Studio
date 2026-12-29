import unittest

from production.ipadapter_workflow_gate import assess_ipadapter_candidate


class IPAdapterWorkflowGateTests(unittest.TestCase):
    def setUp(self):
        self.nodes = {
            "IPAdapterUnifiedLoader": {
                "input": {"required": {"preset": [["STANDARD", "PLUS"]], "model": ["MODEL"]}},
                "output": ["MODEL", "IPADAPTER"],
            },
            "IPAdapterAdvanced": {
                "input": {"required": {"model": ["MODEL"], "ipadapter": ["IPADAPTER"], "image": ["IMAGE"]}},
                "output": ["MODEL"],
            },
            "LoadImage": {"input": {"required": {"image": ["STRING"]}}, "output": ["IMAGE", "MASK"]},
            "ImageBatch": {"input": {"required": {"image1": ["IMAGE"], "image2": ["IMAGE"]}}, "output": ["IMAGE"]},
            "KSampler": {"input": {"required": {"model": ["MODEL"]}}, "output": ["LATENT"]},
            "CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [["sdxl.safetensors"]]}}, "output": ["MODEL", "CLIP", "VAE"]},
        }
        self.inventory = {
            "checkpoints": {"status": "listed", "files": ["sdxl.safetensors"]},
            "ipadapter": {"status": "listed", "files": ["ip-adapter-plus.safetensors"]},
            "clip_vision": {"status": "listed", "files": ["clip-vit-h.safetensors"]},
        }
        self.workflow = {
            "0": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "sdxl.safetensors"}},
            "1": {"class_type": "IPAdapterUnifiedLoader", "inputs": {"preset": "PLUS", "model": ["0", 0]}},
            "2": {"class_type": "LoadImage", "inputs": {"image": "reference-a.png"}},
            "4": {"class_type": "LoadImage", "inputs": {"image": "reference-b.png"}},
            "5": {"class_type": "ImageBatch", "inputs": {"image1": ["2", 0], "image2": ["4", 0]}},
            "3": {"class_type": "IPAdapterAdvanced", "inputs": {
                "model": ["1", 0], "ipadapter": ["1", 1], "image": ["5", 0],
            }},
            "6": {"class_type": "KSampler", "inputs": {"model": ["3", 0]}},
        }
        self.review = {
            "checkpoint_file": "sdxl.safetensors",
            "loader_preset": "PLUS",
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
        self.assertEqual(result["selected_model_files"]["checkpoints"], "sdxl.safetensors")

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

    def test_disconnected_image_input_blocks_candidate(self):
        workflow = {key: dict(value) for key, value in self.workflow.items()}
        workflow["3"]["inputs"] = dict(workflow["3"]["inputs"], image="reference.png")
        result = assess_ipadapter_candidate(workflow, self.nodes, self.inventory, self.review)
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("IPAdapterAdvanced.image" in item for item in result["blockers"]))

    def test_model_and_adapter_must_use_distinct_loader_outputs(self):
        workflow = {key: dict(value) for key, value in self.workflow.items()}
        workflow["3"]["inputs"] = dict(workflow["3"]["inputs"], ipadapter=["1", 0])
        result = assess_ipadapter_candidate(workflow, self.nodes, self.inventory, self.review)
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("distinct outputs" in item for item in result["blockers"]))

    def test_single_reference_image_is_not_eligible_as_multireference(self):
        workflow = {key: dict(value) for key, value in self.workflow.items()}
        workflow["3"]["inputs"] = dict(workflow["3"]["inputs"], image=["2", 0])
        result = assess_ipadapter_candidate(workflow, self.nodes, self.inventory, self.review)
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("ImageBatch" in item for item in result["blockers"]))

    def test_missing_downstream_model_consumer_blocks_candidate(self):
        workflow = {key: dict(value) for key, value in self.workflow.items() if key != "6"}
        result = assess_ipadapter_candidate(workflow, self.nodes, self.inventory, self.review)
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("downstream model input" in item for item in result["blockers"]))

    def test_duplicate_reference_filenames_are_not_multireference(self):
        workflow = {key: dict(value) for key, value in self.workflow.items()}
        workflow["4"]["inputs"] = {"image": "reference-a.png"}
        result = assess_ipadapter_candidate(workflow, self.nodes, self.inventory, self.review)
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("different reference image filenames" in item for item in result["blockers"]))

    def test_imagebatch_requires_two_connected_images(self):
        workflow = {key: dict(value) for key, value in self.workflow.items()}
        workflow["5"]["inputs"] = {"image1": ["2", 0], "image2": "unconnected"}
        result = assess_ipadapter_candidate(workflow, self.nodes, self.inventory, self.review)
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("ImageBatch.image2" in item for item in result["blockers"]))

    def test_adapted_model_output_must_use_declared_model_slot(self):
        nodes = dict(self.nodes)
        nodes["IPAdapterAdvanced"] = {
            "input": {"required": {"model": ["MODEL"], "ipadapter": ["IPADAPTER"], "image": ["IMAGE"]}},
            "output": ["LATENT"],
        }
        result = assess_ipadapter_candidate(self.workflow, nodes, self.inventory, self.review)
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("output slot 0 is not declared as MODEL" in item for item in result["blockers"]))

    def test_loader_preset_must_match_live_schema(self):
        workflow = {key: dict(value) for key, value in self.workflow.items()}
        workflow["1"]["inputs"] = {"preset": "UNSUPPORTED", "model": ["0", 0]}
        result = assess_ipadapter_candidate(workflow, self.nodes, self.inventory, self.review)
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("preset is not offered" in item for item in result["blockers"]))


if __name__ == "__main__":
    unittest.main()
