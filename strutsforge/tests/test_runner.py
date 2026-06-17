"""Tests for strutsforge.pipeline.runner.PipelineRunner (Stories 1.9, 2.3)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pytest

from strutsforge.engine.maven import MavenResult
from strutsforge.exit_codes import ExitCode
from strutsforge.pipeline.runner import PipelineRunner
from strutsforge.state.manifest import get_artifact, init_db, list_clusters, upsert_artifact, upsert_cluster
from strutsforge.logging import JsonLinesLogger
from strutsforge.state.models import Artifact, ArtifactStatus, ArtifactType, Cluster, ClusterStatus
from strutsforge.verify.tiers import VerifyResult


@pytest.fixture(autouse=True)
def mock_t1_t2():
    """Auto-mock T1/T2 verify functions to prevent actual boot attempts in unit tests."""
    ok_t1 = VerifyResult(tier="T1", success=True, exit_code=0, stdout="", stderr="")
    ok_t2 = VerifyResult(tier="T2", success=True, exit_code=0, stdout="", stderr="")
    with patch("strutsforge.verify.tiers.verify_boot", return_value=ok_t1), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=ok_t2):
        yield


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_verify_ok() -> VerifyResult:
    return VerifyResult(tier="T0", success=True, exit_code=0, stdout="", stderr="")


def _make_verify_fail() -> VerifyResult:
    return VerifyResult(tier="T0", success=False, exit_code=1, stdout="", stderr="", failed_artifacts=["Foo.java"])


def _seed_cluster(conn, cluster_id: str = "cluster-login", status: ClusterStatus = ClusterStatus.PENDING) -> None:
    upsert_cluster(
        conn,
        Cluster(cluster_id=cluster_id, action_class="com.example.LoginAction", status=status),
    )


# ---------------------------------------------------------------------------
# Stage ordering + fresh-run behaviour
# ---------------------------------------------------------------------------

@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_all_stages_called_on_fresh_run(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_uncommitted,
    mock_verify,
    tmp_path,
):
    """All stages execute in order on a fresh (empty manifest) run with no clusters."""
    runner = PipelineRunner(app_root=tmp_path, no_ai=True)
    code = runner.run()

    assert code == int(ExitCode.SUCCESS)
    mock_doctor.assert_called_once()
    mock_scan.assert_called_once()
    mock_plan.assert_called_once()
    mock_scaffold.assert_called_once()
    mock_git_init.assert_called_once()
    mock_verify.assert_called_once()


@patch("strutsforge.pipeline.runner.run_verify")
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold")
@patch("strutsforge.pipeline.runner.run_plan")
@patch("strutsforge.pipeline.runner.run_scan")
@patch("strutsforge.pipeline.runner.run_doctor", return_value=int(ExitCode.TOOLCHAIN_ERROR))
def test_doctor_exit_2_aborts_pipeline(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_verify,
    tmp_path,
):
    """Doctor returning TOOLCHAIN_ERROR must abort; no other stage is called."""
    runner = PipelineRunner(app_root=tmp_path, no_ai=True)
    code = runner.run()

    assert code == int(ExitCode.TOOLCHAIN_ERROR)
    mock_doctor.assert_called_once()
    mock_scan.assert_not_called()
    mock_plan.assert_not_called()
    mock_scaffold.assert_not_called()
    mock_git_init.assert_not_called()
    mock_verify.assert_not_called()


# ---------------------------------------------------------------------------
# Resume / idempotency
# ---------------------------------------------------------------------------

@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_scan_skipped_when_manifest_already_populated(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_uncommitted,
    mock_verify,
    tmp_path,
):
    """Scan stage is skipped when the manifest already contains artifacts."""
    # Pre-populate manifest
    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    upsert_artifact(
        conn,
        Artifact(
            artifact_id="ACTION:src/LoginAction.java",
            artifact_type=ArtifactType.ACTION,
            source_file="src/LoginAction.java",
        ),
    )
    conn.close()

    runner = PipelineRunner(app_root=tmp_path, no_ai=True)
    runner.run()

    mock_scan.assert_not_called()
    mock_plan.assert_called_once()  # plan still called — no clusters yet


@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_plan_skipped_when_clusters_exist(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_uncommitted,
    mock_verify,
    tmp_path,
):
    """Plan stage is skipped when clusters already exist in the manifest."""
    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    upsert_artifact(
        conn,
        Artifact(
            artifact_id="ACTION:LoginAction.java",
            artifact_type=ArtifactType.ACTION,
            source_file="LoginAction.java",
        ),
    )
    _seed_cluster(conn)
    conn.close()

    runner = PipelineRunner(app_root=tmp_path, no_ai=True)
    runner.run()

    mock_scan.assert_not_called()
    mock_plan.assert_not_called()


@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_scaffold_skipped_when_pom_exists(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_uncommitted,
    mock_verify,
    tmp_path,
):
    """Scaffold stage is skipped when pom.xml already exists in the output dir."""
    output_dir = tmp_path / "migrated"
    output_dir.mkdir()
    (output_dir / "pom.xml").write_text("<project/>")

    runner = PipelineRunner(app_root=tmp_path, output_dir=output_dir, no_ai=True)
    runner.run()

    mock_scaffold.assert_not_called()


# ---------------------------------------------------------------------------
# no_ai behaviour
# ---------------------------------------------------------------------------

@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_no_ai_flag_does_not_call_ai_repair(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_uncommitted,
    mock_verify,
    tmp_path,
):
    """Running with no_ai=True must not invoke any AI repair stage (Epic 4)."""
    runner = PipelineRunner(app_root=tmp_path, no_ai=True)
    code = runner.run()
    # If ai-repair were implemented, we'd assert it was not called.
    # For v1, we verify the pipeline completes with SUCCESS and no error.
    assert code == int(ExitCode.SUCCESS)


# ---------------------------------------------------------------------------
# Cluster transform loop — failure handling
# ---------------------------------------------------------------------------

@patch("strutsforge.pipeline.runner.update_cluster_status")
@patch("strutsforge.pipeline.runner.rollback")
@patch("strutsforge.pipeline.runner.commit_cluster", return_value="abc123")
@patch("strutsforge.pipeline.runner.run_rewrite")
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=Path("/fake/jar.jar"))
@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_cluster_transform_success(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_uncommitted,
    mock_verify,
    mock_jar,
    mock_rewrite,
    mock_commit,
    mock_rollback,
    mock_update_status,
    tmp_path,
):
    """Successful rewrite + commit marks cluster AUTO_MIGRATED and returns SUCCESS."""
    mock_rewrite.return_value = MagicMock(success=True, changed_files=["Login.java"])
    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    _seed_cluster(conn)
    conn.close()

    runner = PipelineRunner(app_root=tmp_path, no_ai=True, recipes_root=Path("/fake"))
    code = runner.run()

    assert code == int(ExitCode.SUCCESS)
    mock_commit.assert_called_once()
    mock_rollback.assert_not_called()
    # update_cluster_status called with AUTO_MIGRATED
    args = mock_update_status.call_args[0]
    assert args[2] == ClusterStatus.AUTO_MIGRATED


@patch("strutsforge.pipeline.runner.update_cluster_status")
@patch("strutsforge.pipeline.runner.rollback")
@patch("strutsforge.pipeline.runner.commit_cluster")
@patch("strutsforge.pipeline.runner.run_rewrite")
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=Path("/fake/jar.jar"))
@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_cluster_transform_failure_continues_and_returns_exit_1(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_uncommitted,
    mock_verify,
    mock_jar,
    mock_rewrite,
    mock_commit,
    mock_rollback,
    mock_update_status,
    tmp_path,
):
    """Rewrite failure triggers rollback, marks cluster FAILED, and returns TOOLCHAIN_ERROR (AC6)."""
    mock_rewrite.return_value = MagicMock(success=False, exit_code=1)
    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    upsert_artifact(
        conn,
        Artifact(artifact_id="ACTION:Login.java", artifact_type=ArtifactType.ACTION, source_file="Login.java"),
    )
    _seed_cluster(conn)
    conn.close()

    runner = PipelineRunner(app_root=tmp_path, no_ai=True, recipes_root=Path("/fake"))
    code = runner.run()

    assert code == int(ExitCode.TOOLCHAIN_ERROR)
    mock_rollback.assert_called_once()
    mock_commit.assert_not_called()
    args = mock_update_status.call_args[0]
    assert args[2] == ClusterStatus.FAILED


@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_fail())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_compile_failure_returns_exit_1(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_uncommitted,
    mock_verify,
    tmp_path,
):
    """Compile failure (no clusters) returns GAPS_OR_VERIFY_FAILED (1)."""
    runner = PipelineRunner(app_root=tmp_path, no_ai=True)
    code = runner.run()
    assert code == int(ExitCode.GAPS_OR_VERIFY_FAILED)


# ---------------------------------------------------------------------------
# Default output_dir derivation
# ---------------------------------------------------------------------------

def test_default_output_dir_is_sibling(tmp_path: Path) -> None:
    app_root = tmp_path / "my-app"
    app_root.mkdir()
    runner = PipelineRunner(app_root=app_root)
    assert runner.output_dir == tmp_path / "my-app-migrated"


# ---------------------------------------------------------------------------
# Recipe JAR resolution — exit 2 when JAR cannot be found or built (Dev Notes)
# ---------------------------------------------------------------------------

@patch("strutsforge.pipeline.runner.build_recipe_jar", return_value=None)
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=None)
@patch("strutsforge.pipeline.runner.run_verify")
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_recipe_jar_missing_and_unbuildable_returns_exit_2(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_uncommitted,
    mock_verify,
    mock_jar,
    mock_build,
    tmp_path,
):
    """When the recipe JAR is absent and cannot be built, the pipeline aborts with exit 2."""
    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    upsert_artifact(
        conn,
        Artifact(artifact_id="ACTION:Login.java", artifact_type=ArtifactType.ACTION, source_file="Login.java"),
    )
    _seed_cluster(conn)
    conn.close()

    runner = PipelineRunner(app_root=tmp_path, no_ai=True)
    code = runner.run()

    assert code == int(ExitCode.TOOLCHAIN_ERROR)
    mock_verify.assert_not_called()


# ---------------------------------------------------------------------------
# Git commit failure in cluster loop (Dev Notes — error handling)
# ---------------------------------------------------------------------------

@patch("strutsforge.pipeline.runner.update_cluster_status")
@patch("strutsforge.pipeline.runner.rollback")
@patch("strutsforge.pipeline.runner.commit_cluster", side_effect=RuntimeError("git commit exploded"))
@patch("strutsforge.pipeline.runner.run_rewrite")
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=Path("/fake/jar.jar"))
@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_git_commit_failure_triggers_rollback_and_returns_exit_1(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_uncommitted,
    mock_verify,
    mock_jar,
    mock_rewrite,
    mock_commit,
    mock_rollback,
    mock_update_status,
    tmp_path,
):
    """When commit_cluster raises RuntimeError the cluster is marked FAILED and exit 1 is returned."""
    mock_rewrite.return_value = MagicMock(success=True, changed_files=["Login.java"])
    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    upsert_artifact(
        conn,
        Artifact(artifact_id="ACTION:Login.java", artifact_type=ArtifactType.ACTION, source_file="Login.java"),
    )
    _seed_cluster(conn)
    conn.close()

    runner = PipelineRunner(app_root=tmp_path, no_ai=True, recipes_root=Path("/fake"))
    code = runner.run()

    assert code == int(ExitCode.GAPS_OR_VERIFY_FAILED)
    mock_rollback.assert_called_once()
    mock_commit.assert_called_once()
    # update_cluster_status must be called with FAILED (not AUTO_MIGRATED)
    args = mock_update_status.call_args[0]
    assert args[2] == ClusterStatus.FAILED


# ---------------------------------------------------------------------------
# Noop detection — changed_files=[] marks FAILED and returns exit 1 (Story 1.13 AC1)
# ---------------------------------------------------------------------------

@patch("strutsforge.pipeline.runner.update_cluster_status")
@patch("strutsforge.pipeline.runner.rollback")
@patch("strutsforge.pipeline.runner.commit_cluster")
@patch("strutsforge.pipeline.runner.run_rewrite")
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=Path("/fake/jar.jar"))
@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_cluster_noop_marks_failed_and_returns_exit_1(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_uncommitted,
    mock_verify,
    mock_jar,
    mock_rewrite,
    mock_commit,
    mock_rollback,
    mock_update_status,
    tmp_path,
):
    """When rewrite succeeds (exit 0) but changes no files, cluster is FAILED and exit 1 is returned."""
    mock_rewrite.return_value = MavenResult(
        success=True, exit_code=0, stdout="", stderr="", changed_files=[]
    )
    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    upsert_artifact(
        conn,
        Artifact(artifact_id="ACTION:Login.java", artifact_type=ArtifactType.ACTION, source_file="Login.java"),
    )
    _seed_cluster(conn)
    conn.close()

    runner = PipelineRunner(app_root=tmp_path, no_ai=True, recipes_root=Path("/fake"))
    code = runner.run()

    assert code == int(ExitCode.GAPS_OR_VERIFY_FAILED)
    mock_commit.assert_not_called()
    mock_rollback.assert_not_called()
    args = mock_update_status.call_args[0]
    assert args[2] == ClusterStatus.FAILED


# ---------------------------------------------------------------------------
# Two clusters — first fails, second succeeds → any_failed=True → exit 1
# ---------------------------------------------------------------------------

@patch("strutsforge.pipeline.runner.update_cluster_status")
@patch("strutsforge.pipeline.runner.rollback")
@patch("strutsforge.pipeline.runner.commit_cluster", return_value="abc123")
@patch("strutsforge.pipeline.runner.run_rewrite")
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=Path("/fake/jar.jar"))
@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_run_rewrite_called_once_for_multiple_pending_clusters(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_uncommitted,
    mock_verify,
    mock_jar,
    mock_rewrite,
    mock_commit,
    mock_rollback,
    mock_update_status,
    tmp_path,
):
    """With N pending clusters run_rewrite is invoked exactly once, not once-per-cluster."""
    mock_rewrite.return_value = MagicMock(success=True, changed_files=["Alpha.java", "Beta.java"])
    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    upsert_artifact(
        conn,
        Artifact(artifact_id="ACTION:Alpha.java", artifact_type=ArtifactType.ACTION, source_file="Alpha.java"),
    )
    upsert_artifact(
        conn,
        Artifact(artifact_id="ACTION:Beta.java", artifact_type=ArtifactType.ACTION, source_file="Beta.java"),
    )
    _seed_cluster(conn, cluster_id="cluster-alpha")
    _seed_cluster(conn, cluster_id="cluster-beta")
    conn.close()

    runner = PipelineRunner(app_root=tmp_path, no_ai=True, recipes_root=Path("/fake"))
    runner.run()

    mock_rewrite.assert_called_once()
    mock_commit.assert_called_once()
    statuses = [ca[0][2] for ca in mock_update_status.call_args_list]
    assert all(s == ClusterStatus.AUTO_MIGRATED for s in statuses)


# ---------------------------------------------------------------------------
# --fresh flag and stale manifest warning — Story 1.18
# ---------------------------------------------------------------------------

@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_fresh_flag_re_invokes_scan_on_populated_manifest(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_changes,
    mock_verify,
    tmp_path,
):
    """--fresh resets a pre-populated manifest so scan is called instead of skipped."""
    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    upsert_artifact(
        conn,
        Artifact(
            artifact_id="ACTION:src/LoginAction.java",
            artifact_type=ArtifactType.ACTION,
            source_file="src/LoginAction.java",
        ),
    )
    conn.close()

    runner = PipelineRunner(app_root=tmp_path, no_ai=True, fresh=True)
    runner.run()

    # With --fresh, reset clears artifacts so scan must be called
    mock_scan.assert_called_once()


@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_non_fresh_run_skips_scan_on_populated_manifest(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_changes,
    mock_verify,
    tmp_path,
):
    """Without --fresh, a pre-populated manifest still skips scan (backward compatible)."""
    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    upsert_artifact(
        conn,
        Artifact(
            artifact_id="ACTION:src/LoginAction.java",
            artifact_type=ArtifactType.ACTION,
            source_file="src/LoginAction.java",
        ),
    )
    conn.close()

    runner = PipelineRunner(app_root=tmp_path, no_ai=True, fresh=False)
    runner.run()

    mock_scan.assert_not_called()


@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_stale_manifest_warning_emitted_for_auto_migrated_cluster(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_changes,
    mock_verify,
    tmp_path,
):
    """pipeline_stale_manifest_reuse warning fires when reusing a manifest with an auto-migrated cluster."""
    output_dir = tmp_path / "migrated"
    output_dir.mkdir()
    # pom.xml present → fresh_scaffold=False → stale-manifest guard does not reset clusters,
    # so the run sees the AUTO_MIGRATED cluster and emits the stale-manifest warning as before.
    (output_dir / "pom.xml").write_text("<project/>")

    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    upsert_artifact(
        conn,
        Artifact(
            artifact_id="ACTION:src/LoginAction.java",
            artifact_type=ArtifactType.ACTION,
            source_file="src/LoginAction.java",
        ),
    )
    upsert_cluster(
        conn,
        Cluster(
            cluster_id="cluster-login",
            action_class="com.example.LoginAction",
            status=ClusterStatus.AUTO_MIGRATED,
        ),
    )
    conn.close()

    warning_events = []

    class _CapturingLogger(JsonLinesLogger):
        def warning(self, event: str, **fields):  # type: ignore[override]
            warning_events.append(event)
            super().warning(event, **fields)

    runner = PipelineRunner(app_root=tmp_path, output_dir=output_dir, no_ai=True, log=_CapturingLogger())
    runner.run()

    assert "pipeline_stale_manifest_reuse" in warning_events


@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_stale_manifest_warning_absent_on_clean_first_run(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_changes,
    mock_verify,
    tmp_path,
):
    """pipeline_stale_manifest_reuse warning must NOT fire on a clean (empty manifest) run."""
    warning_events = []

    class _CapturingLogger(JsonLinesLogger):
        def warning(self, event: str, **fields):  # type: ignore[override]
            warning_events.append(event)
            super().warning(event, **fields)

    runner = PipelineRunner(app_root=tmp_path, no_ai=True, log=_CapturingLogger())
    runner.run()

    assert "pipeline_stale_manifest_reuse" not in warning_events


# ---------------------------------------------------------------------------
# All-clusters-failed abort gate (Story 1.20, AC 6, 7)
# ---------------------------------------------------------------------------

@patch("strutsforge.pipeline.runner.update_cluster_status")
@patch("strutsforge.pipeline.runner.rollback")
@patch("strutsforge.pipeline.runner.commit_cluster")
@patch("strutsforge.pipeline.runner.run_rewrite")
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=Path("/fake/jar.jar"))
@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_all_clusters_failed_returns_toolchain_error(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_uncommitted,
    mock_verify,
    mock_jar,
    mock_rewrite,
    mock_commit,
    mock_rollback,
    mock_update_status,
    tmp_path,
):
    """When every cluster fails (rewrite returns success=False) and none is AUTO_MIGRATED,
    runner returns TOOLCHAIN_ERROR and does not proceed to JSP/verify stages."""
    mock_rewrite.return_value = MavenResult(
        success=False, exit_code=1, stdout="", stderr="", changed_files=[]
    )
    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    upsert_artifact(
        conn,
        Artifact(artifact_id="ACTION:Login.java", artifact_type=ArtifactType.ACTION, source_file="Login.java"),
    )
    _seed_cluster(conn)
    conn.close()

    runner = PipelineRunner(app_root=tmp_path, no_ai=True, recipes_root=Path("/fake"))
    code = runner.run()

    assert code == int(ExitCode.TOOLCHAIN_ERROR)
    mock_verify.assert_not_called()


@patch("strutsforge.pipeline.runner.rollback")
@patch("strutsforge.pipeline.runner.commit_cluster", return_value="abc123")
@patch("strutsforge.pipeline.runner.run_rewrite")
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=Path("/fake/jar.jar"))
@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_stale_manifest_guard_resets_terminal_clusters_on_fresh_output(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_uncommitted,
    mock_verify,
    mock_jar,
    mock_rewrite,
    mock_commit,
    mock_rollback,
    tmp_path,
):
    """When scaffold runs fresh but all clusters are terminal, the guard resets them to PENDING
    and OpenRewrite runs — emitting pipeline_manifest_output_mismatch warning.

    update_cluster_status is NOT mocked here so the guard's reset actually persists to the
    DB, making list_clusters see the updated PENDING state and proceeding to run_rewrite.
    """
    mock_rewrite.return_value = MagicMock(success=True, changed_files=["Login.java"])
    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    upsert_artifact(
        conn,
        Artifact(artifact_id="ACTION:Login.java", artifact_type=ArtifactType.ACTION, source_file="Login.java"),
    )
    upsert_cluster(
        conn,
        Cluster(cluster_id="cluster-login", action_class="com.example.LoginAction",
                status=ClusterStatus.AUTO_MIGRATED),
    )
    conn.close()

    warning_events = []

    class _CapturingLogger(JsonLinesLogger):
        def warning(self, event: str, **fields):  # type: ignore[override]
            warning_events.append(event)
            super().warning(event, **fields)

    runner = PipelineRunner(app_root=tmp_path, no_ai=True, recipes_root=Path("/fake"),
                            log=_CapturingLogger())
    runner.run()

    assert "pipeline_manifest_output_mismatch" in warning_events
    mock_rewrite.assert_called_once()


@patch("strutsforge.pipeline.runner.rollback")
@patch("strutsforge.pipeline.runner.commit_cluster", return_value="abc123")
@patch("strutsforge.pipeline.runner.run_rewrite")
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=Path("/fake/jar.jar"))
@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_stale_manifest_guard_not_triggered_when_pom_already_exists(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_uncommitted,
    mock_verify,
    mock_jar,
    mock_rewrite,
    mock_commit,
    mock_rollback,
    tmp_path,
):
    """When pom.xml already exists (fresh_scaffold=False), terminal clusters are NOT reset
    and run_rewrite is NOT called for those clusters."""
    output_dir = tmp_path / "migrated"
    output_dir.mkdir()
    (output_dir / "pom.xml").write_text("<project/>")

    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    upsert_artifact(
        conn,
        Artifact(artifact_id="ACTION:Login.java", artifact_type=ArtifactType.ACTION, source_file="Login.java"),
    )
    upsert_cluster(
        conn,
        Cluster(cluster_id="cluster-login", action_class="com.example.LoginAction",
                status=ClusterStatus.AUTO_MIGRATED),
    )
    conn.close()

    warning_events = []

    class _CapturingLogger(JsonLinesLogger):
        def warning(self, event: str, **fields):  # type: ignore[override]
            warning_events.append(event)
            super().warning(event, **fields)

    runner = PipelineRunner(app_root=tmp_path, output_dir=output_dir, no_ai=True,
                            recipes_root=Path("/fake"), log=_CapturingLogger())
    runner.run()

    assert "pipeline_manifest_output_mismatch" not in warning_events
    mock_rewrite.assert_not_called()


# ---------------------------------------------------------------------------
# Artifact-status reconciliation after OpenRewrite (bugfix: converted actions
# were mislabeled as UNCLASSIFIED "not processed by any migration pass", while
# by-design gaps must NOT be marked migrated even when javax->jakarta touches them)
# ---------------------------------------------------------------------------

def _write_controller_file(output_dir: Path, pkg_rel: str) -> None:
    """Create a controller .java file on disk under the output Maven source root.

    The reconciliation signal is the OUTPUT FILESYSTEM (the converted action moved into a
    controller package), not rewrite_result.changed_files — git diff does not report the
    newly-created (untracked) controller file.
    """
    dest = output_dir / "src" / "main" / "java" / pkg_rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("// converted controller stub\n", encoding="utf-8")


@patch("strutsforge.pipeline.runner.commit_cluster", return_value="abc123")
@patch("strutsforge.pipeline.runner.run_rewrite")
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=Path("/fake/jar.jar"))
@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_converted_action_marked_auto_migrated_jakarta_touched_dispatch_stays_gap(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_uncommitted,
    mock_verify,
    mock_jar,
    mock_rewrite,
    mock_commit,
    tmp_path,
):
    """Reconciliation keys on the controller-package move detected from the output filesystem.

    A converted Action has a controller/ file on disk -> AUTO_MIGRATED. A by-design
    DispatchAction gap is only javax->jakarta-touched (stays in action/, no controller file)
    -> must remain a gap. Note changed_files contains only action-package paths (what git diff
    actually reports), proving reconciliation does not depend on changed_files.
    """
    output_dir = tmp_path / "out"
    mock_rewrite.return_value = MagicMock(
        success=True,
        changed_files=[
            # git reports the OLD path of the moved login action (deleted) + the in-place
            # jakarta edit of the dispatch action — neither is a controller path.
            "src/main/java/com/example/struts1/action/LoginAction.java",
            "src/main/java/com/example/struts1/action/EmployeeDispatchAction.java",
        ],
    )
    # The converted action exists in the controller package on disk; the dispatch gap does not.
    _write_controller_file(output_dir, "com/example/struts1/controller/LoginAction.java")

    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    login_id = "ACTION:src/java/com/example/struts1/action/LoginAction.java"
    dispatch_id = "DISPATCH_ACTION:src/java/com/example/struts1/action/EmployeeDispatchAction.java"
    upsert_artifact(
        conn,
        Artifact(
            artifact_id=login_id,
            artifact_type=ArtifactType.ACTION,
            source_file="src/java/com/example/struts1/action/LoginAction.java",
        ),
    )
    upsert_artifact(
        conn,
        Artifact(
            artifact_id=dispatch_id,
            artifact_type=ArtifactType.DISPATCH_ACTION,
            source_file="src/java/com/example/struts1/action/EmployeeDispatchAction.java",
        ),
    )
    _seed_cluster(conn)
    conn.close()

    runner = PipelineRunner(
        app_root=tmp_path, output_dir=output_dir, no_ai=True, recipes_root=Path("/fake")
    )
    runner.run()

    conn = init_db(sf_dir / "manifest.sqlite")
    login = get_artifact(conn, login_id)
    dispatch = get_artifact(conn, dispatch_id)
    conn.close()

    # Converted action: controller file exists on disk -> AUTO_MIGRATED,
    # so the completeness sweep does not mislabel it as a gap.
    assert login.status == ArtifactStatus.AUTO_MIGRATED
    # DispatchAction: no controller file (jakarta-only touch, stayed in action/)
    # -> NOT marked migrated; promoted to a gap by the real completeness sweep.
    assert dispatch.status != ArtifactStatus.AUTO_MIGRATED
    assert dispatch.status == ArtifactStatus.GAP_OPEN


@patch("strutsforge.pipeline.runner.commit_cluster", return_value="abc123")
@patch("strutsforge.pipeline.runner.run_rewrite")
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=Path("/fake/jar.jar"))
@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_reconcile_same_basename_different_packages_does_not_cross_mark(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_uncommitted,
    mock_verify,
    mock_jar,
    mock_rewrite,
    mock_commit,
    tmp_path,
):
    """Two actions share a basename across packages; only one is converted.

    Matching must be package-precise (not bare basename) so the converted one is
    marked AUTO_MIGRATED while the same-named sibling (a by-design gap) stays a gap.
    """
    output_dir = tmp_path / "out"
    mock_rewrite.return_value = MagicMock(success=True, changed_files=["src/main/java/x.java"])
    # Only package 'a' was converted -> only its controller file exists on disk.
    _write_controller_file(output_dir, "com/a/controller/SaveAction.java")

    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    a_id = "ACTION:src/java/com/a/action/SaveAction.java"
    b_id = "ACTION:src/java/com/b/action/SaveAction.java"
    upsert_artifact(
        conn,
        Artifact(artifact_id=a_id, artifact_type=ArtifactType.ACTION,
                 source_file="src/java/com/a/action/SaveAction.java"),
    )
    upsert_artifact(
        conn,
        Artifact(artifact_id=b_id, artifact_type=ArtifactType.ACTION,
                 source_file="src/java/com/b/action/SaveAction.java"),
    )
    _seed_cluster(conn)
    conn.close()

    runner = PipelineRunner(
        app_root=tmp_path, output_dir=output_dir, no_ai=True, recipes_root=Path("/fake")
    )
    runner.run()

    conn = init_db(sf_dir / "manifest.sqlite")
    a = get_artifact(conn, a_id)
    b = get_artifact(conn, b_id)
    conn.close()

    assert a.status == ArtifactStatus.AUTO_MIGRATED   # converted (controller file on disk)
    assert b.status == ArtifactStatus.GAP_OPEN        # same basename, no controller file -> stays a gap


# ---------------------------------------------------------------------------
# Datatable ingestion — FORM reconciliation via StrutsGapTable CSV
# ---------------------------------------------------------------------------

def _write_gap_csv(output_dir: Path, gap_source_files: list[str]) -> None:
    """Write a minimal StrutsGapTable CSV with the given post-scaffold source paths as gaps."""
    csv_dir = output_dir / "target" / "rewrite" / "datatables" / "2026-06-15_10-00-00-000"
    csv_dir.mkdir(parents=True, exist_ok=True)
    csv_path = csv_dir / "com.strutsforge.recipes.tables.StrutsGapTable.csv"
    lines = [
        "Source file,Artifact ID,Issue,Struts snippet,Suggested target\n",
        "Path to the source file.,The artifact identifier.,Description.,The Struts code.,Suggested Spring MVC.\n",
    ]
    for sf in gap_source_files:
        lines.append(f"{sf},SomeClass,some issue,some snippet,some target\n")
    csv_path.write_text("".join(lines), encoding="utf-8")


@patch("strutsforge.pipeline.runner.commit_cluster", return_value="abc123")
@patch("strutsforge.pipeline.runner.run_rewrite")
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=Path("/fake/jar.jar"))
@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_form_not_in_gap_csv_marked_auto_migrated(
    mock_doctor, mock_scan, mock_plan, mock_scaffold, mock_git_init,
    mock_uncommitted, mock_verify, mock_jar, mock_rewrite, mock_commit,
    tmp_path,
):
    """FORM artifact absent from gap CSV → AUTO_MIGRATED (plain ActionForm, fully converted)."""
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    mock_rewrite.return_value = MagicMock(
        success=True, changed_files=["src/main/java/com/example/form/FileUploadForm.java"]
    )

    # Gap CSV exists but does NOT list FileUploadForm → it was converted
    _write_gap_csv(output_dir, [
        "src/main/java/com/example/form/EmployeeForm.java",  # a different form IS a gap
    ])

    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    upload_id = "FORM:src/java/com/example/form/FileUploadForm.java"
    employee_id = "FORM:src/java/com/example/form/EmployeeForm.java"
    upsert_artifact(conn, Artifact(
        artifact_id=upload_id, artifact_type=ArtifactType.FORM,
        source_file="src/java/com/example/form/FileUploadForm.java",
    ))
    upsert_artifact(conn, Artifact(
        artifact_id=employee_id, artifact_type=ArtifactType.FORM,
        source_file="src/java/com/example/form/EmployeeForm.java",
    ))
    _seed_cluster(conn)
    conn.close()

    PipelineRunner(app_root=tmp_path, output_dir=output_dir, no_ai=True, recipes_root=Path("/fake")).run()

    conn = init_db(sf_dir / "manifest.sqlite")
    upload = get_artifact(conn, upload_id)
    employee = get_artifact(conn, employee_id)
    conn.close()

    assert upload.status == ArtifactStatus.AUTO_MIGRATED   # not in gap CSV → converted
    assert employee.status != ArtifactStatus.AUTO_MIGRATED  # in gap CSV → stays a gap


@patch("strutsforge.pipeline.runner.commit_cluster", return_value="abc123")
@patch("strutsforge.pipeline.runner.run_rewrite")
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=Path("/fake/jar.jar"))
@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_form_in_gap_csv_stays_pending(
    mock_doctor, mock_scan, mock_plan, mock_scaffold, mock_git_init,
    mock_uncommitted, mock_verify, mock_jar, mock_rewrite, mock_commit,
    tmp_path,
):
    """FORM artifact present in gap CSV → NOT marked AUTO_MIGRATED."""
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    mock_rewrite.return_value = MagicMock(
        success=True, changed_files=["src/main/java/com/example/form/EmployeeForm.java"]
    )

    # Gap CSV lists EmployeeForm → it is a by-design gap (ValidatorForm / validate() issue)
    _write_gap_csv(output_dir, ["src/main/java/com/example/form/EmployeeForm.java"])

    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    emp_id = "FORM:src/java/com/example/form/EmployeeForm.java"
    upsert_artifact(conn, Artifact(
        artifact_id=emp_id, artifact_type=ArtifactType.FORM,
        source_file="src/java/com/example/form/EmployeeForm.java",
    ))
    _seed_cluster(conn)
    conn.close()

    PipelineRunner(app_root=tmp_path, output_dir=output_dir, no_ai=True, recipes_root=Path("/fake")).run()

    conn = init_db(sf_dir / "manifest.sqlite")
    emp = get_artifact(conn, emp_id)
    conn.close()

    assert emp.status != ArtifactStatus.AUTO_MIGRATED  # in gap CSV → must not be marked done


@patch("strutsforge.pipeline.runner.commit_cluster", return_value="abc123")
@patch("strutsforge.pipeline.runner.run_rewrite")
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=Path("/fake/jar.jar"))
@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_datatable_absent_no_marking_no_error(
    mock_doctor, mock_scan, mock_plan, mock_scaffold, mock_git_init,
    mock_uncommitted, mock_verify, mock_jar, mock_rewrite, mock_commit,
    tmp_path,
):
    """CSV absent (no datatables dir) → no FORM artifacts marked, no exception raised."""
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    mock_rewrite.return_value = MagicMock(
        success=True, changed_files=["src/main/java/com/example/form/FileUploadForm.java"]
    )
    # Deliberately do NOT create any datatable directory

    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    form_id = "FORM:src/java/com/example/form/FileUploadForm.java"
    upsert_artifact(conn, Artifact(
        artifact_id=form_id, artifact_type=ArtifactType.FORM,
        source_file="src/java/com/example/form/FileUploadForm.java",
    ))
    _seed_cluster(conn)
    conn.close()

    PipelineRunner(app_root=tmp_path, output_dir=output_dir, no_ai=True, recipes_root=Path("/fake")).run()

    conn = init_db(sf_dir / "manifest.sqlite")
    form = get_artifact(conn, form_id)
    conn.close()

    assert form.status != ArtifactStatus.AUTO_MIGRATED  # CSV absent → safe skip, not marked done


# ---------------------------------------------------------------------------
# Datatable ingestion — ACTION artifacts in non-action/actions packages (step 5c)
# These actions are NOT caught by the controller-path reconciliation in step 5b
# (which requires an "action"/"actions" segment in the source path), so the
# datatable CSV is the only signal available.
# ---------------------------------------------------------------------------

@patch("strutsforge.pipeline.runner.commit_cluster", return_value="abc123")
@patch("strutsforge.pipeline.runner.run_rewrite")
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=Path("/fake/jar.jar"))
@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_non_action_package_action_not_in_gap_csv_marked_auto_migrated(
    mock_doctor, mock_scan, mock_plan, mock_scaffold, mock_git_init,
    mock_uncommitted, mock_verify, mock_jar, mock_rewrite, mock_commit,
    tmp_path,
):
    """ACTION not in action/actions package, absent from gap CSV → AUTO_MIGRATED via step 5c.

    Step 5b skips this action (no controller-path move signal — the source path
    has no 'action'/'actions' segment). Step 5c uses the datatable CSV as the
    authoritative converted-vs-gap signal and marks it AUTO_MIGRATED.
    """
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    mock_rewrite.return_value = MagicMock(
        success=True,
        changed_files=["src/main/java/com/example/handler/LeadAction.java"],
    )
    # CSV exists; LeadAction is NOT listed → it was fully converted.
    _write_gap_csv(output_dir, [
        "src/main/java/com/example/handler/PartialAction.java",  # some other action is a gap
    ])

    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    lead_id = "ACTION:src/java/com/example/handler/LeadAction.java"
    partial_id = "ACTION:src/java/com/example/handler/PartialAction.java"
    upsert_artifact(conn, Artifact(
        artifact_id=lead_id, artifact_type=ArtifactType.ACTION,
        source_file="src/java/com/example/handler/LeadAction.java",
    ))
    upsert_artifact(conn, Artifact(
        artifact_id=partial_id, artifact_type=ArtifactType.ACTION,
        source_file="src/java/com/example/handler/PartialAction.java",
    ))
    _seed_cluster(conn)
    conn.close()

    PipelineRunner(app_root=tmp_path, output_dir=output_dir, no_ai=True, recipes_root=Path("/fake")).run()

    conn = init_db(sf_dir / "manifest.sqlite")
    lead = get_artifact(conn, lead_id)
    partial = get_artifact(conn, partial_id)
    conn.close()

    assert lead.status == ArtifactStatus.AUTO_MIGRATED   # absent from CSV → converted
    assert partial.status != ArtifactStatus.AUTO_MIGRATED  # present in CSV → still a gap


@patch("strutsforge.pipeline.runner.commit_cluster", return_value="abc123")
@patch("strutsforge.pipeline.runner.run_rewrite")
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=Path("/fake/jar.jar"))
@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_non_action_package_action_in_gap_csv_stays_pending(
    mock_doctor, mock_scan, mock_plan, mock_scaffold, mock_git_init,
    mock_uncommitted, mock_verify, mock_jar, mock_rewrite, mock_commit,
    tmp_path,
):
    """ACTION not in action/actions package, present in gap CSV → NOT marked AUTO_MIGRATED."""
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    mock_rewrite.return_value = MagicMock(
        success=True,
        changed_files=["src/main/java/com/example/handler/LeadAction.java"],
    )
    _write_gap_csv(output_dir, [
        "src/main/java/com/example/handler/LeadAction.java",  # explicitly in gap CSV
    ])

    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    lead_id = "ACTION:src/java/com/example/handler/LeadAction.java"
    upsert_artifact(conn, Artifact(
        artifact_id=lead_id, artifact_type=ArtifactType.ACTION,
        source_file="src/java/com/example/handler/LeadAction.java",
    ))
    _seed_cluster(conn)
    conn.close()

    PipelineRunner(app_root=tmp_path, output_dir=output_dir, no_ai=True, recipes_root=Path("/fake")).run()

    conn = init_db(sf_dir / "manifest.sqlite")
    lead = get_artifact(conn, lead_id)
    conn.close()

    assert lead.status != ArtifactStatus.AUTO_MIGRATED  # in gap CSV → must stay as a gap


# ---------------------------------------------------------------------------
# Datatable ingestion — stale CSV guard: only the NEWEST timestamp dir is read.
# If the newest dir has no CSV (partial cluster failure), None is returned and
# no artifact is incorrectly marked AUTO_MIGRATED from an older run's CSV.
# ---------------------------------------------------------------------------

@patch("strutsforge.pipeline.runner.commit_cluster", return_value="abc123")
@patch("strutsforge.pipeline.runner.run_rewrite")
@patch("strutsforge.pipeline.runner.get_recipe_jar_path", return_value=Path("/fake/jar.jar"))
@patch("strutsforge.pipeline.runner.run_verify", return_value=_make_verify_ok())
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_stale_csv_not_used_when_newer_empty_dir_exists(
    mock_doctor, mock_scan, mock_plan, mock_scaffold, mock_git_init,
    mock_uncommitted, mock_verify, mock_jar, mock_rewrite, mock_commit,
    tmp_path,
):
    """Newer timestamp dir without CSV (partial failure) must NOT fall back to older CSV.

    Scenario: previous run wrote a CSV; current run created a newer timestamp dir
    but crashed before writing the CSV. Using the old CSV would incorrectly mark
    artifacts AUTO_MIGRATED that are still gaps in the current run.
    """
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    mock_rewrite.return_value = MagicMock(
        success=True,
        changed_files=["src/main/java/com/example/form/FileUploadForm.java"],
    )

    # Older timestamp dir HAS a CSV (FileUploadForm is not a gap → absent from CSV)
    old_csv_dir = output_dir / "target" / "rewrite" / "datatables" / "2026-06-14_10-00-00-000"
    old_csv_dir.mkdir(parents=True)
    csv_path = old_csv_dir / "com.strutsforge.recipes.tables.StrutsGapTable.csv"
    csv_path.write_text(
        "Source file,Artifact ID,Issue,Struts snippet,Suggested target\n"
        "Path to the source file.,The artifact identifier.,Description.,The Struts code.,Suggested Spring MVC.\n",
        encoding="utf-8",
    )

    # NEWER timestamp dir exists but has NO CSV (simulates a crash mid-run)
    new_empty_dir = output_dir / "target" / "rewrite" / "datatables" / "2026-06-15_12-00-00-000"
    new_empty_dir.mkdir(parents=True)
    # Deliberately no CSV in this dir

    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    form_id = "FORM:src/java/com/example/form/FileUploadForm.java"
    upsert_artifact(conn, Artifact(
        artifact_id=form_id, artifact_type=ArtifactType.FORM,
        source_file="src/java/com/example/form/FileUploadForm.java",
    ))
    _seed_cluster(conn)
    conn.close()

    PipelineRunner(app_root=tmp_path, output_dir=output_dir, no_ai=True, recipes_root=Path("/fake")).run()

    conn = init_db(sf_dir / "manifest.sqlite")
    form = get_artifact(conn, form_id)
    conn.close()

    # The stale CSV would have marked this AUTO_MIGRATED (form absent from old CSV).
    # The fix: newest dir has no CSV → None returned → no marking → form stays as gap.
    assert form.status != ArtifactStatus.AUTO_MIGRATED
