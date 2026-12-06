import unittest
from audio.qc_manifest import manifest_from_timeline


class AudioQCManifestTests(unittest.TestCase):
    def test_collects_unique_generated_audio_files(self):
        report = manifest_from_timeline({"events": [
            {"event_id": "d1", "kind": "dialogue", "audio_file": "dialogue.wav"},
            {"event_id": "d1-copy", "kind": "dialogue", "audio_file": "dialogue.wav"},
            {"event_id": "sfx", "kind": "sound_effect", "audio_file": "impact.wav"},
            {"event_id": "missing", "kind": "music", "status": "unmatched"}]})
        self.assertEqual(report["asset_count"], 2)
        self.assertEqual({x["path"] for x in report["assets"]}, {"dialogue.wav", "impact.wav"})

    def test_empty_timeline_produces_empty_manifest(self):
        self.assertEqual(manifest_from_timeline({"events": []})["assets"], [])


if __name__ == "__main__":
    unittest.main()
