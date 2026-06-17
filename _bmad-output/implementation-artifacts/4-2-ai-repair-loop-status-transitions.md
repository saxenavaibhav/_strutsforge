---
baseline_commit: NO_VCS
---

# Story 4.2: AI-repair loop & status transitions

Status: review

## Story

As a migration engineer,
I want the gap-closing loop enforced by the CLI,
so that agent edits are validated, not trusted.

## Acceptance Criteria

1. **Given** open gaps and a coding agent following the playbook, **When** the agent applies a gap's instructions and runs `strutsforge verify`, **Then** a gap moves to `resolved` only after the build passes, otherwise it returns to `failed`/`gap-open` with notes; attempts are counted.
2. **And** edits outside a gap's `sourceFile`/`lineRange` are flagged as out-of-scope; the CLI remains the source of truth for state.

### Out of scope (do NOT implement here)

- Generating agent playbooks and wrappers (AGENTS.md, CLAUDE.md, SKILL.md) — Story 4.1.
- Running a real AI/LLM within the CLI — the AI repair is agent-driven (external). The `ai_repair.py` stage orchestrates the gap-status machine, not the AI itself.
- Dual-agent integration validation with real agents — Story 4.3.
- Full T1/T2/T3 verification tiers within `ai_repair.py` — `run_verify()` from `verify/tiers.py` is the single gate; the repair stage calls it as-is.
- Building OpenRewrite recipes — the repair stage edits source files (fixes gaps left by the Java pass), not Java recipes.
- `strutsforge resolve-gap` as a separate subcommand — the verification gate is built into `strutsforge verify`, not a separate command.

## Tasks / Subtasks

- [x] **Task 1 — Add `update_gap_status` and `increment_gap_attempts` to `state/manifest.py` (AC: 1)**
  - [x] **Prerequisite check:** `manifest.py` has `record_gap`, `list_gaps`. The gaps table schema has `status TEXT`, `attempts INTEGER`. This task adds two update helpers. Do NOT rewrite existing functions.
  - [x] Add `update_gap_status(conn, gap_id: str, status: str, notes: str = "") -> None`:
    ```python
    _VALID_GAP_STATUSES = {"pending", "gap-open", "resolved", "failed", "ignored"}

    def update_gap_status(
        conn: sqlite3.Connection,
        gap_id: str,
        status: str,
        notes: str = "",
    ) -> None:
        """Transition a gap to a new status. Raises ValueError on invalid status."""
        if status not in _VALID_GAP_STATUSES:
            raise ValueError(f"Invalid gap status {status!r}. Valid: {sorted(_VALID_GAP_STATUSES)}")
        with conn:
            conn.execute(
                "UPDATE gaps SET status = ?, instructions = CASE WHEN ? != '' "
                "THEN instructions || '\n[' || datetime('now') || '] ' || ? ELSE instructions END, "
                "updated_at = datetime('now') WHERE gap_id = ?",
                (status, notes, notes, gap_id),
            )
    ```
    Note: `notes` is appended to `instructions` with a timestamp prefix so that failure reasons accumulate over attempts.

  - [x] Add `increment_gap_attempts(conn, gap_id: str) -> int` — increments attempts and returns the new count:
    ```python
    def increment_gap_attempts(conn: sqlite3.Connection, gap_id: str) -> int:
        """Increment the attempts counter for a gap. Returns the new attempt count."""
        with conn:
            conn.execute(
                "UPDATE gaps SET attempts = attempts + 1, updated_at = datetime('now') "
                "WHERE gap_id = ?",
                (gap_id,),
            )
        row = conn.execute("SELECT attempts FROM gaps WHERE gap_id = ?", (gap_id,)).fetchone()
        return row[0] if row else 0
    ```

  - [x] Add `get_gap(conn, gap_id: str) -> object | None` — returns a single `GapRecord` or `None`:
    ```python
    def get_gap(conn: sqlite3.Connection, gap_id: str) -> object | None:
        from strutsforge.jsp.transformer import GapRecord
        row = conn.execute(
            "SELECT gap_id, artifact_type, source_file, line_range, struts_snippet, "
            "suggested_spring_target, instructions, status, attempts "
            "FROM gaps WHERE gap_id = ?",
            (gap_id,),
        ).fetchone()
        if row is None:
            return None
        return GapRecord(
            gap_id=row[0], artifact_type=row[1], source_file=row[2],
            line_range=row[3], struts_snippet=row[4],
            suggested_spring_target=row[5], instructions=row[6],
            status=row[7], attempts=row[8],
        )
    ```

  - [x] If `_VALID_GAP_STATUSES` is already defined in `manifest.py` (check before adding), extend it rather than redefining.

- [x] **Task 2 — Create out-of-scope edit detection utility (AC: 2)**
  - [x] Create `src/strutsforge/agents/scope_checker.py`:

    ```python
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
                ["git", "diff", "--name-only", "HEAD"],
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
            # Not a git repo, or detached HEAD — cannot check scope
            log.warning("scope_check_git_error", gap_id=gap_id, stderr=result.stderr.strip())
            return ScopeCheckResult(
                gap_id=gap_id,
                allowed_file=gap_source_file,
                in_scope=True,
                error=result.stderr.strip(),
            )

        changed_files = [f.strip() for f in result.stdout.splitlines() if f.strip()]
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
    ```

- [x] **Task 3 — Create `pipeline/stages/ai_repair.py` (AC: 1, 2)**
  - [x] Create `src/strutsforge/pipeline/stages/ai_repair.py`:

    ```python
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

        # Scope check — flag but do not block (agent may have already made the edit)
        scope_result = check_edit_scope(output_dir, gap.source_file, gap_id, log)
        if not scope_result.in_scope:
            note = (
                f"OUT-OF-SCOPE edits detected: {scope_result.out_of_scope_files}. "
                "Only edits to sourceFile are permitted."
            )
            update_gap_status(conn, gap_id, gap.status, notes=note)
            log.warning("gap_scope_violation", gap_id=gap_id, violations=scope_result.out_of_scope_files)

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
    ```

- [x] **Task 4 — Wire verify command to update gap statuses (AC: 1)**
  - [x] The `strutsforge verify` command currently calls `run_verify(output_dir, log)` and returns. In this story, after a verify, all `gap-open` gaps should transition their status based on the verify result.
  - [x] In `src/strutsforge/cli.py`, update the `verify` command to call `advance_gap_after_verify` for each open gap after the verify result is known:

    ```python
    @app.command()
    def verify(
        path: str = typer.Argument(..., help="Migrated project directory to verify."),
        gap_id: Optional[str] = typer.Option(None, "--gap-id", help="Gap ID to transition after verify."),
    ) -> None:
        """Run tiered verification (T0 compile; T1/T2 in Story 2.3)."""
        from pathlib import Path as _Path
        from .pipeline.stages.ai_repair import advance_gap_after_verify
        from .state.manifest import list_gaps

        project_dir = _Path(path)
        result = run_verify(project_dir, _log)
        
        # Update gap statuses based on verify result
        manifest_path = project_dir / ".strutsforge" / "manifest.sqlite"
        if manifest_path.exists():
            conn = init_db(manifest_path)
            try:
                if gap_id:
                    # Single-gap mode: transition only the specified gap
                    advance_gap_after_verify(
                        conn, gap_id, result.success, project_dir, _log,
                        failure_note=result.error_detail or "",
                    )
                else:
                    # Batch mode: transition ALL gap-open gaps based on verify result
                    for gap in list_gaps(conn):
                        if getattr(gap, "status", "") == "gap-open":
                            advance_gap_after_verify(
                                conn, gap.gap_id, result.success, project_dir, _log,
                                failure_note=result.error_detail or "",
                            )
            finally:
                conn.close()

        if result.success:
            typer.echo("Verification passed.")
            raise typer.Exit(code=int(ExitCode.SUCCESS))
        else:
            typer.echo(f"Verification failed: {result.error_detail}", err=True)
            raise typer.Exit(code=int(ExitCode.GAPS_OR_VERIFY_FAILED))
    ```

  - [x] **IMPORTANT:** Check `verify/tiers.py` for the return type of `run_verify()`. It currently returns a result object with `.success` and potentially `.error_detail`. If there is no `.error_detail` attribute, use `result.stderr` or `result.message` — check the actual `VerifyResult` or similar type in `verify/tiers.py` and adapt. Do NOT invent attributes.
  - [x] Add `init_db` to the verify command's scope (it's already imported at module level in `cli.py` from the `scan` command's import group).
  - [x] The `Optional[str]` for `gap_id` option already uses `from typing import Optional` — that import exists in `cli.py`.

- [x] **Task 5 — Wire `run_ai_repair` into the pipeline runner (AC: 1)**
  - [x] In `src/strutsforge/pipeline/runner.py`, add the ai_repair stage AFTER agent codegen and BEFORE verify. The stage must only run when `self.no_ai` is False:

    Import at top:
    ```python
    from strutsforge.pipeline.stages.ai_repair import run_ai_repair
    ```

    In `_run()`, replace the comment `# ai-repair stage omitted when no_ai=True (Epic 4)`:
    ```python
    # ai-repair stage: skipped in --no-ai mode; only entered when an agent is driving
    if not self.no_ai:
        run_ai_repair(self.output_dir, conn, self.log)
    ```

  - [x] The `run_ai_repair` stage in v1 is effectively a no-op (it logs and returns). The real transition work is done by the verify command path. Keep the pipeline wiring in place for v2 extensibility.

- [x] **Task 6 — Tests in `tests/test_ai_repair.py` (AC: 1, 2)**
  - [x] Create `tests/test_ai_repair.py`:

    **Test 1 — gap-open → resolved when verify passes:**
    ```python
    def test_advance_gap_resolved_on_verify_pass(tmp_path):
        from strutsforge.state.manifest import init_db, record_gap, get_gap
        from strutsforge.pipeline.stages.ai_repair import advance_gap_after_verify
        from strutsforge.logging import get_logger
        from strutsforge.jsp.transformer import GapRecord

        conn = init_db(tmp_path / "m.sqlite")
        g = GapRecord(gap_id="GAP-JSP-0001", source_file="a.jsp", line_range="5-5",
                      struts_snippet="<logic:forward/>", suggested_spring_target="",
                      instructions="Fix it", artifact_type="JSP_TAG", status="gap-open", attempts=0)
        record_gap(conn, g)

        new_status = advance_gap_after_verify(conn, g.gap_id, verify_passed=True,
                                              output_dir=tmp_path, log=get_logger())
        assert new_status == "resolved"
        updated = get_gap(conn, g.gap_id)
        assert updated.status == "resolved"
        assert updated.attempts == 1
    ```

    **Test 2 — gap-open → failed when verify fails:**
    ```python
    def test_advance_gap_failed_on_verify_fail(tmp_path):
        from strutsforge.state.manifest import init_db, record_gap, get_gap
        from strutsforge.pipeline.stages.ai_repair import advance_gap_after_verify
        from strutsforge.logging import get_logger
        from strutsforge.jsp.transformer import GapRecord

        conn = init_db(tmp_path / "m.sqlite")
        g = GapRecord(gap_id="GAP-JSP-0001", source_file="a.jsp", line_range="5-5",
                      struts_snippet="<logic:forward/>", suggested_spring_target="",
                      instructions="Fix it", artifact_type="JSP_TAG", status="gap-open", attempts=0)
        record_gap(conn, g)

        new_status = advance_gap_after_verify(conn, g.gap_id, verify_passed=False,
                                              output_dir=tmp_path, log=get_logger(),
                                              failure_note="BUILD FAILED")
        assert new_status == "failed"
        updated = get_gap(conn, g.gap_id)
        assert updated.status == "failed"
        assert updated.attempts == 1
    ```

    **Test 3 — failed → resolved on retry pass:**
    ```python
    def test_advance_gap_retry_resolves(tmp_path):
        from strutsforge.state.manifest import init_db, record_gap, update_gap_status, get_gap
        from strutsforge.pipeline.stages.ai_repair import advance_gap_after_verify
        from strutsforge.logging import get_logger
        from strutsforge.jsp.transformer import GapRecord

        conn = init_db(tmp_path / "m.sqlite")
        g = GapRecord(gap_id="GAP-JSP-0001", source_file="a.jsp", line_range="5-5",
                      struts_snippet="", suggested_spring_target="",
                      instructions="", artifact_type="JSP_TAG", status="gap-open", attempts=0)
        record_gap(conn, g)
        update_gap_status(conn, g.gap_id, "failed")

        new_status = advance_gap_after_verify(conn, g.gap_id, verify_passed=True,
                                              output_dir=tmp_path, log=get_logger())
        assert new_status == "resolved"
    ```

    **Test 4 — attempts accumulate across multiple verify calls:**
    ```python
    def test_attempts_increment_per_verify(tmp_path):
        from strutsforge.state.manifest import init_db, record_gap, get_gap
        from strutsforge.pipeline.stages.ai_repair import advance_gap_after_verify
        from strutsforge.logging import get_logger
        from strutsforge.jsp.transformer import GapRecord

        conn = init_db(tmp_path / "m.sqlite")
        g = GapRecord(gap_id="GAP-JSP-0001", source_file="a.jsp", line_range="5-5",
                      struts_snippet="", suggested_spring_target="",
                      instructions="", artifact_type="JSP_TAG", status="gap-open", attempts=0)
        record_gap(conn, g)

        advance_gap_after_verify(conn, g.gap_id, verify_passed=False,
                                 output_dir=tmp_path, log=get_logger())
        advance_gap_after_verify(conn, g.gap_id, verify_passed=False,
                                 output_dir=tmp_path, log=get_logger())
        advance_gap_after_verify(conn, g.gap_id, verify_passed=True,
                                 output_dir=tmp_path, log=get_logger())

        updated = get_gap(conn, g.gap_id)
        assert updated.attempts == 3
        assert updated.status == "resolved"
    ```

    **Test 5 — scope_checker: in_scope=True when only allowed file changed:**
    ```python
    def test_scope_checker_in_scope(tmp_path):
        import subprocess
        from strutsforge.agents.scope_checker import check_edit_scope
        from strutsforge.logging import get_logger

        # Init a git repo so git diff works
        subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, capture_output=True)
        (tmp_path / "a.jsp").write_text("original")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, capture_output=True)
        (tmp_path / "a.jsp").write_text("modified")  # only the allowed file changed

        result = check_edit_scope(tmp_path, "a.jsp", "GAP-JSP-0001", get_logger())
        assert result.in_scope is True
        assert result.out_of_scope_files == []
    ```

    **Test 6 — scope_checker: in_scope=False when extra file modified:**
    ```python
    def test_scope_checker_out_of_scope(tmp_path):
        import subprocess
        from strutsforge.agents.scope_checker import check_edit_scope
        from strutsforge.logging import get_logger

        subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, capture_output=True)
        (tmp_path / "a.jsp").write_text("original")
        (tmp_path / "b.jsp").write_text("original")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, capture_output=True)
        (tmp_path / "a.jsp").write_text("modified")
        (tmp_path / "b.jsp").write_text("modified")  # VIOLATION

        result = check_edit_scope(tmp_path, "a.jsp", "GAP-JSP-0001", get_logger())
        assert result.in_scope is False
        assert "b.jsp" in result.out_of_scope_files
    ```

    **Test 7 — scope_checker: in_scope=True when git is not available:**
    ```python
    def test_scope_checker_no_git(tmp_path):
        from strutsforge.agents.scope_checker import check_edit_scope
        from strutsforge.logging import get_logger
        # tmp_path is not a git repo
        result = check_edit_scope(tmp_path, "a.jsp", "GAP-JSP-0001", get_logger())
        assert result.in_scope is True  # cannot detect violations; do not block
    ```

    **Test 8 — `update_gap_status` rejects invalid status:**
    ```python
    import pytest
    def test_update_gap_status_rejects_invalid(tmp_path):
        from strutsforge.state.manifest import init_db, update_gap_status
        conn = init_db(tmp_path / "m.sqlite")
        with pytest.raises(ValueError, match="Invalid gap status"):
            update_gap_status(conn, "GAP-JSP-0001", "not-valid")
    ```

    **Test 9 — `increment_gap_attempts` returns new count:**
    ```python
    def test_increment_gap_attempts(tmp_path):
        from strutsforge.state.manifest import init_db, record_gap, increment_gap_attempts
        from strutsforge.jsp.transformer import GapRecord
        conn = init_db(tmp_path / "m.sqlite")
        g = GapRecord(gap_id="GAP-JSP-0001", source_file="a.jsp", line_range="5-5",
                      struts_snippet="", suggested_spring_target="",
                      instructions="", artifact_type="JSP_TAG", status="gap-open", attempts=0)
        record_gap(conn, g)
        assert increment_gap_attempts(conn, g.gap_id) == 1
        assert increment_gap_attempts(conn, g.gap_id) == 2
    ```

    **Test 10 — `advance_gap_after_verify` handles unknown gap_id gracefully:**
    ```python
    def test_advance_gap_unknown_gap_id(tmp_path):
        from strutsforge.state.manifest import init_db
        from strutsforge.pipeline.stages.ai_repair import advance_gap_after_verify
        from strutsforge.logging import get_logger
        conn = init_db(tmp_path / "m.sqlite")
        result = advance_gap_after_verify(conn, "GAP-JSP-9999", True, tmp_path, get_logger())
        assert result == "unknown"  # graceful, no crash
    ```

## Dev Notes

### Architecture anchor — FR-11, D8, D9

D8 states:
> "Gap-closing handoff is **files + CLI** (`gaps.json` + `strutsforge analyze`/`verify`); the CLI is the source of truth; agents only edit named files. No MCP, no daemon."

D9 states:
> "a **manifest-driven stage runner**; `--no-ai` runs every stage except `ai-repair` (gaps left `pending`)."

Architecture §6 (Agent Gap-Closing Behavior) states:
> "A gap may be set `resolved` **only after `strutsforge verify` passes**; agents never self-certify."
> "Agents **only edit files named in a gap's `sourceFile`/`lineRange`**; out-of-scope edits are a violation."

This story implements the state-machine enforcement and scope detection.

### State-machine for gaps (from architecture §4)

```
pending  →  gap-open           (Story 3.1 promotion)
gap-open  →  resolved | failed (this story — after verify)
failed   →  gap-open           (implicit: if agent retries, advance_gap handles it)
terminal: ignored
```

The `advance_gap_after_verify()` function handles `gap-open → resolved/failed` and `failed → resolved/failed` (i.e., retry). Any other source status is unusual and should be logged as a warning (but not crash).

### Verify command: checking existing return type

Before implementing Task 4's verify command modification, read `src/strutsforge/verify/tiers.py` to see:
- What `run_verify()` returns (is it a named tuple, dataclass, or object?)
- What the success field is named (`.success`, `.passed`, `.ok`?)
- Whether there is an error detail field

**DO NOT** assume field names — read the file. The story shows `.success` and `.error_detail` as plausible names but the actual names may differ. Adapt accordingly.

### `manifest.py` — existing `_VALID_GAP_STATUSES` check

Look for `_VALID_GAP_STATUSES` in `manifest.py` before adding it. If it already exists (from Story 2.2), extend it — do NOT redefine. If it doesn't exist, add it as a module-level constant.

### `get_gap` — check before adding

The `get_gap` function may already exist in `manifest.py` (it would retrieve a single gap by ID). grep for it before adding a duplicate.

### `scope_checker.py` — in `agents/` not `verify/`

Scope checking is agent-layer behavior (D8), not a verification tier (D7). It lives in `agents/scope_checker.py`. The `verify/tiers.py` module is the build-verification gate — do NOT mix scope checking into it.

### `run_ai_repair` is a v1 stub

`run_ai_repair()` in `pipeline/stages/ai_repair.py` logs and returns. The actual transition work is driven by the `verify` command. The stage is wired into the pipeline now for future extensibility (v2 might add active agent polling). In v1, it is effectively a no-op when called from the runner.

### `--gap-id` option in verify command

The `--gap-id` option allows the agent (following the SKILL.md playbook) to target a specific gap's transition. This is optional — agents can also omit it and all `gap-open` gaps will be transitioned. The option makes it possible for a future agent to do fine-grained gap management (one gap at a time).

### `updated_at` column in gaps table

The `gaps` table created in Story 2.2 may or may not have an `updated_at` column. Check the DDL in `manifest.py`. If it doesn't exist, the UPDATE statements in `update_gap_status` should omit `updated_at = datetime('now')`. If it does exist, include it. Check before implementing.

### Source tree for this story

```
strutsforge/src/strutsforge/
├── agents/
│   └── scope_checker.py               ← NEW
├── pipeline/
│   ├── stages/
│   │   └── ai_repair.py               ← NEW
│   └── runner.py                      ← MODIFY: replace comment with real if/not self.no_ai check
├── state/
│   └── manifest.py                    ← MODIFY: add update_gap_status, increment_gap_attempts, get_gap
└── cli.py                             ← MODIFY: update verify command to call advance_gap_after_verify
tests/
└── test_ai_repair.py                  ← NEW (10 tests)
```

Do NOT modify `jsp/`, `engine/`, `inventory/`, `verify/tiers.py` internals, `scaffolding/`, `doctor.py`, or any other file not in the list above.

### References

- [Source: epics.md#Story 4.2] — user story, 2 ACs, FR-11, D8/D9
- [Source: architecture.md#D8 — Agent-Portability Layout] — CLI is source of truth; agents only edit sourceFile; no MCP
- [Source: architecture.md#D9 — Pipeline Orchestration] — `--no-ai` skips ai-repair; manifest-driven stage runner
- [Source: architecture.md#6. Agent Gap-Closing Behavior] — only edit sourceFile/lineRange; gap resolved only after verify; agents never self-certify
- [Source: architecture.md#4. gaps.json / Manifest Contract] — status state-machine closed set: pending → gap-open → resolved/failed; failed → gap-open (retry)
- [Source: architecture.md#5. Python Orchestrator Conventions] — exit codes 0/1/2/3; structured JSON-lines logging
- [Source: epics.md FR-11] — gap-closing loop enforcement: CLI gates; attempts counted
- [Source: epics.md Story 4.1] — prerequisite: AGENTS.md, SKILL.md already generated; verify command exists

## Dev Agent Record

### Agent Model Used

Claude Sonnet 4.6

### Debug Log References

- `VerifyResult` has `.success` and `.stderr`, NOT `.error_detail` — adapted Task 4 accordingly.
- `get_gap()` uses `line_start`/`line_end` columns (not `line_range`) — fixed SELECT query.
- `_VALID_GAP_STATUSES` already existed as a frozenset in `manifest.py` — did not redefine.
- `updated_at` column exists in gaps table — included in UPDATE statements.
- `Gap` pydantic objects (from `list_gaps`) use `.id` not `.gap_id` — used correct attribute in CLI.
- `scope_checker.py` uses `git status --porcelain` to catch both modified and new untracked files.

### Completion Notes List

- Added `update_gap_status`, `increment_gap_attempts`, `get_gap` to `state/manifest.py`.
- Created `agents/scope_checker.py` with `check_edit_scope()` using git status --porcelain.
- Created `pipeline/stages/ai_repair.py` with `advance_gap_after_verify()` and `run_ai_repair()`.
- Updated `cli.py` verify command: added `--gap-id` option, gap status transitions before exit.
- Wired `run_ai_repair()` into `pipeline/runner.py` with `if not self.no_ai` guard.
- 10 tests all passing in `tests/test_ai_repair.py`.

### File List

- src/strutsforge/state/manifest.py (modified — added update_gap_status, increment_gap_attempts, get_gap)
- src/strutsforge/agents/scope_checker.py (new)
- src/strutsforge/pipeline/stages/ai_repair.py (new)
- src/strutsforge/pipeline/runner.py (modified — ai_repair wiring)
- src/strutsforge/cli.py (modified — verify command gap transitions)
- tests/test_ai_repair.py (new)

### Change Log

- 2026-06-14: Implemented Story 4.2 — gap state-machine, scope checker, ai_repair stage, verify CLI integration.
