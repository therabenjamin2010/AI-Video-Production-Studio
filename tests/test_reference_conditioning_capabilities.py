import unittest
from unittest.mock import patch

from production.smoke_tests import _reference_conditioning_capabilities


class ReferenceConditioningCapabilityTests(unittest.TestCase):
    def _nodes(self):
        return {
            "IPAdapterUnifiedLoader": {"input": {"required": {"preset": [["STANDARD", "PLUS"]]}}},
            "IPAdapterAdvanced": {"input": {"required": {"model": ["MODEL"], "image": ["IMAGE"]}}},
            "Wan22ImageToVideoLatent": {"input": {"required": {"start_image": ["IMAGE"]}}},
        }

    def test_ipadapter_nodes_do_not_claim_compatibility(self):
        inventory = {key: {"status": "listed", "files": ["candidate.safetensors"]}
                     for key in ("checkpoints", "ipadapter", "clip_vision", "loras", "vae")}
        nodes = self._nodes()
        with patch("production.smoke_tests._optional_comfy_node_info", side_effect=lambda server, name: nodes.get(name, {})), patch("production.smoke_tests._comfy_model_inventory", return_value=inventory):
            result = _reference_conditioning_capabilities("http://127.0.0.1:8188")
        self.assertTrue(result["ipadapter"]["nodes_available"])
        self.assertEqual(result["ipadapter"]["status"], "candidate_files_detected_compatibility_unverified")
        self.assertFalse(result["wan22_i2v"]["supports_multiple_reference_images"])
        self.assertEqual(result["wan22_i2v"]["status"], "single_start_image_only")
        self.assertEqual(result["ipadapter"]["node_input_schemas"]["IPAdapterUnifiedLoader"]["preset"]["choices"], ["STANDARD", "PLUS"])

    def test_missing_nodes_are_not_available(self):
        with patch("production.smoke_tests._optional_comfy_node_info", return_value={}), patch("production.smoke_tests._comfy_model_inventory", return_value={}):
            result = _reference_conditioning_capabilities("http://127.0.0.1:8188")
        self.assertFalse(result["ipadapter"]["nodes_available"])
        self.assertEqual(result["ipadapter"]["status"], "required_custom_nodes_not_detected")
        self.assertFalse(result["wan22_i2v"]["node_available"])

    def test_missing_adapter_weights_are_reported(self):
        inventory = {
            "checkpoints": {"status": "listed", "files": ["sdxl.safetensors"]},
            "ipadapter": {"status": "listed", "files": []},
            "clip_vision": {"status": "listed", "files": ["clip-vit.safetensors"]},
            "loras": {"status": "listed", "files": []},
            "vae": {"status": "listed", "files": []},
        }
        nodes = self._nodes()
        with patch("production.smoke_tests._optional_comfy_node_info", side_effect=lambda server, name: nodes.get(name, {})), patch("production.smoke_tests._comfy_model_inventory", return_value=inventory):
            result = _reference_conditioning_capabilities("http://127.0.0.1:8188")
        self.assertEqual(result["ipadapter"]["status"], "nodes_detected_required_model_files_missing")
        self.assertEqual(result["ipadapter"]["candidate_file_counts"]["ipadapter"], 0)

    def test_inventory_candidates_still_do_not_prove_compatibility(self):
        inventory = {key: {"status": "listed", "files": ["candidate.safetensors"]}
                     for key in ("checkpoints", "ipadapter", "clip_vision", "loras", "vae")}
        nodes = self._nodes()
        with patch("production.smoke_tests._optional_comfy_node_info", side_effect=lambda server, name: nodes.get(name, {})), patch("production.smoke_tests._comfy_model_inventory", return_value=inventory):
            result = _reference_conditioning_capabilities("http://127.0.0.1:8188")
        self.assertEqual(result["ipadapter"]["status"], "candidate_files_detected_compatibility_unverified")
        self.assertTrue(result["ipadapter"]["candidate_files_detected"])
        self.assertIn("compatibility", result["ipadapter"]["scope"])


if __name__ == "__main__":
    unittest.main()
