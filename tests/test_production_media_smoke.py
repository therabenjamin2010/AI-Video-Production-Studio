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
from studio_ui.server import release_qc_snapshot
from studio_ui.workspace import build_workspace
from quality.sequence_continuity import build_sequence_continuity
from quality.vision_continuity_bridge import build_film_continuity_input
from quality.film_continuity import audit_film_continuity


FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


@unittest.skipUnless(FFMPEG and FFPROBE, "FFmpeg and FFprobe are required for media integration")
class ProductionMediaSmokeTests(unittest.TestCase):
    def _run(self, command):
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode:
            self.fail(f"Command failed: {' '.join(command)}\n{result.stderr[-2500:]}")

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
                    f"color=c={color}:s=640x360:r=24:d=1",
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
                "1\n00:00:00,200 --> 00:00:01,700\nIntegration smoke test\n",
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
                subtitles_file=str(subtitles), width=640, height=360, fps=24
            )
            self.assertEqual(render_result["status"], "rendered")
            self.assertEqual(render_result["metadata"]["shot_count"], 2)
            self.assertTrue(render_result["metadata"]["audio_included"])
            self.assertTrue(render_result["metadata"]["subtitles_included"])
            self.assertGreater(master.stat().st_size, 0)

            # Publish the rendered assets through the same manifests consumed by
            # the browser workspace, then exercise the dashboard's real QC service.
            (root / "video_manifest_local.json").write_text(json.dumps({
                "requests": [
                    {"job_id": "video-scene-01-shot-01", "shot_id": "scene-01-shot-01"},
                    {"job_id": "video-scene-01-shot-02", "shot_id": "scene-01-shot-02"},
                ],
                "results": [
                    {"job_id": "video-scene-01-shot-01", "status": "succeeded", "output_path": str(shot_a)},
                    {"job_id": "video-scene-01-shot-02", "status": "succeeded", "output_path": str(shot_b)},
                ],
            }), encoding="utf-8")
            (root / "dialogue_audio_manifest.json").write_text(json.dumps({
                "requests": [{"job_id": "dialogue-01", "subject_name": "Smoke-test dialogue"}],
                "results": [{"job_id": "dialogue-01", "status": "succeeded", "audio_file": str(mix)}],
            }), encoding="utf-8")
            workspace = build_workspace(root)
            workspace_paths = {asset["path"] for asset in workspace["assets"]}
            self.assertIn(shot_a.name, workspace_paths)
            self.assertIn(shot_b.name, workspace_paths)
            self.assertIn(mix.name, workspace_paths)

            # Exercise continuity gates using explicitly human-approved metadata.
            # The smoke test does not claim that pixels were recognized by AI.
            expected_plan = {"shots": [
                {"shot_id": "scene-01-shot-01", "sequence": 1,
                 "expected_entities": [{"entity_id": "hero", "wardrobe": "blue"}]},
                {"shot_id": "scene-01-shot-02", "sequence": 2,
                 "expected_entities": [{"entity_id": "hero", "wardrobe": "blue"}]},
            ]}
            reviewed_identity_report = {
                "reviewer": "integration-smoke-reviewer",
                "identity_mapping_source": "explicit_human_review",
                "results": [
                    {"asset_id": "scene-01-shot-01", "observed_entities": [
                        {"detection_id": "det-01", "entity_id": "hero",
                         "class_name": "person", "confidence": 1.0,
                         "wardrobe": "blue"}]},
                    {"asset_id": "scene-01-shot-02", "observed_entities": [
                        {"detection_id": "det-02", "entity_id": "hero",
                         "class_name": "person", "confidence": 1.0,
                         "wardrobe": "blue"}]},
                ],
            }
            film_input = build_film_continuity_input(expected_plan, reviewed_identity_report)
            film_continuity = audit_film_continuity(film_input)
            self.assertEqual(film_continuity["summary"]["pass_count"], 2)
            self.assertEqual(film_continuity["summary"]["review_count"], 0)
            self.assertEqual(len(film_continuity["continuity_edges"]), 1)
            self.assertFalse(film_continuity["inference_performed"])

            sequence_clips = [
                {"shot_id": "scene-01-shot-01", "frames": [
                    {"detections": [{"entity_id": "hero", "track_id": "track-a"}]}]},
                {"shot_id": "scene-01-shot-02", "frames": [
                    {"detections": [{"entity_id": "hero", "track_id": "track-b"}]}]},
            ]
            sequence_continuity = build_sequence_continuity(expected_plan, sequence_clips)
            self.assertEqual(sequence_continuity["summary"]["pass_count"], 2)
            self.assertEqual(sequence_continuity["summary"]["review_count"], 0)
            self.assertEqual(sequence_continuity["transitions"][0]["shared_entity_ids"], ["hero"])
            self.assertFalse(sequence_continuity["model_inference_performed"])

            build = root / "build"
            build.mkdir(exist_ok=True)
            (build / "film_continuity_report.json").write_text(
                json.dumps(film_continuity, indent=2), encoding="utf-8")
            (build / "sequence_continuity_report.json").write_text(
                json.dumps(sequence_continuity, indent=2), encoding="utf-8")
            workspace = build_workspace(root)
            self.assertEqual(workspace["film_continuity"]["summary"]["pass_count"], 2)
            self.assertEqual(workspace["sequence_continuity"]["summary"]["pass_count"], 2)
            build.mkdir(exist_ok=True)
            delivery = {"project": {"project_id": "synthetic-media-smoke"}, "assets": [
                {"asset_id": "master", "role": "film_master", "path": master.name},
                {"asset_id": "audio", "role": "final_audio_mix", "path": mix.name},
                {"asset_id": "captions", "role": "subtitle_file", "path": subtitles.name},
            ]}
            (build / "delivery_manifest.json").write_text(
                json.dumps(delivery, indent=2), encoding="utf-8")
            dashboard_qc = release_qc_snapshot(root, run=True, ffprobe=FFPROBE, ffmpeg=FFMPEG)
            self.assertEqual(dashboard_qc["status"], "completed")
            qc = dashboard_qc["report"]
            self.assertEqual(qc["summary"]["asset_count"], 3)
            self.assertEqual(qc["summary"]["failed_count"], 0, qc)
            self.assertEqual(qc["release_qc_status"], "passed", qc)
            self.assertTrue((build / "qc_report.json").is_file())


if __name__ == "__main__":
    unittest.main()
