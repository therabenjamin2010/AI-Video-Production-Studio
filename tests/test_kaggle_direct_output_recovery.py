import tempfile
import unittest
from pathlib import Path

from scripts.recover_kaggle_kernel_files import download_files


class KaggleDirectOutputPathTests(unittest.TestCase):
    def test_rejects_path_traversal_before_network_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                download_files("owner", "kernel", ["../secret"], Path(tmp), "u", "k")


if __name__ == "__main__":
    unittest.main()
