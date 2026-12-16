import json
import tempfile
import unittest
from pathlib import Path

from engines.openvideostudio_adapter import normalize_bundle
from production.openvideostudio_voice_bridge import prepare_openvideostudio_voice_inputs


def make_bundle():
    script={"title":"Voice test","logline":"A woman enters.","theme":"Drama",
            "scenes":[{"scene_number":1,"description":"Mara enters."}]}
    board={"character_identity":{"name_or_role":"Mara","hair":"dark","wardrobe":"coat"},
           "environment_identity":{"architecture":"room"},
           "scenes":[{"scene_number":1,"description":"Mara enters.",
             "narrative_purpose":"Introduction","shot_size":"wide","camera_movement":"static",
             "mood":"calm","transition_intent":"cut","image_prompt":"Mara enters.",
             "video_motion_prompt":"Mara enters.","narration_text":"Mara arrived.",
             "subtitle_text":"Mara arrived.","duration_seconds":5}]}
    return normalize_bundle(script,board,premise="A woman enters.",genre="Drama",
        style="cinematic",aspect_ratio="16:9",language="en",target_duration_seconds=5,
        project_id="voice-bridge")


class OpenVideoStudioVoiceBridgeTests(unittest.TestCase):
    def test_exports_approved_character_voice_inputs_without_synthesizing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            bundle=make_bundle()
            profile=bundle["voice_profiles"][0]
            profile.update(status="approved",voice_id="en_US-lessac-medium",
                           model_name="models/en_US-lessac-medium.onnx",provider="piper")
            shot=bundle["shots"][0]
            shot["voice_profile_id"]=profile["voice_profile_id"]
            package={"project":{"project_id":"voice-bridge"},"voice_profiles":bundle["voice_profiles"],
                     "characters":bundle["characters"],"scenes":bundle["scenes"],"shots":bundle["shots"]}
            folder=root/"build/scene-to-shot/voice-bridge"
            folder.mkdir(parents=True)
            (folder/"production_package.json").write_text(json.dumps(package))
            result=prepare_openvideostudio_voice_inputs(root,"voice-bridge")
            self.assertEqual(result["status"],"ready_for_explicit_piper_approval")
            self.assertEqual(result["narration_line_count"],1)
            scenes=json.loads((root/result["scenes_file"]).read_text())
            cast=json.loads((root/result["voice_cast_file"]).read_text())
            self.assertEqual(scenes[0]["dialogue_blocks"][0]["text"],"Mara arrived.")
            self.assertEqual(cast["assignments"][0]["voice_profile"]["voice_id"],"en_US-lessac-medium")
            self.assertFalse(result["synthesis_started"])

    def test_unapproved_voice_is_blocked_from_tts_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            bundle=make_bundle()
            profile=bundle["voice_profiles"][0]
            shot=bundle["shots"][0]
            shot["voice_profile_id"]=profile["voice_profile_id"]
            package={"project":{"project_id":"voice-bridge"},"voice_profiles":bundle["voice_profiles"],
                     "characters":bundle["characters"],"scenes":bundle["scenes"],"shots":bundle["shots"]}
            folder=root/"build/scene-to-shot/voice-bridge"
            folder.mkdir(parents=True)
            (folder/"production_package.json").write_text(json.dumps(package))
            result=prepare_openvideostudio_voice_inputs(root,"voice-bridge")
            self.assertEqual(result["status"],"voice_approval_required")
            self.assertEqual(result["narration_line_count"],0)
            self.assertEqual(len(result["blocked_lines"]),1)


if __name__=="__main__":
    unittest.main()
