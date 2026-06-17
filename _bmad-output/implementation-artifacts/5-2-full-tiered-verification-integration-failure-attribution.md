---
baseline_commit: NO_VCS
---

# Story 5.2: Full tiered-verification integration & failure attribution

Status: review

## Story

As a migration engineer,
I want `verify` to run the full tier ladder with clear attribution,
so that I know exactly what failed and why.

## Acceptance Criteria

1. **Given** a migrated project, **When** `strutsforge verify <path>` runs (no `--tier` flag), **Then** it executes doctor preflight → T0 compile → T1 boot → T2 JSP render → T3 characterization in order, stops at the first failing tier, prints each `failed_artifact` with the `[Tx FAIL]` prefix, and exits with the correct code.

2. **Given** a tier failure at any of T0–T3, **When** `run_verify()` is called from the pipeline runner, **Then** each `VerifyResult.failed_artifacts` entry is stored in the `engine_runs` table (column `failed_artifacts`) under the matching tier stage name (`T0`, `T1`, `T2`, `T3`), and the pipeline exits `1` (GAPS_OR_VERIFY_FAILED) unless a port conflict (T1 exit code `2`) or doctor failure causes a `2` (TOOLCHAIN_ERROR).

3. **Given** `--tier t0|t1|t2|t3`, **When** that flag is passed, **Then** only that single tier runs (no doctor preflight, no chain), prints `[Tx PASS]` or `[Tx FAIL]`, and exits `0` or `1` accordingly.

4. **Given** the pipeline runner (`strutsforge run`), **When** the verify stage executes, **Then** all tiers in `self.verify_tiers` (default `["T0", "T1", "T2", "T3"]`) run in sequence with the open manifest `conn` passed through for per-tier attribution recording.

### Out of scope (do NOT implement here)

- The real T3 characterization implementation — Story 5.1 (prerequisite, already done).
- T1 `verify_boot()` and T2 `verify_jsp_render()` — Story 2.3 (prerequisite, already done).
- `run_doctor()` — Story 1.2 (already done).
- The `report` subcommand — separate story.
- A `--manifest <path>` flag on `strutsforge verify` for explicit manifest path — deferred.
- Parallel tier execution — sequential order only, always.
- CI golden-diff integration — Story 5.3.

## Tasks / Subtasks

### Task 1 — Add `failed_artifacts` field to `EngineRun` model (AC: 2)

**File:** `strutsforge/src/strutsforge/state/models.py`

The `EngineRun` model currently has `error_detail: str | None` (a human-readable summary string) but no machine-readable list of which artifacts caused the failure. Add `failed_artifacts` as a proper field so tier failures can be fully attributed in the manifest.

Add one field to `EngineRun`. **Replace** the existing `EngineRun` class with:

```python
class EngineRun(BaseModel):
    run_id: str
    stage: str
    cluster_id: str | None = None
    started_at: str
    completed_at: str | None = None
    success: bool = False
    exit_code: int | None = None
    changed_files: list[str] = Field(default_factory=list)
    error_detail: str | None = None
    failed_artifacts: list[str] = Field(default_factory=list)  # NEW — Story 5.2
```

All existing callers that construct `EngineRun(...)` without `failed_artifacts` continue to work because the field defaults to `[]`.

### Task 2 — Add `failed_artifacts` column to `engine_runs` table; update `record_engine_run` (AC: 2)

**File:** `strutsforge/src/strutsforge/state/manifest.py`

**2a.** Replace `_CREATE_ENGINE_RUNS_TABLE` with the version that includes the new column:

```python
_CREATE_ENGINE_RUNS_TABLE = """
CREATE TABLE IF NOT EXISTS engine_runs (
    run_id           TEXT PRIMARY KEY,
    stage            TEXT NOT NULL,
    cluster_id       TEXT,
    started_at       TEXT NOT NULL,
    completed_at     TEXT,
    success          INTEGER NOT NULL DEFAULT 0,
    exit_code        INTEGER,
    changed_files    TEXT NOT NULL DEFAULT '[]',
    error_detail     TEXT,
    failed_artifacts TEXT NOT NULL DEFAULT '[]'
);
"""
```

**2b.** Replace `record_engine_run` with the version that persists the new field:

```python
def record_engine_run(conn: sqlite3.Connection, run: EngineRun) -> None:
    with conn:
        conn.execute(
            "INSERT INTO engine_runs "
            "(run_id, stage, cluster_id, started_at, completed_at, success, exit_code, "
            "changed_files, error_detail, failed_artifacts) "
            "VALUES (?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(run_id) DO UPDATE SET "
            "stage=excluded.stage, cluster_id=excluded.cluster_id, "
            "completed_at=excluded.completed_at, success=excluded.success, "
            "exit_code=excluded.exit_code, changed_files=excluded.changed_files, "
            "error_detail=excluded.error_detail, "
            "failed_artifacts=excluded.failed_artifacts",
            (
                run.run_id,
                run.stage,
                run.cluster_id,
                run.started_at,
                run.completed_at,
                1 if run.success else 0,
                run.exit_code,
                json.dumps(run.changed_files),
                run.error_detail,
                json.dumps(run.failed_artifacts),
            ),
        )
```

**2c.** Add a forward-migration guard inside `init_db` so that any existing database that was created before this story (which lacks the `failed_artifacts` column) gets it added automatically. Insert the guard **after** the four `conn.execute(CREATE TABLE ...)` calls and **before** `conn.commit()`:

```python
def init_db(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(_CREATE_ARTIFACTS_TABLE)
    conn.execute(_CREATE_CLUSTERS_TABLE)
    conn.execute(_CREATE_ENGINE_RUNS_TABLE)
    conn.execute(_CREATE_GAPS_TABLE)
    # Forward-migration: add failed_artifacts column when opening a pre-5.2 database
    _existing = {row[1] for row in conn.execute("PRAGMA table_info(engine_runs)").fetchall()}
    if "failed_artifacts" not in _existing:
        conn.execute(
            "ALTER TABLE engine_runs ADD COLUMN failed_artifacts TEXT NOT NULL DEFAULT '[]'"
        )
    conn.commit()
    return conn
```

### Task 3 — Replace `pipeline/stages/verify.py` with full T0→T1→T2→T3 chain (AC: 2, 4)

**File:** `strutsforge/src/strutsforge/pipeline/stages/verify.py`

**Replace the entire file** with the following. The key changes from Story 1.9's version:
- `run_verify` now accepts optional `verify_tiers` and `conn` parameters (backward-compatible defaults).
- It iterates the ordered tier list, calling each requested tier function in order.
- It records each result to the manifest if `conn` is provided (via the private `_record_tier` helper).
- It stops and returns on the **first failing tier**.
- T3 (`verify_characterization`) is imported lazily inside `run_verify` to keep this module importable before Story 5.1 lands (see Dev Notes).

```python
"""Verify stage: full T0→T1→T2→T3 tier chain (Stories 1.9, 2.3, 5.2).

``run_verify()`` is the pipeline integration point. It runs the requested tiers
in fixed order (T0 compile → T1 boot → T2 JSP render → T3 characterization),
stops at the first failure, records each result to the manifest (when a
connection is supplied), and returns the final VerifyResult — the first failing
tier's result, or the last passing tier's result when all requested tiers pass.
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from strutsforge.logging import JsonLinesLogger
from strutsforge.state.manifest import record_engine_run
from strutsforge.state.models import EngineRun
from strutsforge.verify.tiers import VerifyResult, verify_compile

# Canonical tier execution order — never reorder.
_TIER_ORDER: list[str] = ["T0", "T1", "T2", "T3"]


def run_verify(
    output_dir: Path,
    log: JsonLinesLogger,
    verify_tiers: list[str] | None = None,
    conn: sqlite3.Connection | None = None,
) -> VerifyResult:
    """Execute the requested verification tiers in canonical order.

    Args:
        output_dir:    Root of the migrated Spring Boot project.
        log:           Structured JSON-lines logger.
        verify_tiers:  Which tiers to run, e.g. ["T0", "T1"].  Defaults to all
                       four tiers when None.  Unknown tier names are silently
                       ignored so callers do not need to track which tiers exist.
        conn:          Open SQLite connection for recording tier results to the
                       manifest.  When None the results are not persisted
                       (standalone CLI path or unit tests that don't need it).

    Returns:
        The VerifyResult of the first failing tier (if any tier fails), or the
        VerifyResult of the last requested tier when all pass.  If no tiers were
        requested, returns a synthetic success result with tier="none".
    """
    # Lazy imports so this module stays importable even if 2.3 / 5.1 are not yet
    # on-disk (e.g. when running only T0 in an isolated unit test).
    from strutsforge.verify.characterization import verify_characterization  # Story 5.1
    from strutsforge.verify.tiers import verify_boot, verify_jsp_render  # Story 2.3

    if verify_tiers is None:
        verify_tiers = list(_TIER_ORDER)

    tier_funcs = {
        "T0": verify_compile,
        "T1": verify_boot,
        "T2": verify_jsp_render,
        "T3": verify_characterization,
    }

    last_result: VerifyResult | None = None

    for tier_name in _TIER_ORDER:
        if tier_name not in verify_tiers:
            continue

        tier_fn = tier_funcs[tier_name]
        started_at = datetime.now(timezone.utc).isoformat()
        result = tier_fn(output_dir, log)
        completed_at = datetime.now(timezone.utc).isoformat()
        last_result = result

        if conn is not None:
            _record_tier(conn, result, started_at, completed_at)

        if not result.success:
            log.error(
                "verify_tier_failed",
                tier=tier_name,
                exit_code=result.exit_code,
                failed_artifacts_count=len(result.failed_artifacts),
            )
            return result  # Stop — do NOT execute subsequent tiers

        log.info("verify_tier_passed", tier=tier_name)

    if last_result is None:
        # No tiers were requested (empty verify_tiers list)
        return VerifyResult(
            tier="none",
            success=True,
            exit_code=0,
            stdout="no tiers requested",
            stderr="",
        )
    return last_result


def _record_tier(
    conn: sqlite3.Connection,
    result: VerifyResult,
    started_at: str,
    completed_at: str,
) -> None:
    """Write a single VerifyResult to the engine_runs manifest table.

    The ``stage`` column holds the tier name ("T0", "T1", "T2", or "T3").
    The ``failed_artifacts`` column holds the JSON-serialised list from
    ``VerifyResult.failed_artifacts``.
    """
    run = EngineRun(
        run_id=f"verify-{result.tier.lower()}-{uuid.uuid4().hex[:8]}",
        stage=result.tier,
        started_at=started_at,
        completed_at=completed_at,
        success=result.success,
        exit_code=result.exit_code,
        failed_artifacts=result.failed_artifacts,
        error_detail=(
            f"{result.tier} failed: {len(result.failed_artifacts)} artifact(s)"
            if not result.success
            else None
        ),
    )
    record_engine_run(conn, run)
```

### Task 4 — Update `pipeline/runner.py`: include T3 in default tiers; pass `conn` and `verify_tiers` (AC: 4)

**File:** `strutsforge/src/strutsforge/pipeline/runner.py`

Two surgical changes only — do NOT rewrite anything else:

**4a.** Update the default `verify_tiers` in `__init__` (currently line ~49) to include T3:

```python
# OLD (Story 2.3):
self.verify_tiers = verify_tiers if verify_tiers is not None else ["T0", "T1", "T2"]

# NEW (Story 5.2):
self.verify_tiers = verify_tiers if verify_tiers is not None else ["T0", "T1", "T2", "T3"]
```

**4b.** Update the verify call in `_run()` (currently line ~143, comment says "T1/T2 wired in Story 2.3") to pass `conn` and `verify_tiers`:

```python
# OLD:
# 7. Verify (T0 compile in v1; T1/T2 wired in Story 2.3)
verify_result = run_verify(self.output_dir, self.log)

# NEW:
# 7. Verify T0→T1→T2→T3 (Story 5.2: full tier chain with manifest attribution)
verify_result = run_verify(
    self.output_dir,
    self.log,
    verify_tiers=self.verify_tiers,
    conn=conn,
)
```

`conn` is already in scope in `_run()` (opened at the top of `run()`). The exit-code logic that follows (`if any_failed: ...`, `if not verify_result.success: ...`) is unchanged.

### Task 5 — Replace the `verify` command in `cli.py` (AC: 1, 2, 3)

**File:** `strutsforge/src/strutsforge/cli.py`

**Replace** the current `verify` function (currently lines ~205–218) **entirely** with the version below. The module-level imports at the top of `cli.py` are unchanged — `run_doctor` is already imported there.

```python
@app.command()
def verify(
    path: str = typer.Argument(..., help="Migrated project directory to verify."),
    tier: str = typer.Option(
        "all",
        "--tier",
        "-t",
        help="Tier to run: t0, t1, t2, t3, all. Default: all (includes doctor preflight).",
    ),
) -> None:
    """Run the full tiered verification gate.

    Default (--tier all): doctor preflight → T0 compile → T1 boot →
    T2 JSP render → T3 characterization, stopping at the first failure.

    Pass --tier t0|t1|t2|t3 to run a single tier in isolation (no doctor
    preflight, no chaining).

    Exit codes: 0=all tiers passed, 1=tier failure, 2=toolchain/port error,
    3=bad --tier value.
    """
    from pathlib import Path as _Path

    from .verify.characterization import verify_characterization
    from .verify.tiers import verify_boot, verify_compile, verify_jsp_render

    project_dir = _Path(path)

    _valid = {"all", "t0", "t1", "t2", "t3"}
    if tier not in _valid:
        typer.echo(
            f"Error: --tier must be one of {sorted(_valid)!r}, got {tier!r}.",
            err=True,
        )
        raise typer.Exit(code=int(ExitCode.USAGE_ERROR))

    run_t0 = tier in ("all", "t0")
    run_t1 = tier in ("all", "t1")
    run_t2 = tier in ("all", "t2")
    run_t3 = tier in ("all", "t3")

    # Doctor preflight — only when running the full ladder (--tier all).
    # Skipped for single-tier runs so engineers can probe a tier in isolation
    # even when the toolchain is partially broken.
    if tier == "all":
        doctor_code = run_doctor(_log)
        if doctor_code != int(ExitCode.SUCCESS):
            typer.echo(
                "[PREFLIGHT FAIL] Toolchain check failed — run `strutsforge doctor` for details.",
                err=False,
            )
            raise typer.Exit(code=int(ExitCode.TOOLCHAIN_ERROR))

    if run_t0:
        r = verify_compile(project_dir, _log)
        if not r.success:
            for artifact in r.failed_artifacts:
                typer.echo(f"[T0 FAIL] {artifact}", err=False)
            if not r.failed_artifacts:
                typer.echo("[T0 FAIL] Compilation failed — no artifact details available.", err=False)
            raise typer.Exit(code=int(ExitCode.GAPS_OR_VERIFY_FAILED))
        typer.echo("[T0 PASS] Compile gate passed.")

    if run_t1:
        r = verify_boot(project_dir, _log)
        if not r.success:
            # Port conflict is a toolchain/environment problem (exit 2), NOT a
            # migration failure (exit 1).  verify_boot sets exit_code=2 for port
            # conflicts; all other T1 failures map to exit 1.
            _exit = (
                int(ExitCode.TOOLCHAIN_ERROR)
                if r.exit_code == int(ExitCode.TOOLCHAIN_ERROR)
                else int(ExitCode.GAPS_OR_VERIFY_FAILED)
            )
            for artifact in r.failed_artifacts:
                typer.echo(f"[T1 FAIL] {artifact}", err=False)
            if not r.failed_artifacts:
                detail = r.stderr[:200].replace("\n", " ") if r.stderr else "boot timed out"
                typer.echo(f"[T1 FAIL] Boot failed: {detail}", err=False)
            raise typer.Exit(code=_exit)
        typer.echo("[T1 PASS] Boot smoke passed.")

    if run_t2:
        r = verify_jsp_render(project_dir, _log)
        if not r.success:
            for artifact in r.failed_artifacts:
                typer.echo(f"[T2 FAIL] {artifact}", err=False)
            if not r.failed_artifacts:
                typer.echo("[T2 FAIL] JSP render check failed.", err=False)
            raise typer.Exit(code=int(ExitCode.GAPS_OR_VERIFY_FAILED))
        typer.echo("[T2 PASS] JSP render gate passed.")

    if run_t3:
        r = verify_characterization(project_dir, _log)
        if not r.success:
            for artifact in r.failed_artifacts:
                typer.echo(f"[T3 FAIL] {artifact}", err=False)
            if not r.failed_artifacts:
                typer.echo("[T3 FAIL] Characterization replay failed.", err=False)
            raise typer.Exit(code=int(ExitCode.GAPS_OR_VERIFY_FAILED))
        typer.echo("[T3 PASS] Characterization gate passed.")

    tiers_run = [
        name
        for name, active in [("T0", run_t0), ("T1", run_t1), ("T2", run_t2), ("T3", run_t3)]
        if active
    ]
    typer.echo(f"All {len(tiers_run)} verification tier(s) passed: {', '.join(tiers_run)}")
    raise typer.Exit(code=int(ExitCode.SUCCESS))
```

No other lines in `cli.py` need changing. The `from .doctor import run_doctor` module-level import already exists and must not be removed.

### Task 6 — Update `tests/test_verify.py`: add pipeline-stage integration tests (AC: 2, 4)

**File:** `strutsforge/tests/test_verify.py`

**Preserve** all existing Story 1.9 tests (`test_verify_compile_*`, `test_verify_result_dataclass_defaults`). Add the following imports and test cases at the end of the file.

**Add to the imports block at the top of the file:**

```python
from unittest.mock import MagicMock, call, patch

from strutsforge.pipeline.stages.verify import run_verify
from strutsforge.state.manifest import init_db
```

**Add these test functions:**

```python
# ---------------------------------------------------------------------------
# Story 5.2 — run_verify() full tier chain (pipeline/stages/verify.py)
# ---------------------------------------------------------------------------

def _ok(tier: str) -> VerifyResult:
    """Convenience: a passing VerifyResult for the given tier."""
    return VerifyResult(tier=tier, success=True, exit_code=0, stdout="", stderr="")


def _fail(tier: str, artifacts: list[str] | None = None, exit_code: int = 1) -> VerifyResult:
    """Convenience: a failing VerifyResult for the given tier."""
    return VerifyResult(
        tier=tier,
        success=False,
        exit_code=exit_code,
        stdout="",
        stderr="",
        failed_artifacts=artifacts or [],
    )


def test_run_verify_all_four_tiers_pass_returns_t3_result(tmp_path: Path) -> None:
    """When T0→T3 all pass, run_verify returns the T3 result (last tier)."""
    with patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=_ok("T2")), \
         patch("strutsforge.verify.characterization.verify_characterization", return_value=_ok("T3")):
        result = run_verify(tmp_path, _log)

    assert result.success is True
    assert result.tier == "T3"


def test_run_verify_t0_failure_stops_chain(tmp_path: Path) -> None:
    """When T0 fails, T1/T2/T3 must NOT be called."""
    t1_mock = MagicMock(return_value=_ok("T1"))
    t2_mock = MagicMock(return_value=_ok("T2"))
    t3_mock = MagicMock(return_value=_ok("T3"))

    with patch("strutsforge.verify.tiers.verify_compile",
               return_value=_fail("T0", ["LoginAction.java:10: error"])), \
         patch("strutsforge.verify.tiers.verify_boot", t1_mock), \
         patch("strutsforge.verify.tiers.verify_jsp_render", t2_mock), \
         patch("strutsforge.verify.characterization.verify_characterization", t3_mock):
        result = run_verify(tmp_path, _log)

    assert result.success is False
    assert result.tier == "T0"
    assert result.failed_artifacts == ["LoginAction.java:10: error"]
    t1_mock.assert_not_called()
    t2_mock.assert_not_called()
    t3_mock.assert_not_called()


def test_run_verify_t1_failure_stops_t2_and_t3(tmp_path: Path) -> None:
    """When T1 fails, T2 and T3 must NOT run."""
    t2_mock = MagicMock(return_value=_ok("T2"))
    t3_mock = MagicMock(return_value=_ok("T3"))

    with patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_fail("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", t2_mock), \
         patch("strutsforge.verify.characterization.verify_characterization", t3_mock):
        result = run_verify(tmp_path, _log)

    assert result.success is False
    assert result.tier == "T1"
    t2_mock.assert_not_called()
    t3_mock.assert_not_called()


def test_run_verify_t2_failure_stops_t3(tmp_path: Path) -> None:
    """When T2 fails, T3 must NOT run."""
    t3_mock = MagicMock(return_value=_ok("T3"))

    with patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render",
               return_value=_fail("T2", ["WEB-INF/views/login.jsp — JspException"])), \
         patch("strutsforge.verify.characterization.verify_characterization", t3_mock):
        result = run_verify(tmp_path, _log)

    assert result.success is False
    assert result.tier == "T2"
    t3_mock.assert_not_called()


def test_run_verify_verify_tiers_subset_skips_others(tmp_path: Path) -> None:
    """verify_tiers=['T0'] means only T0 runs; T1/T2/T3 are never called."""
    t1_mock = MagicMock()

    with patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", t1_mock), \
         patch("strutsforge.verify.tiers.verify_jsp_render"), \
         patch("strutsforge.verify.characterization.verify_characterization"):
        result = run_verify(tmp_path, _log, verify_tiers=["T0"])

    assert result.success is True
    assert result.tier == "T0"
    t1_mock.assert_not_called()


def test_run_verify_records_all_passing_tiers_to_manifest(tmp_path: Path) -> None:
    """When conn is provided and all tiers pass, all four stages appear in engine_runs."""
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)

    with patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=_ok("T2")), \
         patch("strutsforge.verify.characterization.verify_characterization",
               return_value=_ok("T3")):
        run_verify(tmp_path, _log, conn=conn)

    rows = conn.execute(
        "SELECT stage, success FROM engine_runs ORDER BY stage"
    ).fetchall()
    conn.close()

    stages = {row[0] for row in rows}
    assert stages == {"T0", "T1", "T2", "T3"}
    assert all(row[1] == 1 for row in rows)  # all success=1


def test_run_verify_records_failed_artifacts_in_manifest(tmp_path: Path) -> None:
    """failed_artifacts from a failing tier are stored as JSON in engine_runs.failed_artifacts."""
    import json

    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)

    fail = _fail("T0", ["com/example/LoginAction.java:10: ';' expected"])

    with patch("strutsforge.verify.tiers.verify_compile", return_value=fail), \
         patch("strutsforge.verify.tiers.verify_boot"), \
         patch("strutsforge.verify.tiers.verify_jsp_render"), \
         patch("strutsforge.verify.characterization.verify_characterization"):
        run_verify(tmp_path, _log, verify_tiers=["T0"], conn=conn)

    row = conn.execute(
        "SELECT failed_artifacts, success FROM engine_runs WHERE stage='T0'"
    ).fetchone()
    conn.close()

    assert row is not None
    assert row[1] == 0  # success = false
    artifacts = json.loads(row[0])
    assert "com/example/LoginAction.java:10: ';' expected" in artifacts


def test_run_verify_only_records_executed_tiers(tmp_path: Path) -> None:
    """When T0 fails, only T0 is recorded — T1/T2/T3 rows must NOT appear."""
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)

    with patch("strutsforge.verify.tiers.verify_compile", return_value=_fail("T0")), \
         patch("strutsforge.verify.tiers.verify_boot"), \
         patch("strutsforge.verify.tiers.verify_jsp_render"), \
         patch("strutsforge.verify.characterization.verify_characterization"):
        run_verify(tmp_path, _log, conn=conn)

    count = conn.execute("SELECT COUNT(*) FROM engine_runs").fetchone()[0]
    conn.close()
    assert count == 1  # only T0 recorded


def test_run_verify_conn_none_does_not_raise(tmp_path: Path) -> None:
    """conn=None (the default) must not raise even when all tiers pass."""
    with patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=_ok("T2")), \
         patch("strutsforge.verify.characterization.verify_characterization",
               return_value=_ok("T3")):
        result = run_verify(tmp_path, _log)  # conn defaults to None
    assert result.success is True


def test_run_verify_empty_tier_list_returns_synthetic_success(tmp_path: Path) -> None:
    """verify_tiers=[] means no tiers run; a synthetic success result is returned."""
    result = run_verify(tmp_path, _log, verify_tiers=[])
    assert result.success is True
    assert result.tier == "none"
```

### Task 7 — Update `tests/test_cli.py`: update three existing tests and add eight new ones (AC: 1, 2, 3)

**File:** `strutsforge/tests/test_cli.py`

**7a. UPDATE three existing Story 1.9 verify tests** (they were written before Story 2.3 changed the CLI format and before Story 5.2 adds doctor preflight). Find and REPLACE the following three functions:

```python
# REPLACE this existing function:
# def test_verify_cli_exits_one_on_compile_failure(tmp_path: Path) -> None:

def test_verify_cli_exits_one_on_compile_failure(tmp_path) -> None:
    """verify must exit 1 (GAPS_OR_VERIFY_FAILED) when T0 compile fails."""
    from strutsforge.verify.tiers import VerifyResult
    fail_result = VerifyResult(
        tier="T0", success=False, exit_code=1, stdout="", stderr="",
        failed_artifacts=["com/example/LoginAction.java:10: error: ';' expected"],
    )
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=fail_result):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == ExitCode.GAPS_OR_VERIFY_FAILED


# REPLACE this existing function:
# def test_verify_cli_prints_failed_artifacts_on_failure(tmp_path: Path) -> None:

def test_verify_cli_prints_failed_artifacts_on_t0_failure(tmp_path) -> None:
    """verify prints '[T0 FAIL] <artifact>' for each failed artifact on T0 failure."""
    from strutsforge.verify.tiers import VerifyResult
    fail_result = VerifyResult(
        tier="T0", success=False, exit_code=1, stdout="", stderr="",
        failed_artifacts=["com/example/LoginAction.java:10: error",
                          "com/example/LoginForm.java:3: error"],
    )
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=fail_result):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert "[T0 FAIL] com/example/LoginAction.java:10: error" in result.output
    assert "[T0 FAIL] com/example/LoginForm.java:3: error" in result.output


# REPLACE this existing function:
# def test_verify_cli_exits_zero_on_compile_success(tmp_path: Path) -> None:

def test_verify_cli_exits_zero_all_tiers_pass(tmp_path) -> None:
    """verify exits 0 only when all requested tiers pass (default = all four)."""
    from strutsforge.verify.tiers import VerifyResult
    _ok = lambda tier: VerifyResult(tier=tier, success=True, exit_code=0, stdout="", stderr="")
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=_ok("T2")), \
         patch("strutsforge.verify.characterization.verify_characterization",
               return_value=_ok("T3")):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == ExitCode.SUCCESS
```

**7b. ADD the following new test functions** (place them in the Story 5.2 section of the file):

```python
# ---------------------------------------------------------------------------
# Story 5.2: verify --tier flag and full ladder behaviour
# ---------------------------------------------------------------------------

def test_verify_cli_tier_t0_skips_doctor_and_other_tiers(tmp_path) -> None:
    """--tier t0: only T0 runs; run_doctor and T1/T2/T3 are never called."""
    from strutsforge.verify.tiers import VerifyResult
    ok_t0 = VerifyResult(tier="T0", success=True, exit_code=0, stdout="", stderr="")
    doctor_mock = MagicMock(return_value=0)
    t1_mock = MagicMock()
    with patch("strutsforge.cli.run_doctor", doctor_mock), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=ok_t0), \
         patch("strutsforge.verify.tiers.verify_boot", t1_mock):
        result = runner.invoke(app, ["verify", str(tmp_path), "--tier", "t0"])
    assert result.exit_code == ExitCode.SUCCESS
    doctor_mock.assert_not_called()
    t1_mock.assert_not_called()
    assert "[T0 PASS]" in result.output


def test_verify_cli_tier_t3_runs_only_characterization(tmp_path) -> None:
    """--tier t3: only T3 runs; compile, boot, and render are never called."""
    from strutsforge.verify.tiers import VerifyResult
    ok_t3 = VerifyResult(tier="T3", success=True, exit_code=0, stdout="", stderr="")
    compile_mock = MagicMock()
    with patch("strutsforge.cli.run_doctor"), \
         patch("strutsforge.verify.tiers.verify_compile", compile_mock), \
         patch("strutsforge.verify.characterization.verify_characterization",
               return_value=ok_t3):
        result = runner.invoke(app, ["verify", str(tmp_path), "--tier", "t3"])
    assert result.exit_code == ExitCode.SUCCESS
    compile_mock.assert_not_called()
    assert "[T3 PASS]" in result.output


def test_verify_cli_doctor_preflight_failure_exits_two(tmp_path) -> None:
    """When doctor preflight fails (--tier all), verify exits 2 (TOOLCHAIN_ERROR)."""
    with patch("strutsforge.cli.run_doctor", return_value=int(ExitCode.TOOLCHAIN_ERROR)):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == ExitCode.TOOLCHAIN_ERROR
    assert "[PREFLIGHT FAIL]" in result.output


def test_verify_cli_doctor_not_called_for_single_tier(tmp_path) -> None:
    """--tier t1 must NOT run the doctor preflight even though t1 is not compile."""
    from strutsforge.verify.tiers import VerifyResult
    ok_t1 = VerifyResult(tier="T1", success=True, exit_code=0, stdout="", stderr="")
    doctor_mock = MagicMock(return_value=0)
    with patch("strutsforge.cli.run_doctor", doctor_mock), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=ok_t1):
        result = runner.invoke(app, ["verify", str(tmp_path), "--tier", "t1"])
    assert result.exit_code == ExitCode.SUCCESS
    doctor_mock.assert_not_called()


def test_verify_cli_t1_port_conflict_exits_two(tmp_path) -> None:
    """T1 failure with exit_code=2 (port conflict) propagates as TOOLCHAIN_ERROR (2)."""
    from strutsforge.verify.tiers import VerifyResult
    t1_port_fail = VerifyResult(
        tier="T1", success=False, exit_code=2, stdout="", stderr="Port 8080 already in use",
    )
    ok_t0 = VerifyResult(tier="T0", success=True, exit_code=0, stdout="", stderr="")
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=ok_t0), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=t1_port_fail):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == ExitCode.TOOLCHAIN_ERROR


def test_verify_cli_t3_failure_exits_one_with_attribution(tmp_path) -> None:
    """T3 characterization failure exits 1 and prints '[T3 FAIL] <fixture>' lines."""
    from strutsforge.verify.tiers import VerifyResult
    _ok = lambda t: VerifyResult(tier=t, success=True, exit_code=0, stdout="", stderr="")
    t3_fail = VerifyResult(
        tier="T3", success=False, exit_code=1, stdout="", stderr="",
        failed_artifacts=["fixture=F001 expected=200 actual=302",
                          "fixture=F002 expected=200 actual=500"],
    )
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=_ok("T2")), \
         patch("strutsforge.verify.characterization.verify_characterization",
               return_value=t3_fail):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == ExitCode.GAPS_OR_VERIFY_FAILED
    assert "[T3 FAIL] fixture=F001 expected=200 actual=302" in result.output
    assert "[T3 FAIL] fixture=F002 expected=200 actual=500" in result.output


def test_verify_cli_t2_failure_stops_t3(tmp_path) -> None:
    """T2 failure stops the chain; T3 must never be called."""
    from strutsforge.verify.tiers import VerifyResult
    _ok = lambda t: VerifyResult(tier=t, success=True, exit_code=0, stdout="", stderr="")
    t2_fail = VerifyResult(
        tier="T2", success=False, exit_code=1, stdout="", stderr="",
        failed_artifacts=["WEB-INF/views/login.jsp — JspException: tag error"],
    )
    t3_mock = MagicMock()
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=t2_fail), \
         patch("strutsforge.verify.characterization.verify_characterization", t3_mock):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == ExitCode.GAPS_OR_VERIFY_FAILED
    assert "[T2 FAIL] WEB-INF/views/login.jsp" in result.output
    t3_mock.assert_not_called()


def test_verify_cli_invalid_tier_exits_usage_error(tmp_path) -> None:
    """An unknown --tier value must exit 3 (USAGE_ERROR) and print an error."""
    result = runner.invoke(app, ["verify", str(tmp_path), "--tier", "t9"])
    assert result.exit_code == ExitCode.USAGE_ERROR


def test_verify_cli_all_tiers_pass_output_contains_all_tier_names(tmp_path) -> None:
    """Success summary line must mention all four tier names."""
    from strutsforge.verify.tiers import VerifyResult
    _ok = lambda t: VerifyResult(tier=t, success=True, exit_code=0, stdout="", stderr="")
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=_ok("T2")), \
         patch("strutsforge.verify.characterization.verify_characterization",
               return_value=_ok("T3")):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == ExitCode.SUCCESS
    for tier in ("T0", "T1", "T2", "T3"):
        assert tier in result.output
```

## Dev Notes

### Prerequisites — what must already be on disk when this story is implemented

This story builds on top of two already-completed stories. Do NOT re-implement anything from them:

| Module | Added by | What it provides |
|--------|----------|-----------------|
| `verify/tiers.py` — `verify_boot()` | Story 2.3 | T1 boot smoke, port-conflict exit-code 2 |
| `verify/tiers.py` — `verify_jsp_render()` | Story 2.3 | T2 JSP render, JspException attribution |
| `config.py` — `APP_BOOT_PORT`, `APP_BOOT_TIMEOUT_SECONDS`, `APP_BOOT_POLL_INTERVAL`, `MAVEN_BOOT_TIMEOUT_SECONDS` | Story 2.3 | Boot timing constants |
| `verify/characterization.py` — `verify_characterization()` | Story 5.1 | T3 fixture replay |

If Story 5.1 is not yet implemented and `verify/characterization.py` does not exist, create a minimal stub so that this story's tests pass:

```python
# strutsforge/src/strutsforge/verify/characterization.py  — temporary stub
"""T3 characterization harness stub (real impl in Story 5.1)."""
from pathlib import Path
from strutsforge.logging import JsonLinesLogger
from strutsforge.verify.tiers import VerifyResult


def verify_characterization(project_dir: Path, log: JsonLinesLogger) -> VerifyResult:
    log.info("verify_T3_skipped", reason="stub — Story 5.1 not yet implemented")
    return VerifyResult(tier="T3", success=True, exit_code=0,
                        stdout="T3 stub", stderr="", failed_artifacts=[])
```

### Tier chain stop-on-failure is non-negotiable (AC 1, architecture D7)

The architecture D7 states the ladder must stop "per tier". This is enforced in BOTH:
1. `pipeline/stages/verify.py` — `run_verify()` returns immediately on the first failing tier.
2. `cli.py` — each `if run_tN:` block calls `raise typer.Exit(...)` on failure before the next block executes.

Never add a "continue on failure" mode — that belongs in a separate `--force` flag (deferred).

### Doctor preflight is only for `--tier all`, not single-tier runs (AC 3)

A migration engineer might run `strutsforge verify ./output --tier t1` to re-test boot after fixing a port conflict. In that case they already know the toolchain is OK. Running doctor first would add ~3 seconds and is not helpful. Single-tier invocations therefore skip the preflight entirely.

For `--tier all` (the default), doctor runs first. If it fails, the exit code is `2` (TOOLCHAIN_ERROR), which is distinguishable in CI from exit code `1` (migration failure).

### Exit code rules — do NOT conflate these (architecture §5)

| Scenario | Exit code |
|----------|-----------|
| All requested tiers passed | 0 |
| T0, T2, or T3 failure | 1 |
| T1 failure (port conflict, i.e. `VerifyResult.exit_code == 2`) | 2 |
| Doctor preflight failure | 2 |
| Unknown `--tier` value | 3 |

The CLI reads `r.exit_code` (not just `r.success`) to distinguish port-conflict from general T1 failure. `verify_boot()` (Story 2.3) sets `exit_code=2` on port conflicts.

### `EngineRun.failed_artifacts` vs `error_detail` — both are kept

`error_detail` (existing) is a human-readable string summary (e.g., `"T1 failed: 3 artifact(s)"`). `failed_artifacts` (new) is the machine-readable JSON list. Both serve different consumers: humans scanning logs vs. tooling querying `engine_runs`.

### Schema migration guard in `init_db`

The `ALTER TABLE engine_runs ADD COLUMN failed_artifacts ...` guard in `init_db` is a one-time migration for any engineer whose `.strutsforge/manifest.sqlite` was created before this story. It uses `PRAGMA table_info(engine_runs)` to check first — safe to call on every `init_db` invocation.

Tests all use fresh `tmp_path` databases (via `init_db(tmp_path / "manifest.sqlite")`), so they always get the full schema from `CREATE TABLE IF NOT EXISTS`. The guard never fires in tests.

### `run_verify` backward compatibility

The new signature `run_verify(output_dir, log, verify_tiers=None, conn=None)` is backward compatible. The existing call in `runner.py` (`run_verify(self.output_dir, self.log)`) continues to compile and run — it just means `verify_tiers=["T0","T1","T2","T3"]` and `conn=None`. Task 4 updates the runner call to pass both new args explicitly.

### Lazy imports in `run_verify` for forward compatibility

`verify_boot`, `verify_jsp_render`, and `verify_characterization` are imported **inside** `run_verify()`, not at module level. This is intentional: it allows the module to be imported (`from strutsforge.pipeline.stages.verify import run_verify`) even when those functions don't yet exist on disk — useful in test isolation or when running only T0 in a fresh checkout. The cost is a tiny per-call overhead (Python caches module objects, so repeated calls pay virtually nothing after the first).

### Existing `test_cli.py` tests that MUST be deleted or replaced (Task 7a)

Three tests from Story 1.9 use the old `[FAIL]` output format (pre-2.3) and only patch `verify_compile`. After Story 5.2 the default `verify` invocation runs all four tiers plus the doctor, so those tests will fail unless updated. Task 7a provides the replacement functions. Delete the originals by name:

- `test_verify_cli_exits_one_on_compile_failure` → replaced
- `test_verify_cli_prints_failed_artifacts_on_failure` → replaced and renamed
- `test_verify_cli_exits_zero_on_compile_success` → replaced and renamed

The `test_run_no_ai_flag_is_accepted` test in `test_cli.py` patches `strutsforge.pipeline.runner.run_verify` at the module level and returns `VerifyResult(tier="T0", success=True, ...)`. This mock still works after Task 3 because `run_verify` still returns `VerifyResult`. No change needed for that test.

### Attribution format for each tier

```
[PREFLIGHT FAIL] Toolchain check failed — run `strutsforge doctor` for details.
[T0 FAIL] com/example/LoginController.java — compilation error (from failed_artifacts)
[T0 PASS] Compile gate passed.
[T1 FAIL] Boot failed: APPLICATION FAILED TO START    (when failed_artifacts is empty)
[T1 FAIL] <artifact string from failed_artifacts>      (when populated)
[T1 PASS] Boot smoke passed.
[T2 FAIL] WEB-INF/views/login.jsp — JspException: ...
[T2 PASS] JSP render gate passed.
[T3 FAIL] fixture=F001 expected=200 actual=302
[T3 PASS] Characterization gate passed.
All 4 verification tier(s) passed: T0, T1, T2, T3
```

The tier prefix is mandatory. Never conflate failures from different tiers into a single message.

### References

- [Source: epics.md §Story 5.2] — user story, AC1, AC2, FR-9 full, D7
- [Source: architecture.md §D7 — Tiered Verification] — "doctor preflight → T0 compile → T1 boot smoke → T2 JSP smoke-render → T3 characterization replay; v1 automates T0–T2; T3 harness is basic"
- [Source: architecture.md §5 Python Orchestrator Conventions] — exit codes 0/1/2/3
- [Source: architecture.md §D9 Pipeline Orchestration] — manifest-driven, idempotent, resumable
- [Source: implementation-artifacts/2-3-boot-smoke-jsp-render-verification-tiers.md §Tasks 4,5,6] — Story 2.3's CLI + runner wiring (prerequisite)
- [Source: strutsforge/src/strutsforge/verify/tiers.py] — `VerifyResult` dataclass, `verify_compile`
- [Source: strutsforge/src/strutsforge/state/models.py] — `EngineRun` model
- [Source: strutsforge/src/strutsforge/state/manifest.py] — `record_engine_run`, `init_db`
- [Source: strutsforge/src/strutsforge/pipeline/runner.py line 49] — `verify_tiers` default
- [Source: strutsforge/src/strutsforge/pipeline/runner.py line 143] — verify call site
- [Source: strutsforge/src/strutsforge/cli.py lines 205–218] — current verify command

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Debug Log References

### Completion Notes List

- Critical fix: `verify_compile` was imported at module level in `pipeline/stages/verify.py`, causing test patches on `strutsforge.verify.tiers.verify_compile` to not intercept the already-bound local reference — real `mvn` was invoked, failing with `FileNotFoundError` (exit_code=-1). Fixed by removing all tier function imports from the module level and moving them lazily inside `run_verify()`, so patches applied during `with patch(...)` blocks are correctly intercepted.
- `run_verify()` returns a synthetic `VerifyResult(tier="none", success=True)` when `verify_tiers=[]` (empty list) to distinguish from `None` (run all).
- Doctor preflight in CLI runs only for `--tier all`, not for single-tier invocations — consistent with the design spec.
- 78 tests pass in `test_verify.py` + `test_cli.py` combined; full suite (556 tests) has zero regressions.

### File List

- `strutsforge/src/strutsforge/state/models.py` — add `failed_artifacts` field to `EngineRun`
- `strutsforge/src/strutsforge/state/manifest.py` — add `failed_artifacts` column, update `record_engine_run`, add migration guard in `init_db`
- `strutsforge/src/strutsforge/pipeline/stages/verify.py` — replace with full T0→T3 chain
- `strutsforge/src/strutsforge/pipeline/runner.py` — update default `verify_tiers` (add T3), pass `conn` + `verify_tiers` to `run_verify`
- `strutsforge/src/strutsforge/cli.py` — replace `verify` command with full ladder + `--tier` + doctor preflight
- `strutsforge/tests/test_verify.py` — add 10 pipeline-stage integration tests
- `strutsforge/tests/test_cli.py` — replace 3 stale tests, add 9 new Story 5.2 tests
