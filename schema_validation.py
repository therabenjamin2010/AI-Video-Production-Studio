"""JSON Schema Draft 2020-12 validation helpers for Studio records.

Install the optional validator dependency with:
    python -m pip install -r requirements-validation.txt
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parent
SCHEMA_DIR = ROOT / "schemas"
SCHEMA_FILES = {
    "project": "project.schema.json",
    "script": "script.schema.json",
    "scene": "scene.schema.json",
    "shot": "shot.schema.json",
    "asset": "asset.schema.json",
    "generation-job": "generation-job.schema.json",
}


class RecordValidationError(ValueError):
    """Raised when a record does not satisfy its selected schema."""


def load_schema(schema_name: str) -> dict[str, Any]:
    try:
        filename = SCHEMA_FILES[schema_name]
    except KeyError as exc:
        raise ValueError(
            f"Unknown schema {schema_name!r}; choose one of: "
            + ", ".join(sorted(SCHEMA_FILES))
        ) from exc
    path = SCHEMA_DIR / filename
    with path.open(encoding="utf-8") as handle:
        schema = json.load(handle)
    Draft202012Validator.check_schema(schema)
    return schema


def validate_record(record: Any, schema_name: str) -> list[str]:
    """Return sorted, human-readable validation errors (empty means valid)."""
    schema = load_schema(schema_name)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = []
    for error in validator.iter_errors(record):
        location = ".".join(str(part) for part in error.absolute_path) or "$"
        errors.append(f"{location}: {error.message}")
    return sorted(errors)


def validate_file(path: str | Path, schema_name: str) -> list[str]:
    source = Path(path)
    try:
        with source.open(encoding="utf-8") as handle:
            record = json.load(handle)
    except json.JSONDecodeError as exc:
        return [f"Invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}"]
    return validate_record(record, schema_name)


def check_all_schemas() -> list[str]:
    """Check every versioned schema document for Draft 2020-12 validity."""
    failures = []
    for name in sorted(SCHEMA_FILES):
        try:
            load_schema(name)
        except Exception as exc:  # report every broken schema in one pass
            failures.append(f"{name}: {exc}")
    return failures
