"""Tests for the StrutsForge CLI skeleton (Story 1.1) and doctor wiring (Story 1.2)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from strutsforge.cli import app
from strutsforge.exit_codes import ExitCode

runner = CliRunner()

SUBCOMMANDS = ("scan", "analyze", "run", "verify", "report", "doctor")
# All commands are now real — no stubs remain after Story 3.3.
STUB_COMMANDS: tuple[str, ...] = ()


def test_help_lists_all_subcommands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for command in SUBCOMMANDS:
        assert command in result.stdout, f"{command!r} missing from --help"


def test_each_stub_command_exits_zero() -> None:
    for command in STUB_COMMANDS:
        result = runner.invoke(app, [command])
        assert result.exit_code == ExitCode.SUCCESS, f"{command} did not exit 0"


def test_report_requires_path_argument() -> None:
    result = _run_entrypoint("report")
    assert result.returncode == ExitCode.USAGE_ERROR


def _run_entrypoint(*args: str, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    """Invoke the real entry point (`python -m strutsforge`) in a subprocess.

    This exercises ``cli.main`` — including the Click-usage→exit-3 remap — which
    the in-process ``CliRunner`` deliberately bypasses.
    """
    return subprocess.run(
        [sys.executable, "-m", "strutsforge", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def test_unknown_command_exits_three() -> None:
    result = _run_entrypoint("definitely-not-a-command")
    assert result.returncode == ExitCode.USAGE_ERROR


def test_unknown_option_exits_three() -> None:
    result = _run_entrypoint("scan", "--no-such-flag")
    assert result.returncode == ExitCode.USAGE_ERROR


def test_no_args_shows_help_and_exits_zero() -> None:
    result = _run_entrypoint()
    assert result.returncode == ExitCode.SUCCESS
    for command in SUBCOMMANDS:
        assert command in result.stdout


def test_scan_exits_zero_on_empty_dir_via_entrypoint(tmp_path) -> None:
    result = _run_entrypoint("scan", str(tmp_path))
    assert result.returncode == ExitCode.SUCCESS


def test_scan_exits_three_for_missing_path_via_entrypoint() -> None:
    result = _run_entrypoint("scan", "/no/such/directory/xyz123")
    assert result.returncode == ExitCode.USAGE_ERROR


def test_console_script_honors_exit_code_contract(tmp_path) -> None:
    """Exercise the installed `strutsforge` console script directly.

    This guards the `[project.scripts]` wiring: the script MUST point at
    `cli:main` (which applies the usage->3 remap), not `cli:app` (which would
    let Click's default exit code 2 leak out).
    """
    script = shutil.which("strutsforge")
    if script is None:
        pytest.skip("strutsforge console script not on PATH")
    assert subprocess.run([script, "scan", str(tmp_path)]).returncode == ExitCode.SUCCESS
    assert subprocess.run([script, "bogus-command"]).returncode == ExitCode.USAGE_ERROR


# ---------------------------------------------------------------------------
# Gap: per-subcommand --help (AC 1)
# ---------------------------------------------------------------------------

def test_each_subcommand_help_exits_zero() -> None:
    """Each of the six subcommands must respond to --help with exit 0."""
    for command in SUBCOMMANDS:
        result = runner.invoke(app, [command, "--help"])
        assert result.exit_code == 0, (
            f"`strutsforge {command} --help` exited {result.exit_code}"
        )


# ---------------------------------------------------------------------------
# Gap: all stub commands exit 0 with a path arg via the real entry point (AC 1)
# ---------------------------------------------------------------------------

def test_report_missing_manifest_exits_usage_error(tmp_path) -> None:
    """report exits USAGE_ERROR (3) when the manifest does not exist."""
    result = _run_entrypoint("report", str(tmp_path))
    assert result.returncode == ExitCode.USAGE_ERROR


# ---------------------------------------------------------------------------
# Story 1.9: run and verify command wiring
# ---------------------------------------------------------------------------

def test_run_requires_path_argument() -> None:
    """run without a path argument must exit with a usage error (3)."""
    result = _run_entrypoint("run")
    assert result.returncode == ExitCode.USAGE_ERROR


def test_verify_requires_path_argument() -> None:
    """verify without a path argument must exit with a usage error (3)."""
    result = _run_entrypoint("verify")
    assert result.returncode == ExitCode.USAGE_ERROR


def test_run_no_ai_flag_is_accepted(tmp_path) -> None:
    """run accepts --no-ai flag (must not exit 3)."""
    from unittest.mock import MagicMock, patch
    from strutsforge.verify.tiers import VerifyResult
    verify_ok = VerifyResult(tier="T0", success=True, exit_code=0, stdout="", stderr="")
    with patch("strutsforge.pipeline.runner.run_doctor", return_value=0), \
         patch("strutsforge.pipeline.runner.run_scan", return_value=0), \
         patch("strutsforge.pipeline.runner.run_plan", return_value=0), \
         patch("strutsforge.pipeline.runner.run_scaffold", return_value=0), \
         patch("strutsforge.pipeline.runner.init_if_needed"), \
         patch("strutsforge.pipeline.runner.run_verify", return_value=verify_ok):
        result = runner.invoke(app, ["run", str(tmp_path), "--no-ai"])
    assert result.exit_code != ExitCode.USAGE_ERROR


# ---------------------------------------------------------------------------
# Gap: stdout must be empty for stub commands (architecture §5 — stdout reserved)
# ---------------------------------------------------------------------------

def test_stub_commands_write_nothing_to_stdout() -> None:
    """Stub commands must produce no stdout output."""
    for command in STUB_COMMANDS:
        result = _run_entrypoint(command)
        assert result.stdout == "", (
            f"`strutsforge {command}` wrote to stdout: {result.stdout!r}"
        )


def test_stub_commands_log_json_event_to_stderr() -> None:
    """Stub commands must emit a JSON-lines log record to stderr."""
    for command in STUB_COMMANDS:
        result = _run_entrypoint(command)
        assert result.stderr, f"`strutsforge {command}` wrote nothing to stderr"
        last_line = result.stderr.strip().splitlines()[-1]
        record = json.loads(last_line)
        assert record["event"] == "command_not_implemented"
        assert record["command"] == command


def test_report_command_exits_zero_with_valid_manifest(tmp_path) -> None:
    """report exits 0 when the project manifest exists."""
    import subprocess as _sp
    import sys as _sys
    strutsforge_dir = tmp_path / ".strutsforge"
    strutsforge_dir.mkdir()
    from strutsforge.state.manifest import init_db as _init_db
    _init_db(strutsforge_dir / "manifest.sqlite").close()
    result = _run_entrypoint("report", str(tmp_path))
    assert result.returncode == ExitCode.SUCCESS
    assert "StrutsForge Coverage Report" in result.stdout


# ---------------------------------------------------------------------------
# Gap: ExitCode enum values match the hard contract (AC 3 / FR-13)
# ---------------------------------------------------------------------------

def test_exit_code_values_match_contract() -> None:
    """The ExitCode IntEnum must exactly match the 0/1/2/3 contract used by CI."""
    assert int(ExitCode.SUCCESS) == 0
    assert int(ExitCode.GAPS_OR_VERIFY_FAILED) == 1
    assert int(ExitCode.TOOLCHAIN_ERROR) == 2
    assert int(ExitCode.USAGE_ERROR) == 3


# ---------------------------------------------------------------------------
# Story 1.2: doctor command wiring — CLI invokes run_doctor (not a stub)
# ---------------------------------------------------------------------------

def test_doctor_cli_calls_run_doctor_all_ok() -> None:
    """CLI `doctor` command delegates to run_doctor; exits 0 when all tools pass."""
    with patch("strutsforge.cli.run_doctor", return_value=int(ExitCode.SUCCESS)) as mock_rd:
        result = runner.invoke(app, ["doctor"])
    mock_rd.assert_called_once()
    assert result.exit_code == ExitCode.SUCCESS


def test_doctor_cli_calls_run_doctor_tool_missing() -> None:
    """CLI `doctor` command propagates TOOLCHAIN_ERROR (2) from run_doctor."""
    with patch("strutsforge.cli.run_doctor", return_value=int(ExitCode.TOOLCHAIN_ERROR)):
        result = runner.invoke(app, ["doctor"])
    assert result.exit_code == ExitCode.TOOLCHAIN_ERROR


def test_doctor_command_exits_valid_code_via_entrypoint() -> None:
    """doctor must exit 0 or 2 at the process boundary — never 1 or 3."""
    result = _run_entrypoint("doctor")
    assert result.returncode in (ExitCode.SUCCESS, ExitCode.TOOLCHAIN_ERROR), (
        f"Unexpected exit code {result.returncode}; stderr: {result.stderr}"
    )


def test_doctor_command_writes_to_stdout_via_entrypoint() -> None:
    """doctor must write its toolchain table to stdout (not a silent stub)."""
    result = _run_entrypoint("doctor")
    assert result.stdout.strip(), "doctor produced no stdout output"
    assert "StrutsForge doctor" in result.stdout


# ---------------------------------------------------------------------------
# Story 1.3: scan command integration gaps
# ---------------------------------------------------------------------------

def test_scan_stdout_contains_summary_table(tmp_path) -> None:
    (tmp_path / "WEB-INF").mkdir()
    (tmp_path / "WEB-INF" / "web.xml").write_text("")
    result = _run_entrypoint("scan", str(tmp_path))
    assert result.returncode == ExitCode.SUCCESS
    assert "StrutsForge scan complete" in result.stdout
    assert "Artifact Type" in result.stdout
    assert "TOTAL" in result.stdout


def test_scan_logs_scan_complete_event_to_stderr(tmp_path) -> None:
    result = _run_entrypoint("scan", str(tmp_path))
    assert result.returncode == ExitCode.SUCCESS
    last_line = result.stderr.strip().splitlines()[-1]
    record = json.loads(last_line)
    assert record["event"] == "scan_complete"
    assert "artifact_count" in record


def test_scan_exits_one_with_unclassified_artifacts(tmp_path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "Helper.java").write_text("public class Helper {}")
    result = _run_entrypoint("scan", str(tmp_path))
    assert result.returncode == ExitCode.GAPS_OR_VERIFY_FAILED


def test_scan_creates_manifest_at_strutsforge_path(tmp_path) -> None:
    result = _run_entrypoint("scan", str(tmp_path))
    assert result.returncode == ExitCode.SUCCESS
    manifest = tmp_path / ".strutsforge" / "manifest.sqlite"
    assert manifest.exists()


def test_scan_is_idempotent(tmp_path) -> None:
    import sqlite3 as _sqlite3
    (tmp_path / "WEB-INF").mkdir()
    (tmp_path / "WEB-INF" / "web.xml").write_text("")
    _run_entrypoint("scan", str(tmp_path))
    result2 = _run_entrypoint("scan", str(tmp_path))
    assert result2.returncode == ExitCode.SUCCESS
    conn = _sqlite3.connect(str(tmp_path / ".strutsforge" / "manifest.sqlite"))
    count = conn.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0]
    conn.close()
    assert count == 1


def test_scan_preserves_artifact_status_on_rescan(tmp_path) -> None:
    """Re-scanning must not reset manually-changed statuses to 'pending'."""
    import sqlite3 as _sqlite3
    (tmp_path / "WEB-INF").mkdir()
    (tmp_path / "WEB-INF" / "web.xml").write_text("")
    _run_entrypoint("scan", str(tmp_path))
    # Simulate a later pipeline stage advancing the artifact's status.
    conn = _sqlite3.connect(str(tmp_path / ".strutsforge" / "manifest.sqlite"))
    conn.execute("UPDATE artifacts SET status='resolved' WHERE artifact_type='WEB_XML'")
    conn.commit()
    conn.close()
    # Re-scan — status must survive.
    result2 = _run_entrypoint("scan", str(tmp_path))
    assert result2.returncode == ExitCode.SUCCESS
    conn = _sqlite3.connect(str(tmp_path / ".strutsforge" / "manifest.sqlite"))
    row = conn.execute("SELECT status FROM artifacts WHERE artifact_type='WEB_XML'").fetchone()
    conn.close()
    assert row is not None
    assert row[0] == "resolved", f"Status was reset to {row[0]!r} instead of being preserved"


def test_scan_detects_plugins_from_struts_config(tmp_path) -> None:
    import sqlite3 as _sqlite3
    (tmp_path / "WEB-INF").mkdir()
    (tmp_path / "WEB-INF" / "struts-config.xml").write_text(
        "<struts-config>"
        '  <plug-in className="com.example.TilesPlugin"/>'
        "</struts-config>"
    )
    result = _run_entrypoint("scan", str(tmp_path))
    assert result.returncode == ExitCode.SUCCESS
    conn = _sqlite3.connect(str(tmp_path / ".strutsforge" / "manifest.sqlite"))
    row = conn.execute(
        "SELECT artifact_type FROM artifacts WHERE artifact_id LIKE 'PLUGIN:%'"
    ).fetchone()
    conn.close()
    assert row is not None
    assert row[0] == "PLUGIN"


def test_scan_adds_request_processor_variant_to_action_artifacts(tmp_path) -> None:
    import sqlite3 as _sqlite3
    import json as _json
    (tmp_path / "WEB-INF").mkdir()
    (tmp_path / "WEB-INF" / "struts-config.xml").write_text(
        "<struts-config>"
        '  <controller processorClass="com.example.CustomRequestProcessor"/>'
        "  <action-mappings>"
        '    <action path="/login" type="com.example.LoginAction"/>'
        "  </action-mappings>"
        "</struts-config>"
    )
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "LoginAction.java").write_text(
        "public class LoginAction extends Action {}"
    )
    result = _run_entrypoint("scan", str(tmp_path))
    assert result.returncode == ExitCode.SUCCESS
    conn = _sqlite3.connect(str(tmp_path / ".strutsforge" / "manifest.sqlite"))
    row = conn.execute(
        "SELECT feature_variants FROM artifacts WHERE artifact_type = 'ACTION'"
    ).fetchone()
    conn.close()
    assert row is not None
    variants = _json.loads(row[0])
    assert "RequestProcessor" in variants


def test_doctor_command_logs_doctor_result_event_to_stderr() -> None:
    """doctor must emit a `doctor_result` JSON-lines event to stderr."""
    result = _run_entrypoint("doctor")
    assert result.stderr, "doctor wrote nothing to stderr"
    last_line = result.stderr.strip().splitlines()[-1]
    record = json.loads(last_line)
    assert record["event"] == "doctor_result", (
        f"Expected event 'doctor_result', got {record['event']!r}"
    )
    assert "tools" in record, "doctor_result log record missing 'tools' field"


# ---------------------------------------------------------------------------
# Story 1.4: analyze command
# ---------------------------------------------------------------------------

def test_analyze_nonexistent_path_exits_toolchain_error() -> None:
    result = _run_entrypoint("analyze", "/nonexistent/path/xyz123")
    assert result.returncode == ExitCode.TOOLCHAIN_ERROR


def test_analyze_path_without_manifest_exits_toolchain_error(tmp_path) -> None:
    result = _run_entrypoint("analyze", str(tmp_path))
    assert result.returncode == ExitCode.TOOLCHAIN_ERROR


def test_analyze_empty_manifest_exits_zero(tmp_path) -> None:
    _run_entrypoint("scan", str(tmp_path))
    result = _run_entrypoint("analyze", str(tmp_path))
    assert result.returncode == ExitCode.SUCCESS


def test_analyze_writes_cluster_table_to_stdout(tmp_path) -> None:
    _run_entrypoint("scan", str(tmp_path))
    result = _run_entrypoint("analyze", str(tmp_path))
    assert result.returncode == ExitCode.SUCCESS
    assert "Cluster ID" in result.stdout
    assert "Total:" in result.stdout


def _seed_manifest_with_cluster(tmp_path, cluster_id, action_class, form_class=None, jsp_files=None, forwards=None):
    """Create a manifest DB with one cluster pre-seeded."""
    from strutsforge.state.manifest import init_db as _init_db, upsert_cluster as _upsert
    from strutsforge.state.models import Cluster as _Cluster, ClusterStatus as _CS
    strutsforge_dir = tmp_path / ".strutsforge"
    strutsforge_dir.mkdir(exist_ok=True)
    conn = _init_db(strutsforge_dir / "manifest.sqlite")
    _upsert(conn, _Cluster(
        cluster_id=cluster_id,
        action_class=action_class,
        form_class=form_class,
        forwards=forwards or [],
        jsp_files=jsp_files or [],
        status=_CS.PENDING,
    ))
    conn.close()


def test_analyze_with_clusters_shows_cluster_id_in_stdout(tmp_path) -> None:
    """analyze renders the cluster row — not just the header — when clusters exist."""
    _seed_manifest_with_cluster(
        tmp_path,
        cluster_id="cluster-login",
        action_class="com.example.LoginAction",
        form_class="com.example.LoginForm",
        jsp_files=["home.jsp"],
        forwards=["success", "failure"],
    )
    result = _run_entrypoint("analyze", str(tmp_path))
    assert result.returncode == ExitCode.SUCCESS
    assert "cluster-login" in result.stdout
    assert "Total: 1 cluster(s)" in result.stdout


def test_analyze_success_writes_nothing_to_stderr(tmp_path) -> None:
    """analyze must not write to stderr on the happy path."""
    _run_entrypoint("scan", str(tmp_path))
    result = _run_entrypoint("analyze", str(tmp_path))
    assert result.returncode == ExitCode.SUCCESS
    assert result.stderr.strip() == ""


def test_scan_preserves_cluster_id_on_rescan(tmp_path) -> None:
    """Re-scanning must not clear cluster_id assignments set by the plan stage."""
    import sqlite3 as _sqlite3
    (tmp_path / "WEB-INF").mkdir()
    (tmp_path / "WEB-INF" / "web.xml").write_text("")
    _run_entrypoint("scan", str(tmp_path))
    # Simulate plan stage assigning a cluster_id to an artifact.
    conn = _sqlite3.connect(str(tmp_path / ".strutsforge" / "manifest.sqlite"))
    conn.execute("UPDATE artifacts SET cluster_id='cluster-login' WHERE artifact_type='WEB_XML'")
    conn.commit()
    conn.close()
    # Re-scan — cluster_id must survive.
    result2 = _run_entrypoint("scan", str(tmp_path))
    assert result2.returncode == ExitCode.SUCCESS
    conn = _sqlite3.connect(str(tmp_path / ".strutsforge" / "manifest.sqlite"))
    row = conn.execute("SELECT cluster_id FROM artifacts WHERE artifact_type='WEB_XML'").fetchone()
    conn.close()
    assert row is not None
    assert row[0] == "cluster-login", f"cluster_id was cleared on rescan (got {row[0]!r})"


def test_analyze_shows_dash_for_cluster_without_form(tmp_path) -> None:
    """analyze renders '—' in Form Class column when form_class is None."""
    _seed_manifest_with_cluster(
        tmp_path,
        cluster_id="cluster-search",
        action_class="SearchAction",
        form_class=None,
    )
    result = _run_entrypoint("analyze", str(tmp_path))
    assert result.returncode == ExitCode.SUCCESS
    assert "—" in result.stdout


# ---------------------------------------------------------------------------
# Story 1.9 / Story 5.2: verify command — output and exit code
# ---------------------------------------------------------------------------

def test_verify_cli_exits_one_on_compile_failure(tmp_path) -> None:
    """verify must exit 1 (GAPS_OR_VERIFY_FAILED) when T0 compile fails."""
    from strutsforge.verify.tiers import VerifyResult
    fail_result = VerifyResult(
        tier="T0", success=False, exit_code=1, stdout="", stderr="",
        failed_artifacts=["com/example/LoginAction.java:10: error: ';' expected"],
    )
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=fail_result):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == ExitCode.GAPS_OR_VERIFY_FAILED


def test_verify_cli_prints_failed_artifacts_on_t0_failure(tmp_path) -> None:
    """verify prints '[T0 FAIL] <artifact>' for each failed artifact on T0 failure."""
    from strutsforge.verify.tiers import VerifyResult
    fail_result = VerifyResult(
        tier="T0", success=False, exit_code=1, stdout="", stderr="",
        failed_artifacts=["com/example/LoginAction.java:10: error",
                          "com/example/LoginForm.java:3: error"],
    )
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=fail_result):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert "[T0 FAIL] com/example/LoginAction.java:10: error" in result.output
    assert "[T0 FAIL] com/example/LoginForm.java:3: error" in result.output


def test_verify_cli_exits_zero_all_tiers_pass(tmp_path) -> None:
    """verify exits 0 only when all requested tiers pass (default = all four)."""
    from strutsforge.verify.tiers import VerifyResult
    _ok = lambda tier: VerifyResult(tier=tier, success=True, exit_code=0, stdout="", stderr="")
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=_ok("T2")), \
         patch("strutsforge.verify.characterization.verify_characterization",
               return_value=_ok("T3")):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == ExitCode.SUCCESS


# ---------------------------------------------------------------------------
# Story 1.9: integration smoke test — end-to-end run --no-ai (AC 1, 2, 3)
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Story 2.3: verify --tier option (AC 1, 2)
# ---------------------------------------------------------------------------

def test_verify_tier_t0_runs_only_compile(tmp_path) -> None:
    """verify --tier t0 runs only T0 (compile) and exits 0 on success (no doctor)."""
    from strutsforge.verify.tiers import VerifyResult
    ok = VerifyResult(tier="T0", success=True, exit_code=0, stdout="BUILD SUCCESS", stderr="")
    doctor_mock = patch("strutsforge.cli.run_doctor")
    with patch("strutsforge.verify.tiers.verify_compile", return_value=ok) as mock_compile, \
         patch("strutsforge.verify.tiers.verify_boot") as mock_boot, \
         patch("strutsforge.verify.tiers.verify_jsp_render") as mock_t2, \
         doctor_mock as mock_doctor:
        result = runner.invoke(app, ["verify", str(tmp_path), "--tier", "t0"])
    assert result.exit_code == ExitCode.SUCCESS
    mock_compile.assert_called_once()
    mock_boot.assert_not_called()
    mock_t2.assert_not_called()
    mock_doctor.assert_not_called()  # single-tier skips doctor


def test_verify_no_tier_runs_all(tmp_path) -> None:
    """verify with no --tier option runs doctor + T0→T1→T2→T3."""
    from strutsforge.verify.tiers import VerifyResult
    _ok = lambda t: VerifyResult(tier=t, success=True, exit_code=0, stdout="", stderr="")
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=_ok("T2")), \
         patch("strutsforge.verify.characterization.verify_characterization",
               return_value=_ok("T3")):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == ExitCode.SUCCESS


def test_verify_t1_port_conflict_exits_2(tmp_path) -> None:
    """verify --tier t1 with port conflict must propagate exit code 2."""
    from strutsforge.verify.tiers import VerifyResult
    ok0 = VerifyResult(tier="T0", success=True, exit_code=0, stdout="", stderr="")
    t1_fail = VerifyResult(tier="T1", success=False, exit_code=2, stdout="", stderr="Port 8080 already in use")
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=ok0), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=t1_fail):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == 2


def test_verify_t0_failure_stops_chain(tmp_path) -> None:
    """T0 failure must prevent T1/T2/T3 from running."""
    from strutsforge.verify.tiers import VerifyResult
    t0_fail = VerifyResult(tier="T0", success=False, exit_code=1, stdout="", stderr="",
                           failed_artifacts=["Foo.java"])
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=t0_fail), \
         patch("strutsforge.verify.tiers.verify_boot") as mock_boot:
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == ExitCode.GAPS_OR_VERIFY_FAILED
    mock_boot.assert_not_called()


# ---------------------------------------------------------------------------
# Story 5.2: verify --tier flag and full ladder behaviour
# ---------------------------------------------------------------------------

def test_verify_cli_tier_t0_skips_doctor_and_other_tiers(tmp_path) -> None:
    """--tier t0: only T0 runs; run_doctor and T1/T2/T3 are never called."""
    from strutsforge.verify.tiers import VerifyResult
    from unittest.mock import MagicMock
    ok_t0 = VerifyResult(tier="T0", success=True, exit_code=0, stdout="", stderr="")
    doctor_mock = MagicMock(return_value=0)
    t1_mock = MagicMock()
    with patch("strutsforge.cli.run_doctor", doctor_mock), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=ok_t0), \
         patch("strutsforge.verify.tiers.verify_boot", t1_mock):
        result = runner.invoke(app, ["verify", str(tmp_path), "--tier", "t0"])
    assert result.exit_code == ExitCode.SUCCESS
    doctor_mock.assert_not_called()
    t1_mock.assert_not_called()
    assert "[T0 PASS]" in result.output


def test_verify_cli_tier_t3_runs_only_characterization(tmp_path) -> None:
    """--tier t3: only T3 runs; compile, boot, and render are never called."""
    from strutsforge.verify.tiers import VerifyResult
    from unittest.mock import MagicMock
    ok_t3 = VerifyResult(tier="T3", success=True, exit_code=0, stdout="", stderr="")
    compile_mock = MagicMock()
    with patch("strutsforge.cli.run_doctor"), \
         patch("strutsforge.verify.tiers.verify_compile", compile_mock), \
         patch("strutsforge.verify.characterization.verify_characterization",
               return_value=ok_t3):
        result = runner.invoke(app, ["verify", str(tmp_path), "--tier", "t3"])
    assert result.exit_code == ExitCode.SUCCESS
    compile_mock.assert_not_called()
    assert "[T3 PASS]" in result.output


def test_verify_cli_doctor_preflight_failure_exits_two(tmp_path) -> None:
    """When doctor preflight fails (--tier all), verify exits 2 (TOOLCHAIN_ERROR)."""
    with patch("strutsforge.cli.run_doctor", return_value=int(ExitCode.TOOLCHAIN_ERROR)):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == ExitCode.TOOLCHAIN_ERROR
    assert "[PREFLIGHT FAIL]" in result.output


def test_verify_cli_doctor_not_called_for_single_tier(tmp_path) -> None:
    """--tier t1 must NOT run the doctor preflight even though t1 is not compile."""
    from strutsforge.verify.tiers import VerifyResult
    from unittest.mock import MagicMock
    ok_t1 = VerifyResult(tier="T1", success=True, exit_code=0, stdout="", stderr="")
    doctor_mock = MagicMock(return_value=0)
    with patch("strutsforge.cli.run_doctor", doctor_mock), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=ok_t1):
        result = runner.invoke(app, ["verify", str(tmp_path), "--tier", "t1"])
    assert result.exit_code == ExitCode.SUCCESS
    doctor_mock.assert_not_called()


def test_verify_cli_t1_port_conflict_exits_two(tmp_path) -> None:
    """T1 failure with exit_code=2 (port conflict) propagates as TOOLCHAIN_ERROR (2)."""
    from strutsforge.verify.tiers import VerifyResult
    t1_port_fail = VerifyResult(
        tier="T1", success=False, exit_code=2, stdout="", stderr="Port 8080 already in use",
    )
    ok_t0 = VerifyResult(tier="T0", success=True, exit_code=0, stdout="", stderr="")
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=ok_t0), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=t1_port_fail):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == ExitCode.TOOLCHAIN_ERROR


def test_verify_cli_t3_failure_exits_one_with_attribution(tmp_path) -> None:
    """T3 characterization failure exits 1 and prints '[T3 FAIL] <fixture>' lines."""
    from strutsforge.verify.tiers import VerifyResult
    _ok = lambda t: VerifyResult(tier=t, success=True, exit_code=0, stdout="", stderr="")
    t3_fail = VerifyResult(
        tier="T3", success=False, exit_code=1, stdout="", stderr="",
        failed_artifacts=["fixture=F001 expected=200 actual=302",
                          "fixture=F002 expected=200 actual=500"],
    )
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=_ok("T2")), \
         patch("strutsforge.verify.characterization.verify_characterization",
               return_value=t3_fail):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == ExitCode.GAPS_OR_VERIFY_FAILED
    assert "[T3 FAIL] fixture=F001 expected=200 actual=302" in result.output
    assert "[T3 FAIL] fixture=F002 expected=200 actual=500" in result.output


def test_verify_cli_t2_failure_stops_t3(tmp_path) -> None:
    """T2 failure stops the chain; T3 must never be called."""
    from strutsforge.verify.tiers import VerifyResult
    from unittest.mock import MagicMock
    _ok = lambda t: VerifyResult(tier=t, success=True, exit_code=0, stdout="", stderr="")
    t2_fail = VerifyResult(
        tier="T2", success=False, exit_code=1, stdout="", stderr="",
        failed_artifacts=["WEB-INF/views/login.jsp — JspException: tag error"],
    )
    t3_mock = MagicMock()
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=t2_fail), \
         patch("strutsforge.verify.characterization.verify_characterization", t3_mock):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == ExitCode.GAPS_OR_VERIFY_FAILED
    assert "[T2 FAIL] WEB-INF/views/login.jsp" in result.output
    t3_mock.assert_not_called()


def test_verify_cli_invalid_tier_exits_usage_error(tmp_path) -> None:
    """An unknown --tier value must exit 3 (USAGE_ERROR) and print an error."""
    result = runner.invoke(app, ["verify", str(tmp_path), "--tier", "t9"])
    assert result.exit_code == ExitCode.USAGE_ERROR


def test_verify_cli_all_tiers_pass_output_contains_all_tier_names(tmp_path) -> None:
    """Success summary line must mention all four tier names."""
    from strutsforge.verify.tiers import VerifyResult
    _ok = lambda t: VerifyResult(tier=t, success=True, exit_code=0, stdout="", stderr="")
    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=_ok("T2")), \
         patch("strutsforge.verify.characterization.verify_characterization",
               return_value=_ok("T3")):
        result = runner.invoke(app, ["verify", str(tmp_path)])
    assert result.exit_code == ExitCode.SUCCESS
    for tier in ("T0", "T1", "T2", "T3"):
        assert tier in result.output


# ---------------------------------------------------------------------------
# verify command — gap loop wiring (gap-open → resolved/failed after T0)
# ---------------------------------------------------------------------------

_GAP_ID = "GAP:src/java/com/example/LeadAction.java"


def _seed_gap_manifest(project_dir: Path) -> Path:
    """Create a manifest with one open gap in the SOURCE dir; write manifest-path.txt in project_dir."""
    from strutsforge.state.manifest import init_db as _init_db, upsert_gap
    from strutsforge.state.models import ArtifactType, Gap, GapStatus

    source_dir = project_dir.parent / "source-app"
    source_dir.mkdir(parents=True, exist_ok=True)
    sf_dir = source_dir / ".strutsforge"
    sf_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = sf_dir / "manifest.sqlite"
    conn = _init_db(manifest_path)
    upsert_gap(
        conn,
        Gap(
            id=_GAP_ID,
            source_file="src/java/com/example/LeadAction.java",
            artifact_type=ArtifactType.ACTION,
            status=GapStatus.GAP_OPEN,
        ),
    )
    conn.close()

    (project_dir / ".strutsforge").mkdir(parents=True, exist_ok=True)
    (project_dir / ".strutsforge" / "manifest-path.txt").write_text(
        str(manifest_path), encoding="utf-8"
    )
    return manifest_path


def test_verify_t0_pass_advances_open_gaps_to_resolved(tmp_path) -> None:
    """When T0 passes, all gap-open gaps in the manifest are advanced to resolved."""
    from strutsforge.state.manifest import init_db as _init_db, get_gap
    from strutsforge.state.models import GapStatus
    from strutsforge.verify.tiers import VerifyResult

    _ok = lambda t: VerifyResult(tier=t, success=True, exit_code=0, stdout="", stderr="")
    manifest_path = _seed_gap_manifest(tmp_path)

    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=_ok("T2")), \
         patch("strutsforge.verify.characterization.verify_characterization", return_value=_ok("T3")), \
         patch("strutsforge.agents.scope_checker.check_edit_scope") as mock_scope:
        mock_scope.return_value = type("SR", (), {"in_scope": True, "out_of_scope_files": []})()
        result = runner.invoke(app, ["verify", str(tmp_path)])

    assert result.exit_code == ExitCode.SUCCESS
    conn = _init_db(manifest_path)
    gap = get_gap(conn, "GAP:src/java/com/example/LeadAction.java")
    conn.close()
    assert gap is not None
    assert gap.status == GapStatus.RESOLVED


def test_verify_t0_fail_advances_open_gaps_to_failed(tmp_path) -> None:
    """When T0 fails, all gap-open gaps in the manifest are advanced to failed."""
    from strutsforge.state.manifest import init_db as _init_db, get_gap
    from strutsforge.state.models import GapStatus
    from strutsforge.verify.tiers import VerifyResult

    _fail = lambda t: VerifyResult(tier=t, success=False, exit_code=1, stdout="", stderr="")
    manifest_path = _seed_gap_manifest(tmp_path)

    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=_fail("T0")), \
         patch("strutsforge.agents.scope_checker.check_edit_scope") as mock_scope:
        mock_scope.return_value = type("SR", (), {"in_scope": True, "out_of_scope_files": []})()
        result = runner.invoke(app, ["verify", str(tmp_path)])

    assert result.exit_code == ExitCode.GAPS_OR_VERIFY_FAILED
    conn = _init_db(manifest_path)
    gap = get_gap(conn, "GAP:src/java/com/example/LeadAction.java")
    conn.close()
    assert gap is not None
    assert gap.status == GapStatus.FAILED


def test_verify_no_manifest_ref_skips_gap_advancement(tmp_path) -> None:
    """When no manifest-path.txt exists, verify runs normally with no gap side effects."""
    from strutsforge.verify.tiers import VerifyResult

    _ok = lambda t: VerifyResult(tier=t, success=True, exit_code=0, stdout="", stderr="")

    with patch("strutsforge.cli.run_doctor", return_value=0), \
         patch("strutsforge.verify.tiers.verify_compile", return_value=_ok("T0")), \
         patch("strutsforge.verify.tiers.verify_boot", return_value=_ok("T1")), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=_ok("T2")), \
         patch("strutsforge.verify.characterization.verify_characterization", return_value=_ok("T3")):
        result = runner.invoke(app, ["verify", str(tmp_path)])

    # No manifest-path.txt → gap advancement is silently skipped; verify still exits 0
    assert result.exit_code == ExitCode.SUCCESS


@pytest.mark.skipif(shutil.which("mvn") is None, reason="Maven not on PATH — skip integration smoke")
def test_e2e_smoke_run_no_ai_exits_zero_or_one(tmp_path) -> None:
    """End-to-end smoke: run --no-ai on the sample fixture exits 0 or 1, never 2 or 3.

    Exit 0 = full success; exit 1 = compile gate failed (acceptable — no real SB4 project).
    Exit 2 = toolchain error (unacceptable); exit 3 = usage error (unacceptable).
    """
    fixture = Path(__file__).parent / "fixtures" / "sample-struts1-app"
    app_dir = tmp_path / "sample-struts1-app"
    shutil.copytree(fixture, app_dir)
    result = _run_entrypoint("run", str(app_dir), "--no-ai", timeout=120)
    assert result.returncode in (ExitCode.SUCCESS, ExitCode.GAPS_OR_VERIFY_FAILED), (
        f"Expected exit 0 or 1, got {result.returncode}; stderr={result.stderr[:500]}"
    )
