"""Tests for Story 3.3 — coverage report."""
from __future__ import annotations

import pytest
from typer.testing import CliRunner

from strutsforge.cli import app
from strutsforge.exit_codes import ExitCode
from strutsforge.logging import get_logger
from strutsforge.pipeline.stages.report import run_report
from strutsforge.state.manifest import (
    count_artifacts_by_status,
    init_db,
    record_engine_run,
    upsert_artifact,
    upsert_gap,
)
from strutsforge.state.models import (
    Artifact,
    ArtifactStatus,
    ArtifactType,
    EngineRun,
    Gap,
    GapStatus,
)

runner = CliRunner()


def test_run_report_empty_manifest(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    text = run_report(tmp_path, conn, get_logger())
    assert "StrutsForge Coverage Report" in text
    assert "Total artifacts" in text
    assert "Manual / Runtime Audit Checklist" in text


def test_run_report_auto_pct(tmp_path) -> None:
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
    assert "10" in text


def test_run_report_shows_gaps_by_category(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    upsert_gap(conn, Gap(id="GAP-JSP-0001", artifact_type=ArtifactType.JSP_TAG,
                         source_file="a.jsp", status=GapStatus.GAP_OPEN))
    upsert_gap(conn, Gap(id="GAP-ACTION-0001", artifact_type=ArtifactType.ACTION,
                         source_file="b.java", status=GapStatus.GAP_OPEN))
    text = run_report(tmp_path, conn, get_logger())
    assert "Gaps by Category" in text
    assert "JSP_TAG" in text
    assert "ACTION" in text


def test_run_report_shows_failed_runs(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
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


def test_run_report_no_ai_flag(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    text = run_report(tmp_path, conn, get_logger(), no_ai=True)
    assert "--no-ai" in text


def test_run_report_checklist_has_items(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    text = run_report(tmp_path, conn, get_logger())
    assert "Manual / Runtime Audit Checklist" in text
    assert "dynamic" in text.lower() or "requestprocessor" in text.lower()


def test_cli_report_command(tmp_path) -> None:
    (tmp_path / ".strutsforge").mkdir()
    init_db(tmp_path / ".strutsforge" / "manifest.sqlite")
    result = runner.invoke(app, ["report", str(tmp_path)])
    assert result.exit_code == 0
    assert "StrutsForge Coverage Report" in result.output


def test_cli_report_missing_manifest(tmp_path) -> None:
    result = runner.invoke(app, ["report", str(tmp_path)])
    assert result.exit_code == int(ExitCode.USAGE_ERROR)


def test_count_artifacts_by_status(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    upsert_artifact(conn, Artifact(
        artifact_id="A:a.java",
        artifact_type=ArtifactType.ACTION,
        source_file="a.java",
        status=ArtifactStatus.AUTO_MIGRATED,
    ))
    upsert_artifact(conn, Artifact(
        artifact_id="B:b.java",
        artifact_type=ArtifactType.ACTION,
        source_file="b.java",
        status=ArtifactStatus.GAP_OPEN,
    ))
    counts = count_artifacts_by_status(conn)
    assert counts["auto-migrated"] == 1
    assert counts["gap-open"] == 1
