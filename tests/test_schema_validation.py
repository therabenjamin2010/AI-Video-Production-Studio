import json
import tempfile
import unittest
from pathlib import Path

from schema_validation import (
    SCHEMA_FILES,
    check_all_schemas,
    load_schema,
    validate_file,
    validate_record,
)


ROOT = Path(__file__).resolve().parents[1]


class SchemaValidationTests(unittest.TestCase):
    def test_all_schemas_are_valid_draft_2020_12(self):
        self.assertEqual(check_all_schemas(), [])

    def test_every_schema_can_be_loaded(self):
        for name in SCHEMA_FILES:
            with self.subTest(schema=name):
                self.assertIsInstance(load_schema(name), dict)

    def test_sample_project_matches_project_schema(self):
        errors = validate_file(ROOT / "examples" / "sample-project.json", "project")
        self.assertEqual(errors, [])

    def test_invalid_project_is_rejected(self):
        record = json.loads(
            (ROOT / "examples" / "sample-project.json").read_text(encoding="utf-8")
        )
        record["production"]["aspect_ratio"] = "unsupported"
        errors = validate_record(record, "project")
        self.assertTrue(any("aspect_ratio" in error for error in errors))

    def test_unknown_schema_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_record({}, "not-a-schema")

    def test_invalid_json_file_reports_parse_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.json"
            path.write_text("{broken", encoding="utf-8")
            errors = validate_file(path, "project")
        self.assertTrue(errors)
        self.assertIn("Invalid JSON", errors[0])


if __name__ == "__main__":
    unittest.main()
