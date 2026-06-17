"""Tests for manifest.py — gaps table (Story 2.2)."""

from __future__ import annotations

import pytest

from strutsforge.jsp.transformer import GapRecord
from strutsforge.state.manifest import init_db, list_gaps, record_gap


def _make_gap(**kwargs) -> GapRecord:
    defaults = dict(
        gap_id="GAP-JSP-0001",
        source_file="WEB-INF/views/login.jsp",
        line_range="10-10",
        struts_snippet='<logic:forward name="success" />',
        suggested_spring_target="manual migration required",
        instructions="Unmappable tag",
        artifact_type="JSP_TAG",
        status="gap-open",
        attempts=0,
    )
    defaults.update(kwargs)
    return GapRecord(**defaults)


class TestRecordGap:
    def test_record_gap_inserts_and_list_retrieves(self) -> None:
        conn = init_db(":memory:")
        g = _make_gap()
        record_gap(conn, g)
        gaps = list_gaps(conn)
        assert len(gaps) == 1
        assert gaps[0].source_file == "WEB-INF/views/login.jsp"
        assert gaps[0].artifact_type == "JSP_TAG"

    def test_record_gap_assigns_global_id(self) -> None:
        conn = init_db(":memory:")
        g = _make_gap(gap_id="temp-local-id")
        record_gap(conn, g)
        # After record_gap, gap_id should be reassigned to global format
        assert g.gap_id.startswith("GAP-")
        assert g.gap_id != "temp-local-id"

    def test_gap_id_format_zero_padded_4_digits(self) -> None:
        conn = init_db(":memory:")
        g = _make_gap()
        record_gap(conn, g)
        # First JSP_TAG gap → GAP-JSP-TAG-0001
        assert "0001" in g.gap_id

    def test_multiple_gaps_get_sequential_ids(self) -> None:
        conn = init_db(":memory:")
        ids = []
        for _ in range(3):
            g = _make_gap()
            record_gap(conn, g)
            ids.append(g.gap_id)
        assert len(set(ids)) == 3, "All gap IDs must be unique"

    def test_record_gap_invalid_status_raises_value_error(self) -> None:
        conn = init_db(":memory:")
        g = _make_gap(status="bogus-status")
        with pytest.raises(ValueError):
            record_gap(conn, g)

    def test_list_gaps_filters_by_artifact_type(self) -> None:
        conn = init_db(":memory:")
        g1 = _make_gap(artifact_type="JSP_TAG")
        g2 = _make_gap(artifact_type="TLD")
        record_gap(conn, g1)
        record_gap(conn, g2)
        jsp_gaps = list_gaps(conn, artifact_type="JSP_TAG")
        assert len(jsp_gaps) == 1
        assert jsp_gaps[0].artifact_type == "JSP_TAG"

    def test_list_gaps_no_filter_returns_all(self) -> None:
        conn = init_db(":memory:")
        for i in range(3):
            record_gap(conn, _make_gap())
        all_gaps = list_gaps(conn)
        assert len(all_gaps) == 3

    def test_record_gap_preserves_snippet_and_instructions(self) -> None:
        conn = init_db(":memory:")
        snippet = '<tiles:insert attribute="body" />'
        instr = "Tiles tag — needs manual layout migration"
        g = _make_gap(struts_snippet=snippet, instructions=instr)
        record_gap(conn, g)
        retrieved = list_gaps(conn)[0]
        assert retrieved.struts_snippet == snippet
        assert retrieved.instructions == instr

    def test_record_gap_type_error_for_non_gap_record(self) -> None:
        conn = init_db(":memory:")
        with pytest.raises(TypeError):
            record_gap(conn, {"gap_id": "x"})  # type: ignore[arg-type]
