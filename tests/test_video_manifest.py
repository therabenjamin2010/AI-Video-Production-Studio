import unittest
from quality.video_manifest import build_video_analysis_manifest


class VideoAnalysisManifestTests(unittest.TestCase):
    def test_joins_local_video_paths_with_storyboard_subjects(self):
        report = build_video_analysis_manifest({
            "requests": [{"job_id": "video-a", "shot_id": "shot-a"}],
            "results": [{"job_id": "video-a", "status": "succeeded", "output_uri": "clip.mp4"}]},
            {"shots": [{"shot_id": "shot-a", "continuity": {"character_ids": ["hero"]}}]},
            {"assets": [{"subject_id": "hero", "local_path": "refs/hero.png"}]})
        self.assertEqual(report["clips"][0]["video_path"], "clip.mp4")
        self.assertEqual(report["clips"][0]["expected_subjects"][0]["subject_id"], "hero")
        self.assertEqual(report["clips"][0]["expected_subjects"][0]["reference_paths"], ["refs/hero.png"])

    def test_ignores_simulated_video(self):
        report = build_video_analysis_manifest({"results": [
            {"job_id": "video-a", "status": "simulated"}]}, [])
        self.assertEqual(report["clips"], [])


if __name__ == "__main__":
    unittest.main()
