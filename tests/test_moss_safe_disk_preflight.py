import tempfile
import unittest
from pathlib import Path

from scripts.moss_safe_disk_preflight import cleanup_candidates, run


class MossSafeDiskPreflightTests(unittest.TestCase):
    def test_allowlist_contains_only_disposable_cache_and_archive_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = cleanup_candidates(root / "work", root / "home")
            self.assertIn(root / "home" / ".cache" / "pip", paths)
            self.assertIn(root / "work" / ".cache" / "huggingface", paths)
            self.assertTrue(all(".git" not in str(path) and ".venv" not in str(path)
                                for path in paths))

    def test_audit_does_not_delete_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work, home = root / "work", root / "home"
            work.mkdir()
            cache = home / ".cache" / "pip"
            cache.mkdir(parents=True)
            (cache / "wheel").write_bytes(b"cache")
            result = run(work, home, apply=False)
            self.assertTrue((cache / "wheel").is_file())
            self.assertEqual(result["mode"], "audit")
            self.assertIn("required_free_gib", result)
            self.assertIn("shortfall_gib", result)

    def test_apply_deletes_only_allowlisted_cache_and_preserves_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work, home = root / "work", root / "home"
            (work / "ComfyUI" / ".git").mkdir(parents=True)
            (work / "ComfyUI" / ".git" / "index").write_bytes(b"git")
            cache = work / ".cache" / "huggingface"
            cache.mkdir(parents=True)
            (cache / "temporary").write_bytes(b"cache")
            (work / "ComfyUI" / "custom_nodes").mkdir()
            (work / "ComfyUI" / "custom_nodes" / "keep.txt").write_text("keep")
            result = run(work, home, apply=True)
            self.assertTrue((work / "ComfyUI" / ".git" / "index").is_file())
            self.assertFalse(cache.exists())
            self.assertTrue((work / "ComfyUI" / "custom_nodes" / "keep.txt").is_file())
            self.assertEqual(result["mode"], "apply")
            self.assertEqual(result["reclaimed_on_working_filesystem_bytes"], len(b"cache"))
            self.assertTrue(all(item["same_filesystem_as_working"]
                                for item in result["candidates"] if item["exists"]))


if __name__ == "__main__":
    unittest.main()
