import tempfile
import unittest
from unittest.mock import patch, Mock
from pathlib import Path
from audio.mixer import build_ffmpeg_command, render_timeline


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
            self.assertIn("-ar 48000", rendered)
            self.assertFalse(warnings)

    def test_looped_music_does_not_shift_later_ffmpeg_input_indexes(self):
        with tempfile.TemporaryDirectory() as directory:
            music = Path(directory) / "music.wav"
            dialogue = Path(directory) / "dialogue.wav"
            effect = Path(directory) / "effect.wav"
            for path in (music, dialogue, effect):
                path.touch()
            timeline = {"events": [
                {"event_id": "music", "kind": "music", "audio_file": str(music),
                 "start_seconds": 0, "duration_seconds": 4},
                {"event_id": "dialogue", "kind": "dialogue", "audio_file": str(dialogue),
                 "start_seconds": 0.5, "duration_seconds": 2},
                {"event_id": "effect", "kind": "sound_effect", "audio_file": str(effect),
                 "start_seconds": 1, "duration_seconds": 0.5},
            ]}
            command, warnings = build_ffmpeg_command(timeline, "mix.wav")
            graph = command[command.index("-filter_complex") + 1]
            self.assertIn("[0:a]", graph)
            self.assertIn("[1:a]", graph)
            self.assertIn("[2:a]", graph)
            self.assertNotIn("[4:a]", graph)
            self.assertNotIn("[6:a]", graph)
            self.assertFalse(warnings)

    def test_looped_audio_output_is_bounded_to_last_timeline_event(self):
        with tempfile.TemporaryDirectory() as directory:
            music = Path(directory) / "music.wav"
            dialogue = Path(directory) / "dialogue.wav"
            music.touch()
            dialogue.touch()
            timeline = {"events": [
                {"event_id": "music", "kind": "music", "audio_file": str(music),
                 "start_seconds": 0, "duration_seconds": 8},
                {"event_id": "dialogue", "kind": "dialogue", "audio_file": str(dialogue),
                 "start_seconds": 1.25, "duration_seconds": 2.5},
            ]}
            command, warnings = build_ffmpeg_command(timeline, "mix.wav")
            self.assertEqual(command[command.index("-t") + 1], "8.000")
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

    def test_rejects_non_finite_event_timing(self):
        with tempfile.TemporaryDirectory() as directory:
            voice = Path(directory) / "voice.wav"
            voice.touch()
            for start, duration in [(float("nan"), 1), (0, float("inf")), (-float("inf"), 1)]:
                timeline = {"events": [{"event_id": "bad-time", "kind": "dialogue",
                    "audio_file": str(voice), "start_seconds": start, "duration_seconds": duration}]}
                with self.subTest(start=start, duration=duration):
                    with self.assertRaisesRegex(ValueError, "invalid timing"):
                        build_ffmpeg_command(timeline, "mix.wav")

    def test_rejects_non_finite_event_gain(self):
        with tempfile.TemporaryDirectory() as directory:
            voice = Path(directory) / "voice.wav"
            voice.touch()
            for gain in [float("nan"), float("inf"), -float("inf")]:
                timeline = {"events": [{"event_id": "bad-gain", "kind": "dialogue",
                    "audio_file": str(voice), "start_seconds": 0, "duration_seconds": 1,
                    "gain_multiplier": gain}]}
                with self.subTest(gain=gain):
                    with self.assertRaisesRegex(ValueError, "gain_multiplier"):
                        build_ffmpeg_command(timeline, "mix.wav")

    def test_applies_per_event_fades_to_dialogue_and_sound_effects(self):
        with tempfile.TemporaryDirectory() as directory:
            voice = Path(directory) / "voice.wav"
            effect = Path(directory) / "effect.wav"
            voice.touch()
            effect.touch()
            timeline = {"events": [
                {"event_id": "voice", "kind": "dialogue", "audio_file": str(voice),
                 "start_seconds": 0, "duration_seconds": 4,
                 "fade_in_seconds": 0.12, "fade_out_seconds": 0.35},
                {"event_id": "effect", "kind": "sound_effect", "audio_file": str(effect),
                 "start_seconds": 2, "duration_seconds": 1, "fade_out_seconds": 0.2},
            ]}
            command, warnings = build_ffmpeg_command(timeline, "mix.wav")
            graph = command[command.index("-filter_complex") + 1]
            self.assertIn("afade=t=in:st=0:d=0.120", graph)
            self.assertIn("afade=t=out:st=3.650:d=0.350", graph)
            self.assertIn("afade=t=out:st=0.800:d=0.200", graph)
            self.assertFalse(warnings)

    def test_rejects_invalid_event_fade_durations(self):
        with tempfile.TemporaryDirectory() as directory:
            voice = Path(directory) / "voice.wav"
            voice.touch()
            invalid = [
                {"fade_in_seconds": -0.1},
                {"fade_out_seconds": float("nan")},
                {"fade_in_seconds": float("inf")},
                {"fade_in_seconds": 2.5, "fade_out_seconds": 2.0},
            ]
            for fade in invalid:
                event = {"event_id": "bad-fade", "kind": "dialogue",
                    "audio_file": str(voice), "start_seconds": 0, "duration_seconds": 4}
                event.update(fade)
                with self.subTest(fade=fade):
                    with self.assertRaisesRegex(ValueError, "fade durations"):
                        build_ffmpeg_command({"events": [event]}, "mix.wav")

    def test_rejects_invalid_gain(self):
        with self.assertRaisesRegex(ValueError, "gain"):
            build_ffmpeg_command({"events": []}, "mix.wav", gains={"music": 8})

    def test_rejects_timeline_without_usable_audio(self):
        with self.assertRaisesRegex(ValueError, "no usable audio"):
            build_ffmpeg_command({"events": []}, "mix.wav")


    def test_render_requires_ffmpeg_to_create_nonempty_mix(self):
        with tempfile.TemporaryDirectory() as directory:
            voice = Path(directory) / "voice.wav"
            voice.write_bytes(b"voice")
            output = Path(directory) / "mix.wav"
            timeline = {"events": [{"event_id": "voice", "kind": "dialogue",
                "audio_file": str(voice), "start_seconds": 0, "duration_seconds": 1}]}
            with patch("audio.mixer.subprocess.run", return_value=Mock(returncode=0, stderr="")):
                with self.assertRaisesRegex(RuntimeError, "non-empty audio mix"):
                    render_timeline(timeline, output)

    def test_render_reports_audio_mix_size(self):
        with tempfile.TemporaryDirectory() as directory:
            voice = Path(directory) / "voice.wav"
            voice.write_bytes(b"voice")
            output = Path(directory) / "mix.wav"
            timeline = {"events": [{"event_id": "voice", "kind": "dialogue",
                "audio_file": str(voice), "start_seconds": 0, "duration_seconds": 1}]}
            def fake_ffmpeg(*args, **kwargs):
                output.write_bytes(b"mixed-audio")
                return Mock(returncode=0, stderr="")
            with patch("audio.mixer.subprocess.run", side_effect=fake_ffmpeg):
                report = render_timeline(timeline, output)
        self.assertEqual(report["size_bytes"], len(b"mixed-audio"))

if __name__ == "__main__":
    unittest.main()
