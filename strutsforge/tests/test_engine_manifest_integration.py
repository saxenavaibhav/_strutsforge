"""End-to-end integration tests for the engine → manifest pipeline — Story 1.5.

These tests exercise the full flow:
  run_rewrite (mocked subprocess) → record_engine_run → mark_artifacts_auto_migrated

No real Maven or Git process is invoked; subprocess.run is always mocked.
The SQLite manifest is real (in-memory via tmp_path).
"""

from __future__ import annotations

import io
import json
import subprocess
import uuid
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from strutsforge.engine.maven import MavenResult, run_rewrite
from strutsforge.engine.recipes import build_recipe_jar, get_recipe_jar_path
from strutsforge.logging import JsonLinesLogger
from strutsforge.state.manifest import (
    get_artifact,
    init_db,
    mark_artifacts_auto_migrated,
    record_engine_run,
    upsert_artifact,
)
from strutsforge.state.models import (
    Artifact,
    ArtifactStatus,
    ArtifactType,
    EngineRun,
)


def _logger() -> JsonLinesLogger:
    return JsonLinesLogger(stream=io.StringIO())


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _make_artifact(artifact_id: str, source_file: str) -> Artifact:
    return Artifact(
        artifact_id=artifact_id,
        artifact_type=ArtifactType.ACTION,
        source_file=source_file,
        status=ArtifactStatus.PENDING,
    )


# ---------------------------------------------------------------------------
# Full success pipeline: run_rewrite → record_engine_run → artifact updated
# ---------------------------------------------------------------------------

def test_full_pipeline_success_records_engine_run(tmp_path: Path) -> None:
    """Happy path: engine run recorded in DB with success=True and changed files."""
    conn = init_db(tmp_path / "manifest.sqlite")

    mock_proc = MagicMock(returncode=0, stdout="BUILD SUCCESS", stderr="")
    changed = ["src/LoginAction.java"]

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_proc), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=changed):
        maven_result = run_rewrite(tmp_path / "project", Path("recipes.jar"), _logger())

    run_id = str(uuid.uuid4())
    engine_run = EngineRun(
        run_id=run_id,
        stage="openrewrite",
        started_at=_now(),
        completed_at=_now(),
        success=maven_result.success,
        exit_code=maven_result.exit_code,
        changed_files=maven_result.changed_files,
    )
    record_engine_run(conn, engine_run)

    row = conn.execute(
        "SELECT success, exit_code, changed_files FROM engine_runs WHERE run_id = ?",
        (run_id,),
    ).fetchone()
    assert row is not None
    assert row[0] == 1
    assert row[1] == 0
    assert json.loads(row[2]) == changed
    conn.close()


def test_full_pipeline_failure_records_engine_run(tmp_path: Path) -> None:
    """Failure path: engine run recorded with success=False and exit_code=1."""
    conn = init_db(tmp_path / "manifest.sqlite")

    mock_proc = MagicMock(returncode=1, stdout="", stderr="BUILD FAILED")

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_proc), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        maven_result = run_rewrite(tmp_path / "project", Path("recipes.jar"), _logger())

    run_id = str(uuid.uuid4())
    engine_run = EngineRun(
        run_id=run_id,
        stage="openrewrite",
        started_at=_now(),
        success=maven_result.success,
        exit_code=maven_result.exit_code,
        changed_files=maven_result.changed_files,
        error_detail=maven_result.stderr or None,
    )
    record_engine_run(conn, engine_run)

    row = conn.execute(
        "SELECT success, exit_code, error_detail FROM engine_runs WHERE run_id = ?",
        (run_id,),
    ).fetchone()
    assert row[0] == 0
    assert row[1] == 1
    assert row[2] == "BUILD FAILED"
    conn.close()


def test_full_pipeline_timeout_records_engine_run(tmp_path: Path) -> None:
    """Timeout path: exit_code=-1, error_detail contains timeout information."""
    conn = init_db(tmp_path / "manifest.sqlite")

    with patch(
        "strutsforge.engine.maven.subprocess.run",
        side_effect=subprocess.TimeoutExpired(cmd="mvn", timeout=600),
    ):
        maven_result = run_rewrite(tmp_path / "project", Path("recipes.jar"), _logger())

    run_id = str(uuid.uuid4())
    engine_run = EngineRun(
        run_id=run_id,
        stage="openrewrite",
        started_at=_now(),
        success=maven_result.success,
        exit_code=maven_result.exit_code,
        error_detail=maven_result.error_detail,
    )
    record_engine_run(conn, engine_run)

    row = conn.execute(
        "SELECT success, exit_code, error_detail FROM engine_runs WHERE run_id = ?",
        (run_id,),
    ).fetchone()
    assert row[0] == 0
    assert row[1] == -1
    assert row[2] is not None
    conn.close()


# ---------------------------------------------------------------------------
# Full pipeline: changed_files flow through to artifact status update
# ---------------------------------------------------------------------------

def test_full_pipeline_marks_artifacts_auto_migrated(tmp_path: Path) -> None:
    """After run_rewrite, artifacts matching changed_files are updated to auto-migrated."""
    conn = init_db(tmp_path / "manifest.sqlite")

    # Insert two pending artifacts
    art1 = _make_artifact("ACTION:src/LoginAction.java", "src/LoginAction.java")
    art2 = _make_artifact("FORM:src/LoginForm.java", "src/LoginForm.java")
    upsert_artifact(conn, art1)
    upsert_artifact(conn, art2)

    changed = ["src/LoginAction.java"]  # only one file changed
    mock_proc = MagicMock(returncode=0, stdout="BUILD SUCCESS", stderr="")

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_proc), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=changed):
        maven_result = run_rewrite(tmp_path / "project", Path("recipes.jar"), _logger())

    # Record the engine run
    engine_run = EngineRun(
        run_id=str(uuid.uuid4()),
        stage="openrewrite",
        started_at=_now(),
        completed_at=_now(),
        success=maven_result.success,
        exit_code=maven_result.exit_code,
        changed_files=maven_result.changed_files,
    )
    record_engine_run(conn, engine_run)

    # Update artifact statuses
    mark_artifacts_auto_migrated(conn, maven_result.changed_files)

    # LoginAction.java was changed → auto-migrated
    stored1 = get_artifact(conn, art1.artifact_id)
    assert stored1 is not None
    assert stored1.status == ArtifactStatus.AUTO_MIGRATED

    # LoginForm.java was NOT changed → still pending
    stored2 = get_artifact(conn, art2.artifact_id)
    assert stored2 is not None
    assert stored2.status == ArtifactStatus.PENDING

    conn.close()


def test_full_pipeline_multiple_artifacts_auto_migrated(tmp_path: Path) -> None:
    """All matching artifacts in a batch are updated in one mark_artifacts_auto_migrated call."""
    conn = init_db(tmp_path / "manifest.sqlite")

    sources = [f"src/Action{i}.java" for i in range(4)]
    for i, src in enumerate(sources):
        upsert_artifact(conn, _make_artifact(f"ACTION:{src}", src))

    # Simulate only the first 3 being changed
    changed = sources[:3]

    mark_artifacts_auto_migrated(conn, changed)

    for i, src in enumerate(sources):
        stored = get_artifact(conn, f"ACTION:{src}")
        expected = ArtifactStatus.AUTO_MIGRATED if i < 3 else ArtifactStatus.PENDING
        assert stored.status == expected, f"{src}: expected {expected}, got {stored.status}"

    conn.close()


# ---------------------------------------------------------------------------
# Record two sequential runs for the same stage (compile after openrewrite)
# ---------------------------------------------------------------------------

def test_pipeline_openrewrite_then_compile_both_recorded(tmp_path: Path) -> None:
    """Two distinct engine runs (openrewrite + compile) are recorded independently."""
    conn = init_db(tmp_path / "manifest.sqlite")

    rewrite_run = EngineRun(
        run_id="run-rewrite-1",
        stage="openrewrite",
        started_at=_now(),
        completed_at=_now(),
        success=True,
        exit_code=0,
        changed_files=["src/Foo.java"],
    )
    compile_run = EngineRun(
        run_id="run-compile-1",
        stage="compile",
        started_at=_now(),
        completed_at=_now(),
        success=True,
        exit_code=0,
    )

    record_engine_run(conn, rewrite_run)
    record_engine_run(conn, compile_run)

    all_runs = conn.execute("SELECT run_id, stage FROM engine_runs ORDER BY run_id").fetchall()
    assert len(all_runs) == 2

    run_map = {r[0]: r[1] for r in all_runs}
    assert run_map["run-rewrite-1"] == "openrewrite"
    assert run_map["run-compile-1"] == "compile"

    conn.close()


# ---------------------------------------------------------------------------
# Idempotent re-run: same run_id replaces the previous record
# ---------------------------------------------------------------------------

def test_pipeline_rerun_same_id_updates_record(tmp_path: Path) -> None:
    """Re-recording the same run_id (e.g. after retry) overwrites the old record."""
    conn = init_db(tmp_path / "manifest.sqlite")

    run_id = "run-retry-001"

    first_attempt = EngineRun(
        run_id=run_id,
        stage="openrewrite",
        started_at=_now(),
        success=False,
        exit_code=1,
    )
    record_engine_run(conn, first_attempt)

    second_attempt = EngineRun(
        run_id=run_id,
        stage="openrewrite",
        started_at=_now(),
        completed_at=_now(),
        success=True,
        exit_code=0,
    )
    record_engine_run(conn, second_attempt)

    count = conn.execute(
        "SELECT COUNT(*) FROM engine_runs WHERE run_id = ?", (run_id,)
    ).fetchone()[0]
    assert count == 1

    row = conn.execute(
        "SELECT success, exit_code FROM engine_runs WHERE run_id = ?", (run_id,)
    ).fetchone()
    assert row[0] == 1
    assert row[1] == 0

    conn.close()


# ---------------------------------------------------------------------------
# JAR discovery integration: get_recipe_jar_path feeds into run_rewrite call
# ---------------------------------------------------------------------------

def test_recipe_jar_path_used_in_run_rewrite_invocation(tmp_path: Path) -> None:
    """get_recipe_jar_path locates the JAR, and run_rewrite accepts it without error."""
    # Create the JAR in the expected Gradle output location
    libs_dir = tmp_path / "recipes" / "build" / "libs"
    libs_dir.mkdir(parents=True)
    jar = libs_dir / "strutsforge-recipes-0.1.0-SNAPSHOT.jar"
    jar.write_bytes(b"fake jar")

    discovered_jar = get_recipe_jar_path(tmp_path / "recipes")
    assert discovered_jar == jar

    mock_proc = MagicMock(returncode=0, stdout="BUILD SUCCESS", stderr="")
    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_proc), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        result = run_rewrite(tmp_path / "target-project", discovered_jar, _logger())

    assert result.success is True
