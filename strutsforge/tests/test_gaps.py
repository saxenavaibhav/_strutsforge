"""Tests for Story 3.1 — versioned gaps.json exporter."""
from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from strutsforge.gaps.exporter import export_gaps_json
from strutsforge.pipeline.stages.gap_report import run_gap_report
from strutsforge.state.manifest import (
    count_gaps_by_type,
    init_db,
    list_gaps,
    next_gap_sequence,
    upsert_gap,
)
from strutsforge.state.models import ArtifactType, Gap, GapStatus, GapsDocument
from strutsforge.logging import get_logger


def _make_gap(**kwargs) -> Gap:
    defaults = dict(
        id="GAP-JSP-0001",
        artifact_type=ArtifactType.JSP_TAG,
        source_file="WEB-INF/views/login.jsp",
    )
    defaults.update(kwargs)
    return Gap(**defaults)


def test_gap_camel_case_serialization() -> None:
    gap = Gap(
        id="GAP-JSP-0001",
        artifact_type=ArtifactType.JSP_TAG,
        source_file="WEB-INF/views/login.jsp",
        line_range=[42, 42],
        struts_snippet="<html:form action='/login'>",
        status=GapStatus.GAP_OPEN,
    )
    data = gap.model_dump(by_alias=True)
    assert "artifactType" in data
    assert "sourceFile" in data
    assert "lineRange" in data
    assert "schemaVersion" in data
    assert "strutsSnippet" in data
    assert "suggestedSpringTarget" in data


def test_gaps_document_json_round_trip(tmp_path) -> None:
    gap = _make_gap(line_range=[1, 2])
    doc = GapsDocument(gaps=[gap])
    path = tmp_path / "gaps.json"
    path.write_text(json.dumps(doc.model_dump(by_alias=True)), encoding="utf-8")
    loaded = GapsDocument.model_validate(json.loads(path.read_text()))
    assert loaded.schema_version == doc.schema_version
    assert len(loaded.gaps) == len(doc.gaps)


def test_gap_status_closed_set() -> None:
    expected = {"pending", "gap-open", "resolved", "failed", "ignored"}
    assert {s.value for s in GapStatus} == expected


def test_gap_invalid_status_rejected() -> None:
    with pytest.raises(ValidationError):
        Gap(
            id="G-1",
            artifact_type=ArtifactType.JSP_TAG,
            source_file="a.jsp",
            status="not-a-real-status",
        )


def test_upsert_and_list_gaps(tmp_path) -> None:
    conn = init_db(tmp_path / "manifest.sqlite")
    gap = Gap(id="GAP-JSP-0001", artifact_type=ArtifactType.JSP_TAG, source_file="a.jsp")
    upsert_gap(conn, gap)
    gaps = list_gaps(conn)
    assert len(gaps) == 1
    assert gaps[0].id == "GAP-JSP-0001"


def test_export_gaps_json_writes_valid_json(tmp_path) -> None:
    conn = init_db(tmp_path / "manifest.sqlite")
    gap = Gap(id="GAP-JSP-0001", artifact_type=ArtifactType.JSP_TAG, source_file="a.jsp")
    upsert_gap(conn, gap)
    out = tmp_path / "gaps.json"
    doc = export_gaps_json(conn, out)
    assert out.exists()
    data = json.loads(out.read_text())
    assert "schemaVersion" in data
    assert isinstance(data["gaps"], list)
    assert data["gaps"][0]["id"] == "GAP-JSP-0001"


def test_run_gap_report_scans_jsp_markers(tmp_path) -> None:
    conn = init_db(tmp_path / "manifest.sqlite")
    # Create a fake JSP with a STRUTSFORGE-GAP marker
    webapp = tmp_path / "src" / "main" / "webapp"
    webapp.mkdir(parents=True)
    (webapp / "login.jsp").write_text(
        "<%-- STRUTSFORGE-GAP:0042 --%>\n<html:form action='/login'>\n",
        encoding="utf-8",
    )
    log = get_logger()
    run_gap_report(tmp_path, conn, log)
    gaps = list_gaps(conn)
    assert len(gaps) == 1
    assert "JSP" in gaps[0].id


def test_json_schema_export(tmp_path) -> None:
    from strutsforge.gaps.schema_export import export_json_schema
    path = export_json_schema(tmp_path)
    data = json.loads(path.read_text())
    assert "title" in data or "$schema" in data


def test_count_gaps_by_type(tmp_path) -> None:
    conn = init_db(tmp_path / "manifest.sqlite")
    upsert_gap(conn, Gap(id="GAP-JSP-0001", artifact_type=ArtifactType.JSP_TAG, source_file="a.jsp"))
    upsert_gap(conn, Gap(id="GAP-JSP-0002", artifact_type=ArtifactType.JSP_TAG, source_file="b.jsp"))
    upsert_gap(conn, Gap(id="GAP-ACTION-0001", artifact_type=ArtifactType.ACTION, source_file="c.java"))
    counts = count_gaps_by_type(conn)
    assert counts["JSP_TAG"] == 2
    assert counts["ACTION"] == 1


def test_next_gap_sequence(tmp_path) -> None:
    conn = init_db(tmp_path / "manifest.sqlite")
    assert next_gap_sequence(conn, "JSP") == 1
    upsert_gap(conn, Gap(id="GAP-JSP-0001", artifact_type=ArtifactType.JSP_TAG, source_file="a.jsp"))
    assert next_gap_sequence(conn, "JSP") == 2
