"""Fixed StrutsForge exit-code contract.

These codes are a hard contract relied on by CI and every later pipeline stage
(architecture.md §5 "Python Orchestrator Conventions", epics.md FR-13). Do NOT
add or repurpose values without updating that contract.

    0  success
    1  completed-with-open-gaps / verification-failed
    2  toolchain / environment error
    3  usage error

NOTE: Click (which Typer is built on) defaults usage errors to exit code 2,
which collides with StrutsForge's "toolchain error". The CLI entry point
(`strutsforge.cli:main`) remaps Click usage errors to ``USAGE_ERROR`` (3).
"""

from __future__ import annotations

from enum import IntEnum


class ExitCode(IntEnum):
    """The closed set of process exit codes StrutsForge may return."""

    SUCCESS = 0
    GAPS_OR_VERIFY_FAILED = 1
    TOOLCHAIN_ERROR = 2
    USAGE_ERROR = 3
