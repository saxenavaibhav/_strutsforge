"""Tests for strutsforge.verify.tiers (Stories 1.9 and 2.3)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pytest

from strutsforge.engine.maven import MavenResult
from strutsforge.logging import get_logger
from strutsforge.verify.tiers import VerifyResult, verify_boot, verify_compile, verify_jsp_render
from strutsforge.pipeline.stages.verify import run_verify
from strutsforge.state.manifest import init_db

_log = get_logger()


def _mock_maven_result(success: bool, exit_code: int, stdout: str = "", stderr: str = "") -> MavenResult:
    return MavenResult(
        success=success,
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
    )


def test_verify_compile_success(tmp_path: Path) -> None:
    maven_success = _mock_maven_result(success=True, exit_code=0, stdout="BUILD SUCCESS")
    with patch("strutsforge.verify.tiers.run_compile", return_value=maven_success):
        result = verify_compile(tmp_path, _log)

    assert isinstance(result, VerifyResult)
    assert result.success is True
    assert result.tier == "T0"
    assert result.exit_code == 0
    assert result.failed_artifacts == []


def test_verify_compile_failure_populates_failed_artifacts(tmp_path: Path) -> None:
    error_output = (
        "[ERROR] /src/LoginAction.java:[10,5] ';' expected\n"
        "[ERROR] /src/LoginForm.java:[3,1] class not found\n"
        "BUILD FAILURE\n"
    )
    maven_failure = _mock_maven_result(success=False, exit_code=1, stdout=error_output)
    with patch("strutsforge.verify.tiers.run_compile", return_value=maven_failure):
        result = verify_compile(tmp_path, _log)

    assert result.success is False
    assert result.tier == "T0"
    assert result.exit_code == 1
    assert len(result.failed_artifacts) == 2
    assert any("LoginAction" in fa for fa in result.failed_artifacts)
    assert any("LoginForm" in fa for fa in result.failed_artifacts)


def test_verify_compile_failure_empty_output_no_artifacts(tmp_path: Path) -> None:
    maven_failure = _mock_maven_result(success=False, exit_code=1, stdout="", stderr="BUILD FAILURE")
    with patch("strutsforge.verify.tiers.run_compile", return_value=maven_failure):
        result = verify_compile(tmp_path, _log)

    assert result.success is False
    assert result.failed_artifacts == []


def test_verify_compile_parses_stderr_errors(tmp_path: Path) -> None:
    maven_failure = _mock_maven_result(
        success=False,
        exit_code=1,
        stdout="",
        stderr="[ERROR] /src/UserAction.java:[5,3] symbol not found\n",
    )
    with patch("strutsforge.verify.tiers.run_compile", return_value=maven_failure):
        result = verify_compile(tmp_path, _log)

    assert result.success is False
    assert any("UserAction" in fa for fa in result.failed_artifacts)


def test_verify_result_dataclass_defaults() -> None:
    r = VerifyResult(tier="T0", success=True, exit_code=0, stdout="", stderr="")
    assert r.failed_artifacts == []


# ---------------------------------------------------------------------------
# Story 2.3: T1 — verify_boot
# ---------------------------------------------------------------------------

def _make_mock_proc(stdout: str = "", stderr: str = "") -> MagicMock:
    proc = MagicMock()
    proc.communicate.return_value = (stdout, stderr)
    proc.returncode = 0
    return proc


class TestVerifyBoot:
    def test_boot_success_returns_t1_success(self, tmp_path: Path) -> None:
        mock_proc = _make_mock_proc()
        mock_resp = MagicMock()
        mock_resp.status = 200

        with patch("strutsforge.verify.tiers.subprocess.Popen", return_value=mock_proc), \
             patch("strutsforge.verify.tiers.urllib.request.urlopen", return_value=mock_resp):
            result = verify_boot(tmp_path, _log)

        assert result.tier == "T1"
        assert result.success is True
        assert result.exit_code == 0

    def test_boot_failure_timeout_returns_t1_failure(self, tmp_path: Path) -> None:
        mock_proc = _make_mock_proc(stderr="Connection refused")

        with patch("strutsforge.verify.tiers.subprocess.Popen", return_value=mock_proc), \
             patch("strutsforge.verify.tiers.urllib.request.urlopen", side_effect=OSError("refused")), \
             patch("strutsforge.verify.tiers.APP_BOOT_TIMEOUT_SECONDS", 0):
            result = verify_boot(tmp_path, _log)

        assert result.tier == "T1"
        assert result.success is False
        assert result.exit_code == 1  # migration failure, not environment error

    def test_port_conflict_returns_exit_code_2(self, tmp_path: Path) -> None:
        stderr_msg = "Port 8080 already in use"
        mock_proc = _make_mock_proc(stderr=stderr_msg)

        with patch("strutsforge.verify.tiers.subprocess.Popen", return_value=mock_proc), \
             patch("strutsforge.verify.tiers.urllib.request.urlopen", side_effect=OSError("refused")), \
             patch("strutsforge.verify.tiers.APP_BOOT_TIMEOUT_SECONDS", 0):
            result = verify_boot(tmp_path, _log)

        assert result.success is False
        assert result.exit_code == 2

    def test_boot_always_terminates_subprocess(self, tmp_path: Path) -> None:
        mock_proc = _make_mock_proc()

        with patch("strutsforge.verify.tiers.subprocess.Popen", return_value=mock_proc), \
             patch("strutsforge.verify.tiers.urllib.request.urlopen", side_effect=OSError("refused")), \
             patch("strutsforge.verify.tiers.APP_BOOT_TIMEOUT_SECONDS", 0):
            verify_boot(tmp_path, _log)

        mock_proc.terminate.assert_called()


# ---------------------------------------------------------------------------
# Story 2.3: T2 — verify_jsp_render
# ---------------------------------------------------------------------------

class TestVerifyJspRender:
    def _make_jsp_project(self, tmp_path: Path) -> Path:
        """Create a minimal project structure with one JSP."""
        views = tmp_path / "src" / "main" / "webapp" / "WEB-INF" / "views"
        views.mkdir(parents=True)
        (views / "login.jsp").write_text("<html>Login</html>", encoding="utf-8")
        return tmp_path

    def test_t2_success_http_200_clean_body(self, tmp_path: Path) -> None:
        project = self._make_jsp_project(tmp_path)
        mock_proc = _make_mock_proc()
        mock_health_resp = MagicMock()
        mock_health_resp.status = 200

        mock_jsp_resp = MagicMock()
        mock_jsp_resp.status = 200
        mock_jsp_resp.read.return_value = b"<html>Login</html>"

        with patch("strutsforge.verify.tiers.subprocess.Popen", return_value=mock_proc), \
             patch("strutsforge.verify.tiers.urllib.request.urlopen", side_effect=[mock_health_resp, mock_jsp_resp]):
            result = verify_jsp_render(project, _log)

        assert result.tier == "T2"
        assert result.success is True

    def test_t2_failure_jsp_exception_in_body(self, tmp_path: Path) -> None:
        project = self._make_jsp_project(tmp_path)
        mock_proc = _make_mock_proc()
        error_body = "jakarta.servlet.jsp.JspException: tag file compilation failed"
        mock_health_resp = MagicMock()
        mock_health_resp.status = 200
        mock_jsp_resp = MagicMock()
        mock_jsp_resp.status = 200
        mock_jsp_resp.read.return_value = error_body.encode()

        with patch("strutsforge.verify.tiers.subprocess.Popen", return_value=mock_proc), \
             patch("strutsforge.verify.tiers.urllib.request.urlopen", side_effect=[mock_health_resp, mock_jsp_resp]):
            result = verify_jsp_render(project, _log)

        assert result.success is False
        assert len(result.failed_artifacts) > 0

    def test_t2_no_jsps_returns_success_skipped(self, tmp_path: Path) -> None:
        """When no JSP files exist, T2 returns success with a 'skipped' note."""
        result = verify_jsp_render(tmp_path, _log)
        assert result.tier == "T2"
        assert result.success is True
        assert "skipped" in result.stdout.lower()


# ---------------------------------------------------------------------------
# Story 2.3: T3 — verify_characterization (now real implementation from Story 5.1)
# ---------------------------------------------------------------------------

def test_verify_characterization_no_fixtures_returns_t3_success(tmp_path: Path) -> None:
    from strutsforge.verify.characterization import verify_characterization
    result = verify_characterization(tmp_path, _log)
    assert result.tier == "T3"
    assert result.success is True
    assert result.exit_code == 0


# ---------------------------------------------------------------------------
# Story 5.2 — run_verify() full tier chain (pipeline/stages/verify.py)
# ---------------------------------------------------------------------------

def _ok(tier: str) -> VerifyResult:
    """Convenience: a passing VerifyResult for the given tier."""
    return VerifyResult(tier=tier, success=True, exit_code=0, stdout="", stderr="")


def _fail(tier: str, artifacts: list[str] | None = None, exit_code: int = 1) -> VerifyResult:
    """Convenience: a failing VerifyResult for the given tier."""
    return VerifyResult(
        tier=tier,
        success=False,
        exit_code=exit_code,
        stdout="",
        stderr="",
        failed_artifacts=artifacts or [],
    )


def test_run_verify_all_four_tiers_pass_returns_t3_result(tmp_path: Path) -> None:
    """When T0→T3 all pass, run_verify returns the T3 result (last tier)."""
    with patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=_ok("T2")), \
         patch("strutsforge.verify.characterization.verify_characterization", return_value=_ok("T3")):
        result = run_verify(tmp_path, _log)

    assert result.success is True
    assert result.tier == "T3"


def test_run_verify_t0_failure_stops_chain(tmp_path: Path) -> None:
    """When T0 fails, T1/T2/T3 must NOT be called."""
    t1_mock = MagicMock(return_value=_ok("T1"))
    t2_mock = MagicMock(return_value=_ok("T2"))
    t3_mock = MagicMock(return_value=_ok("T3"))

    with patch("strutsforge.verify.tiers.verify_compile",
               return_value=_fail("T0", ["LoginAction.java:10: error"])), \
         patch("strutsforge.verify.tiers.verify_boot", t1_mock), \
         patch("strutsforge.verify.tiers.verify_jsp_render", t2_mock), \
         patch("strutsforge.verify.characterization.verify_characterization", t3_mock):
        result = run_verify(tmp_path, _log)

    assert result.success is False
    assert result.tier == "T0"
    assert result.failed_artifacts == ["LoginAction.java:10: error"]
    t1_mock.assert_not_called()
    t2_mock.assert_not_called()
    t3_mock.assert_not_called()


def test_run_verify_t1_failure_stops_t2_and_t3(tmp_path: Path) -> None:
    """When T1 fails, T2 and T3 must NOT run."""
    t2_mock = MagicMock(return_value=_ok("T2"))
    t3_mock = MagicMock(return_value=_ok("T3"))

    with patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_fail("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", t2_mock), \
         patch("strutsforge.verify.characterization.verify_characterization", t3_mock):
        result = run_verify(tmp_path, _log)

    assert result.success is False
    assert result.tier == "T1"
    t2_mock.assert_not_called()
    t3_mock.assert_not_called()


def test_run_verify_t2_failure_stops_t3(tmp_path: Path) -> None:
    """When T2 fails, T3 must NOT run."""
    t3_mock = MagicMock(return_value=_ok("T3"))

    with patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render",
               return_value=_fail("T2", ["WEB-INF/views/login.jsp — JspException"])), \
         patch("strutsforge.verify.characterization.verify_characterization", t3_mock):
        result = run_verify(tmp_path, _log)

    assert result.success is False
    assert result.tier == "T2"
    t3_mock.assert_not_called()


def test_run_verify_verify_tiers_subset_skips_others(tmp_path: Path) -> None:
    """verify_tiers=['T0'] means only T0 runs; T1/T2/T3 are never called."""
    t1_mock = MagicMock()

    with patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", t1_mock), \
         patch("strutsforge.verify.tiers.verify_jsp_render"), \
         patch("strutsforge.verify.characterization.verify_characterization"):
        result = run_verify(tmp_path, _log, verify_tiers=["T0"])

    assert result.success is True
    assert result.tier == "T0"
    t1_mock.assert_not_called()


def test_run_verify_records_all_passing_tiers_to_manifest(tmp_path: Path) -> None:
    """When conn is provided and all tiers pass, all four stages appear in engine_runs."""
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)

    with patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=_ok("T2")), \
         patch("strutsforge.verify.characterization.verify_characterization",
               return_value=_ok("T3")):
        run_verify(tmp_path, _log, conn=conn)

    rows = conn.execute(
        "SELECT stage, success FROM engine_runs ORDER BY stage"
    ).fetchall()
    conn.close()

    stages = {row[0] for row in rows}
    assert stages == {"T0", "T1", "T2", "T3"}
    assert all(row[1] == 1 for row in rows)


def test_run_verify_records_failed_artifacts_in_manifest(tmp_path: Path) -> None:
    """failed_artifacts from a failing tier are stored as JSON in engine_runs.failed_artifacts."""
    import json

    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)

    fail = _fail("T0", ["com/example/LoginAction.java:10: ';' expected"])

    with patch("strutsforge.verify.tiers.verify_compile", return_value=fail), \
         patch("strutsforge.verify.tiers.verify_boot"), \
         patch("strutsforge.verify.tiers.verify_jsp_render"), \
         patch("strutsforge.verify.characterization.verify_characterization"):
        run_verify(tmp_path, _log, verify_tiers=["T0"], conn=conn)

    row = conn.execute(
        "SELECT failed_artifacts, success FROM engine_runs WHERE stage='T0'"
    ).fetchone()
    conn.close()

    assert row is not None
    assert row[1] == 0
    artifacts = json.loads(row[0])
    assert "com/example/LoginAction.java:10: ';' expected" in artifacts


def test_run_verify_only_records_executed_tiers(tmp_path: Path) -> None:
    """When T0 fails, only T0 is recorded — T1/T2/T3 rows must NOT appear."""
    db_path = tmp_path / "manifest.sqlite"
    conn = init_db(db_path)

    with patch("strutsforge.verify.tiers.verify_compile", return_value=_fail("T0")), \
         patch("strutsforge.verify.tiers.verify_boot"), \
         patch("strutsforge.verify.tiers.verify_jsp_render"), \
         patch("strutsforge.verify.characterization.verify_characterization"):
        run_verify(tmp_path, _log, conn=conn)

    count = conn.execute("SELECT COUNT(*) FROM engine_runs").fetchone()[0]
    conn.close()
    assert count == 1


def test_run_verify_conn_none_does_not_raise(tmp_path: Path) -> None:
    """conn=None (the default) must not raise even when all tiers pass."""
    with patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=_ok("T2")), \
         patch("strutsforge.verify.characterization.verify_characterization",
               return_value=_ok("T3")):
        result = run_verify(tmp_path, _log)
    assert result.success is True


def test_run_verify_empty_tier_list_returns_synthetic_success(tmp_path: Path) -> None:
    """verify_tiers=[] means no tiers run; a synthetic success result is returned."""
    result = run_verify(tmp_path, _log, verify_tiers=[])
    assert result.success is True
    assert result.tier == "none"
