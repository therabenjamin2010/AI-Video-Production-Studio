import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from quality.media_correction import apply_audio_operations, apply_edit_operations, execute_approved_correction


class MediaCorrectionTests(unittest.TestCase):
    def test_audio_timing_gain_and_original_unchanged(self):
        original={"events":[{"event_id":"line-1","start_seconds":1,"duration_seconds":2}]}
        updated=apply_audio_operations(original,[{"event_id":"line-1","operation":"set_timing","start_seconds":2,"duration_seconds":3},{"event_id":"line-1","operation":"set_gain","gain_multiplier":0.6}])
        self.assertEqual(updated["events"][0]["end_seconds"],5)
        self.assertEqual(updated["events"][0]["gain_multiplier"],0.6)
        self.assertEqual(original["events"][0]["start_seconds"],1)

    def test_audio_rejects_unknown_event_and_unsafe_gain(self):
        with self.assertRaisesRegex(ValueError,"unknown audio event"):
            apply_audio_operations({"events":[]},[{"event_id":"x","operation":"set_gain","gain_multiplier":1}])
        with self.assertRaisesRegex(ValueError,"gain_multiplier"):
            apply_audio_operations({"events":[{"event_id":"x"}]},[{"event_id":"x","operation":"set_gain","gain_multiplier":5}])

    def test_edit_duration_and_full_reorder(self):
        source={"shots":[{"shot_id":"a","duration_seconds":2},{"shot_id":"b","duration_seconds":3}]}
        updated=apply_edit_operations(source,[{"operation":"set_shot_duration","shot_id":"a","duration_seconds":4},{"operation":"set_shot_order","shot_ids":["b","a"]}])
        self.assertEqual([x["shot_id"] for x in updated["shots"]],["b","a"])
        self.assertEqual(updated["shots"][1]["duration_seconds"],4)
        self.assertEqual(source["shots"][0]["duration_seconds"],2)

    def test_edit_rejects_partial_order_and_unknown_operation(self):
        with self.assertRaisesRegex(ValueError,"every shot"):
            apply_edit_operations([{"shot_id":"a"}],[{"operation":"set_shot_order","shot_ids":[]}])
        with self.assertRaisesRegex(ValueError,"unsupported edit"):
            apply_edit_operations([{"shot_id":"a"}],[{"operation":"delete_shot"}])

    def test_audio_execution_requires_approval_and_consumes_once(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/"timeline.json").write_text(json.dumps({"events":[{"event_id":"line","kind":"dialogue","audio_file":"voice.wav","start_seconds":0,"duration_seconds":1}]}))
            approval={"approved":True,"reviewer":"Editor","action":"audio_correction","timeline_file":"timeline.json","corrected_timeline_file":"build/corrected.json","output_file":"build/mix.wav","operations":[{"event_id":"line","operation":"set_gain","gain_multiplier":1}]}
            (root/"approval.json").write_text(json.dumps(approval))
            with patch("audio.mixer.render_timeline",return_value={"status":"rendered","output_file":"x"}) as render:
                result=execute_approved_correction(root,"approval.json")
            self.assertEqual(result["status"],"rendered")
            self.assertEqual(json.loads((root/"approval.json").read_text())["execution_status"],"rendered")
            render.assert_called_once()
            with self.assertRaisesRegex(ValueError,"already been consumed"):
                execute_approved_correction(root,"approval.json")

    def test_failed_render_consumes_approval(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/"timeline.json").write_text(json.dumps({"events":[{"event_id":"line","kind":"dialogue","audio_file":"voice.wav","start_seconds":0,"duration_seconds":1}]}))
            (root/"approval.json").write_text(json.dumps({"approved":True,"reviewer":"R","action":"audio_correction","timeline_file":"timeline.json","corrected_timeline_file":"build/corrected.json","output_file":"build/mix.wav","operations":[{"event_id":"line","operation":"set_gain","gain_multiplier":1}]}))
            with patch("audio.mixer.render_timeline",side_effect=RuntimeError("ffmpeg error")):
                with self.assertRaisesRegex(RuntimeError,"ffmpeg error"):
                    execute_approved_correction(root,"approval.json")
            self.assertEqual(json.loads((root/"approval.json").read_text())["execution_status"],"failed_consumed_no_replay")


if __name__=="__main__": unittest.main()
