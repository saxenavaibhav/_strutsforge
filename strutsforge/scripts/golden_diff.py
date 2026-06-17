#!/usr/bin/env python3
"""Golden-diff helper: assert byte-identical output across two strutsforge run --no-ai runs.

Usage:
    python scripts/golden_diff.py <dir1> <dir2>

Exits:
    0  All compared files are byte-identical — determinism contract holds.
    1  One or more files differ, are missing from one directory, or an unexpected
       error occurred — determinism contract violated, CI must fail.
    2  Usage error (wrong number of arguments, non-existent directory).

Excluded paths (non-deterministic by design — see Dev Notes in Story 5.3):
    .git/           git object store; commit timestamps differ across runs
    target/         Maven compile output; .class files embed non-deterministic timestamps
    manifest.sqlite SQLite WAL and internal page counters; lives in app_root, not
                    output_dir, but excluded defensively
    __pycache__/    Python bytecode; mtime-sensitive
    *.log           Structured JSON-lines logs; contain timestamps
    *.pyc           Python bytecode compiled files
"""

from __future__ import annotations

import filecmp
import fnmatch
import sys
from pathlib import Path

# Directory names that make the entire subtree non-deterministic.
# Any path whose components include one of these names is skipped.
EXCLUDED_DIR_NAMES: frozenset[str] = frozenset({
    ".git",
    "target",
    "__pycache__",
})

# Exact file names that are non-deterministic regardless of location.
EXCLUDED_FILE_NAMES: frozenset[str] = frozenset({
    "manifest.sqlite",
    "manifest.sqlite-wal",
    "manifest.sqlite-shm",
})

# Glob patterns matched against the file's basename only.
EXCLUDED_FILE_PATTERNS: tuple[str, ...] = (
    "*.log",
    "*.pyc",
)


def _is_excluded(rel_path: str) -> bool:
    """Return True if rel_path (relative to the base dir) should be skipped."""
    parts = Path(rel_path).parts
    # Exclude if any directory component is a non-deterministic dir name.
    for part in parts[:-1]:
        if part in EXCLUDED_DIR_NAMES:
            return True
    if len(parts) == 1 and parts[0] in EXCLUDED_DIR_NAMES:
        return True
    name = parts[-1]
    if name in EXCLUDED_FILE_NAMES:
        return True
    return any(fnmatch.fnmatch(name, pat) for pat in EXCLUDED_FILE_PATTERNS)


def _collect_files(base: Path) -> dict[str, Path]:
    """Return {relative_path: absolute_path} for all non-excluded files under base."""
    result: dict[str, Path] = {}
    for p in sorted(base.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(base).as_posix()
        if not _is_excluded(rel):
            result[rel] = p
    return result


def _compare(dir1: Path, dir2: Path) -> list[str]:
    """Compare dir1 and dir2; return a list of human-readable difference messages."""
    files1 = _collect_files(dir1)
    files2 = _collect_files(dir2)
    all_keys = sorted(set(files1) | set(files2))

    diffs: list[str] = []
    for rel in all_keys:
        in1 = rel in files1
        in2 = rel in files2
        if in1 and not in2:
            diffs.append(f"  ONLY IN run1:  {rel}")
        elif in2 and not in1:
            diffs.append(f"  ONLY IN run2:  {rel}")
        elif not filecmp.cmp(str(files1[rel]), str(files2[rel]), shallow=False):
            diffs.append(f"  CONTENT DIFF:  {rel}")

    return diffs


def main() -> int:
    if len(sys.argv) != 3:
        print(
            f"Usage: {sys.argv[0]} <run1-output-dir> <run2-output-dir>",
            file=sys.stderr,
        )
        print("", file=sys.stderr)
        print(
            "Both directories must be the --output-dir produced by "
            "`strutsforge run --no-ai`.",
            file=sys.stderr,
        )
        return 2

    dir1 = Path(sys.argv[1])
    dir2 = Path(sys.argv[2])

    for label, d in (("run1", dir1), ("run2", dir2)):
        if not d.exists():
            print(f"Error: {label} directory does not exist: {d}", file=sys.stderr)
            return 2
        if not d.is_dir():
            print(f"Error: {label} path is not a directory: {d}", file=sys.stderr)
            return 2

    print(f"Golden-diff comparing:")
    print(f"  run1: {dir1}")
    print(f"  run2: {dir2}")
    print()

    diffs = _compare(dir1, dir2)

    if diffs:
        print(f"FAIL — {len(diffs)} difference(s) found (determinism contract violated):")
        for d in diffs:
            print(d)
        print()
        print(
            "Hint: check for non-deterministic output sources such as UUID-seeded IDs, "
            "system clocks, hash-map iteration order, or race conditions in Jinja2 "
            "template rendering."
        )
        return 1

    files1 = _collect_files(dir1)
    print(
        f"PASS — {len(files1)} file(s) compared, all byte-identical. "
        "Determinism contract holds."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
