import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class CLIManifestTests(unittest.TestCase):
    def test_image_runner_writes_parseable_json(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "references.json"
            output = Path(tmp) / "manifest.json"
            source.write_text(json.dumps({"project_id": "p1", "assets": []}))
            result = subprocess.run([sys.executable, "-m", "generation.runner", str(source),
                                     "--backend", "mock", "--output", str(output)],
                                    cwd=root, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            parsed = json.loads(output.read_text())
            self.assertEqual(parsed["execution_mode"], "simulation")

    def test_voice_casting_writes_parseable_json(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            briefs = Path(tmp) / "briefs.json"
            catalog = Path(tmp) / "catalog.json"
            output = Path(tmp) / "cast.json"
            briefs.write_text("[]")
            catalog.write_text("[]")
            result = subprocess.run([sys.executable, "-m", "voice.casting",
                                     str(briefs), str(catalog), "--output", str(output)],
                                    cwd=root, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            parsed = json.loads(output.read_text())
            self.assertEqual(parsed["assignment_count"], 0)


if __name__ == "__main__":
    unittest.main()
