import tempfile, unittest
from pathlib import Path
from unittest.mock import patch, Mock
from scripts.build_video_review_sheet import build_video_review_sheet

class VideoReviewSheetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "clip.mp4").write_bytes(b"video")
    def tearDown(self):
        self.temp.cleanup()
    @patch("scripts.build_video_review_sheet.shutil.which", return_value="/usr/bin/ffmpeg")
    @patch("scripts.build_video_review_sheet.subprocess.run")
    def test_extracts_midpoint_and_writes_review_page(self, run, which):
        def fake_run(command, **kwargs):
            Path(command[-1]).write_bytes(b"jpeg")
            return Mock(returncode=0, stderr="")
        run.side_effect = fake_run
        report = build_video_review_sheet({"project_id":"p","results":[
            {"job_id":"j1","status":"succeeded","output_uri":"clip.mp4","duration_seconds":8}
        ]}, self.root, "review")
        self.assertEqual(report["summary"]["frame_ready"], 1)
        self.assertEqual(report["assets"][0]["sample_time_seconds"], 4.0)
        self.assertTrue((self.root / "review/index.html").is_file())
        self.assertTrue((self.root / "review/001_j1.jpg").is_file())
        self.assertFalse(report["automated_visual_quality_scoring"])
    @patch("scripts.build_video_review_sheet.shutil.which", return_value="/usr/bin/ffmpeg")
    def test_marks_failed_and_remote_outputs(self, which):
        report = build_video_review_sheet({"results":[
            {"job_id":"failed","status":"failed"},
            {"job_id":"remote","status":"success","output_uri":"https://example.com/a.mp4"}
        ]}, self.root, "review")
        self.assertEqual([x["status"] for x in report["assets"]], ["not_generated","not_reviewable"])
    @patch("scripts.build_video_review_sheet.shutil.which", return_value="/usr/bin/ffmpeg")
    def test_rejects_path_traversal(self, which):
        with self.assertRaisesRegex(ValueError,"escapes"):
            build_video_review_sheet({"results":[
                {"job_id":"bad","status":"success","output_uri":"../outside.mp4"}
            ]}, self.root, "review")
    @patch("scripts.build_video_review_sheet.shutil.which", return_value="/usr/bin/ffmpeg")
    def test_rejects_duplicate_asset_ids(self, which):
        with self.assertRaisesRegex(ValueError,"duplicate"):
            build_video_review_sheet({"results":[
                {"job_id":"same","status":"failed"},{"job_id":"same","status":"failed"}
            ]}, self.root, "review")

if __name__ == "__main__":
    unittest.main()
