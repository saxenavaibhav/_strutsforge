"""Tests for pipeline/stages/jsp_transform.py — Stories 2.1 (declaration-swap) and 2.2 (tag transforms + gaps)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from strutsforge.pipeline.stages.jsp_transform import run_jsp_transform
from strutsforge.state.manifest import init_db


def _make_app_root(tmp_path: Path) -> Path:
    """Create a minimal Struts app root with one JSP."""
    app_root = tmp_path / "struts-app"
    app_root.mkdir()
    jsp = app_root / "WEB-INF" / "views" / "login.jsp"
    jsp.parent.mkdir(parents=True)
    jsp.write_text(
        '<%@ taglib uri="http://struts.apache.org/tags-html" prefix="html" %>\n'
        '<html:form action="/login.do">\n'
        '</html:form>',
        encoding="utf-8",
    )
    return app_root


def _make_output_dir(tmp_path: Path) -> Path:
    """Create output directory structure matching Story 1.8 scaffold."""
    out = tmp_path / "struts-app-migrated"
    (out / "src" / "main" / "webapp" / "WEB-INF" / "views").mkdir(parents=True)
    return out


class TestRunJspTransform:
    def test_jsps_copied_to_output(self, tmp_path: Path) -> None:
        app_root = _make_app_root(tmp_path)
        out = _make_output_dir(tmp_path)
        conn = init_db(":memory:")
        from strutsforge.logging import get_logger
        log = get_logger()
        run_jsp_transform(app_root, out, conn, log)
        # JSP should appear in output webapp dir
        copied = list((out / "src" / "main" / "webapp").rglob("*.jsp"))
        assert len(copied) >= 1

    def test_transformed_jsp_has_spring_form_taglib(self, tmp_path: Path) -> None:
        app_root = _make_app_root(tmp_path)
        out = _make_output_dir(tmp_path)
        conn = init_db(":memory:")
        from strutsforge.logging import get_logger
        log = get_logger()
        run_jsp_transform(app_root, out, conn, log)
        jsps = list((out / "src" / "main" / "webapp").rglob("*.jsp"))
        assert jsps, "No JSP files in output"
        content = jsps[0].read_text(encoding="utf-8")
        assert "springframework" in content

    def test_struts_declaration_removed_from_output(self, tmp_path: Path) -> None:
        app_root = _make_app_root(tmp_path)
        out = _make_output_dir(tmp_path)
        conn = init_db(":memory:")
        from strutsforge.logging import get_logger
        log = get_logger()
        run_jsp_transform(app_root, out, conn, log)
        jsps = list((out / "src" / "main" / "webapp").rglob("*.jsp"))
        content = jsps[0].read_text(encoding="utf-8")
        assert "struts.apache.org/tags-html" not in content

    def test_no_jsps_returns_success(self, tmp_path: Path) -> None:
        app_root = tmp_path / "empty-app"
        app_root.mkdir()
        out = _make_output_dir(tmp_path)
        conn = init_db(":memory:")
        from strutsforge.logging import get_logger
        log = get_logger()
        result = run_jsp_transform(app_root, out, conn, log)
        assert result == 0

    def test_idempotent_second_run(self, tmp_path: Path) -> None:
        app_root = _make_app_root(tmp_path)
        out = _make_output_dir(tmp_path)
        conn = init_db(":memory:")
        from strutsforge.logging import get_logger
        log = get_logger()
        run_jsp_transform(app_root, out, conn, log)
        first = list((out / "src" / "main" / "webapp").rglob("*.jsp"))[0].read_text()
        # Second run
        run_jsp_transform(app_root, out, conn, log)
        second = list((out / "src" / "main" / "webapp").rglob("*.jsp"))[0].read_text()
        assert first == second

    def test_tag_file_also_processed(self, tmp_path: Path) -> None:
        app_root = tmp_path / "struts-app-tag"
        app_root.mkdir()
        tag = app_root / "WEB-INF" / "tags" / "header.tag"
        tag.parent.mkdir(parents=True)
        tag.write_text(
            '<%@ taglib uri="http://struts.apache.org/tags-html" prefix="html" %>',
            encoding="utf-8",
        )
        out = _make_output_dir(tmp_path)
        conn = init_db(":memory:")
        from strutsforge.logging import get_logger
        log = get_logger()
        run_jsp_transform(app_root, out, conn, log)
        tags = list((out / "src" / "main" / "webapp").rglob("*.tag"))
        assert tags, "No .tag files in output"
        content = tags[0].read_text()
        assert "springframework" in content

    def test_unmappable_tags_recorded_as_gaps(self, tmp_path: Path) -> None:
        """Gaps from unmappable tags must be recorded in the manifest."""
        app_root = tmp_path / "struts-app-gaps"
        app_root.mkdir()
        jsp = app_root / "WEB-INF" / "views" / "home.jsp"
        jsp.parent.mkdir(parents=True)
        jsp.write_text(
            '<logic:forward name="success" />\n<tiles:insert attribute="header" />',
            encoding="utf-8",
        )
        out = _make_output_dir(tmp_path)
        conn = init_db(":memory:")
        from strutsforge.logging import get_logger
        from strutsforge.state.manifest import list_gaps
        log = get_logger()
        run_jsp_transform(app_root, out, conn, log)
        gaps = list_gaps(conn)
        assert len(gaps) >= 2  # at least two unmappable tags

    def test_mapped_tags_transformed_in_output(self, tmp_path: Path) -> None:
        """html:text should be rewritten to form:input in the output JSP."""
        app_root = tmp_path / "struts-app-mapped"
        app_root.mkdir()
        jsp = app_root / "WEB-INF" / "views" / "form.jsp"
        jsp.parent.mkdir(parents=True)
        jsp.write_text(
            '<%@ taglib uri="http://struts.apache.org/tags-html" prefix="html" %>\n'
            '<html:text property="username" />',
            encoding="utf-8",
        )
        out = _make_output_dir(tmp_path)
        conn = init_db(":memory:")
        from strutsforge.logging import get_logger
        log = get_logger()
        run_jsp_transform(app_root, out, conn, log)
        jsps = list((out / "src" / "main" / "webapp").rglob("*.jsp"))
        content = jsps[0].read_text(encoding="utf-8")
        assert "<form:input" in content
        assert 'path="username"' in content

    def test_gap_source_file_relative_to_output_dir(self, tmp_path: Path) -> None:
        """Recorded gap source_file must be relative to output_dir."""
        app_root = tmp_path / "struts-app-rel"
        app_root.mkdir()
        jsp = app_root / "views" / "x.jsp"
        jsp.parent.mkdir(parents=True)
        jsp.write_text('<logic:forward name="home" />', encoding="utf-8")
        out = _make_output_dir(tmp_path)
        conn = init_db(":memory:")
        from strutsforge.logging import get_logger
        from strutsforge.state.manifest import list_gaps
        log = get_logger()
        run_jsp_transform(app_root, out, conn, log)
        gaps = list_gaps(conn)
        assert gaps, "Expected at least one gap"
        # source_file must not start with '/' and must not contain the output_dir prefix
        assert not gaps[0].source_file.startswith(str(out))
        assert "x.jsp" in gaps[0].source_file
