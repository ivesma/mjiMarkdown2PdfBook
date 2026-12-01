#!/usr/bin/env python3

"""Report text files that are not valid UTF-8.

This utility is deliberately read-only.  Pass a different path and/or file
extensions to scan subsets of a project.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Iterable, Iterator


DEFAULT_EXTENSIONS = (".md", ".py", ".json", ".yml", ".yaml", ".css", ".html")
EXCLUDED_DIRECTORIES = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".pytest_cache",
}


def iter_files(root: Path, extensions: Iterable[str]) -> Iterator[Path]:
    """Yield files below root that have one of the requested extensions."""
    normalized = {
        extension if extension.startswith(".") else f".{extension}"
        for extension in extensions
    }
    normalized = {extension.lower() for extension in normalized}

    if root.is_file():
        if root.suffix.lower() in normalized:
            yield root
        return

    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in EXCLUDED_DIRECTORIES for part in path.parts):
            continue
        if path.suffix.lower() in normalized:
            yield path


def find_encoding_errors(path: Path) -> list[UnicodeDecodeError]:
    """Read a file as UTF-8 and return any decoding errors found."""
    errors: list[UnicodeDecodeError] = []
    try:
        path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        errors.append(exc)
    return errors


def parse_extensions(values: Iterable[str]) -> list[str]:
    """Normalize comma-separated extension arguments."""
    extensions: list[str] = []
    for value in values:
        for extension in value.split(","):
            extension = extension.strip()
            if extension:
                extensions.append(extension)
    return extensions


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Report files that are not valid UTF-8.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="File or directory to scan (default: repository root)",
    )
    parser.add_argument(
        "-e",
        "--extensions",
        action="append",
        default=[],
        metavar="EXTENSIONS",
        help="Comma-separated extensions to scan (default: common text formats)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = args.path.expanduser().resolve()

    if not root.exists():
        print(f"Error: path does not exist: {root}", file=sys.stderr)
        return 2

    extensions = parse_extensions(args.extensions) or list(DEFAULT_EXTENSIONS)
    invalid_files = 0

    for path in sorted(iter_files(root, extensions)):
        errors = find_encoding_errors(path)
        if not errors:
            continue

        invalid_files += 1
        for exc in errors:
            try:
                display_path = path.relative_to(root)
            except ValueError:
                display_path = path
            print(
                f"{display_path}: invalid UTF-8 at byte {exc.start}: "
                f"{exc.reason}",
            )

    if invalid_files:
        print(f"\nFound {invalid_files} file(s) containing invalid UTF-8.")
        return 1

    print(f"All scanned text files in {root} are valid UTF-8.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())