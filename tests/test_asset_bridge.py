import unittest
from generation.asset_bridge import build_reference_records


class AssetBridgeTests(unittest.TestCase):
    def test_maps_subject_ids_to_successful_outputs_only(self):
        manifest = {
            "requests": [{"job_id": "image-hero", "subject_id": "character-hero"},
                         {"job_id": "image-room", "subject_id": "location-room"}],
            "results": [{"job_id": "image-hero", "status": "succeeded", "output_uri": "http://localhost/view?a=1"},
                        {"job_id": "image-room", "status": "failed", "output_uri": None}]}
        records = build_reference_records(manifest)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["subject_id"], "character-hero")

    def test_uses_shot_id_when_subject_id_absent(self):
        records = build_reference_records({"requests": [{"job_id": "v1", "shot_id": "shot-1"}],
            "results": [{"job_id": "v1", "status": "succeeded", "output_uri": "http://localhost/view"}]})
        self.assertEqual(records[0]["subject_id"], "shot-1")


if __name__ == "__main__":
    unittest.main()
