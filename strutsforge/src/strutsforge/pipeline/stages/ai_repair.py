"""AI-repair loop stage — gap status state-machine (Story 4.2, FR-11, D8/D9).

This stage is SKIPPED when --no-ai is set (D9 pipeline orchestration).

It does NOT call an LLM. The AI (agent) is external. This stage:
1. Exports gaps.json so the agent can read it.
2. Waits for the agent to signal completion (via a flag file or CLI invocation).
3. When `strutsforge verify` is called by the agent, the verify stage updates gap
   statuses via advance_gap_after_verify().

In the pipeline runner, this stage is a no-op / pass-through in --no-ai mode.
In --ai mode (future), it would watch for an agent completion signal and then
drive the verify+transition loop. For v1, the transition is driven by the
verify command reading from the manifest, not by this stage actively waiting.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from strutsforge.agents.scope_checker import check_edit_scope
from strutsforge.logging import JsonLinesLogger
from strutsforge.state.manifest import (
    get_gap,
    increment_gap_attempts,
    list_gaps,
    update_gap_status,
)


def advance_gap_after_verify(
    conn: sqlite3.Connection,
    gap_id: str,
    verify_passed: bool,
    output_dir: Path,
    log: JsonLinesLogger,
    failure_note: str = "",
) -> str:
    """Transition a gap's status after a verify run and return the new status.

    State-machine transitions:
      gap-open  + verify pass  →  resolved
      gap-open  + verify fail  →  failed
      failed    + verify pass  →  resolved
      failed    + verify fail  →  failed (stays)

    Attempts are incremented on every call (every verify attempt).
    Scope check is performed BEFORE status transition.
    """
    gap = get_gap(conn, gap_id)
    if gap is None:
        log.warning("advance_gap_unknown", gap_id=gap_id)
        return "unknown"

    # Scope check — out-of-scope edits fail the gap regardless of verify result.
    scope_result = check_edit_scope(output_dir, gap.source_file, gap_id, log)
    if not scope_result.in_scope:
        note = (
            f"OUT-OF-SCOPE edits detected: {scope_result.out_of_scope_files}. "
            "Only edits to sourceFile are permitted."
        )
        increment_gap_attempts(conn, gap_id)
        update_gap_status(conn, gap_id, "failed", notes=note)
        log.warning("gap_scope_violation", gap_id=gap_id, violations=scope_result.out_of_scope_files)
        return "scope_violation"

    attempts = increment_gap_attempts(conn, gap_id)

    if verify_passed:
        update_gap_status(conn, gap_id, "resolved")
        log.info("gap_resolved", gap_id=gap_id, attempts=attempts)
        return "resolved"
    else:
        note = failure_note or "verify failed"
        update_gap_status(conn, gap_id, "failed", notes=note)
        log.info("gap_failed", gap_id=gap_id, attempts=attempts, note=note)
        return "failed"


def run_ai_repair(
    output_dir: Path,
    conn: sqlite3.Connection,
    log: JsonLinesLogger,
) -> None:
    """Pipeline stage entry point for the AI repair loop.

    In v1: emits a reminder log message and returns immediately.
    The actual gap-status transitions happen when `strutsforge verify` is called
    by the agent (via advance_gap_after_verify in the verify command path).

    This stage is only called when --no-ai is False (i.e., AI mode is active).
    The pipeline runner (runner.py) MUST NOT call this when no_ai=True.
    """
    open_gaps = [g for g in list_gaps(conn) if getattr(g, "status", "") in ("gap-open", "failed")]
    log.info(
        "ai_repair_stage_entered",
        open_gaps=len(open_gaps),
        message="Agent should follow AGENTS.md / SKILL.md playbook in the output project.",
    )
