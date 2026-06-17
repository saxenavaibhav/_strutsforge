"""Tests for Story 3.2 — completeness invariant: catch-all & reconciliation."""
from __future__ import annotations

from strutsforge.gaps.completeness import CompletenessResult, run_completeness_check
from strutsforge.state.manifest import (
    count_scanned_files,
    get_artifact,
    init_db,
    list_gaps,
    list_scanned_files,
    record_scanned_file,
    upsert_artifact,
)
from strutsforge.state.models import Artifact, ArtifactStatus, ArtifactType
from strutsforge.logging import get_logger


def _get_logger():
    return get_logger()


def test_pending_artifact_promoted_to_gap(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    upsert_artifact(conn, Artifact(
        artifact_id="UNCLASSIFIED:some/weird.xml",
        artifact_type=ArtifactType.UNCLASSIFIED,
        source_file="some/weird.xml",
        status=ArtifactStatus.PENDING,
    ))
    result = run_completeness_check(conn, _get_logger())
    assert result.promoted_count == 1
    gaps = list_gaps(conn)
    assert len(gaps) == 1
    assert gaps[0].artifact_type == ArtifactType.UNCLASSIFIED
    art = get_artifact(conn, "UNCLASSIFIED:some/weird.xml")
    assert art is not None
    assert art.status == ArtifactStatus.GAP_OPEN


def test_auto_migrated_not_promoted(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    upsert_artifact(conn, Artifact(
        artifact_id="ACTION:src/Foo.java",
        artifact_type=ArtifactType.ACTION,
        source_file="src/Foo.java",
        status=ArtifactStatus.AUTO_MIGRATED,
    ))
    result = run_completeness_check(conn, _get_logger())
    assert result.promoted_count == 0
    assert list_gaps(conn) == []


def test_reconciliation_ok_when_all_files_classified(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    record_scanned_file(conn, "src/A.java")
    upsert_artifact(conn, Artifact(
        artifact_id="ACTION:src/A.java",
        artifact_type=ArtifactType.ACTION,
        source_file="src/A.java",
        status=ArtifactStatus.AUTO_MIGRATED,
    ))
    result = run_completeness_check(conn, _get_logger())
    assert result.reconciliation_ok is True
    assert result.unmatched_files == []


def test_reconciliation_fails_for_unmatched_file(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    record_scanned_file(conn, "src/Mystery.java")
    result = run_completeness_check(conn, _get_logger())
    assert result.reconciliation_ok is False
    assert "src/Mystery.java" in result.unmatched_files


def test_multiple_pending_all_promoted(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    for i in range(3):
        upsert_artifact(conn, Artifact(
            artifact_id=f"UNCLASSIFIED:f{i}.xml",
            artifact_type=ArtifactType.UNCLASSIFIED,
            source_file=f"f{i}.xml",
            status=ArtifactStatus.PENDING,
        ))
    result = run_completeness_check(conn, _get_logger())
    assert result.promoted_count == 3
    assert len(list_gaps(conn)) == 3


def test_record_scanned_file_idempotent(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    record_scanned_file(conn, "src/A.java")
    record_scanned_file(conn, "src/A.java")
    assert count_scanned_files(conn) == 1


def test_completeness_result_fields_present(tmp_path) -> None:
    conn = init_db(tmp_path / "m.sqlite")
    result = run_completeness_check(conn, _get_logger())
    assert hasattr(result, "total_scanned")
    assert hasattr(result, "total_classified")
    assert hasattr(result, "promoted_count")
    assert hasattr(result, "reconciliation_ok")
    assert hasattr(result, "unmatched_files")
    assert result.total_scanned == 0
    assert result.total_classified == 0
    assert result.promoted_count == 0
    assert result.reconciliation_ok is True
    assert result.unmatched_files == []
