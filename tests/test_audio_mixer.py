import tempfile
import unittest
from pathlib import Path
from audio.mixer import build_ffmpeg_command


class AudioMixerTests(unittest.TestCase):
    def test_builds_music_loop_dialogue_ducking_and_loudness_chain(self):
        with tempfile.TemporaryDirectory() as directory:
            dialogue = Path(directory) / "dialogue.wav"
            music = Path(directory) / "music.wav"
            dialogue.touch()
            music.touch()
            timeline = {"events": [
                {"event_id": "line-1", "kind": "dialogue", "audio_file": str(dialogue),
                 "start_seconds": 1.0, "duration_seconds": 2.5, "status": "generated"},
                {"event_id": "score-1", "kind": "music", "audio_file": str(music),
                 "start_seconds": 0, "duration_seconds": 8, "status": "matched"},
            ]}
            command, warnings = build_ffmpeg_command(timeline, "mix.wav")
            rendered = " ".join(command)
            self.assertIn("-stream_loop -1", rendered)
            self.assertIn("sidechaincompress", rendered)
            self.assertIn("loudnorm=I=-16", rendered)
            self.assertFalse(warnings)

    def test_missing_files_are_reported_and_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            existing = Path(directory) / "voice.wav"
            existing.touch()
            timeline = {"events": [
                {"event_id": "missing", "kind": "music", "audio_file": "not-here.wav",
                 "start_seconds": 0, "duration_seconds": 4, "status": "matched"},
                {"event_id": "voice", "kind": "dialogue", "audio_file": str(existing),
                 "start_seconds": 0, "duration_seconds": 2, "status": "generated"},
            ]}
            command, warnings = build_ffmpeg_command(timeline, "mix.wav")
            self.assertEqual(len(warnings), 1)
            self.assertIn("not-here.wav", warnings[0])
            self.assertIn(str(existing), command)

    def test_applies_per_event_gain_multiplier(self):
        with tempfile.TemporaryDirectory() as directory:
            voice = Path(directory) / "voice.wav"
            voice.touch()
            timeline = {"events": [{"event_id": "voice", "kind": "dialogue", "audio_file": str(voice),
                "start_seconds": 0, "duration_seconds": 2, "gain_multiplier": 0.5}]}
            command, _ = build_ffmpeg_command(timeline, "mix.wav")
            self.assertIn("volume=0.5000", " ".join(command))

    def test_rejects_invalid_event_gain_multiplier(self):
        with tempfile.TemporaryDirectory() as directory:
            voice = Path(directory) / "voice.wav"
            voice.touch()
            timeline = {"events": [{"event_id": "voice", "kind": "dialogue", "audio_file": str(voice),
                "start_seconds": 0, "duration_seconds": 2, "gain_multiplier": 5}]}
            with self.assertRaisesRegex(ValueError, "gain_multiplier"):
                build_ffmpeg_command(timeline, "mix.wav")

    def test_rejects_invalid_gain(self):
        with self.assertRaisesRegex(ValueError, "gain"):
            build_ffmpeg_command({"events": []}, "mix.wav", gains={"music": 8})

    def test_rejects_timeline_without_usable_audio(self):
        with self.assertRaisesRegex(ValueError, "no usable audio"):
            build_ffmpeg_command({"events": []}, "mix.wav")


if __name__ == "__main__":
    unittest.main()
