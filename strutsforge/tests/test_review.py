"""Tests for the deterministic Struts-residue scanner, the `review` CLI command,
the `run --all` handoff, and the residue attestation in the report."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from strutsforge.cli import app
from strutsforge.exit_codes import ExitCode
from strutsforge.review.residue import scan_residue, write_residue_json

runner = CliRunner()


def _make_dirty_project(root: Path) -> None:
    """Create a project containing one residue per category."""
    java_dir = root / "src" / "main" / "java" / "com" / "acme"
    java_dir.mkdir(parents=True)
    # action + import residue
    (java_dir / "LoginAction.java").write_text(
        "package com.acme;\n"
        "import org.apache.struts.action.Action;\n"
        "public class LoginAction extends Action {\n"
        "    public ActionForward execute(ActionMapping m) { return null; }\n"
        "}\n",
        encoding="utf-8",
    )
    # form residue
    (java_dir / "LoginForm.java").write_text(
        "package com.acme;\n"
        "public class LoginForm extends ActionForm {\n}\n",
        encoding="utf-8",
    )
    # interceptor residue
    (java_dir / "MyProcessor.java").write_text(
        "package com.acme;\n"
        "public class MyProcessor extends RequestProcessor {\n}\n",
        encoding="utf-8",
    )
    # config residue (by presence)
    web_inf = root / "src" / "main" / "webapp" / "WEB-INF"
    web_inf.mkdir(parents=True)
    (web_inf / "struts-config.xml").write_text("<struts-config/>\n", encoding="utf-8")
    (web_inf / "validation.xml").write_text("<form-validation/>\n", encoding="utf-8")
    # web.xml residue
    (web_inf / "web.xml").write_text(
        "<web-app>\n"
        "  <servlet-class>org.apache.struts.action.ActionServlet</servlet-class>\n"
        "  <url-pattern>*.do</url-pattern>\n"
        "</web-app>\n",
        encoding="utf-8",
    )
    # view residue
    jsp_dir = root / "src" / "main" / "webapp"
    (jsp_dir / "login.jsp").write_text(
        '<%@ taglib uri="http://struts.apache.org/tags-html" prefix="html" %>\n'
        '<html:form action="/login"/>\n',
        encoding="utf-8",
    )


def test_scan_residue_finds_all_categories(tmp_path):
    _make_dirty_project(tmp_path)
    report = scan_residue(tmp_path)

    assert not report.clean
    assert report.total_findings > 0
    for category in ("action", "form", "config", "interceptor", "view"):
        assert report.by_category.get(category, 0) > 0, f"missing {category}"


def test_scan_residue_clean_project(tmp_path):
    java_dir = tmp_path / "src" / "main" / "java" / "com" / "acme"
    java_dir.mkdir(parents=True)
    (java_dir / "LoginController.java").write_text(
        "package com.acme;\n"
        "import org.springframework.stereotype.Controller;\n"
        "@Controller public class LoginController {}\n",
        encoding="utf-8",
    )
    (tmp_path / "src" / "main" / "webapp").mkdir(parents=True)
    (tmp_path / "src" / "main" / "webapp" / "login.jsp").write_text(
        '<%@ taglib uri="http://www.springframework.org/tags/form" prefix="form" %>\n'
        '<form:form/>\n',
        encoding="utf-8",
    )
    report = scan_residue(tmp_path)
    assert report.clean
    assert report.total_findings == 0


def test_scan_skips_build_and_tool_dirs(tmp_path):
    # Residue inside target/ and .strutsforge/ must be ignored.
    (tmp_path / "target").mkdir()
    (tmp_path / "target" / "Old.java").write_text("class X extends Action {}\n", encoding="utf-8")
    (tmp_path / ".strutsforge").mkdir()
    (tmp_path / ".strutsforge" / "x.java").write_text("class Y extends ActionForm {}\n", encoding="utf-8")
    report = scan_residue(tmp_path)
    assert report.clean


def test_write_residue_json_camel_case(tmp_path):
    _make_dirty_project(tmp_path)
    report = scan_residue(tmp_path)
    out = tmp_path / ".strutsforge" / "residue.json"
    write_residue_json(report, out)
    data = json.loads(out.read_text())
    assert data["totalFindings"] == report.total_findings
    assert "byCategory" in data
    assert data["findings"][0]["suggestedTarget"]  # camelCase alias present


def test_cli_review_dirty_exits_one(tmp_path):
    _make_dirty_project(tmp_path)
    result = runner.invoke(app, ["review", str(tmp_path)])
    assert result.exit_code == ExitCode.GAPS_OR_VERIFY_FAILED
    assert (tmp_path / ".strutsforge" / "residue.json").exists()
    assert "residual Struts construct" in result.stdout


def test_cli_review_clean_exits_zero(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "App.java").write_text("class App {}\n", encoding="utf-8")
    result = runner.invoke(app, ["review", str(tmp_path)])
    assert result.exit_code == ExitCode.SUCCESS
    assert "CLEAN" in result.stdout


def test_cli_review_bad_path_usage_error(tmp_path):
    result = runner.invoke(app, ["review", str(tmp_path / "nope")])
    assert result.exit_code == ExitCode.USAGE_ERROR


def test_agent_layer_emits_orchestration_and_reviewer(tmp_path):
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    generate_agent_layer(tmp_path, get_logger())
    pb = tmp_path / ".strutsforge" / "playbooks"
    assert (pb / "migrate-all.SKILL.md").exists()
    assert (pb / "review-spring-migration.SKILL.md").exists()
    subagent = tmp_path / ".claude" / "agents" / "struts-migration-reviewer.md"
    assert subagent.exists()
    content = subagent.read_text()
    assert "name: struts-migration-reviewer" in content
    assert "strutsforge review" in content


def test_emit_all_handoff_writes_residue_and_playbooks(tmp_path):
    from strutsforge.cli import _emit_all_handoff

    _make_dirty_project(tmp_path)
    _emit_all_handoff(tmp_path)
    assert (tmp_path / ".strutsforge" / "residue.json").exists()
    assert (tmp_path / ".strutsforge" / "playbooks" / "migrate-all.SKILL.md").exists()


def test_report_residue_attestation(tmp_path):
    from strutsforge.pipeline.stages.report import _load_residue, run_report  # noqa: F401

    # clean attestation
    (tmp_path / ".strutsforge").mkdir()
    (tmp_path / ".strutsforge" / "residue.json").write_text(
        json.dumps({"clean": True, "totalFindings": 0, "byCategory": {}}),
        encoding="utf-8",
    )
    loaded = _load_residue(tmp_path)
    assert loaded["clean"] is True
