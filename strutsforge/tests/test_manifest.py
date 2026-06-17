"""Tests for the SQLite manifest (state/manifest.py) — Story 1.3 + 1.5."""

from __future__ import annotations

import json
import sqlite3

import pytest

from strutsforge.state.manifest import (
    count_artifacts_by_status,
    count_by_type,
    count_scanned_files,
    get_artifact,
    get_cluster,
    init_db,
    list_artifacts,
    list_clusters,
    list_failed_engine_runs,
    list_scanned_files,
    mark_artifacts_auto_migrated,
    record_engine_run,
    record_scanned_file,
    reset_manifest,
    update_artifact_cluster,
    update_artifact_status,
    upsert_artifact,
    upsert_cluster,
)
from strutsforge.state.models import (
    Artifact,
    ArtifactStatus,
    ArtifactType,
    Cluster,
    ClusterStatus,
    EngineRun,
    FeatureVariant,
)


def _make_artifact(
    artifact_id: str = "ACTION:src/MyAction.java",
    artifact_type: ArtifactType = ArtifactType.ACTION,
    source_file: str = "src/MyAction.java",
    status: ArtifactStatus = ArtifactStatus.PENDING,
    feature_variants: list[FeatureVariant] | None = None,
) -> Artifact:
    return Artifact(
        artifact_id=artifact_id,
        artifact_type=artifact_type,
        source_file=source_file,
        status=status,
        feature_variants=feature_variants or [],
    )


# ---------------------------------------------------------------------------
# init_db
# ---------------------------------------------------------------------------

def test_init_db_creates_file(tmp_path) -> None:
    db = tmp_path / "test.sqlite"
    conn = init_db(db)
    assert db.exists()
    conn.close()


def test_init_db_creates_artifacts_table(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='artifacts'"
    ).fetchone()
    assert row is not None
    conn.close()


def test_init_db_idempotent(tmp_path) -> None:
    db = tmp_path / "m.sqlite"
    conn1 = init_db(db)
    conn1.close()
    conn2 = init_db(db)
    conn2.close()


# ---------------------------------------------------------------------------
# upsert_artifact / get_artifact round-trip
# ---------------------------------------------------------------------------

def test_upsert_then_get_round_trip(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    art = _make_artifact()
    upsert_artifact(conn, art)
    stored = get_artifact(conn, art.artifact_id)
    assert stored is not None
    assert stored.artifact_id == art.artifact_id
    assert stored.artifact_type == art.artifact_type
    assert stored.source_file == art.source_file
    assert stored.status == art.status
    assert stored.feature_variants == art.feature_variants
    conn.close()


def test_upsert_with_feature_variants(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    art = _make_artifact(
        artifact_id="DISPATCH_ACTION:src/SearchAction.java",
        artifact_type=ArtifactType.DISPATCH_ACTION,
        source_file="src/SearchAction.java",
        feature_variants=[FeatureVariant.DISPATCH_ACTION, FeatureVariant.REQUEST_PROCESSOR],
    )
    upsert_artifact(conn, art)
    stored = get_artifact(conn, art.artifact_id)
    assert stored is not None
    assert stored.feature_variants == [FeatureVariant.DISPATCH_ACTION, FeatureVariant.REQUEST_PROCESSOR]
    conn.close()


def test_get_artifact_returns_none_for_missing(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    result = get_artifact(conn, "ACTION:nonexistent.java")
    assert result is None
    conn.close()


# ---------------------------------------------------------------------------
# Idempotent upsert
# ---------------------------------------------------------------------------

def test_idempotent_upsert_replaces_not_appends(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    art = _make_artifact()
    upsert_artifact(conn, art)

    updated = _make_artifact(status=ArtifactStatus.AUTO_MIGRATED)
    upsert_artifact(conn, updated)

    stored = get_artifact(conn, art.artifact_id)
    assert stored is not None
    assert stored.status == ArtifactStatus.AUTO_MIGRATED
    # Must be exactly 1 row — no duplicate
    assert count_by_type(conn) == {"ACTION": 1}
    conn.close()


def test_idempotent_upsert_preserves_pending_when_not_updated(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    art = _make_artifact()
    upsert_artifact(conn, art)
    upsert_artifact(conn, art)  # same data twice

    all_arts = list_artifacts(conn)
    assert len(all_arts) == 1
    conn.close()


# ---------------------------------------------------------------------------
# count_by_type
# ---------------------------------------------------------------------------

def test_count_by_type_empty(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    assert count_by_type(conn) == {}
    conn.close()


def test_count_by_type_multiple(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    upsert_artifact(conn, _make_artifact("ACTION:A1.java", ArtifactType.ACTION, "A1.java"))
    upsert_artifact(conn, _make_artifact("ACTION:A2.java", ArtifactType.ACTION, "A2.java"))
    upsert_artifact(conn, _make_artifact("FORM:F1.java", ArtifactType.FORM, "F1.java"))
    upsert_artifact(conn, _make_artifact("JSP_TAG:index.jsp", ArtifactType.JSP_TAG, "index.jsp"))

    counts = count_by_type(conn)
    assert counts["ACTION"] == 2
    assert counts["FORM"] == 1
    assert counts["JSP_TAG"] == 1
    conn.close()


# ---------------------------------------------------------------------------
# list_artifacts with filters
# ---------------------------------------------------------------------------

def test_list_artifacts_no_filter(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    upsert_artifact(conn, _make_artifact("ACTION:A.java", ArtifactType.ACTION, "A.java"))
    upsert_artifact(conn, _make_artifact("FORM:F.java", ArtifactType.FORM, "F.java"))
    assert len(list_artifacts(conn)) == 2
    conn.close()


def test_list_artifacts_filter_by_type(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    upsert_artifact(conn, _make_artifact("ACTION:A.java", ArtifactType.ACTION, "A.java"))
    upsert_artifact(conn, _make_artifact("FORM:F.java", ArtifactType.FORM, "F.java"))
    actions = list_artifacts(conn, artifact_type=ArtifactType.ACTION)
    assert len(actions) == 1
    assert actions[0].artifact_type == ArtifactType.ACTION
    conn.close()


def test_list_artifacts_filter_by_status(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    upsert_artifact(conn, _make_artifact("ACTION:A.java", status=ArtifactStatus.PENDING))
    upsert_artifact(conn, _make_artifact("FORM:F.java", ArtifactType.FORM, "F.java", ArtifactStatus.RESOLVED))
    pending = list_artifacts(conn, status=ArtifactStatus.PENDING)
    assert len(pending) == 1
    conn.close()


# ---------------------------------------------------------------------------
# Atomic write — rollback on error
# ---------------------------------------------------------------------------

def test_upsert_rollback_on_exception(tmp_path) -> None:
    """Verify the `with conn:` pattern rolls back the whole transaction on exception."""
    conn = init_db(tmp_path / "m.sqlite")

    # Manually begin a transaction, insert a row, then raise to force rollback.
    try:
        with conn:
            conn.execute(
                "INSERT INTO artifacts VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'), datetime('now'))",
                ("ACTION:test.java", "ACTION", "test.java", "pending", "[]", None, "1.0.0"),
            )
            raise RuntimeError("deliberate rollback")
    except RuntimeError:
        pass

    # The insert must have been rolled back — no artifact in DB.
    assert get_artifact(conn, "ACTION:test.java") is None
    conn.close()


# ---------------------------------------------------------------------------
# WAL mode
# ---------------------------------------------------------------------------

def test_init_db_enables_wal_mode(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    row = conn.execute("PRAGMA journal_mode").fetchone()
    assert row[0] == "wal"
    conn.close()


# ---------------------------------------------------------------------------
# Combined type + status filter
# ---------------------------------------------------------------------------

def test_list_artifacts_filter_by_type_and_status(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    upsert_artifact(conn, _make_artifact("ACTION:A.java", ArtifactType.ACTION, "A.java", ArtifactStatus.PENDING))
    upsert_artifact(conn, _make_artifact("ACTION:B.java", ArtifactType.ACTION, "B.java", ArtifactStatus.RESOLVED))
    upsert_artifact(conn, _make_artifact("FORM:F.java", ArtifactType.FORM, "F.java", ArtifactStatus.PENDING))

    results = list_artifacts(conn, artifact_type=ArtifactType.ACTION, status=ArtifactStatus.PENDING)
    assert len(results) == 1
    assert results[0].artifact_id == "ACTION:A.java"
    conn.close()


# ---------------------------------------------------------------------------
# cluster_id and schema_version survive the DB round-trip
# ---------------------------------------------------------------------------

def test_get_artifact_preserves_cluster_id_and_schema_version(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    art = Artifact(
        artifact_id="ACTION:src/MyAction.java",
        artifact_type=ArtifactType.ACTION,
        source_file="src/MyAction.java",
        cluster_id="cluster-42",
        schema_version="1.0.0",
    )
    upsert_artifact(conn, art)
    stored = get_artifact(conn, art.artifact_id)
    assert stored is not None
    assert stored.cluster_id == "cluster-42"
    assert stored.schema_version == "1.0.0"
    conn.close()


# ---------------------------------------------------------------------------
# All status values can be stored and retrieved
# ---------------------------------------------------------------------------

def test_list_artifacts_all_status_values_roundtrip(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    for i, status in enumerate(ArtifactStatus):
        upsert_artifact(conn, _make_artifact(
            f"ACTION:file{i}.java", ArtifactType.ACTION, f"file{i}.java", status
        ))
    all_arts = list_artifacts(conn)
    stored_statuses = {a.status for a in all_arts}
    assert stored_statuses == set(ArtifactStatus)
    conn.close()


# ---------------------------------------------------------------------------
# clusters table — Story 1.4
# ---------------------------------------------------------------------------

def _make_cluster(
    cluster_id: str = "cluster-login",
    action_class: str = "com.example.LoginAction",
    form_class: str | None = None,
    forwards: list[str] | None = None,
    jsp_files: list[str] | None = None,
    status: ClusterStatus = ClusterStatus.PENDING,
) -> Cluster:
    return Cluster(
        cluster_id=cluster_id,
        action_class=action_class,
        form_class=form_class,
        forwards=forwards or [],
        jsp_files=jsp_files or [],
        status=status,
    )


def test_upsert_cluster_then_get_round_trip(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    c = _make_cluster(
        form_class="com.example.LoginForm",
        forwards=["success", "failure"],
        jsp_files=["home.jsp"],
    )
    upsert_cluster(conn, c)
    stored = get_cluster(conn, c.cluster_id)
    assert stored is not None
    assert stored.cluster_id == c.cluster_id
    assert stored.action_class == c.action_class
    assert stored.form_class == c.form_class
    assert stored.forwards == ["success", "failure"]
    assert stored.jsp_files == ["home.jsp"]
    assert stored.status == ClusterStatus.PENDING
    conn.close()


def test_init_db_creates_clusters_table(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='clusters'"
    ).fetchone()
    assert row is not None
    conn.close()


def test_get_cluster_returns_none_for_missing(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    assert get_cluster(conn, "cluster-nonexistent") is None
    conn.close()


def test_upsert_cluster_replaces_not_appends(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    c = _make_cluster()
    upsert_cluster(conn, c)
    updated = _make_cluster(status=ClusterStatus.AUTO_MIGRATED)
    upsert_cluster(conn, updated)
    stored = get_cluster(conn, c.cluster_id)
    assert stored is not None
    assert stored.status == ClusterStatus.AUTO_MIGRATED
    assert len(list_clusters(conn)) == 1
    conn.close()


def test_list_clusters_no_filter(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    upsert_cluster(conn, _make_cluster("cluster-a", "ClassA"))
    upsert_cluster(conn, _make_cluster("cluster-b", "ClassB"))
    assert len(list_clusters(conn)) == 2
    conn.close()


def test_list_clusters_with_status_filter(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    upsert_cluster(conn, _make_cluster("cluster-a", "ClassA", status=ClusterStatus.PENDING))
    upsert_cluster(conn, _make_cluster("cluster-b", "ClassB", status=ClusterStatus.AUTO_MIGRATED))
    pending = list_clusters(conn, status=ClusterStatus.PENDING)
    assert len(pending) == 1
    assert pending[0].cluster_id == "cluster-a"
    conn.close()


def test_list_clusters_empty(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    assert list_clusters(conn) == []
    conn.close()


def test_update_artifact_cluster(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    art = _make_artifact()
    upsert_artifact(conn, art)
    update_artifact_cluster(conn, art.artifact_id, "cluster-login")
    stored = get_artifact(conn, art.artifact_id)
    assert stored is not None
    assert stored.cluster_id == "cluster-login"
    conn.close()


def test_update_artifact_cluster_overwrite(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    art = _make_artifact()
    upsert_artifact(conn, art)
    update_artifact_cluster(conn, art.artifact_id, "cluster-first")
    update_artifact_cluster(conn, art.artifact_id, "cluster-second")
    stored = get_artifact(conn, art.artifact_id)
    assert stored is not None
    assert stored.cluster_id == "cluster-second"
    conn.close()


def test_all_cluster_status_values_roundtrip(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    for i, status in enumerate(ClusterStatus):
        upsert_cluster(conn, _make_cluster(f"cluster-{i}", f"Class{i}", status=status))
    stored = {c.status for c in list_clusters(conn)}
    assert stored == set(ClusterStatus)
    conn.close()


# ---------------------------------------------------------------------------
# E2E gaps: cluster schema_version, update noop, status filter completeness
# ---------------------------------------------------------------------------

def test_upsert_cluster_preserves_schema_version(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    c = _make_cluster()
    upsert_cluster(conn, c)
    stored = get_cluster(conn, c.cluster_id)
    assert stored is not None
    assert stored.schema_version == c.schema_version
    conn.close()


def test_update_artifact_cluster_on_nonexistent_is_noop(tmp_path) -> None:
    """update_artifact_cluster on a missing artifact_id must not raise."""
    conn = init_db(tmp_path / "m.sqlite")
    update_artifact_cluster(conn, "ACTION:nonexistent.java", "cluster-x")
    assert get_artifact(conn, "ACTION:nonexistent.java") is None
    conn.close()


def test_list_clusters_filter_by_failed_status(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    upsert_cluster(conn, _make_cluster("cluster-a", "ClassA", status=ClusterStatus.FAILED))
    upsert_cluster(conn, _make_cluster("cluster-b", "ClassB", status=ClusterStatus.PENDING))
    failed = list_clusters(conn, status=ClusterStatus.FAILED)
    assert len(failed) == 1
    assert failed[0].cluster_id == "cluster-a"
    conn.close()


def test_list_clusters_filter_by_skipped_status(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    upsert_cluster(conn, _make_cluster("cluster-a", "ClassA", status=ClusterStatus.SKIPPED))
    upsert_cluster(conn, _make_cluster("cluster-b", "ClassB", status=ClusterStatus.IN_PROGRESS))
    skipped = list_clusters(conn, status=ClusterStatus.SKIPPED)
    assert len(skipped) == 1
    assert skipped[0].cluster_id == "cluster-a"
    conn.close()


# ===========================================================================
# engine_runs table — Story 1.5, Task 4
# ===========================================================================

def _make_engine_run(
    run_id: str = "run-001",
    stage: str = "openrewrite",
    cluster_id: str | None = None,
    started_at: str = "2026-06-13T00:00:00+00:00",
    completed_at: str | None = "2026-06-13T00:10:00+00:00",
    success: bool = True,
    exit_code: int | None = 0,
    changed_files: list[str] | None = None,
    error_detail: str | None = None,
) -> EngineRun:
    return EngineRun(
        run_id=run_id,
        stage=stage,
        cluster_id=cluster_id,
        started_at=started_at,
        completed_at=completed_at,
        success=success,
        exit_code=exit_code,
        changed_files=changed_files or [],
        error_detail=error_detail,
    )


def test_init_db_creates_engine_runs_table(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='engine_runs'"
    ).fetchone()
    assert row is not None
    conn.close()


def test_record_engine_run_success_roundtrip(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    run = _make_engine_run(
        run_id="run-abc",
        stage="openrewrite",
        changed_files=["src/Foo.java", "src/Bar.java"],
    )
    record_engine_run(conn, run)

    row = conn.execute(
        "SELECT run_id, stage, success, exit_code, changed_files, error_detail "
        "FROM engine_runs WHERE run_id = ?",
        ("run-abc",),
    ).fetchone()
    assert row is not None
    run_id, stage, success_int, exit_code, changed_files_json, error_detail = row
    assert run_id == "run-abc"
    assert stage == "openrewrite"
    assert success_int == 1
    assert exit_code == 0
    assert json.loads(changed_files_json) == ["src/Foo.java", "src/Bar.java"]
    assert error_detail is None
    conn.close()


def test_record_engine_run_failure_roundtrip(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    run = _make_engine_run(
        run_id="run-fail",
        stage="openrewrite",
        success=False,
        exit_code=1,
        error_detail="BUILD FAILED: compilation error",
    )
    record_engine_run(conn, run)

    row = conn.execute(
        "SELECT success, exit_code, error_detail FROM engine_runs WHERE run_id = ?",
        ("run-fail",),
    ).fetchone()
    assert row is not None
    assert row[0] == 0  # success stored as 0
    assert row[1] == 1
    assert row[2] == "BUILD FAILED: compilation error"
    conn.close()


def test_record_engine_run_upsert_updates_existing(tmp_path) -> None:
    """Same run_id with updated success/exit_code overwrites the previous record."""
    conn = init_db(tmp_path / "m.sqlite")
    run = _make_engine_run(run_id="run-upd", success=False, exit_code=1)
    record_engine_run(conn, run)

    updated = _make_engine_run(run_id="run-upd", success=True, exit_code=0)
    record_engine_run(conn, updated)

    row = conn.execute(
        "SELECT success, exit_code FROM engine_runs WHERE run_id = ?",
        ("run-upd",),
    ).fetchone()
    assert row[0] == 1
    assert row[1] == 0
    # Only one row in DB for this run_id
    count = conn.execute(
        "SELECT COUNT(*) FROM engine_runs WHERE run_id = ?", ("run-upd",)
    ).fetchone()[0]
    assert count == 1
    conn.close()


def test_record_engine_run_with_cluster_id(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    run = _make_engine_run(run_id="run-clus", cluster_id="cluster-login")
    record_engine_run(conn, run)

    row = conn.execute(
        "SELECT cluster_id FROM engine_runs WHERE run_id = ?",
        ("run-clus",),
    ).fetchone()
    assert row is not None
    assert row[0] == "cluster-login"
    conn.close()


def test_record_engine_run_changed_files_stored_as_json_array(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    files = ["src/LoginAction.java", "WEB-INF/struts-config.xml"]
    run = _make_engine_run(run_id="run-files", changed_files=files)
    record_engine_run(conn, run)

    raw = conn.execute(
        "SELECT changed_files FROM engine_runs WHERE run_id = ?",
        ("run-files",),
    ).fetchone()[0]
    assert json.loads(raw) == files
    conn.close()


def test_record_engine_run_timeout_fields(tmp_path) -> None:
    """A timeout run has exit_code -1, success=False, and error_detail set."""
    conn = init_db(tmp_path / "m.sqlite")
    run = _make_engine_run(
        run_id="run-timeout",
        success=False,
        exit_code=-1,
        completed_at=None,
        error_detail="Command 'mvn' timed out after 600 seconds",
    )
    record_engine_run(conn, run)

    row = conn.execute(
        "SELECT success, exit_code, completed_at, error_detail FROM engine_runs WHERE run_id = ?",
        ("run-timeout",),
    ).fetchone()
    assert row[0] == 0
    assert row[1] == -1
    assert row[2] is None
    assert "timed out" in row[3]
    conn.close()


# ===========================================================================
# mark_artifacts_auto_migrated — Story 1.5, Task 4
# ===========================================================================

def test_mark_artifacts_auto_migrated_transitions_pending(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    art = _make_artifact(source_file="src/LoginAction.java", status=ArtifactStatus.PENDING)
    upsert_artifact(conn, art)

    mark_artifacts_auto_migrated(conn, ["src/LoginAction.java"])

    stored = get_artifact(conn, art.artifact_id)
    assert stored is not None
    assert stored.status == ArtifactStatus.AUTO_MIGRATED
    conn.close()


def test_mark_artifacts_auto_migrated_ignores_non_pending_artifacts(tmp_path) -> None:
    """Artifacts already in gap-open, resolved, failed, or ignored are NOT downgraded."""
    conn = init_db(tmp_path / "m.sqlite")
    for i, status in enumerate([
        ArtifactStatus.GAP_OPEN,
        ArtifactStatus.RESOLVED,
        ArtifactStatus.FAILED,
        ArtifactStatus.IGNORED,
    ]):
        art = Artifact(
            artifact_id=f"ACTION:file{i}.java",
            artifact_type=ArtifactType.ACTION,
            source_file=f"file{i}.java",
            status=status,
        )
        upsert_artifact(conn, art)

    mark_artifacts_auto_migrated(conn, [f"file{i}.java" for i in range(4)])

    for i, expected_status in enumerate([
        ArtifactStatus.GAP_OPEN,
        ArtifactStatus.RESOLVED,
        ArtifactStatus.FAILED,
        ArtifactStatus.IGNORED,
    ]):
        stored = get_artifact(conn, f"ACTION:file{i}.java")
        assert stored is not None
        assert stored.status == expected_status, (
            f"file{i}.java: expected {expected_status}, got {stored.status}"
        )
    conn.close()


def test_mark_artifacts_auto_migrated_empty_list_is_noop(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    art = _make_artifact(status=ArtifactStatus.PENDING)
    upsert_artifact(conn, art)

    mark_artifacts_auto_migrated(conn, [])

    stored = get_artifact(conn, art.artifact_id)
    assert stored is not None
    assert stored.status == ArtifactStatus.PENDING
    conn.close()


def test_mark_artifacts_auto_migrated_no_matching_file_is_noop(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    art = _make_artifact(source_file="src/UnrelatedAction.java", status=ArtifactStatus.PENDING)
    upsert_artifact(conn, art)

    mark_artifacts_auto_migrated(conn, ["src/SomeOtherFile.java"])

    stored = get_artifact(conn, art.artifact_id)
    assert stored is not None
    assert stored.status == ArtifactStatus.PENDING
    conn.close()


def test_mark_artifacts_auto_migrated_multiple_files(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    for i in range(3):
        art = Artifact(
            artifact_id=f"ACTION:src/Action{i}.java",
            artifact_type=ArtifactType.ACTION,
            source_file=f"src/Action{i}.java",
            status=ArtifactStatus.PENDING,
        )
        upsert_artifact(conn, art)

    mark_artifacts_auto_migrated(conn, ["src/Action0.java", "src/Action2.java"])

    assert get_artifact(conn, "ACTION:src/Action0.java").status == ArtifactStatus.AUTO_MIGRATED
    assert get_artifact(conn, "ACTION:src/Action1.java").status == ArtifactStatus.PENDING  # untouched
    assert get_artifact(conn, "ACTION:src/Action2.java").status == ArtifactStatus.AUTO_MIGRATED
    conn.close()


# ===========================================================================
# scanned_files table — Story 3.2
# ===========================================================================

def test_record_scanned_file_inserts_and_list(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    record_scanned_file(conn, "src/A.java")
    assert list_scanned_files(conn) == ["src/A.java"]
    conn.close()


def test_record_scanned_file_is_idempotent(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    record_scanned_file(conn, "src/A.java")
    record_scanned_file(conn, "src/A.java")
    assert count_scanned_files(conn) == 1
    conn.close()


def test_list_scanned_files_ordered_alphabetically(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    record_scanned_file(conn, "src/Z.java")
    record_scanned_file(conn, "src/A.java")
    record_scanned_file(conn, "src/M.java")
    files = list_scanned_files(conn)
    assert files == sorted(files)
    conn.close()


def test_count_scanned_files_empty(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    assert count_scanned_files(conn) == 0
    conn.close()


def test_update_artifact_status_changes_status(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    art = _make_artifact(status=ArtifactStatus.PENDING)
    upsert_artifact(conn, art)
    update_artifact_status(conn, art.artifact_id, ArtifactStatus.AUTO_MIGRATED)
    stored = get_artifact(conn, art.artifact_id)
    assert stored is not None
    assert stored.status == ArtifactStatus.AUTO_MIGRATED
    conn.close()


def test_update_artifact_status_on_nonexistent_is_noop(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    update_artifact_status(conn, "ACTION:missing.java", ArtifactStatus.RESOLVED)
    assert get_artifact(conn, "ACTION:missing.java") is None
    conn.close()


# ===========================================================================
# list_failed_engine_runs + count_artifacts_by_status — Story 3.3
# ===========================================================================

def test_list_failed_engine_runs_returns_failures(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    ok_run = _make_engine_run(run_id="ok", success=True, exit_code=0)
    fail_run = _make_engine_run(run_id="fail", success=False, exit_code=1)
    record_engine_run(conn, ok_run)
    record_engine_run(conn, fail_run)
    failures = list_failed_engine_runs(conn)
    assert len(failures) == 1
    assert failures[0].run_id == "fail"
    conn.close()


def test_list_failed_engine_runs_empty(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    assert list_failed_engine_runs(conn) == []
    conn.close()


def test_count_artifacts_by_status(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    upsert_artifact(conn, _make_artifact("ACTION:a.java", ArtifactType.ACTION, "a.java", ArtifactStatus.AUTO_MIGRATED))
    upsert_artifact(conn, _make_artifact("ACTION:b.java", ArtifactType.ACTION, "b.java", ArtifactStatus.GAP_OPEN))
    upsert_artifact(conn, _make_artifact("FORM:f.java", ArtifactType.FORM, "f.java", ArtifactStatus.AUTO_MIGRATED))
    counts = count_artifacts_by_status(conn)
    assert counts["auto-migrated"] == 2
    assert counts["gap-open"] == 1
    conn.close()


def test_count_artifacts_by_status_empty(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    assert count_artifacts_by_status(conn) == {}
    conn.close()


# ---------------------------------------------------------------------------
# reset_manifest — Story 1.18
# ---------------------------------------------------------------------------

def test_reset_manifest_empties_all_tables(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    upsert_artifact(conn, _make_artifact())
    upsert_cluster(
        conn,
        Cluster(cluster_id="cl-1", action_class="com.example.LoginAction", status=ClusterStatus.AUTO_MIGRATED),
    )
    record_scanned_file(conn, "src/LoginAction.java")

    reset_manifest(conn)

    assert count_by_type(conn) == {}
    assert list_clusters(conn) == []
    assert list_scanned_files(conn) == []
    conn.close()


def test_reset_manifest_count_by_type_empty(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    upsert_artifact(conn, _make_artifact("ACTION:a.java", ArtifactType.ACTION, "a.java"))
    upsert_artifact(conn, _make_artifact("FORM:f.java", ArtifactType.FORM, "f.java"))

    reset_manifest(conn)

    assert count_by_type(conn) == {}
    conn.close()


def test_reset_manifest_schema_intact_after_reset(tmp_path) -> None:
    """Schema must remain valid after reset so subsequent writes succeed without re-running init_db."""
    conn = init_db(tmp_path / "m.sqlite")
    upsert_artifact(conn, _make_artifact())
    reset_manifest(conn)

    # Insert + read round-trip must succeed
    new_artifact = _make_artifact("ACTION:new.java", source_file="new.java")
    upsert_artifact(conn, new_artifact)
    result = get_artifact(conn, "ACTION:new.java")
    assert result is not None
    assert result.source_file == "new.java"
    conn.close()


def test_reset_manifest_idempotent(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    reset_manifest(conn)
    reset_manifest(conn)
    assert count_by_type(conn) == {}
    conn.close()
