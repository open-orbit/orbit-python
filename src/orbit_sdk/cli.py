"""Command-line SDK entry point."""

import argparse
import json
import sys
from pathlib import Path

from . import Document, OrbitValidationError, issue, validate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("validate", "inspect"))
    parser.add_argument("file", help="JSON path, or - for standard input")
    args = parser.parse_args()
    result = {}
    try:
        data = sys.stdin.buffer.read() if args.file == "-" else Path(args.file).read_bytes()
        if args.command == "inspect":
            result["inspection"] = Document(data).inspect()
            errors = []
        else:
            _, errors = validate(data)
    except OrbitValidationError as error:
        errors = error.diagnostics
    except OSError as error:
        errors = [issue("input.unreadable", "", str(error))]
    print(json.dumps({"ok": not errors, "errors": errors, **result}, indent=2, allow_nan=False))
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
