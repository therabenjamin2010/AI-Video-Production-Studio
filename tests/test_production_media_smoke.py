"""Real FFmpeg smoke test for the two-shot + audio + subtitle + release-QC path.

Uses tiny synthetic media fixtures; it does not require a GPU or model downloads.
"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from production.assembly import render_film
from audio.mixer import render_timeline
from quality.release_qc import build_release_qc_report


FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


@unittest.skipUnless(FFMPEG and FFPROBE, "FFmpeg and FFprobe are required for media integration")
class ProductionMediaSmokeTests(unittest.TestCase):
    def _run(self, command):
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode:
            self.fail(f"Command failed: {' '.join(command)}\\n{result.stderr[-2500:]}")

    def test_two_shots_audio_subtitles_and_release_qc(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            shot_a = root / "shot-a.mp4"
            shot_b = root / "shot-b.mp4"
            voice = root / "dialogue.wav"
            mix = root / "final-mix.wav"
            subtitles = root / "captions.srt"
            master = root / "final-film.mp4"

            # Two distinct one-second source shots, not duplicated or looped.
            for output, color in ((shot_a, "0x243b63"), (shot_b, "0x8b4b32")):
                self._run([
                    FFMPEG, "-y", "-f", "lavfi", "-i",
                    f"color=c={color}:s=320x240:r=24:d=1",
                    "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", str(output)
                ])

            self._run([
                FFMPEG, "-y", "-f", "lavfi", "-i",
                "sine=frequency=440:sample_rate=48000:duration=2",
                "-c:a", "pcm_s16le", str(voice)
            ])

            timeline = {"events": [{
                "event_id": "dialogue-01",
                "kind": "dialogue",
                "audio_file": str(voice),
                "start_seconds": 0,
                "duration_seconds": 2,
                "status": "generated",
                "gain_multiplier": 0.35
            }]}
            audio_result = render_timeline(timeline, mix, strict_assets=True)
            self.assertEqual(audio_result["status"], "rendered")
            self.assertGreater(mix.stat().st_size, 0)

            subtitles.write_text(
                "1\\n00:00:00,200 --> 00:00:01,700\\nIntegration smoke test\\n",
                encoding="utf-8"
            )
            shots = [
                {"shot_id": "scene-01-shot-01", "duration_seconds": 1.0},
                {"shot_id": "scene-01-shot-02", "duration_seconds": 1.0},
            ]
            manifest = {
                "requests": [
                    {"job_id": "video-scene-01-shot-01", "shot_id": "scene-01-shot-01"},
                    {"job_id": "video-scene-01-shot-02", "shot_id": "scene-01-shot-02"},
                ],
                "results": [
                    {"job_id": "video-scene-01-shot-01", "status": "succeeded", "output_uri": str(shot_a)},
                    {"job_id": "video-scene-01-shot-02", "status": "succeeded", "output_uri": str(shot_b)},
                ],
            }
            render_result = render_film(
                shots, manifest, master, audio_file=str(mix),
                subtitles_file=str(subtitles), width=320, height=240, fps=24
            )
            self.assertEqual(render_result["status"], "rendered")
            self.assertEqual(render_result["metadata"]["shot_count"], 2)
            self.assertTrue(render_result["metadata"]["audio_included"])
            self.assertTrue(render_result["metadata"]["subtitles_included"])
            self.assertGreater(master.stat().st_size, 0)

            delivery = {"project": {"project_id": "synthetic-media-smoke"}, "assets": [
                {"asset_id": "master", "role": "film_master", "path": master.name},
                {"asset_id": "audio", "role": "final_audio_mix", "path": mix.name},
                {"asset_id": "captions", "role": "subtitle_file", "path": subtitles.name},
            ]}
            qc = build_release_qc_report(delivery, root, ffprobe=FFPROBE, ffmpeg=FFMPEG)
            (root / "release-qc.json").write_text(json.dumps(qc, indent=2), encoding="utf-8")
            self.assertEqual(qc["summary"]["asset_count"], 3)
            self.assertEqual(qc["summary"]["failed_count"], 0, qc)
            self.assertEqual(qc["release_qc_status"], "passed", qc)


if __name__ == "__main__":
    unittest.main()
