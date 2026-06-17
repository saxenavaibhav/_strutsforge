"""Tests for the doctor module (Story 1.2).

All tool checks are mocked so tests are hermetic and never call real subprocesses
or rely on which tools are installed on the host.  The single integration smoke
test at the bottom is the only exception.
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
from unittest.mock import MagicMock, patch

from strutsforge.doctor import (
    ToolResult,
    check_git,
    check_java,
    check_maven,
    check_python,
    run_doctor,
)
from strutsforge.exit_codes import ExitCode
from strutsforge.logging import get_logger


# ---------------------------------------------------------------------------
# ToolResult
# ---------------------------------------------------------------------------

def test_tool_result_ok_when_present_and_version_ok() -> None:
    t = ToolResult(name="jdk", present=True, version="21.0.8")
    assert t.ok is True


def test_tool_result_not_ok_when_absent() -> None:
    t = ToolResult(name="maven", present=False)
    assert t.ok is False


def test_tool_result_not_ok_when_wrong_version() -> None:
    t = ToolResult(name="jdk", present=True, version="17.0.0", version_ok=False)
    assert t.ok is False


# ---------------------------------------------------------------------------
# check_java
# ---------------------------------------------------------------------------

@patch("strutsforge.doctor.shutil.which", return_value=None)
def test_check_java_absent_when_not_on_path(mock_which) -> None:
    result = check_java()
    assert result.present is False
    assert result.name == "jdk"
    assert result.detail is not None and "PATH" in result.detail


@patch("strutsforge.doctor.subprocess.run")
@patch("strutsforge.doctor.shutil.which", return_value="/usr/bin/java")
def test_check_java_present_version_21(mock_which, mock_run) -> None:
    mock_run.return_value = MagicMock(
        stderr='openjdk version "21.0.8" 2024-10-15\nOpenJDK Runtime Environment\n',
        stdout="",
        returncode=0,
    )
    result = check_java()
    assert result.present is True
    assert result.version == "21.0.8"
    assert result.version_ok is True
    assert result.ok is True


@patch("strutsforge.doctor.subprocess.run")
@patch("strutsforge.doctor.shutil.which", return_value="/usr/bin/java")
def test_check_java_version_17_sets_version_ok_false(mock_which, mock_run) -> None:
    mock_run.return_value = MagicMock(
        stderr='openjdk version "17.0.2" 2022-01-18\nOpenJDK Runtime Environment\n',
        stdout="",
        returncode=0,
    )
    result = check_java()
    assert result.present is True
    assert result.version == "17.0.2"
    assert result.version_ok is False
    assert result.ok is False


@patch("strutsforge.doctor.subprocess.run")
@patch("strutsforge.doctor.shutil.which", return_value="/usr/bin/java")
def test_check_java_reads_stderr_not_stdout(mock_which, mock_run) -> None:
    """java -version writes to stderr; reading stdout would give an empty string."""
    mock_run.return_value = MagicMock(
        stderr='openjdk version "21.0.8" 2024-10-15\n',
        stdout="",  # empty — the bug would be reading this
        returncode=0,
    )
    result = check_java()
    assert result.version == "21.0.8"


@patch("strutsforge.doctor.shutil.which", return_value="/usr/bin/java")
def test_check_java_timeout_returns_absent(mock_which) -> None:
    with patch("strutsforge.doctor.subprocess.run", side_effect=subprocess.TimeoutExpired("java", 10)):
        result = check_java()
    assert result.present is False
    assert result.name == "jdk"


# ---------------------------------------------------------------------------
# check_maven
# ---------------------------------------------------------------------------

@patch("strutsforge.doctor.shutil.which", return_value=None)
def test_check_maven_absent(mock_which) -> None:
    result = check_maven()
    assert result.present is False
    assert result.name == "maven"
    assert result.detail is not None and "PATH" in result.detail


@patch("strutsforge.doctor.subprocess.run")
@patch("strutsforge.doctor.shutil.which", return_value="/usr/bin/mvn")
def test_check_maven_present(mock_which, mock_run) -> None:
    mock_run.return_value = MagicMock(
        stdout="Apache Maven 3.9.9 (8e8579a9e76f7d015ee5ec7bfcdc97d260186937)\n",
        stderr="",
        returncode=0,
    )
    result = check_maven()
    assert result.present is True
    assert result.version == "3.9.9"
    assert result.ok is True


# ---------------------------------------------------------------------------
# check_git
# ---------------------------------------------------------------------------

@patch("strutsforge.doctor.shutil.which", return_value=None)
def test_check_git_absent(mock_which) -> None:
    result = check_git()
    assert result.present is False
    assert result.name == "git"


@patch("strutsforge.doctor.subprocess.run")
@patch("strutsforge.doctor.shutil.which", return_value="/usr/bin/git")
def test_check_git_present(mock_which, mock_run) -> None:
    mock_run.return_value = MagicMock(
        stdout="git version 2.49.0\n",
        stderr="",
        returncode=0,
    )
    result = check_git()
    assert result.present is True
    assert result.version == "2.49.0"
    assert result.ok is True


# ---------------------------------------------------------------------------
# check_python
# ---------------------------------------------------------------------------

def test_check_python_always_present() -> None:
    result = check_python()
    assert result.present is True
    assert result.name == "python"
    v = sys.version_info
    assert result.version == f"{v.major}.{v.minor}.{v.micro}"
    assert result.ok is True


# ---------------------------------------------------------------------------
# run_doctor — output and exit-code behaviour
# ---------------------------------------------------------------------------

def test_run_doctor_all_present_exits_zero(capsys) -> None:
    log_stream = io.StringIO()
    log = get_logger(stream=log_stream)
    with (
        patch("strutsforge.doctor.check_java", return_value=ToolResult(name="jdk", present=True, version="21.0.8")),
        patch("strutsforge.doctor.check_maven", return_value=ToolResult(name="maven", present=True, version="3.9.9")),
        patch("strutsforge.doctor.check_git", return_value=ToolResult(name="git", present=True, version="2.49.0")),
        patch("strutsforge.doctor.check_python", return_value=ToolResult(name="python", present=True, version="3.13.11")),
    ):
        code = run_doctor(log)

    assert code == ExitCode.SUCCESS
    captured = capsys.readouterr()
    for name in ("jdk", "maven", "git", "python"):
        assert name in captured.out
    assert "✓" in captured.out
    assert "All tools present" in captured.out


def test_run_doctor_maven_missing_exits_two(capsys) -> None:
    log_stream = io.StringIO()
    log = get_logger(stream=log_stream)
    with (
        patch("strutsforge.doctor.check_java", return_value=ToolResult(name="jdk", present=True, version="21.0.8")),
        patch("strutsforge.doctor.check_maven", return_value=ToolResult(name="maven", present=False, detail="not found on PATH")),
        patch("strutsforge.doctor.check_git", return_value=ToolResult(name="git", present=True, version="2.49.0")),
        patch("strutsforge.doctor.check_python", return_value=ToolResult(name="python", present=True, version="3.13.11")),
    ):
        code = run_doctor(log)

    assert code == ExitCode.TOOLCHAIN_ERROR
    captured = capsys.readouterr()
    assert "MISSING" in captured.out
    assert "maven" in captured.out


def test_run_doctor_java_missing_exits_two(capsys) -> None:
    log_stream = io.StringIO()
    log = get_logger(stream=log_stream)
    with (
        patch("strutsforge.doctor.check_java", return_value=ToolResult(name="jdk", present=False, detail="not found on PATH")),
        patch("strutsforge.doctor.check_maven", return_value=ToolResult(name="maven", present=True, version="3.9.9")),
        patch("strutsforge.doctor.check_git", return_value=ToolResult(name="git", present=True, version="2.49.0")),
        patch("strutsforge.doctor.check_python", return_value=ToolResult(name="python", present=True, version="3.13.11")),
    ):
        code = run_doctor(log)

    assert code == ExitCode.TOOLCHAIN_ERROR
    captured = capsys.readouterr()
    assert "jdk" in captured.out


def test_run_doctor_git_missing_exits_two(capsys) -> None:
    log_stream = io.StringIO()
    log = get_logger(stream=log_stream)
    with (
        patch("strutsforge.doctor.check_java", return_value=ToolResult(name="jdk", present=True, version="21.0.8")),
        patch("strutsforge.doctor.check_maven", return_value=ToolResult(name="maven", present=True, version="3.9.9")),
        patch("strutsforge.doctor.check_git", return_value=ToolResult(name="git", present=False, detail="not found on PATH")),
        patch("strutsforge.doctor.check_python", return_value=ToolResult(name="python", present=True, version="3.13.11")),
    ):
        code = run_doctor(log)

    assert code == ExitCode.TOOLCHAIN_ERROR


def test_run_doctor_multiple_missing_exits_two_and_names_all(capsys) -> None:
    log_stream = io.StringIO()
    log = get_logger(stream=log_stream)
    with (
        patch("strutsforge.doctor.check_java", return_value=ToolResult(name="jdk", present=False, detail="not found on PATH")),
        patch("strutsforge.doctor.check_maven", return_value=ToolResult(name="maven", present=False, detail="not found on PATH")),
        patch("strutsforge.doctor.check_git", return_value=ToolResult(name="git", present=True, version="2.49.0")),
        patch("strutsforge.doctor.check_python", return_value=ToolResult(name="python", present=True, version="3.13.11")),
    ):
        code = run_doctor(log)

    assert code == ExitCode.TOOLCHAIN_ERROR
    captured = capsys.readouterr()
    assert "jdk" in captured.out
    assert "maven" in captured.out


def test_run_doctor_human_table_on_stdout_log_not_on_stderr(capsys) -> None:
    """Human-readable table goes to stdout; nothing should go directly to stderr."""
    log_stream = io.StringIO()
    log = get_logger(stream=log_stream)
    with (
        patch("strutsforge.doctor.check_java", return_value=ToolResult(name="jdk", present=True, version="21.0.8")),
        patch("strutsforge.doctor.check_maven", return_value=ToolResult(name="maven", present=True, version="3.9.9")),
        patch("strutsforge.doctor.check_git", return_value=ToolResult(name="git", present=True, version="2.49.0")),
        patch("strutsforge.doctor.check_python", return_value=ToolResult(name="python", present=True, version="3.13.11")),
    ):
        run_doctor(log)

    captured = capsys.readouterr()
    assert len(captured.out) > 0
    assert captured.err == ""  # logger writes to injected log_stream, not sys.stderr


def test_run_doctor_logs_json_to_logger_stream(capsys) -> None:
    """Structured JSON event is emitted to the injected logger stream."""
    log_stream = io.StringIO()
    log = get_logger(stream=log_stream)
    with (
        patch("strutsforge.doctor.check_java", return_value=ToolResult(name="jdk", present=True, version="21.0.8")),
        patch("strutsforge.doctor.check_maven", return_value=ToolResult(name="maven", present=False, detail="not found on PATH")),
        patch("strutsforge.doctor.check_git", return_value=ToolResult(name="git", present=True, version="2.49.0")),
        patch("strutsforge.doctor.check_python", return_value=ToolResult(name="python", present=True, version="3.13.11")),
    ):
        run_doctor(log)

    log_output = log_stream.getvalue().strip()
    assert log_output, "Expected at least one JSON log line"
    record = json.loads(log_output.splitlines()[-1])
    assert record["event"] == "doctor_result"
    tools_by_name = {t["name"]: t for t in record["tools"]}
    assert tools_by_name["maven"]["present"] is False
    assert tools_by_name["jdk"]["present"] is True
    assert tools_by_name["jdk"]["version"] == "21.0.8"


def test_run_doctor_wrong_java_version_exits_two(capsys) -> None:
    """Java present but < 21 must cause exit 2."""
    log_stream = io.StringIO()
    log = get_logger(stream=log_stream)
    with (
        patch("strutsforge.doctor.check_java", return_value=ToolResult(
            name="jdk", present=True, version="17.0.2", version_ok=False, detail="JDK 21 required",
        )),
        patch("strutsforge.doctor.check_maven", return_value=ToolResult(name="maven", present=True, version="3.9.9")),
        patch("strutsforge.doctor.check_git", return_value=ToolResult(name="git", present=True, version="2.49.0")),
        patch("strutsforge.doctor.check_python", return_value=ToolResult(name="python", present=True, version="3.13.11")),
    ):
        code = run_doctor(log)

    assert code == ExitCode.TOOLCHAIN_ERROR
    captured = capsys.readouterr()
    assert "17.0.2" in captured.out


# ---------------------------------------------------------------------------
# check_maven — timeout and OSError handling
# ---------------------------------------------------------------------------

@patch("strutsforge.doctor.shutil.which", return_value="/usr/bin/mvn")
def test_check_maven_timeout_returns_absent(mock_which) -> None:
    with patch("strutsforge.doctor.subprocess.run", side_effect=subprocess.TimeoutExpired("mvn", 10)):
        result = check_maven()
    assert result.present is False
    assert result.name == "maven"


@patch("strutsforge.doctor.shutil.which", return_value="/usr/bin/mvn")
def test_check_maven_oserror_returns_absent(mock_which) -> None:
    with patch("strutsforge.doctor.subprocess.run", side_effect=OSError("permission denied")):
        result = check_maven()
    assert result.present is False
    assert result.name == "maven"


# ---------------------------------------------------------------------------
# check_git — timeout and OSError handling
# ---------------------------------------------------------------------------

@patch("strutsforge.doctor.shutil.which", return_value="/usr/bin/git")
def test_check_git_timeout_returns_absent(mock_which) -> None:
    with patch("strutsforge.doctor.subprocess.run", side_effect=subprocess.TimeoutExpired("git", 10)):
        result = check_git()
    assert result.present is False
    assert result.name == "git"


@patch("strutsforge.doctor.shutil.which", return_value="/usr/bin/git")
def test_check_git_oserror_returns_absent(mock_which) -> None:
    with patch("strutsforge.doctor.subprocess.run", side_effect=OSError("permission denied")):
        result = check_git()
    assert result.present is False
    assert result.name == "git"


# ---------------------------------------------------------------------------
# run_doctor — output format assertions
# ---------------------------------------------------------------------------

def test_run_doctor_output_contains_header(capsys) -> None:
    """Human-readable output must begin with the StrutsForge doctor header."""
    log_stream = io.StringIO()
    log = get_logger(stream=log_stream)
    with (
        patch("strutsforge.doctor.check_java", return_value=ToolResult(name="jdk", present=True, version="21.0.8")),
        patch("strutsforge.doctor.check_maven", return_value=ToolResult(name="maven", present=True, version="3.9.9")),
        patch("strutsforge.doctor.check_git", return_value=ToolResult(name="git", present=True, version="2.49.0")),
        patch("strutsforge.doctor.check_python", return_value=ToolResult(name="python", present=True, version="3.13.11")),
    ):
        run_doctor(log)

    captured = capsys.readouterr()
    assert "StrutsForge doctor" in captured.out


def test_run_doctor_output_includes_versions(capsys) -> None:
    """AC 1: detected version strings must appear in stdout for present tools."""
    log_stream = io.StringIO()
    log = get_logger(stream=log_stream)
    with (
        patch("strutsforge.doctor.check_java", return_value=ToolResult(name="jdk", present=True, version="21.0.8")),
        patch("strutsforge.doctor.check_maven", return_value=ToolResult(name="maven", present=True, version="3.9.9")),
        patch("strutsforge.doctor.check_git", return_value=ToolResult(name="git", present=True, version="2.49.0")),
        patch("strutsforge.doctor.check_python", return_value=ToolResult(name="python", present=True, version="3.13.11")),
    ):
        run_doctor(log)

    captured = capsys.readouterr()
    for version in ("21.0.8", "3.9.9", "2.49.0", "3.13.11"):
        assert version in captured.out, f"Version {version} missing from stdout"


def test_run_doctor_warn_label_for_wrong_java_version(capsys) -> None:
    """Java present but < 21 must show [WARN] and the actual version in stdout."""
    log_stream = io.StringIO()
    log = get_logger(stream=log_stream)
    with (
        patch("strutsforge.doctor.check_java", return_value=ToolResult(
            name="jdk", present=True, version="17.0.2", version_ok=False, detail="JDK 21 required",
        )),
        patch("strutsforge.doctor.check_maven", return_value=ToolResult(name="maven", present=True, version="3.9.9")),
        patch("strutsforge.doctor.check_git", return_value=ToolResult(name="git", present=True, version="2.49.0")),
        patch("strutsforge.doctor.check_python", return_value=ToolResult(name="python", present=True, version="3.13.11")),
    ):
        run_doctor(log)

    captured = capsys.readouterr()
    assert "WARN" in captured.out
    assert "17.0.2" in captured.out


def test_run_doctor_summary_plural_when_multiple_missing(capsys) -> None:
    """Summary line uses plural 'tools' when more than one tool is missing."""
    log_stream = io.StringIO()
    log = get_logger(stream=log_stream)
    with (
        patch("strutsforge.doctor.check_java", return_value=ToolResult(name="jdk", present=False)),
        patch("strutsforge.doctor.check_maven", return_value=ToolResult(name="maven", present=False)),
        patch("strutsforge.doctor.check_git", return_value=ToolResult(name="git", present=True, version="2.49.0")),
        patch("strutsforge.doctor.check_python", return_value=ToolResult(name="python", present=True, version="3.13.11")),
    ):
        run_doctor(log)

    captured = capsys.readouterr()
    assert "2" in captured.out  # count of missing tools
    assert "tools" in captured.out  # plural form


def test_run_doctor_summary_singular_when_one_missing(capsys) -> None:
    """Summary line uses singular 'tool' when exactly one tool is missing."""
    log_stream = io.StringIO()
    log = get_logger(stream=log_stream)
    with (
        patch("strutsforge.doctor.check_java", return_value=ToolResult(name="jdk", present=True, version="21.0.8")),
        patch("strutsforge.doctor.check_maven", return_value=ToolResult(name="maven", present=False, detail="not found on PATH")),
        patch("strutsforge.doctor.check_git", return_value=ToolResult(name="git", present=True, version="2.49.0")),
        patch("strutsforge.doctor.check_python", return_value=ToolResult(name="python", present=True, version="3.13.11")),
    ):
        run_doctor(log)

    captured = capsys.readouterr()
    # Singular form: "1 tool missing" (not "1 tools missing")
    assert "1 tool" in captured.out
    assert "1 tools" not in captured.out


def test_run_doctor_missing_tool_detail_in_stdout(capsys) -> None:
    """AC 3: detail string for a missing tool must appear in stdout."""
    log_stream = io.StringIO()
    log = get_logger(stream=log_stream)
    with (
        patch("strutsforge.doctor.check_java", return_value=ToolResult(name="jdk", present=True, version="21.0.8")),
        patch("strutsforge.doctor.check_maven", return_value=ToolResult(name="maven", present=False, detail="not found on PATH")),
        patch("strutsforge.doctor.check_git", return_value=ToolResult(name="git", present=True, version="2.49.0")),
        patch("strutsforge.doctor.check_python", return_value=ToolResult(name="python", present=True, version="3.13.11")),
    ):
        run_doctor(log)

    captured = capsys.readouterr()
    assert "not found on PATH" in captured.out


def test_run_doctor_json_log_includes_version_ok_field() -> None:
    """doctor_result JSON log must include version_ok for each tool entry."""
    log_stream = io.StringIO()
    log = get_logger(stream=log_stream)
    with (
        patch("strutsforge.doctor.check_java", return_value=ToolResult(name="jdk", present=True, version="21.0.8")),
        patch("strutsforge.doctor.check_maven", return_value=ToolResult(name="maven", present=False)),
        patch("strutsforge.doctor.check_git", return_value=ToolResult(name="git", present=True, version="2.49.0")),
        patch("strutsforge.doctor.check_python", return_value=ToolResult(name="python", present=True, version="3.13.11")),
    ):
        run_doctor(log)

    record = json.loads(log_stream.getvalue().strip().splitlines()[-1])
    for tool_entry in record["tools"]:
        assert "version_ok" in tool_entry, f"Missing version_ok for {tool_entry['name']}"


# ---------------------------------------------------------------------------
# Integration smoke test (real machine — exit code must be 0 or 2, never 1/3)
# ---------------------------------------------------------------------------

def test_doctor_command_exits_valid_code() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "strutsforge", "doctor"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode in (ExitCode.SUCCESS, ExitCode.TOOLCHAIN_ERROR), (
        f"Unexpected exit code {result.returncode}; stderr: {result.stderr}"
    )
