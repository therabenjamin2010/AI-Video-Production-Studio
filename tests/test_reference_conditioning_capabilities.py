import unittest
from unittest.mock import patch

from production.smoke_tests import _reference_conditioning_capabilities


class ReferenceConditioningCapabilityTests(unittest.TestCase):
    def test_ipadapter_nodes_are_reported_without_claiming_model_compatibility(self):
        nodes = {
            "IPAdapterUnifiedLoader": {"input": {"required": {"preset": [["STANDARD"]]}}},
            "IPAdapterAdvanced": {"input": {"required": {"model": ["MODEL"], "image": ["IMAGE"]}}},
            "Wan22ImageToVideoLatent": {"input": {"required": {"start_image": ["IMAGE"]}}},
        }
        with patch("production.smoke_tests._optional_comfy_node_info",
                   side_effect=lambda server, name: nodes.get(name, {})):
            result = _reference_conditioning_capabilities("http://127.0.0.1:8188")
        self.assertTrue(result["ipadapter"]["nodes_available"])
        self.assertEqual(result["ipadapter"]["status"],
                         "nodes_detected_model_and_weight_compatibility_unverified")
        self.assertFalse(result["wan22_i2v"]["supports_multiple_reference_images"])
        self.assertEqual(result["wan22_i2v"]["status"], "single_start_image_only")

    def test_missing_ipadapter_nodes_are_not_reported_as_available(self):
        with patch("production.smoke_tests._optional_comfy_node_info", return_value={}):
            result = _reference_conditioning_capabilities("http://127.0.0.1:8188")
        self.assertFalse(result["ipadapter"]["nodes_available"])
        self.assertEqual(result["ipadapter"]["status"], "required_custom_nodes_not_detected")
        self.assertFalse(result["wan22_i2v"]["node_available"])


if __name__ == "__main__":
    unittest.main()
