import tempfile
import unittest
from pathlib import Path

from scripts.moss_safe_disk_preflight import cleanup_candidates, run


class MossSafeDiskPreflightTests(unittest.TestCase):
    def test_allowlist_contains_only_disposable_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = cleanup_candidates(root / "work", root / "home")
            self.assertEqual(paths[0], root / "home" / ".cache" / "pip")
            self.assertTrue(all(".git" in str(p) or "cache" in str(p)
                                or p.name == "comfyui_source.tar.gz" for p in paths))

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

    def test_apply_deletes_only_allowlisted_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work, home = root / "work", root / "home"
            (work / "ComfyUI" / ".git").mkdir(parents=True)
            (work / "ComfyUI" / ".git" / "index").write_bytes(b"git")
            (work / "ComfyUI" / "custom_nodes").mkdir()
            (work / "ComfyUI" / "custom_nodes" / "keep.txt").write_text("keep")
            result = run(work, home, apply=True)
            self.assertFalse((work / "ComfyUI" / ".git").exists())
            self.assertTrue((work / "ComfyUI" / "custom_nodes" / "keep.txt").exists())
            self.assertEqual(result["mode"], "apply")


if __name__ == "__main__":
    unittest.main()
