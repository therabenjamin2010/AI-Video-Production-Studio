import unittest
from production.aspect_ratio import resolve_aspect_ratio


class AspectRatioTests(unittest.TestCase):
    def test_landscape_dimensions(self):
        result = resolve_aspect_ratio({"aspect_ratio": "16:9"})
        self.assertEqual((result["width"], result["height"]), (1920, 1080))
        self.assertEqual(result["image"], {"width": 1024, "height": 576})

    def test_portrait_dimensions_flow(self):
        result = resolve_aspect_ratio({"aspect_ratio": "9:16"})
        self.assertEqual((result["width"], result["height"]), (1080, 1920))
        self.assertEqual(result["image"], {"width": 576, "height": 1024})
        self.assertLess(result["video"]["width"], result["video"]["height"])

    def test_custom_ratio(self):
        result = resolve_aspect_ratio({"aspect_ratio": "custom", "aspect_width": 1200, "aspect_height": 1500})
        self.assertEqual((result["width"], result["height"]), (1200, 1500))
        self.assertEqual(result["label"], "Custom (1200:1500)")

    def test_invalid_custom_dimensions_rejected(self):
        with self.assertRaisesRegex(ValueError, "custom aspect ratio"):
            resolve_aspect_ratio({"aspect_ratio": "custom", "aspect_width": 0, "aspect_height": 100})

    def test_output_dimensions_must_be_even(self):
        with self.assertRaisesRegex(ValueError, "even integers"):
            resolve_aspect_ratio({"aspect_ratio": "custom", "aspect_width": 1081, "aspect_height": 1920})

    def test_ultrawide_is_even_and_full_hd(self):
        result = resolve_aspect_ratio({"aspect_ratio": "21:9"})
        self.assertEqual((result["width"], result["height"]), (1920, 824))

    def test_unknown_preset_rejected(self):
        with self.assertRaisesRegex(ValueError, "aspect_ratio must be"):
            resolve_aspect_ratio({"aspect_ratio": "7:5"})


if __name__ == "__main__":
    unittest.main()
