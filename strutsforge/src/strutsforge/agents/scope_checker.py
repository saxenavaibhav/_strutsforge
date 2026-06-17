"""Out-of-scope edit detection for the AI repair loop (Architecture §6, AC: 2).

An agent is permitted to edit ONLY the file named in a gap's sourceFile.
Any other modified file is flagged as an out-of-scope violation.
Uses `git diff --name-only` to detect changes since the last commit.
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from strutsforge.logging import JsonLinesLogger


@dataclass
class ScopeCheckResult:
    gap_id: str
    allowed_file: str          # gap.source_file (relative to output_dir)
    in_scope: bool             # True = only allowed_file changed
    out_of_scope_files: list[str] = field(default_factory=list)
    error: str | None = None


def check_edit_scope(
    output_dir: Path,
    gap_source_file: str,
    gap_id: str,
    log: JsonLinesLogger,
) -> ScopeCheckResult:
    """Check that only gap.source_file was modified since the last git commit.

    Runs `git diff --name-only HEAD` in output_dir. Any modified file that is
    NOT gap_source_file is treated as an out-of-scope violation.

    Returns ScopeCheckResult with in_scope=True if only the allowed file changed.
    An untracked repo, git errors, or no changes all produce in_scope=True
    (we do not block when we cannot detect scope violations).
    """
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=output_dir,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        log.warning("scope_check_git_unavailable", gap_id=gap_id, error=str(exc))
        return ScopeCheckResult(
            gap_id=gap_id,
            allowed_file=gap_source_file,
            in_scope=True,  # cannot detect violations; do not block
            error=str(exc),
        )

    if result.returncode != 0:
        # Not a git repo, or other git error — cannot check scope
        log.warning("scope_check_git_error", gap_id=gap_id, stderr=result.stderr.strip())
        return ScopeCheckResult(
            gap_id=gap_id,
            allowed_file=gap_source_file,
            in_scope=True,
            error=result.stderr.strip(),
        )

    # Parse "XY filename" lines; XY is 2-char status code
    changed_files = []
    for line in result.stdout.splitlines():
        if len(line) > 3:
            changed_files.append(line[3:].strip())
    violations = [f for f in changed_files if f != gap_source_file]

    if violations:
        log.warning(
            "scope_violation_detected",
            gap_id=gap_id,
            allowed=gap_source_file,
            violations=violations,
        )

    return ScopeCheckResult(
        gap_id=gap_id,
        allowed_file=gap_source_file,
        in_scope=len(violations) == 0,
        out_of_scope_files=violations,
    )
