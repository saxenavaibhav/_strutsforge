"""Tests for pydantic models in state/models.py (Story 1.3 + 1.5)."""

from __future__ import annotations

import pytest

from strutsforge.state.models import (
    SCHEMA_VERSION,
    Artifact,
    ArtifactStatus,
    ArtifactType,
    EngineRun,
    FeatureVariant,
)


# ---------------------------------------------------------------------------
# ArtifactType
# ---------------------------------------------------------------------------

def test_artifact_type_has_exactly_14_values() -> None:
    assert len(ArtifactType) == 14


def test_artifact_type_closed_set() -> None:
    expected = {
        "ACTION",
        "DISPATCH_ACTION",
        "FORM",
        "DYNA_FORM",
        "FORWARD",
        "VALIDATION",
        "TILES",
        "MESSAGE",
        "JSP_TAG",
        "TLD",
        "REQUEST_PROCESSOR",
        "PLUGIN",
        "WEB_XML",
        "UNCLASSIFIED",
    }
    assert {t.value for t in ArtifactType} == expected


# ---------------------------------------------------------------------------
# ArtifactStatus
# ---------------------------------------------------------------------------

def test_artifact_status_state_machine_values() -> None:
    expected = {"pending", "auto-migrated", "gap-open", "resolved", "failed", "ignored"}
    assert {s.value for s in ArtifactStatus} == expected


def test_artifact_status_pending_is_default() -> None:
    art = Artifact(
        artifact_id="ACTION:foo.java",
        artifact_type=ArtifactType.ACTION,
        source_file="foo.java",
    )
    assert art.status == ArtifactStatus.PENDING


# ---------------------------------------------------------------------------
# FeatureVariant
# ---------------------------------------------------------------------------

def test_feature_variant_values() -> None:
    expected = {"DispatchAction", "DynaActionForm", "RequestProcessor", "PlugIn"}
    assert {v.value for v in FeatureVariant} == expected


# ---------------------------------------------------------------------------
# Artifact serialization round-trip
# ---------------------------------------------------------------------------

def test_artifact_round_trip_minimal() -> None:
    art = Artifact(
        artifact_id="ACTION:src/MyAction.java",
        artifact_type=ArtifactType.ACTION,
        source_file="src/MyAction.java",
    )
    data = art.model_dump()
    restored = Artifact(**data)
    assert restored == art


def test_artifact_round_trip_full() -> None:
    art = Artifact(
        artifact_id="DISPATCH_ACTION:src/SearchAction.java",
        artifact_type=ArtifactType.DISPATCH_ACTION,
        source_file="src/SearchAction.java",
        status=ArtifactStatus.AUTO_MIGRATED,
        feature_variants=[FeatureVariant.DISPATCH_ACTION, FeatureVariant.REQUEST_PROCESSOR],
        cluster_id="cluster-1",
        schema_version=SCHEMA_VERSION,
    )
    data = art.model_dump()
    restored = Artifact(**data)
    assert restored == art
    assert restored.feature_variants == [FeatureVariant.DISPATCH_ACTION, FeatureVariant.REQUEST_PROCESSOR]


def test_artifact_schema_version_default() -> None:
    art = Artifact(
        artifact_id="JSP_TAG:views/index.jsp",
        artifact_type=ArtifactType.JSP_TAG,
        source_file="views/index.jsp",
    )
    assert art.schema_version == SCHEMA_VERSION


def test_artifact_feature_variants_default_empty() -> None:
    art = Artifact(
        artifact_id="FORM:src/LoginForm.java",
        artifact_type=ArtifactType.FORM,
        source_file="src/LoginForm.java",
    )
    assert art.feature_variants == []


def test_artifact_cluster_id_default_none() -> None:
    art = Artifact(
        artifact_id="TILES:WEB-INF/tiles-defs.xml",
        artifact_type=ArtifactType.TILES,
        source_file="WEB-INF/tiles-defs.xml",
    )
    assert art.cluster_id is None


# ===========================================================================
# EngineRun model — Story 1.5, Task 4
# ===========================================================================

def test_engine_run_defaults() -> None:
    run = EngineRun(
        run_id="run-001",
        stage="openrewrite",
        started_at="2026-06-13T00:00:00+00:00",
    )
    assert run.success is False
    assert run.changed_files == []
    assert run.cluster_id is None
    assert run.completed_at is None
    assert run.exit_code is None
    assert run.error_detail is None


def test_engine_run_success_fields() -> None:
    run = EngineRun(
        run_id="run-ok",
        stage="openrewrite",
        started_at="2026-06-13T00:00:00+00:00",
        completed_at="2026-06-13T00:05:00+00:00",
        success=True,
        exit_code=0,
        changed_files=["src/Foo.java"],
    )
    assert run.success is True
    assert run.exit_code == 0
    assert run.changed_files == ["src/Foo.java"]
    assert run.error_detail is None


def test_engine_run_failure_fields() -> None:
    run = EngineRun(
        run_id="run-fail",
        stage="openrewrite",
        started_at="2026-06-13T00:00:00+00:00",
        success=False,
        exit_code=1,
        error_detail="BUILD FAILED",
    )
    assert run.success is False
    assert run.exit_code == 1
    assert run.error_detail == "BUILD FAILED"


def test_engine_run_timeout_exit_code() -> None:
    run = EngineRun(
        run_id="run-timeout",
        stage="openrewrite",
        started_at="2026-06-13T00:00:00+00:00",
        success=False,
        exit_code=-1,
        error_detail="Command timed out after 600 seconds",
    )
    assert run.exit_code == -1


def test_engine_run_compile_stage() -> None:
    run = EngineRun(
        run_id="run-compile-01",
        stage="compile",
        started_at="2026-06-13T01:00:00+00:00",
        success=True,
        exit_code=0,
    )
    assert run.stage == "compile"


def test_engine_run_round_trip() -> None:
    run = EngineRun(
        run_id="run-rt",
        stage="openrewrite",
        cluster_id="cluster-login",
        started_at="2026-06-13T00:00:00+00:00",
        completed_at="2026-06-13T00:08:00+00:00",
        success=True,
        exit_code=0,
        changed_files=["src/A.java", "src/B.java"],
    )
    data = run.model_dump()
    restored = EngineRun(**data)
    assert restored == run
    assert restored.changed_files == ["src/A.java", "src/B.java"]
    assert restored.cluster_id == "cluster-login"
