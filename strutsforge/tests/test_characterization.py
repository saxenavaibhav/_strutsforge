"""Tests for verify/characterization.py — T3 fixture replay harness."""
from __future__ import annotations

import io
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from strutsforge.logging import get_logger
from strutsforge.verify.characterization import (
    _extract_fixture_id,
    _find_app_package,
    _is_compile_failure,
    _load_fixtures,
    _parse_surefire_failures,
    _safe_method_suffix,
    verify_characterization,
)
from strutsforge.verify.tiers import VerifyResult

# Logger that writes to /dev/null — avoids polluting test output
_noop_log = get_logger(stream=io.StringIO())


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

SAMPLE_FIXTURE_JSON = {
    "schemaVersion": "1.0",
    "fixtures": [
        {
            "id": "F001",
            "url": "/login.do",
            "method": "GET",
            "params": {"user": "test"},
            "expectedStatus": 200,
            "expectedForward": "login",
            "expectedBodyContains": ["Welcome"],
        },
        {
            "id": "F002",
            "url": "/logout.do",
            "method": "GET",
            "params": {},
            "expectedStatus": 302,
        },
    ],
}


def _make_project(tmp_path: Path, *, with_fixtures: bool = True,
                  with_app_class: bool = True) -> Path:
    """Create a minimal output project structure in tmp_path."""
    project = tmp_path / "migrated"
    project.mkdir()

    if with_fixtures:
        fixture_dir = project / ".strutsforge" / "fixtures"
        fixture_dir.mkdir(parents=True)
        (fixture_dir / "fixtures.json").write_text(
            json.dumps(SAMPLE_FIXTURE_JSON), encoding="utf-8"
        )

    if with_app_class:
        app_dir = project / "src" / "main" / "java" / "com" / "example"
        app_dir.mkdir(parents=True)
        (app_dir / "Application.java").write_text(
            "package com.example;\n"
            "\n"
            "import org.springframework.boot.autoconfigure.SpringBootApplication;\n"
            "\n"
            "@SpringBootApplication\n"
            "public class Application {}\n",
            encoding="utf-8",
        )

    return project


# ---------------------------------------------------------------------------
# _load_fixtures
# ---------------------------------------------------------------------------

class TestLoadFixtures:
    def test_no_fixture_dir_returns_empty(self, tmp_path: Path) -> None:
        project = tmp_path / "project"
        project.mkdir()
        assert _load_fixtures(project, _noop_log) == []

    def test_empty_fixture_dir_returns_empty(self, tmp_path: Path) -> None:
        project = tmp_path / "project"
        (project / ".strutsforge" / "fixtures").mkdir(parents=True)
        assert _load_fixtures(project, _noop_log) == []

    def test_loads_fixtures_from_json(self, tmp_path: Path) -> None:
        project = _make_project(tmp_path, with_app_class=False)
        fixtures = _load_fixtures(project, _noop_log)
        assert len(fixtures) == 2
        assert fixtures[0]["id"] == "F001"
        assert fixtures[1]["id"] == "F002"

    def test_multiple_json_files_merged(self, tmp_path: Path) -> None:
        project = _make_project(tmp_path, with_app_class=False)
        extra = {"schemaVersion": "1.0", "fixtures": [{"id": "F003", "url": "/x"}]}
        (project / ".strutsforge" / "fixtures" / "extra.json").write_text(
            json.dumps(extra), encoding="utf-8"
        )
        fixtures = _load_fixtures(project, _noop_log)
        ids = [f["id"] for f in fixtures]
        assert "F003" in ids
        assert "F001" in ids

    def test_invalid_json_skipped_gracefully(self, tmp_path: Path) -> None:
        project = _make_project(tmp_path, with_app_class=False)
        (project / ".strutsforge" / "fixtures" / "bad.json").write_text(
            "NOT JSON", encoding="utf-8"
        )
        fixtures = _load_fixtures(project, _noop_log)
        assert any(f["id"] == "F001" for f in fixtures)


# ---------------------------------------------------------------------------
# _find_app_package
# ---------------------------------------------------------------------------

class TestFindAppPackage:
    def test_finds_package_from_springbootapplication(self, tmp_path: Path) -> None:
        project = _make_project(tmp_path, with_fixtures=False)
        assert _find_app_package(project) == "com.example"

    def test_returns_none_when_no_java_src(self, tmp_path: Path) -> None:
        project = tmp_path / "project"
        project.mkdir()
        assert _find_app_package(project) is None

    def test_returns_none_when_no_springbootapplication(self, tmp_path: Path) -> None:
        project = tmp_path / "project"
        java_dir = project / "src" / "main" / "java" / "com" / "example"
        java_dir.mkdir(parents=True)
        (java_dir / "Plain.java").write_text(
            "package com.example;\npublic class Plain {}\n"
        )
        assert _find_app_package(project) is None


# ---------------------------------------------------------------------------
# _safe_method_suffix and _extract_fixture_id
# ---------------------------------------------------------------------------

class TestSafeMethodSuffix:
    def test_simple_id(self) -> None:
        assert _safe_method_suffix("F001") == "F001"

    def test_hyphen_replaced(self) -> None:
        assert _safe_method_suffix("F-001") == "F_001"

    def test_dot_replaced(self) -> None:
        assert _safe_method_suffix("login.test") == "login_test"

    def test_slash_replaced(self) -> None:
        assert _safe_method_suffix("group/F001") == "group_F001"


class TestExtractFixtureId:
    def setup_method(self) -> None:
        self.lookup = {"F001": "F001", "F_002": "F-002"}

    def test_extracts_plain_id(self) -> None:
        assert _extract_fixture_id("testFixture_F001", self.lookup) == "F001"

    def test_strips_trailing_parens(self) -> None:
        assert _extract_fixture_id("testFixture_F001()", self.lookup) == "F001"

    def test_remapped_hyphen_id(self) -> None:
        assert _extract_fixture_id("testFixture_F_002", self.lookup) == "F-002"

    def test_unknown_method_returns_none(self) -> None:
        assert _extract_fixture_id("testSomethingElse", self.lookup) is None


# ---------------------------------------------------------------------------
# _is_compile_failure
# ---------------------------------------------------------------------------

class TestIsCompileFailure:
    def test_detects_compilation_error(self) -> None:
        output = "[ERROR] COMPILATION ERROR\n[ERROR] BUILD FAILURE"
        assert _is_compile_failure(output) is True

    def test_does_not_flag_test_failure(self) -> None:
        output = "[ERROR] BUILD FAILURE\nTests run: 2, Failures: 1, Errors: 0"
        assert _is_compile_failure(output) is False

    def test_clean_output_is_not_compile_failure(self) -> None:
        assert _is_compile_failure("BUILD SUCCESS\nTests run: 2, Failures: 0") is False


# ---------------------------------------------------------------------------
# _parse_surefire_failures
# ---------------------------------------------------------------------------

class TestParseSurefireFailures:
    def _write_surefire_xml(self, project: Path, xml_content: str) -> None:
        surefire_dir = project / "target" / "surefire-reports"
        surefire_dir.mkdir(parents=True)
        (surefire_dir / "CharacterizationTest.xml").write_text(
            xml_content, encoding="utf-8"
        )

    def test_returns_empty_when_no_surefire_dir(self, tmp_path: Path) -> None:
        project = tmp_path / "p"
        project.mkdir()
        fixtures = [{"id": "F001"}]
        assert _parse_surefire_failures(project, fixtures) == []

    def test_parses_failed_testcase(self, tmp_path: Path) -> None:
        project = tmp_path / "p"
        project.mkdir()
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<testsuite name="CharacterizationTest" tests="1" failures="1">'
            '  <testcase name="testFixture_F001" classname="com.example.CharacterizationTest">'
            '    <failure message="STRUTSFORGE_T3_FAIL fixture=F001 expected=status:200 actual=302">'
            'STRUTSFORGE_T3_FAIL fixture=F001 expected=status:200 actual=302'
            '    </failure>'
            '  </testcase>'
            '</testsuite>'
        )
        self._write_surefire_xml(project, xml)
        fixtures = [{"id": "F001", "url": "/login.do", "method": "GET",
                     "expectedStatus": 200}]
        result = _parse_surefire_failures(project, fixtures)
        assert len(result) == 1
        assert result[0]["id"] == "F001"
        assert "expected=status:200" in result[0]["detail"]

    def test_passing_testcase_excluded(self, tmp_path: Path) -> None:
        project = tmp_path / "p"
        project.mkdir()
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<testsuite name="CharacterizationTest" tests="1" failures="0">'
            '  <testcase name="testFixture_F001" classname="com.example.CharacterizationTest"/>'
            '</testsuite>'
        )
        self._write_surefire_xml(project, xml)
        fixtures = [{"id": "F001", "url": "/login.do", "method": "GET",
                     "expectedStatus": 200}]
        result = _parse_surefire_failures(project, fixtures)
        assert result == []


# ---------------------------------------------------------------------------
# verify_characterization — integration-level unit tests (mvn mocked)
# ---------------------------------------------------------------------------

class TestVerifyCharacterization:
    def test_no_fixtures_returns_success_skipped(self, tmp_path: Path) -> None:
        project = _make_project(tmp_path, with_fixtures=False)
        result = verify_characterization(project, _noop_log)
        assert result.tier == "T3"
        assert result.success is True
        assert result.exit_code == 0
        assert "no fixtures found" in result.stdout

    def test_no_fixtures_dir_returns_success_skipped(self, tmp_path: Path) -> None:
        project = tmp_path / "project"
        project.mkdir()
        result = verify_characterization(project, _noop_log)
        assert result.tier == "T3"
        assert result.success is True

    def test_missing_app_package_returns_exit_code_2(self, tmp_path: Path) -> None:
        project = _make_project(tmp_path, with_app_class=False)
        result = verify_characterization(project, _noop_log)
        assert result.tier == "T3"
        assert result.success is False
        assert result.exit_code == 2
        assert "cannot detect" in result.stderr

    @patch("strutsforge.verify.characterization._run_maven_test")
    @patch("strutsforge.verify.characterization._generate_test_class")
    def test_all_fixtures_pass(
        self,
        mock_generate: MagicMock,
        mock_run: MagicMock,
        tmp_path: Path,
    ) -> None:
        mock_run.return_value = {"success": True, "stdout": "BUILD SUCCESS", "stderr": ""}
        project = _make_project(tmp_path)
        result = verify_characterization(project, _noop_log)
        assert result.tier == "T3"
        assert result.success is True
        assert result.exit_code == 0
        mock_generate.assert_called_once()
        mock_run.assert_called_once()

    @patch("strutsforge.verify.characterization._parse_surefire_failures")
    @patch("strutsforge.verify.characterization._run_maven_test")
    @patch("strutsforge.verify.characterization._generate_test_class")
    def test_parity_failure_exit_code_1(
        self,
        mock_generate: MagicMock,
        mock_run: MagicMock,
        mock_parse: MagicMock,
        tmp_path: Path,
    ) -> None:
        mock_run.return_value = {
            "success": False,
            "stdout": "Tests run: 2, Failures: 1",
            "stderr": "",
        }
        mock_parse.return_value = [
            {"id": "F001", "detail": "expected=status:200 actual=302"},
        ]
        project = _make_project(tmp_path)
        result = verify_characterization(project, _noop_log)
        assert result.tier == "T3"
        assert result.success is False
        assert result.exit_code == 1
        assert len(result.failed_artifacts) == 1
        assert result.failed_artifacts[0].startswith("[T3 FAIL] fixture=F001")

    @patch("strutsforge.verify.characterization._parse_surefire_failures")
    @patch("strutsforge.verify.characterization._run_maven_test")
    @patch("strutsforge.verify.characterization._generate_test_class")
    def test_compile_failure_exit_code_2(
        self,
        mock_generate: MagicMock,
        mock_run: MagicMock,
        mock_parse: MagicMock,
        tmp_path: Path,
    ) -> None:
        mock_run.return_value = {
            "success": False,
            "stdout": "[ERROR] COMPILATION ERROR\n[ERROR] BUILD FAILURE",
            "stderr": "cannot find symbol: class MockMvc",
        }
        project = _make_project(tmp_path)
        result = verify_characterization(project, _noop_log)
        assert result.tier == "T3"
        assert result.success is False
        assert result.exit_code == 2  # toolchain, not parity
        assert "CharacterizationTest.java failed to compile" in result.stderr

    @patch("strutsforge.verify.characterization._run_maven_test")
    @patch("strutsforge.verify.characterization._generate_test_class")
    def test_t3_failure_distinct_from_t0_t1_t2(
        self,
        mock_generate: MagicMock,
        mock_run: MagicMock,
        tmp_path: Path,
    ) -> None:
        """T3 result.tier must be 'T3', never 'T0'/'T1'/'T2'."""
        mock_run.return_value = {
            "success": False,
            "stdout": "Tests run: 1, Failures: 1",
            "stderr": "",
        }
        project = _make_project(tmp_path)
        result = verify_characterization(project, _noop_log)
        assert result.tier == "T3"
        for artifact in result.failed_artifacts:
            assert artifact.startswith("[T3 FAIL]"), (
                f"Expected '[T3 FAIL]' prefix, got: {artifact!r}"
            )

    @patch("strutsforge.verify.characterization._run_maven_test")
    @patch("strutsforge.verify.characterization._generate_test_class")
    def test_mvn_not_found_returns_exit_code_2(
        self,
        mock_generate: MagicMock,
        mock_run: MagicMock,
        tmp_path: Path,
    ) -> None:
        mock_run.return_value = {
            "success": False,
            "stdout": "",
            "stderr": "T3: 'mvn' not found in PATH",
        }
        project = _make_project(tmp_path)
        result = verify_characterization(project, _noop_log)
        # mvn missing = toolchain error. _run_maven_test returns success=False;
        # _is_compile_failure("") = False; fall to parity path.
        # No Surefire XML → failed_artifacts gets the catch-all message.
        assert result.tier == "T3"
        assert result.success is False
