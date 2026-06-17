"""Tests for pipeline/stages/plan.py — Story 1.4."""

from __future__ import annotations

from pathlib import Path

import pytest

from strutsforge.pipeline.stages.plan import run_plan
from strutsforge.state.manifest import (
    get_artifact,
    get_cluster,
    init_db,
    list_artifacts,
    list_clusters,
    update_artifact_cluster,
    upsert_artifact,
    upsert_cluster,
)
from strutsforge.state.models import (
    Artifact,
    ArtifactStatus,
    ArtifactType,
    Cluster,
    ClusterStatus,
)
from strutsforge.logging import get_logger
from strutsforge.exit_codes import ExitCode

import io


def _logger():
    return get_logger(stream=io.StringIO())


def _action(
    name: str,
    status: ArtifactStatus = ArtifactStatus.PENDING,
    artifact_type: ArtifactType = ArtifactType.ACTION,
) -> Artifact:
    source_file = f"src/{name}.java"
    return Artifact(
        artifact_id=f"{artifact_type.value}:{source_file}",
        artifact_type=artifact_type,
        source_file=source_file,
        status=status,
    )


def _form(name: str) -> Artifact:
    source_file = f"src/{name}.java"
    return Artifact(
        artifact_id=f"FORM:{source_file}",
        artifact_type=ArtifactType.FORM,
        source_file=source_file,
    )


def _jsp(path: str) -> Artifact:
    return Artifact(
        artifact_id=f"JSP_TAG:{path}",
        artifact_type=ArtifactType.JSP_TAG,
        source_file=path,
    )


# ---------------------------------------------------------------------------
# Basic cluster creation
# ---------------------------------------------------------------------------

def test_run_plan_creates_cluster_for_action(tmp_path) -> None:
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction"))

    result = run_plan(tmp_path, conn, _logger())

    assert result == int(ExitCode.SUCCESS)
    clusters = list_clusters(conn)
    assert len(clusters) == 1
    assert clusters[0].cluster_id == "cluster-login"
    conn.close()


def test_run_plan_cluster_id_naming(tmp_path) -> None:
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    upsert_artifact(conn, _action("UserRegistrationAction"))

    run_plan(tmp_path, conn, _logger())

    clusters = list_clusters(conn)
    assert clusters[0].cluster_id == "cluster-user-registration"
    conn.close()


def test_run_plan_dispatch_action(tmp_path) -> None:
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    upsert_artifact(conn, _action("HomeDispatchAction", artifact_type=ArtifactType.DISPATCH_ACTION))

    run_plan(tmp_path, conn, _logger())

    clusters = list_clusters(conn)
    assert len(clusters) == 1
    assert clusters[0].cluster_id == "cluster-home-dispatch"
    conn.close()


# ---------------------------------------------------------------------------
# Idempotency
# ---------------------------------------------------------------------------

def test_run_plan_idempotent(tmp_path) -> None:
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction"))

    run_plan(tmp_path, conn, _logger())
    run_plan(tmp_path, conn, _logger())

    clusters = list_clusters(conn)
    assert len(clusters) == 1, "plan must be idempotent — no duplicate clusters"
    conn.close()


def test_run_plan_multiple_actions_no_duplicates(tmp_path) -> None:
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction"))
    upsert_artifact(conn, _action("SearchAction"))

    run_plan(tmp_path, conn, _logger())
    run_plan(tmp_path, conn, _logger())

    clusters = list_clusters(conn)
    assert len(clusters) == 2
    ids = {c.cluster_id for c in clusters}
    assert "cluster-login" in ids
    assert "cluster-search" in ids
    conn.close()


# ---------------------------------------------------------------------------
# Skip terminal-status artifacts
# ---------------------------------------------------------------------------

def test_run_plan_skips_auto_migrated_artifact(tmp_path) -> None:
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction", status=ArtifactStatus.AUTO_MIGRATED))

    run_plan(tmp_path, conn, _logger())

    clusters = list_clusters(conn)
    assert len(clusters) == 0, "auto-migrated artifact must not produce a cluster"
    conn.close()


def test_run_plan_skips_resolved_artifact(tmp_path) -> None:
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction", status=ArtifactStatus.RESOLVED))

    run_plan(tmp_path, conn, _logger())

    assert len(list_clusters(conn)) == 0
    conn.close()


def test_run_plan_skips_ignored_artifact(tmp_path) -> None:
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction", status=ArtifactStatus.IGNORED))

    run_plan(tmp_path, conn, _logger())

    assert len(list_clusters(conn)) == 0
    conn.close()


# ---------------------------------------------------------------------------
# Artifact → cluster assignment
# ---------------------------------------------------------------------------

def test_run_plan_assigns_action_artifact_to_cluster(tmp_path) -> None:
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    art = _action("LoginAction")
    upsert_artifact(conn, art)

    run_plan(tmp_path, conn, _logger())

    stored = get_artifact(conn, art.artifact_id)
    assert stored is not None
    assert stored.cluster_id == "cluster-login"
    conn.close()


# ---------------------------------------------------------------------------
# Struts-config integration
# ---------------------------------------------------------------------------

_STRUTS_CONFIG = """\
<?xml version="1.0" encoding="UTF-8"?>
<struts-config>
  <form-beans>
    <form-bean name="loginForm" type="com.example.LoginForm"/>
  </form-beans>
  <action-mappings>
    <action path="/login" type="com.example.LoginAction" name="loginForm">
      <forward name="success" path="/home.jsp"/>
      <forward name="failure" path="/login.jsp"/>
    </action>
  </action-mappings>
</struts-config>
"""


def test_run_plan_sets_form_class_from_struts_config(tmp_path) -> None:
    (tmp_path / "WEB-INF").mkdir()
    (tmp_path / "WEB-INF" / "struts-config.xml").write_text(_STRUTS_CONFIG)

    db_path = tmp_path / ".strutsforge" / "manifest.sqlite"
    db_path.parent.mkdir()
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction"))

    run_plan(tmp_path, conn, _logger())

    cluster = get_cluster(conn, "cluster-login")
    assert cluster is not None
    assert cluster.form_class == "com.example.LoginForm"
    conn.close()


def test_run_plan_sets_forwards_from_struts_config(tmp_path) -> None:
    (tmp_path / "WEB-INF").mkdir()
    (tmp_path / "WEB-INF" / "struts-config.xml").write_text(_STRUTS_CONFIG)

    db_path = tmp_path / ".strutsforge" / "manifest.sqlite"
    db_path.parent.mkdir()
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction"))

    run_plan(tmp_path, conn, _logger())

    cluster = get_cluster(conn, "cluster-login")
    assert cluster is not None
    assert "success" in cluster.forwards
    assert "failure" in cluster.forwards
    conn.close()


def test_run_plan_collects_jsp_files_from_forwards(tmp_path) -> None:
    (tmp_path / "WEB-INF").mkdir()
    (tmp_path / "WEB-INF" / "struts-config.xml").write_text(_STRUTS_CONFIG)

    db_path = tmp_path / ".strutsforge" / "manifest.sqlite"
    db_path.parent.mkdir()
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction"))

    run_plan(tmp_path, conn, _logger())

    cluster = get_cluster(conn, "cluster-login")
    assert cluster is not None
    assert "home.jsp" in cluster.jsp_files
    assert "login.jsp" in cluster.jsp_files
    conn.close()


# ---------------------------------------------------------------------------
# Resumable: cluster in non-pending state is skipped
# ---------------------------------------------------------------------------

def test_run_plan_skips_cluster_already_in_progress(tmp_path) -> None:
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction"))

    # Pre-create cluster in in-progress state.
    existing = Cluster(
        cluster_id="cluster-login",
        action_class="LoginAction",
        status=ClusterStatus.IN_PROGRESS,
    )
    upsert_cluster(conn, existing)

    run_plan(tmp_path, conn, _logger())

    cluster = get_cluster(conn, "cluster-login")
    assert cluster is not None
    assert cluster.status == ClusterStatus.IN_PROGRESS, "should not reset an in-progress cluster"
    conn.close()


def test_run_plan_skips_cluster_already_auto_migrated(tmp_path) -> None:
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction"))

    existing = Cluster(
        cluster_id="cluster-login",
        action_class="LoginAction",
        status=ClusterStatus.AUTO_MIGRATED,
    )
    upsert_cluster(conn, existing)

    run_plan(tmp_path, conn, _logger())

    cluster = get_cluster(conn, "cluster-login")
    assert cluster is not None
    assert cluster.status == ClusterStatus.AUTO_MIGRATED
    conn.close()


# ---------------------------------------------------------------------------
# No struts-config — clusters created from artifact names only
# ---------------------------------------------------------------------------

def test_run_plan_works_without_struts_config(tmp_path) -> None:
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction"))

    run_plan(tmp_path, conn, _logger())

    clusters = list_clusters(conn)
    assert len(clusters) == 1
    assert clusters[0].cluster_id == "cluster-login"
    assert clusters[0].form_class is None
    conn.close()


# ---------------------------------------------------------------------------
# Collision handling
# ---------------------------------------------------------------------------

def test_run_plan_handles_cluster_id_collision(tmp_path) -> None:
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    # Two different classes that would map to the same cluster-login id.
    upsert_artifact(conn, Artifact(
        artifact_id="ACTION:src/com/a/LoginAction.java",
        artifact_type=ArtifactType.ACTION,
        source_file="src/com/a/LoginAction.java",
    ))
    upsert_artifact(conn, Artifact(
        artifact_id="ACTION:src/com/b/LoginAction.java",
        artifact_type=ArtifactType.ACTION,
        source_file="src/com/b/LoginAction.java",
    ))

    run_plan(tmp_path, conn, _logger())

    clusters = list_clusters(conn)
    ids = {c.cluster_id for c in clusters}
    assert len(ids) == 2
    assert "cluster-login" in ids
    assert "cluster-login-2" in ids
    conn.close()


# ---------------------------------------------------------------------------
# E2E gaps: artifact assignment propagation
# ---------------------------------------------------------------------------

def test_run_plan_assigns_form_artifact_to_cluster(tmp_path) -> None:
    """FORM artifact matched by struts-config form-bean must get cluster_id set."""
    (tmp_path / "WEB-INF").mkdir()
    (tmp_path / "WEB-INF" / "struts-config.xml").write_text(_STRUTS_CONFIG)

    db_path = tmp_path / ".strutsforge" / "manifest.sqlite"
    db_path.parent.mkdir()
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction"))
    form_art = _form("LoginForm")
    upsert_artifact(conn, form_art)

    run_plan(tmp_path, conn, _logger())

    stored = get_artifact(conn, form_art.artifact_id)
    assert stored is not None
    assert stored.cluster_id == "cluster-login"
    conn.close()


def test_run_plan_assigns_jsp_artifact_to_cluster(tmp_path) -> None:
    """JSP artifact whose source_file matches a forward path must get cluster_id set."""
    (tmp_path / "WEB-INF").mkdir()
    (tmp_path / "WEB-INF" / "struts-config.xml").write_text(_STRUTS_CONFIG)

    db_path = tmp_path / ".strutsforge" / "manifest.sqlite"
    db_path.parent.mkdir()
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction"))
    jsp_art = _jsp("home.jsp")
    upsert_artifact(conn, jsp_art)

    run_plan(tmp_path, conn, _logger())

    stored = get_artifact(conn, jsp_art.artifact_id)
    assert stored is not None
    assert stored.cluster_id == "cluster-login"
    conn.close()


# ---------------------------------------------------------------------------
# E2E gaps: additional terminal cluster statuses
# ---------------------------------------------------------------------------

def test_run_plan_skips_cluster_already_failed(tmp_path) -> None:
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction"))
    upsert_cluster(conn, Cluster(
        cluster_id="cluster-login",
        action_class="LoginAction",
        status=ClusterStatus.FAILED,
    ))

    run_plan(tmp_path, conn, _logger())

    cluster = get_cluster(conn, "cluster-login")
    assert cluster is not None
    assert cluster.status == ClusterStatus.FAILED, "FAILED cluster must not be reset"
    conn.close()


def test_run_plan_skips_cluster_already_skipped(tmp_path) -> None:
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction"))
    upsert_cluster(conn, Cluster(
        cluster_id="cluster-login",
        action_class="LoginAction",
        status=ClusterStatus.SKIPPED,
    ))

    run_plan(tmp_path, conn, _logger())

    cluster = get_cluster(conn, "cluster-login")
    assert cluster is not None
    assert cluster.status == ClusterStatus.SKIPPED, "SKIPPED cluster must not be reset"
    conn.close()


# ---------------------------------------------------------------------------
# E2E gaps: structured logging
# ---------------------------------------------------------------------------

def test_run_plan_emits_plan_complete_log(tmp_path) -> None:
    """run_plan must emit a plan_complete event with clusters_created count."""
    import io as _io
    import json as _json

    stream = _io.StringIO()
    log = get_logger(stream=stream)

    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    upsert_artifact(conn, _action("LoginAction"))

    run_plan(tmp_path, conn, log)

    events = [_json.loads(line) for line in stream.getvalue().splitlines() if line.strip()]
    complete = [e for e in events if e.get("event") == "plan_complete"]
    assert len(complete) == 1
    assert complete[0]["clusters_created"] == 1
    conn.close()


# ---------------------------------------------------------------------------
# E2E gaps: empty manifest
# ---------------------------------------------------------------------------

def test_run_plan_empty_manifest_returns_success(tmp_path) -> None:
    """run_plan with no action artifacts must return SUCCESS and create no clusters."""
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)

    result = run_plan(tmp_path, conn, _logger())

    assert result == int(ExitCode.SUCCESS)
    assert list_clusters(conn) == []
    conn.close()


# ---------------------------------------------------------------------------
# E2E gaps: triple collision
# ---------------------------------------------------------------------------

def test_run_plan_handles_triple_collision(tmp_path) -> None:
    """Three distinct classes that collide on cluster-id get -2 and -3 suffixes."""
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)
    for pkg in ("com/a", "com/b", "com/c"):
        upsert_artifact(conn, Artifact(
            artifact_id=f"ACTION:src/{pkg}/LoginAction.java",
            artifact_type=ArtifactType.ACTION,
            source_file=f"src/{pkg}/LoginAction.java",
        ))

    run_plan(tmp_path, conn, _logger())

    ids = {c.cluster_id for c in list_clusters(conn)}
    assert len(ids) == 3
    assert "cluster-login" in ids
    assert "cluster-login-2" in ids
    assert "cluster-login-3" in ids
    conn.close()
