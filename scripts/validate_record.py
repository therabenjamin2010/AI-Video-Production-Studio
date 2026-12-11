#!/usr/bin/env python3
"""Validate one Studio JSON record against a versioned schema."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Allow invocation from any working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from schema_validation import SCHEMA_FILES, check_all_schemas, validate_file


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", choices=sorted(SCHEMA_FILES))
    parser.add_argument("--file", type=Path)
    parser.add_argument(
        "--check-schemas",
        action="store_true",
        help="Check every schema document for Draft 2020-12 validity.",
    )
    args = parser.parse_args()
    if not args.check_schemas and (not args.schema or not args.file):
        parser.error("provide --schema and --file, or use --check-schemas")

    failed = False
    if args.check_schemas:
        errors = check_all_schemas()
        if errors:
            failed = True
            for error in errors:
                print(f"SCHEMA ERROR: {error}", file=sys.stderr)
        else:
            print(f"OK: all {len(SCHEMA_FILES)} JSON Schemas are valid.")

    if args.schema and args.file:
        errors = validate_file(args.file, args.schema)
        if errors:
            failed = True
            for error in errors:
                print(f"INVALID: {error}", file=sys.stderr)
        else:
            print(f"OK: {args.file} matches the {args.schema} schema.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
