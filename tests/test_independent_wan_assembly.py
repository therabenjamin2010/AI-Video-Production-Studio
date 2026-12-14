import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.assemble_independent_wan_shots import (
    assemble, build_assembly_command, probe_video,
)


class IndependentWanAssemblyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.clip_a = self.root / "shot-a.mp4"
        self.clip_b = self.root / "shot-b.mp4"
        self.clip_a.write_bytes(b"a" * 2048)
        self.clip_b.write_bytes(b"b" * 2048)

    def tearDown(self):
        self.temp.cleanup()

    def test_command_does_not_loop_source_clips(self):
        command = build_assembly_command(
            [self.clip_a, self.clip_b], [1.0, 1.5], self.root / "film.mp4"
        )
        self.assertEqual(command.count("-i"), 2)
        self.assertNotIn("-stream_loop", command)
        graph = command[command.index("-filter_complex") + 1]
        self.assertIn("trim=duration=1.000000", graph)
        self.assertIn("trim=duration=1.500000", graph)
        self.assertIn("concat=n=2:v=1:a=0", graph)

    def test_short_source_is_not_stretched_to_requested_duration(self):
        probe = {"duration_seconds": 1.0625, "width": 832, "height": 480, "codec": "h264"}
        def fake_run(command, **kwargs):
            if command[0] == "ffprobe":
                return type("Completed", (), {"stdout": json.dumps({
                    "format": {"duration": str(probe["duration_seconds"])},
                    "streams": [{"codec_type": "video", "codec_name": "h264",
                                 "width": 832, "height": 480}]
                })})()
            return type("Completed", (), {"stdout": "", "stderr": ""})()
        output = self.root / "film.mp4"
        def side_effect(command, **kwargs):
            result = fake_run(command, **kwargs)
            if command[0] != "ffprobe":
                output.write_bytes(b"assembled" * 2048)
            else:
                # Source probes report 1.0625s; final probe reports the sum.
                if str(output) in command:
                    result.stdout = json.dumps({
                        "format": {"duration": "2.125"},
                        "streams": [{"codec_type": "video", "codec_name": "h264",
                                     "width": 1280, "height": 720}]
                    })
            return result
        with patch("scripts.assemble_independent_wan_shots.subprocess.run", side_effect=side_effect):
            report = assemble([self.clip_a, self.clip_b], output, max_seconds_per_shot=3.0)
        self.assertEqual(report["shots"][0]["assembled_duration_seconds"], 1.0625)
        self.assertAlmostEqual(report["expected_duration_seconds"], 2.125)
        self.assertFalse(report["source_looping"])
        self.assertEqual(report["status"], "MULTI_SHOT_ASSEMBLY_PASSED")

    def test_duplicate_sources_are_rejected(self):
        duplicate = self.root / "duplicate.mp4"
        duplicate.write_bytes(self.clip_a.read_bytes())
        with self.assertRaisesRegex(ValueError, "Duplicate source content"):
            assemble([self.clip_a, duplicate], self.root / "film.mp4")

    def test_one_shot_is_not_misrepresented_as_multi_shot(self):
        with self.assertRaisesRegex(ValueError, "at least two"):
            assemble([self.clip_a], self.root / "film.mp4")

    def test_missing_video_stream_is_rejected(self):
        with patch("scripts.assemble_independent_wan_shots.subprocess.run") as run:
            run.return_value.stdout = json.dumps({
                "format": {"duration": "1.0"},
                "streams": [{"codec_type": "audio"}]
            })
            with self.assertRaisesRegex(ValueError, "not a readable video"):
                probe_video(self.clip_a)


if __name__ == "__main__":
    unittest.main()
