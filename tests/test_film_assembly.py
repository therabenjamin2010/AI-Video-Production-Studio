import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from production.assembly import render_film
from production.assembly import build_assembly_command, build_srt


class FilmAssemblyTests(unittest.TestCase):
    def setUp(self):
        self.shots = [{"shot_id": "scene-01-shot-01", "duration_seconds": 3.0},
                      {"shot_id": "scene-01-shot-02", "duration_seconds": 4.0}]
        self.manifest = {
            "requests": [{"job_id": "video-scene-01-shot-01", "shot_id": "scene-01-shot-01"},
                         {"job_id": "video-scene-01-shot-02", "shot_id": "scene-01-shot-02"}],
            "results": [{"job_id": "video-scene-01-shot-01", "status": "succeeded", "output_uri": "clip1.mp4"},
                        {"job_id": "video-scene-01-shot-02", "status": "succeeded", "output_uri": "clip2.mp4"}],
        }

    def test_builds_ordered_concat_and_audio_subtitle_tracks(self):
        command, metadata = build_assembly_command(self.shots, self.manifest, "film.mp4",
            audio_file="mix.wav", subtitles_file="dialogue.srt", width=1280, height=720)
        self.assertLess(command.index("clip1.mp4"), command.index("clip2.mp4"))
        self.assertTrue(any("concat=n=2:v=1:a=0[vout]" in part for part in command))
        self.assertIn("2:a:0", command)
        self.assertIn("3:s:0", command)
        self.assertEqual(metadata["duration_seconds"], 7.0)
        self.assertEqual(metadata["shot_count"], 2)

    def test_shot_job_id_slug_matches_video_runner_for_repeated_punctuation(self):
        from generation.video_runner import build_video_requests
        shot_id = "Scene__01...Shot--A"
        shot = {"shot_id": shot_id, "project_id": "p", "scene_id": "s",
                "duration_seconds": 2.0, "visual_action": "A test shot."}
        request = build_video_requests([shot])[0]
        manifest = {"requests": [request.to_dict()],
                    "results": [{"job_id": request.job_id, "status": "succeeded",
                                 "output_uri": "clip.mp4"}]}
        command, metadata = build_assembly_command([shot], manifest, "film.mp4")
        self.assertIn("clip.mp4", command)
        self.assertEqual(metadata["shot_count"], 1)

    def test_rejects_simulated_or_missing_video(self):
        manifest = dict(self.manifest)
        manifest["results"] = [dict(self.manifest["results"][0], status="simulated"), self.manifest["results"][1]]
        with self.assertRaisesRegex(ValueError, "no completed video"):
            build_assembly_command(self.shots, manifest, "film.mp4")

    def test_rejects_missing_shot_request(self):
        with self.assertRaisesRegex(ValueError, "no matching request"):
            build_assembly_command(self.shots, {"requests": [], "results": []}, "film.mp4")

    def test_subtitle_generation_uses_dialogue_timing(self):
        srt = build_srt({"events": [
            {"kind": "dialogue", "event_id": "d1", "start_seconds": 1.2,
             "end_seconds": 2.7, "text": "Hello there."},
            {"kind": "music", "start_seconds": 0, "end_seconds": 5, "text": "ignored"},
        ]})
        self.assertIn("00:00:01,200 --> 00:00:02,700", srt)
        self.assertIn("Hello there.", srt)
        self.assertNotIn("ignored", srt)

    def test_render_requires_ffmpeg_to_create_nonempty_output(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "film.mp4"
            with patch("production.assembly.subprocess.run", return_value=type(
                    "Completed", (), {"returncode": 0, "stderr": ""})()):
                with self.assertRaisesRegex(RuntimeError, "did not create a non-empty"):
                    render_film(self.shots, self.manifest, output)

    def test_rejects_invalid_subtitle_timing(self):
        with self.assertRaises(ValueError):
            build_srt({"events": [{"kind": "dialogue", "start_seconds": 2,
                                   "end_seconds": 1, "text": "Bad timing"}]})


if __name__ == "__main__":
    unittest.main()
