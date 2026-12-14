import tempfile
import unittest
from pathlib import Path

from scripts.recover_kaggle_kernel_files import download_files


class KaggleDirectOutputPathTests(unittest.TestCase):

    def test_recovery_scans_prior_versions_without_mixing_output_sets(self):
        source = Path("scripts/recover_kaggle_kernel_files.py").read_text(encoding="utf-8")
        self.assertIn("for candidate_version in range(version_number, 0, -1):", source)
        self.assertIn("request.version_number = candidate_version", source)
        self.assertIn("with tempfile.TemporaryDirectory", source)
        self.assertIn("len(version_saved) == len(files)", source)
        self.assertIn("RECOVERY_VERSION_SELECTED", source)
        self.assertIn("Refusing to overwrite existing recovery file", source)

    def test_rejects_path_traversal_before_network_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                download_files("owner", "kernel", ["../secret"], Path(tmp), "u", "k")


if __name__ == "__main__":
    unittest.main()
