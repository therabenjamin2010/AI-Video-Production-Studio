import json
import unittest
from unittest.mock import patch
from quality.video_qc import inspect_video, build_video_qc_report

class VideoQualityTests(unittest.TestCase):
    @patch("quality.video_qc.shutil.which", return_value="/usr/bin/ffprobe")
    @patch("quality.video_qc.subprocess.run")
    def test_valid_video_metadata(self, run, which):
        run.return_value.returncode = 0
        run.return_value.stdout = json.dumps({"format":{"duration":"8.0","format_name":"mov,mp4"},
            "streams":[{"codec_type":"video","codec_name":"h264","width":1280,"height":720,"avg_frame_rate":"24/1"},
                       {"codec_type":"audio","codec_name":"aac"}]})
        report = inspect_video("clip.mp4")
        self.assertEqual(report["status"], "inspected")
        self.assertTrue(report["audio_stream_present"])
        self.assertEqual(report["width"], 1280)

    @patch("quality.video_qc.shutil.which", return_value="/usr/bin/ffprobe")
    @patch("quality.video_qc.subprocess.run")
    def test_embedded_audio_metadata_is_reported(self, run, which):
        run.return_value.returncode = 0
        run.return_value.stdout = json.dumps({"format":{"duration":"10"},
            "streams":[{"codec_type":"video","codec_name":"h264","width":1920,"height":1080,"avg_frame_rate":"24/1"},
                       {"codec_type":"audio","codec_name":"aac","duration":"9.5","sample_rate":"48000","channels":2}]})
        report = inspect_video("film.mp4")
        self.assertEqual(report["audio_stream"]["codec"], "aac")
        self.assertEqual(report["audio_stream"]["duration_seconds"], 9.5)
        self.assertEqual(report["audio_stream"]["sample_rate"], 48000)
        self.assertEqual(report["audio_stream"]["channels"], 2)

    @patch("quality.video_qc.shutil.which", return_value="/usr/bin/ffprobe")
    @patch("quality.video_qc.subprocess.run")
    def test_missing_video_stream_fails(self, run, which):
        run.return_value.returncode = 0
        run.return_value.stdout = json.dumps({"format":{"duration":"5"},"streams":[]})
        self.assertEqual(inspect_video("clip.mp4")["status"], "failed")

    def test_simulated_output_is_not_inspected(self):
        manifest={"project_id":"p","results":[{"job_id":"v-1","status":"simulated"}]}
        report=build_video_qc_report(manifest)
        self.assertEqual(report["assets"][0]["status"], "not_inspected")

    @patch("quality.video_qc.shutil.which", return_value="/usr/bin/ffprobe")
    @patch("quality.video_qc.subprocess.run")
    def test_video_runner_succeeded_status_is_supported(self, run, which):
        run.return_value.returncode=0
        run.return_value.stdout=json.dumps({"format":{"duration":"4"},"streams":[
            {"codec_type":"video","codec_name":"h264","width":832,"height":480,"avg_frame_rate":"24/1"}]})
        manifest={"results":[{"job_id":"video-shot-1","status":"succeeded","output_uri":"clip.mp4"}]}
        report=build_video_qc_report(manifest)
        self.assertEqual(report["assets"][0]["status"], "inspected")
        self.assertEqual(report["assets"][0]["asset_id"], "video-shot-1")


    @patch("quality.video_qc.shutil.which", return_value="/usr/bin/ffprobe")
    @patch("quality.video_qc.subprocess.run")
    def test_strict_resolution_profile_rejects_low_resolution_video(self, run, which):
        run.return_value.returncode = 0
        run.return_value.stdout = json.dumps({"format":{"duration":"2.0"},
            "streams":[{"codec_type":"video","codec_name":"h264","width":480,"height":320,
                        "avg_frame_rate":"16/1"}]})
        report = inspect_video("low-resolution.mp4", min_width=832, min_height=480,
                               strict_resolution=True)
        self.assertEqual(report["status"], "failed")
        self.assertIn("resolution_below_minimum", {x["code"] for x in report["issues"]})

    @patch("quality.video_qc.shutil.which", return_value="/usr/bin/ffprobe")
    @patch("quality.video_qc.subprocess.run")
    def test_baseline_resolution_profile_keeps_low_resolution_as_review(self, run, which):
        run.return_value.returncode = 0
        run.return_value.stdout = json.dumps({"format":{"duration":"2.0"},
            "streams":[{"codec_type":"video","codec_name":"h264","width":480,"height":320,
                        "avg_frame_rate":"16/1"}]})
        report = inspect_video("low-resolution.mp4")
        self.assertEqual(report["status"], "review")

if __name__ == "__main__":
    unittest.main()
