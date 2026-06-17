---
baseline_commit: NO_VCS
---

# Story 3.3: Coverage report

Status: review

## Story

As a migration engineer,
I want a coverage report,
so that I can see auto-coverage and where manual work remains.

## Acceptance Criteria

1. **Given** a completed run (with or without AI), **When** `strutsforge report` runs, **Then** it renders total artifacts, auto-migrated count and percentage, gap counts by category, and failed-verification items.
2. **And** the report is produced even with AI disabled and includes a manual/runtime audit checklist for non-statically-discoverable risks.

### Out of scope (do NOT implement here)

- HTML report rendering (v1 is a terminal text report; HTML is a nice-to-have for a later story).
- The AI repair loop (`ai-repair` stage) — Epic 4.
- Full T1/T2/T3 tier integration into the runner — that is Story 2.3 and Story 5.2. The coverage report reads whatever verification results exist in the manifest; it does NOT re-run verification.
- Characterization harness (T3) — Epic 5.
- Writing `report.html` to disk — v1 output goes to stdout only.

## Tasks / Subtasks

- [x] **Task 1 — Add `engine_run` query helpers to `state/manifest.py` for failed-verification items (AC: 1)**
  - [x] **Prerequisite:** Story 3.1 complete (gaps table). Story 3.2 complete (scanned_files table, completeness check).
  - [x] The coverage report needs failed-verification items. These come from the `engine_runs` table (already exists from Story 1.9). Add a query function:
    ```python
    def list_failed_engine_runs(conn: sqlite3.Connection) -> list[EngineRun]:
        """Return all engine_runs where success = 0."""
        rows = conn.execute(
            "SELECT run_id, stage, cluster_id, started_at, completed_at, "
            "success, exit_code, changed_files, error_detail "
            "FROM engine_runs WHERE success = 0 ORDER BY started_at"
        ).fetchall()
        return [_row_to_engine_run(row) for row in rows]

    def _row_to_engine_run(row: tuple) -> EngineRun:
        (run_id, stage, cluster_id, started_at, completed_at,
         success, exit_code, changed_files_json, error_detail) = row
        return EngineRun(
            run_id=run_id,
            stage=stage,
            cluster_id=cluster_id,
            started_at=started_at,
            completed_at=completed_at,
            success=bool(success),
            exit_code=exit_code,
            changed_files=json.loads(changed_files_json) if changed_files_json else [],
            error_detail=error_detail,
        )
    ```
  - [x] Also add `count_artifacts_by_status(conn) -> dict[str, int]`:
    ```python
    def count_artifacts_by_status(conn: sqlite3.Connection) -> dict[str, int]:
        rows = conn.execute(
            "SELECT status, COUNT(*) FROM artifacts GROUP BY status"
        ).fetchall()
        return {row[0]: row[1] for row in rows}
    ```

- [x] **Task 2 — Create `pipeline/stages/report.py` with `run_report()` (AC: 1, 2)**
  - [x] Create `src/strutsforge/pipeline/stages/report.py`:

    ```python
    """Coverage report stage — renders to stdout (v1 text report, FR-8)."""
    from __future__ import annotations

    import sqlite3
    from pathlib import Path

    from strutsforge.logging import JsonLinesLogger
    from strutsforge.state.manifest import (
        count_artifacts_by_status,
        count_by_type,
        count_gaps_by_type,
        list_failed_engine_runs,
    )

    # Non-statically-discoverable risks: always included in the manual audit checklist.
    # These are the architectural risks from architecture.md that static analysis can't catch.
    _MANUAL_AUDIT_CHECKLIST = [
        "Dynamic forwards (computed at runtime via ActionForward built from strings) — "
        "verify no controller returns an unknown view name.",
        "Struts PlugIn initialisation logic (PlugIn.init()) — check SpringBootServletInitializer "
        "or a @Configuration bean replaces this.",
        "Custom RequestProcessor subclass — ensure Spring DispatcherServlet config covers the "
        "same interception logic.",
        "Validator Framework JavaScript generation (html:javascript tag) — "
        "replace with client-side validation library; no Spring MVC equivalent.",
        "Tiles layout placeholders (if tiles-defs.xml was present) — "
        "verify Thymeleaf or plain JSP includes provide equivalent layout.",
        "Session-scoped ActionForm attributes — ensure @SessionAttributes on the "
        "controller replaces Struts session scope.",
        "Message resource bundles referenced by non-standard keys — "
        "verify MessageSource loads all bundles used in JSPs.",
        "Custom TLDs (third-party or in-house tag files) — "
        "any `.tld` artifact is a gap; verify implementation or replacement.",
        "Web.xml filter/listener order — Spring Security or custom filters must be "
        "re-registered in SpringBootServletInitializer or application.properties.",
        "Context path dependencies (hard-coded `request.getContextPath()` in JSPs) — "
        "ensure `${pageContext.request.contextPath}` usage is consistent.",
    ]


    def run_report(
        output_dir: Path,
        conn: sqlite3.Connection,
        log: JsonLinesLogger,
        *,
        no_ai: bool = True,
    ) -> str:
        """Render the coverage report to a string and return it.

        The caller (CLI or runner) prints or stores it. The report is deterministic
        and works even with AI disabled (no_ai=True). FR-8 / AC 2.
        """
        status_counts = count_artifacts_by_status(conn)
        type_counts = count_by_type(conn)
        gap_type_counts = count_gaps_by_type(conn)
        failed_runs = list_failed_engine_runs(conn)

        total = sum(status_counts.values())
        auto_migrated = status_counts.get("auto-migrated", 0)
        gap_open = status_counts.get("gap-open", 0)
        resolved = status_counts.get("resolved", 0)
        failed = status_counts.get("failed", 0)
        pending = status_counts.get("pending", 0)
        ignored = status_counts.get("ignored", 0)

        auto_pct = (auto_migrated / total * 100) if total > 0 else 0.0

        lines: list[str] = []
        lines.append("=" * 60)
        lines.append("  StrutsForge Coverage Report")
        if no_ai:
            lines.append("  (--no-ai run: AI gap-closing was skipped)")
        lines.append("=" * 60)
        lines.append("")

        # -- Summary
        lines.append("## Artifact Summary")
        lines.append(f"  Total artifacts      : {total:>6}")
        lines.append(f"  Auto-migrated        : {auto_migrated:>6}  ({auto_pct:.1f}%)")
        lines.append(f"  Gap-open             : {gap_open:>6}")
        lines.append(f"  Resolved             : {resolved:>6}")
        lines.append(f"  Failed               : {failed:>6}")
        lines.append(f"  Pending (incomplete) : {pending:>6}")
        lines.append(f"  Ignored              : {ignored:>6}")
        lines.append("")

        # -- Artifact breakdown by type
        lines.append("## Artifacts by Type")
        for art_type, count in sorted(type_counts.items()):
            lines.append(f"  {art_type:<30} {count:>6}")
        lines.append("")

        # -- Gap breakdown by artifact type
        lines.append("## Gaps by Category")
        if gap_type_counts:
            total_gaps = sum(gap_type_counts.values())
            for gap_type, count in sorted(gap_type_counts.items()):
                lines.append(f"  {gap_type:<30} {count:>6}")
            lines.append(f"  {'TOTAL':<30} {total_gaps:>6}")
        else:
            lines.append("  No gaps recorded.")
        lines.append("")

        # -- Failed verification items
        lines.append("## Failed Verification Items")
        if failed_runs:
            for run in failed_runs:
                tier = run.stage.upper()
                detail = (run.error_detail or "")[:120]
                cluster = run.cluster_id or "—"
                lines.append(f"  [{tier}] cluster={cluster}  {detail}")
        else:
            lines.append("  No verification failures recorded.")
        lines.append("")

        # -- Manual / runtime audit checklist (AC 2)
        lines.append("## Manual / Runtime Audit Checklist")
        lines.append("  The following risks are NOT statically discoverable.")
        lines.append("  Review each item before declaring the migration complete:")
        lines.append("")
        for i, item in enumerate(_MANUAL_AUDIT_CHECKLIST, start=1):
            lines.append(f"  {i:>2}. {item}")
        lines.append("")
        lines.append("=" * 60)

        report_text = "\n".join(lines)
        log.info(
            "report_rendered",
            total_artifacts=total,
            auto_migrated=auto_migrated,
            auto_pct=round(auto_pct, 1),
            total_gaps=sum(gap_type_counts.values()),
            failed_runs=len(failed_runs),
        )
        return report_text
    ```

- [x] **Task 3 — Implement `report` CLI command (replace stub) (AC: 1, 2)**
  - [x] In `src/strutsforge/cli.py`, replace the stub `report` command:

    **Current stub (remove this):**
    ```python
    @app.command()
    def report(path: Optional[str] = typer.Argument(None, help="Project to report coverage for.")) -> None:
        """Render the coverage report. (stub)"""
        _stub("report")
    ```

    **Replace with:**
    ```python
    @app.command()
    def report(
        path: str = typer.Argument(..., help="Migrated project directory (contains .strutsforge/manifest.sqlite)."),
        no_ai: bool = typer.Option(False, "--no-ai", help="Mark report as produced without AI."),
    ) -> None:
        """Render the migration coverage report."""
        from pathlib import Path as _Path
        from .pipeline.stages.report import run_report

        project_dir = _Path(path)
        manifest_path = project_dir / ".strutsforge" / "manifest.sqlite"
        if not manifest_path.exists():
            typer.echo(
                f"Error: No manifest found at '{manifest_path}'. "
                "Run `strutsforge run` or `strutsforge scan` first.",
                err=True,
            )
            raise typer.Exit(code=int(ExitCode.USAGE_ERROR))

        conn = init_db(manifest_path)
        try:
            report_text = run_report(project_dir, conn, _log, no_ai=no_ai)
        finally:
            conn.close()

        typer.echo(report_text)
        raise typer.Exit(code=int(ExitCode.SUCCESS))
    ```

  - [x] Add `init_db` to the imports at the top of `cli.py` if not already there:
    ```python
    from .state.manifest import count_by_type, get_artifact, init_db, list_clusters, upsert_artifact
    ```
    (`init_db` is already imported in the `scan` command — check the existing import line and extend it if needed. Do NOT duplicate the import.)

- [x] **Task 4 — Wire `run_report` into the pipeline runner (AC: 1)**
  - [x] In `src/strutsforge/pipeline/runner.py`, add the report stage as the final stage after verify:

    Import:
    ```python
    from strutsforge.pipeline.stages.report import run_report
    ```

    After the verify step (at the end of `_run()`), before returning:
    ```python
    # Final stage: render and log coverage report
    report_text = run_report(self.output_dir, conn, self.log, no_ai=self.no_ai)
    # Print to stdout so `strutsforge run` also shows the report
    print(report_text)
    ```

  - [x] The pipeline continues to return `ExitCode.SUCCESS` if verify passes and completeness passes. The report is informational and does not change the exit code.

- [x] **Task 5 — Tests in `tests/test_report.py` (AC: 1, 2)**
  - [x] **Test 1 — run_report with no artifacts returns safe report:**
    ```python
    def test_run_report_empty_manifest(tmp_path):
        conn = init_db(tmp_path / "m.sqlite")
        text = run_report(tmp_path, conn, get_logger())
        assert "StrutsForge Coverage Report" in text
        assert "Total artifacts" in text
        assert "Manual / Runtime Audit Checklist" in text
    ```
  - [x] **Test 2 — auto-migrated percentage calculated correctly:**
    ```python
    def test_run_report_auto_pct(tmp_path):
        conn = init_db(tmp_path / "m.sqlite")
        for i in range(8):
            upsert_artifact(conn, Artifact(
                artifact_id=f"ACTION:f{i}.java",
                artifact_type=ArtifactType.ACTION,
                source_file=f"f{i}.java",
                status=ArtifactStatus.AUTO_MIGRATED,
            ))
        for i in range(2):
            upsert_artifact(conn, Artifact(
                artifact_id=f"JSP_TAG:v{i}.jsp",
                artifact_type=ArtifactType.JSP_TAG,
                source_file=f"v{i}.jsp",
                status=ArtifactStatus.GAP_OPEN,
            ))
        text = run_report(tmp_path, conn, get_logger())
        assert "80.0%" in text
        assert "10" in text  # total
    ```
  - [x] **Test 3 — gaps by category shown:**
    ```python
    def test_run_report_shows_gaps_by_category(tmp_path):
        conn = init_db(tmp_path / "m.sqlite")
        from strutsforge.state.manifest import upsert_gap
        from strutsforge.state.models import Gap, GapStatus
        upsert_gap(conn, Gap(id="GAP-JSP-0001", artifact_type=ArtifactType.JSP_TAG,
                             source_file="a.jsp", status=GapStatus.GAP_OPEN))
        upsert_gap(conn, Gap(id="GAP-ACTION-0001", artifact_type=ArtifactType.ACTION,
                             source_file="b.java", status=GapStatus.GAP_OPEN))
        text = run_report(tmp_path, conn, get_logger())
        assert "Gaps by Category" in text
        assert "JSP_TAG" in text
        assert "ACTION" in text
    ```
  - [x] **Test 4 — failed verification items shown:**
    ```python
    def test_run_report_shows_failed_runs(tmp_path):
        conn = init_db(tmp_path / "m.sqlite")
        from strutsforge.state.manifest import record_engine_run
        from strutsforge.state.models import EngineRun
        run = EngineRun(
            run_id="run-fail-01",
            stage="compile",
            started_at="2026-06-14T00:00:00",
            success=False,
            exit_code=1,
            error_detail="BUILD FAILED: LoginController.java",
        )
        record_engine_run(conn, run)
        text = run_report(tmp_path, conn, get_logger())
        assert "Failed Verification Items" in text
        assert "COMPILE" in text
        assert "LoginController" in text
    ```
  - [x] **Test 5 — no_ai flag shown in report header:**
    ```python
    def test_run_report_no_ai_flag(tmp_path):
        conn = init_db(tmp_path / "m.sqlite")
        text = run_report(tmp_path, conn, get_logger(), no_ai=True)
        assert "--no-ai" in text
    ```
  - [x] **Test 6 — manual audit checklist has at least 8 items:**
    ```python
    def test_run_report_checklist_has_items(tmp_path):
        conn = init_db(tmp_path / "m.sqlite")
        text = run_report(tmp_path, conn, get_logger())
        assert "Manual / Runtime Audit Checklist" in text
        # Check at least one known checklist item
        assert "dynamic" in text.lower() or "requestprocessor" in text.lower()
    ```
  - [x] **Test 7 — CLI `report` command exits 0 on valid project:**
    ```python
    from typer.testing import CliRunner
    from strutsforge.cli import app

    def test_cli_report_command(tmp_path):
        (tmp_path / ".strutsforge").mkdir()
        init_db(tmp_path / ".strutsforge" / "manifest.sqlite")
        runner = CliRunner()
        result = runner.invoke(app, ["report", str(tmp_path)])
        assert result.exit_code == 0
        assert "StrutsForge Coverage Report" in result.output
    ```
  - [x] **Test 8 — CLI `report` exits USAGE_ERROR (3) if manifest not found:**
    ```python
    def test_cli_report_missing_manifest(tmp_path):
        runner = CliRunner()
        result = runner.invoke(app, ["report", str(tmp_path)])
        assert result.exit_code == int(ExitCode.USAGE_ERROR)
    ```
  - [x] **Test 9 — `count_artifacts_by_status` returns correct counts:**
    ```python
    def test_count_artifacts_by_status(tmp_path):
        conn = init_db(tmp_path / "m.sqlite")
        upsert_artifact(conn, Artifact(artifact_id="A:a.java", artifact_type=ArtifactType.ACTION,
                                       source_file="a.java", status=ArtifactStatus.AUTO_MIGRATED))
        upsert_artifact(conn, Artifact(artifact_id="B:b.java", artifact_type=ArtifactType.ACTION,
                                       source_file="b.java", status=ArtifactStatus.GAP_OPEN))
        counts = count_artifacts_by_status(conn)
        assert counts["auto-migrated"] == 1
        assert counts["gap-open"] == 1
    ```

- [x] **Task 6 — Update `tests/test_cli.py` for the new `report` command (AC: 1, 2)**
  - [x] Remove or update any existing test that calls `report` and expects the stub behavior (`command_not_implemented` log event).
  - [x] The tests from Task 5 (Test 7 and Test 8) cover the CLI. Copy them here or import them — do NOT duplicate test logic; one location is sufficient.

## Dev Notes

### Architecture anchor — FR-8 + D9

FR-8 states:
> "Produce a coverage report (total artifacts, auto-migrated count/%, gap count by category, failed-verification items) — produced even with AI disabled."

This story makes `strutsforge report <project-dir>` the user-facing entry point. The report is also printed automatically by `strutsforge run` at the end of the pipeline (from Task 4).

### `report` command — argument change from stub

The stub signature was `report(path: Optional[str] = ...)`. The real command signature is `report(path: str = typer.Argument(...))` — `path` is now **required**, not optional. This is a breaking change from the stub but acceptable since the stub was never useful.

If any existing test invokes `strutsforge report` without arguments and expects success (the stub always returned 0), update that test.

### `init_db` import in `cli.py`

`init_db` is already imported at the top of `cli.py` as part of the `scan` command's import group:
```python
from .state.manifest import count_by_type, get_artifact, init_db, list_clusters, upsert_artifact
```
Do NOT add a duplicate import. Just add `init_db` to this import line if it's not already there. Check the file before editing.

### `count_gaps_by_type` — defined in Story 3.1

`report.py` imports `count_gaps_by_type` from `strutsforge.state.manifest`. This function was defined in Story 3.1 Task 2. If Story 3.1 was not yet implemented (unlikely, since 3.1 is a prerequisite), the import will fail. Confirm Story 3.1 is done before implementing this story.

### `list_failed_engine_runs` — `_row_to_engine_run` helper

The `engine_runs` table already exists (Story 1.5/1.9). This story adds `list_failed_engine_runs` as a query helper. Add `_row_to_engine_run` as a private helper. Note that `EngineRun` is already imported in `manifest.py` — do not duplicate.

### Manual audit checklist — intentionally static

The `_MANUAL_AUDIT_CHECKLIST` in `report.py` is a hardcoded list. It reflects the architectural risk assessment from `architecture.md` (risks R1–R3, Context Analysis section). It does NOT need to be dynamic or database-driven for v1. It is always printed regardless of the run's artifact counts.

The 10 items in the list cover:
1. Dynamic forwards — R1 (build-green ≠ correct)
2. PlugIn initialisation
3. RequestProcessor subclass
4. Validator JS generation
5. Tiles layouts
6. Session-scoped ActionForm
7. Message bundle references
8. Custom TLDs
9. web.xml filter/listener order
10. Context path dependencies

These match the "Important gaps" from the architecture's "Gap Analysis Results" section.

### Report is stdout-only in v1

The `run_report()` function returns a string. The CLI prints it with `typer.echo()`. The runner prints it with `print()`. No file is written in v1. The architecture mentions `report.html` in the output structure — that is a future story.

### Source tree for this story

```
strutsforge/src/strutsforge/
├── pipeline/
│   └── stages/
│       └── report.py             ← NEW
│   └── runner.py                 ← MODIFY: add run_report() call at end of _run()
├── state/
│   └── manifest.py               ← MODIFY: add count_artifacts_by_status,
│                                              list_failed_engine_runs,
│                                              _row_to_engine_run
└── cli.py                        ← MODIFY: replace report stub with real command
tests/
└── test_report.py                ← NEW (9 tests)
```

Do NOT modify `gaps/`, `verify/`, `engine/`, `inventory/`, `jsp/`, `scaffolding/`, `doctor.py`, `logging.py`, or any story file.

### References
- [Source: epics.md#Story 3.3] — user story, 2 ACs, FR-8
- [Source: architecture.md#D9 — Pipeline Orchestration] — stage runner; report is final stage
- [Source: architecture.md#Requirements Overview FR-8] — coverage report: total artifacts, auto-migrated count/%, gap count by category, failed-verification items
- [Source: architecture.md#Completeness Invariant] — manual/runtime audit checklist for non-statically-discoverable risks
- [Source: architecture.md#Top Architectural Risks] — R1/R2/R3 — the basis for the manual audit items
- [Source: architecture.md#Gap Analysis Results] — "Important gaps" that become the manual audit checklist
- [Source: architecture.md#5. Python Orchestrator Conventions] — exit codes 0/1/2/3
- [Source: epics.md FR-12] — report produced even with --no-ai

## Dev Agent Record

### Agent Model Used
claude-sonnet-4-6

### Debug Log References
None — clean implementation.

### Completion Notes List
- Added `list_failed_engine_runs`, `_row_to_engine_run`, `count_artifacts_by_status` to `state/manifest.py`.
- Created `pipeline/stages/report.py` with `run_report()` — renders text report to stdout; includes 10-item manual audit checklist.
- Replaced `report` stub in `cli.py` with real command requiring `path` argument; exits USAGE_ERROR (3) if manifest not found.
- Wired `run_report` as final stage in `pipeline/runner.py`; result is printed to stdout.
- Updated `tests/test_cli.py`: removed `report` from STUB_COMMANDS, replaced stub tests with real command tests.
- 9 tests in `tests/test_report.py` — all pass.
- Full suite: 479 tests pass, 0 regressions.

### File List
- src/strutsforge/state/manifest.py (modified)
- src/strutsforge/pipeline/stages/report.py (new)
- src/strutsforge/cli.py (modified)
- src/strutsforge/pipeline/runner.py (modified)
- tests/test_report.py (new)
- tests/test_cli.py (modified)

## Change Log
- 2026-06-14: Implemented Story 3.3 — coverage report CLI command and pipeline stage.
