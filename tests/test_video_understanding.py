import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from quality.video_understanding import analyze_video_clip, analyze_video_manifest

class FakeEmbedder:
    name="fake"
    def embed(self,path):
        return [1.0,0.0] if "reference" in Path(path).name or "frame" in Path(path).name else [0.0,1.0]

class VideoUnderstandingTests(unittest.TestCase):
    @patch("quality.video_understanding.extract_sampled_frames")
    def test_samples_are_compared_to_approved_reference(self, extract):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            ref=root/"reference.png"; ref.write_bytes(b"ref")
            frame=root/"frame-001.jpg"; frame.write_bytes(b"frame")
            extract.return_value=[{"frame_index":1,"timestamp_seconds":1.0,"path":frame}]
            report=analyze_video_clip(root/"clip.mp4","clip-1",
                [{"subject_id":"hero","category":"character","reference_paths":["reference.png"]}],
                FakeEmbedder(),root,sample_count=1)
        self.assertEqual(report["status"],"pass")
        self.assertEqual(report["summary"]["subject_frame_comparisons"],1)

    @patch("quality.video_understanding.extract_sampled_frames")
    def test_low_similarity_flags_review(self, extract):
        class DifferentEmbedder:
            name="different"
            def embed(self,path):
                return [1.0,0.0] if "reference" in Path(path).name else [0.0,1.0]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/"reference.png").write_bytes(b"ref")
            frame=root/"frame.jpg"; frame.write_bytes(b"frame")
            extract.return_value=[{"frame_index":1,"timestamp_seconds":1.0,"path":frame}]
            report=analyze_video_clip(root/"clip.mp4","clip-2",
                [{"subject_id":"hero","category":"character","reference_paths":["reference.png"]}],
                DifferentEmbedder(),root,sample_count=1)
        self.assertEqual(report["status"],"review")

    def test_manifest_missing_video_not_compared(self):
        report=analyze_video_manifest({"clips":[{"asset_id":"x","video_path":"missing.mp4"}]},FakeEmbedder())
        self.assertEqual(report["results"][0]["status"],"not_compared")

    def test_missing_subject_references_not_compared(self):
        with tempfile.TemporaryDirectory() as tmp:
            video=Path(tmp)/"clip.mp4"; video.write_bytes(b"")
            report=analyze_video_manifest({"clips":[{"asset_id":"x","video_path":str(video)}]},FakeEmbedder(),tmp)
        self.assertEqual(report["results"][0]["reason"],"no_expected_subject_references")

if __name__=="__main__": unittest.main()
