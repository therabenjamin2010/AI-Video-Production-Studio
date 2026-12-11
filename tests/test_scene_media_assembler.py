import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from production.scene_to_shot_pipeline import build_scene_to_shot_plan
from production.scene_media_assembler import build_scene_assembly_plan, prepare_assembly_approval, render_approved_assembly
from audio.timeline import _dialogue_id

SCRIPT = """Title: Assembly Test

INT. ROOM - DAY

A person enters the room.

MARA
Hello there.
"""


class SceneMediaAssemblerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        build_scene_to_shot_plan(self.root, {"project_id": "assembly-film",
            "title": "Assembly Film", "screenplay_text": SCRIPT,
            "visual_style": "cinematic_photoreal", "aspect_ratio": "16:9",
            "fps": 24, "shots_per_scene": 1})
        self.package = json.loads((self.root / "build/scene-to-shot/assembly-film/production_package.json").read_text())
        self.shot = self.package["shots"][0]
        self.video = self.root / "build/generated_video/clip.mp4"
        self.video.parent.mkdir(parents=True)
        self.video.write_bytes(b"video")
        self.jobdir = self.root / "build/generation-jobs"
        self.jobdir.mkdir(parents=True)
        (self.jobdir / "video-job.json").write_text(json.dumps({
            "job_id": "video-job", "project_id": "assembly-film", "scene_id": self.shot["scene_id"],
            "shot_id": self.shot["shot_id"], "engine": "video", "status": "succeeded",
            "result": {"local_output": "build/generated_video/clip.mp4"}}))

    def tearDown(self):
        self.temp.cleanup()

    @patch("production.scene_media_assembler._probe", return_value={"duration_seconds": 30, "width": 640, "height": 360, "fps": "24/1", "has_audio": False})
    def test_builds_ordered_plan_from_completed_local_video(self, probe):
        result = build_scene_assembly_plan(self.root, {"project_id": "assembly-film"})
        self.assertEqual(result["status"], "ready_for_review")
        self.assertEqual(result["plan"]["summary"]["included_segments"], 1)
        self.assertEqual(result["plan"]["segments"][0]["kind"], "video")
        self.assertEqual(result["plan"]["segments"][0]["shot_id"], self.shot["shot_id"])
        self.assertFalse(result["plan"]["rendered"])

    @patch("production.scene_media_assembler._probe", return_value={"duration_seconds": 30, "width": 640, "height": 360, "fps": "24/1", "has_audio": False})
    def test_missing_clip_blocks_render_approval(self, probe):
        self.video.unlink()
        result = build_scene_assembly_plan(self.root, {"project_id": "assembly-film"})
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["plan"]["summary"]["missing_shots"], 1)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            prepare_assembly_approval(self.root, "assembly-film", "Reviewer", "approval-1")

    @patch("production.scene_media_assembler._probe", return_value={"duration_seconds": 30, "width": 640, "height": 360, "fps": "24/1", "has_audio": False})
    def test_accepts_localizer_absolute_path_inside_project(self, probe):
        record = json.loads((self.jobdir / "video-job.json").read_text())
        record["result"]["local_output"] = str(self.video.resolve())
        (self.jobdir / "video-job.json").write_text(json.dumps(record))
        result = build_scene_assembly_plan(self.root, {"project_id": "assembly-film"})
        self.assertEqual(result["plan"]["segments"][0]["media_file"], "build/generated_video/clip.mp4")

    @patch("production.scene_media_assembler._probe", return_value={"duration_seconds": 30, "width": 640, "height": 360, "fps": "24/1", "has_audio": False})
    def test_uses_localized_video_manifest_when_job_has_no_local_output(self, probe):
        localized = self.root / "build/video_assets/clip.mp4"
        localized.parent.mkdir(parents=True)
        localized.write_bytes(b"localized video")
        record = json.loads((self.jobdir / "video-job.json").read_text())
        record["result"] = {}
        (self.jobdir / "video-job.json").write_text(json.dumps(record))
        (self.root / "video_manifest_local.json").write_text(json.dumps({"project_id": "assembly-film",
            "results": [{"job_id": "video-job", "status": "succeeded",
                        "output_uri": "build/video_assets/clip.mp4", "downloaded_locally": True}]}))
        result = build_scene_assembly_plan(self.root, {"project_id": "assembly-film"})
        self.assertEqual(result["status"], "ready_for_review")
        self.assertEqual(result["plan"]["segments"][0]["media_file"], "build/video_assets/clip.mp4")
    @patch("production.scene_media_assembler._probe", return_value={"duration_seconds": 0, "width": 512, "height": 512, "fps": None, "has_audio": False})
    def test_uses_completed_image_as_still_placeholder(self, probe):
        image = self.root / "build/generated_images/keyframe.png"
        image.parent.mkdir(parents=True)
        image.write_bytes(b"png")
        (self.jobdir / "image-job.json").write_text(json.dumps({
            "job_id": "image-job", "project_id": "assembly-film", "scene_id": self.shot["scene_id"],
            "shot_id": self.shot["shot_id"], "engine": "image", "status": "succeeded",
            "result": {"local_output": {"path": "build/generated_images/keyframe.png"}}}))
        (self.jobdir / "video-job.json").unlink()
        result = build_scene_assembly_plan(self.root, {"project_id": "assembly-film", "mode": "video_with_stills"})
        self.assertEqual(result["plan"]["segments"][0]["kind"], "still")
        self.assertEqual(result["plan"]["summary"]["still_placeholders"], 1)

    @patch("production.scene_media_assembler._probe", return_value={"duration_seconds": 30, "width": 640, "height": 360, "fps": "24/1", "has_audio": False})
    def test_supplied_qc_report_must_show_inspected_clip(self, probe):
        report = self.root / "build/video_qc_report.json"
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps({"project_id": "assembly-film", "assets": [
            {"asset_id": "video-job", "status": "failed", "issues": [{"severity": "error"}]}
        ]}))
        result = build_scene_assembly_plan(self.root, {"project_id": "assembly-film",
            "video_qc_report_file": "build/video_qc_report.json"})
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["plan"]["summary"]["included_segments"], 0)
        self.assertEqual(result["plan"]["missing_shots"][0]["qc_status"], "failed")

    @patch("production.scene_media_assembler._probe", return_value={"duration_seconds": 30, "width": 320, "height": 240, "fps": "24/1", "has_audio": False})
    def test_low_resolution_video_fails_assembly_technical_qc(self, probe):
        result = build_scene_assembly_plan(self.root, {"project_id": "assembly-film"})
        self.assertEqual(result["status"], "incomplete")
        self.assertIn("resolution_width_below_minimum", result["plan"]["missing_shots"][0]["qc_issues"])

    def test_rejects_unsafe_local_output_path(self):
        record = json.loads((self.jobdir / "video-job.json").read_text())
        record["result"]["local_output"] = "../../outside.mp4"
        (self.jobdir / "video-job.json").write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "escapes"):
            build_scene_assembly_plan(self.root, {"project_id": "assembly-film"})

    @patch("production.scene_media_assembler.audit_assembled_film", return_value={"status": "review_required", "report_file": "build/qc.json", "summary": {}, "issues": []})
    @patch("production.scene_media_assembler._probe", return_value={"duration_seconds": 30, "width": 640, "height": 360, "fps": "24/1", "has_audio": False})
    def test_approval_is_one_use_and_bound_to_unchanged_plan(self, probe, audit):
        build_scene_assembly_plan(self.root, {"project_id": "assembly-film"})
        approval = prepare_assembly_approval(self.root, "assembly-film", "Reviewer", "approval-2")
        with patch("production.scene_media_assembler.subprocess.run") as run:
            run.return_value = Mock(returncode=0, stderr="", stdout="")
            output = self.root / "build/scene-to-shot/assembly-film/final_film.mp4"
            run.side_effect = lambda *a, **k: (output.parent.mkdir(parents=True, exist_ok=True), output.write_bytes(b"mp4"), Mock(returncode=0, stderr=""))[-1]
            result = render_approved_assembly(self.root, "assembly-film", approval["approval_file"], "Reviewer")
        self.assertEqual(result["status"], "rendered")
        with self.assertRaisesRegex(ValueError, "already been consumed|not available"):
            render_approved_assembly(self.root, "assembly-film", approval["approval_file"], "Reviewer")

    @patch("production.scene_media_assembler.audit_assembled_film", return_value={"status": "review_required", "report_file": "build/qc.json", "summary": {}, "issues": []})
    @patch("production.scene_media_assembler._probe", return_value={"duration_seconds": 30, "width": 640, "height": 360, "fps": "24/1", "has_audio": False})
    def test_builds_dialogue_timeline_and_mixes_only_after_approval(self, probe, audit):
        scene = self.package["scenes"][0]
        block = scene["dialogue_blocks"][0]
        dialogue_id = _dialogue_id(scene["scene_id"], block["character_id"], 1)
        wav = self.root / "build/dialogue_audio/line.wav"
        wav.parent.mkdir(parents=True)
        wav.write_bytes(b"wav")
        manifest = {"results": [{"dialogue_id": dialogue_id, "status": "generated",
            "audio_file": "build/dialogue_audio/line.wav", "duration_seconds": 1.2,
            "voice_id": "voice-mara"}]}
        manifest_path = self.root / "build/dialogue-manifest.json"
        manifest_path.write_text(json.dumps(manifest))
        plan = build_scene_assembly_plan(self.root, {"project_id": "assembly-film",
            "audio_manifest_file": "build/dialogue-manifest.json"})
        events = plan["plan"]["audio_timeline"]["events"]
        self.assertTrue(any(e["kind"] == "dialogue" and e["audio_file"] for e in events))
        approval = prepare_assembly_approval(self.root, "assembly-film", "Reviewer", "approval-audio")
        with patch("production.scene_media_assembler.render_timeline") as mixer:
            with patch("production.scene_media_assembler.subprocess.run") as ffmpeg:
                mixer.return_value = {"status": "rendered"}
                output = self.root / "build/scene-to-shot/assembly-film/final_film.mp4"
                def fake_ffmpeg(*args, **kwargs):
                    output.parent.mkdir(parents=True, exist_ok=True)
                    output.write_bytes(b"mp4")
                    return Mock(returncode=0, stderr="")
                ffmpeg.side_effect = fake_ffmpeg
                rendered = render_approved_assembly(self.root, "assembly-film",
                    approval["approval_file"], "Reviewer")
        mixer.assert_called_once()
        self.assertEqual(rendered["status"], "rendered")
        self.assertTrue((self.root / "build/scene-to-shot/assembly-film/final_film.srt").is_file())

    @patch("production.scene_media_assembler._probe", return_value={"duration_seconds": 30, "width": 640, "height": 360, "fps": "24/1", "has_audio": False})
    def test_modified_media_after_approval_is_rejected_before_render(self, probe):
        build_scene_assembly_plan(self.root, {"project_id": "assembly-film"})
        approval = prepare_assembly_approval(self.root, "assembly-film", "Reviewer", "approval-tamper")
        self.video.write_bytes(b"changed after review")
        with self.assertRaisesRegex(ValueError, "changed after review"):
            render_approved_assembly(self.root, "assembly-film", approval["approval_file"], "Reviewer")
        saved = json.loads((self.root / approval["approval_file"]).read_text())
        self.assertEqual(saved["execution_status"], "unused")

    @patch("production.scene_media_assembler._probe", return_value={"duration_seconds": 30, "width": 640, "height": 360, "fps": "24/1", "has_audio": False})
    def test_invalid_continuity_observations_rejected_during_planning(self, probe):
        bad = self.root / "bad-observations.json"
        bad.write_text(json.dumps({"shots": "not-a-list"}))
        with self.assertRaisesRegex(ValueError, "continuity observations are invalid"):
            build_scene_assembly_plan(self.root, {"project_id": "assembly-film",
                "continuity_observations_file": "bad-observations.json"})

    @patch("production.scene_media_assembler._probe", return_value={"duration_seconds": 30, "width": 640, "height": 360, "fps": "24/1", "has_audio": False})
    def test_plan_only_does_not_call_ffmpeg(self, probe):
        with patch("production.scene_media_assembler.subprocess.run") as run:
            result = build_scene_assembly_plan(self.root, {"project_id": "assembly-film"})
        run.assert_not_called()
        self.assertFalse(result["plan"]["rendered"])


    @patch("production.scene_media_assembler.audit_assembled_film", return_value={"status": "review_required", "report_file": "build/qc.json", "summary": {}, "issues": []})
    @patch("production.scene_media_assembler._probe", return_value={"duration_seconds": 30, "width": 640, "height": 360, "fps": "24/1", "has_audio": False})
    def test_final_audio_is_padded_or_trimmed_to_film_duration(self, probe, audit):
        audio = self.root / "build/test-audio.wav"
        audio.parent.mkdir(parents=True, exist_ok=True)
        audio.write_bytes(b"audio")
        build_scene_assembly_plan(self.root, {"project_id": "assembly-film", "audio_file": "build/test-audio.wav"})
        approval = prepare_assembly_approval(self.root, "assembly-film", "Reviewer", "approval-sync")
        output = self.root / "build/scene-to-shot/assembly-film/final_film.mp4"
        def fake_ffmpeg(command, **kwargs):
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"mp4")
            return Mock(returncode=0, stderr="")
        with patch("production.scene_media_assembler.subprocess.run", side_effect=fake_ffmpeg) as run:
            render_approved_assembly(self.root, "assembly-film", approval["approval_file"], "Reviewer")
        command = " ".join(run.call_args.args[0])
        self.assertIn("apad,atrim=duration=", command)
        self.assertIn("asetpts=PTS-STARTPTS", command)

if __name__ == "__main__":
    unittest.main()
