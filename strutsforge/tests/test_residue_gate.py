"""Tests for the Story 1.16 deterministic Struts-residue gate in the pipeline.

AC coverage:
  AC1 — residue present -> residue.json written, verify_residue_failed logged, exit 1
  AC3 — clean tree -> residue.json clean=true, gate passes, verify called
  AC4 — gate fires *before* run_verify (run_verify not called on residue-present path)
  AC7 — zero residue but open gaps -> residue.json clean=false, exit 1
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from strutsforge.exit_codes import ExitCode
from strutsforge.pipeline.runner import PipelineRunner
from strutsforge.review.residue import ResidueFinding, ResidueReport
from strutsforge.state.manifest import init_db, upsert_gap
from strutsforge.state.models import ArtifactType, Gap, GapStatus
from strutsforge.verify.tiers import VerifyResult


@pytest.fixture(autouse=True)
def mock_t1_t2():
    ok_t1 = VerifyResult(tier="T1", success=True, exit_code=0, stdout="", stderr="")
    ok_t2 = VerifyResult(tier="T2", success=True, exit_code=0, stdout="", stderr="")
    with patch("strutsforge.verify.tiers.verify_boot", return_value=ok_t1), \
         patch("strutsforge.verify.tiers.verify_jsp_render", return_value=ok_t2):
        yield


def _dirty_report() -> ResidueReport:
    return ResidueReport(
        clean=False,
        total_findings=1,
        by_category={"action": 1},
        findings=[
            ResidueFinding(
                id="RES-ACTION-0001",
                category="action",
                file="src/main/java/com/x/FooAction.java",
                line=2,
                snippet="import org.apache.struts.action.Action;",
                detail="Struts API import",
                suggested_target="",
            )
        ],
    )


def _clean_report() -> ResidueReport:
    return ResidueReport(clean=True, total_findings=0, by_category={}, findings=[])


def _ok_verify() -> VerifyResult:
    return VerifyResult(tier="T0", success=True, exit_code=0, stdout="", stderr="")


# ---------------------------------------------------------------------------
# AC1 + AC4: residue present -> exit 1, run_verify NOT called
# ---------------------------------------------------------------------------

@patch("strutsforge.pipeline.runner.run_verify")
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
@patch("strutsforge.pipeline.runner.scan_residue")
@patch("strutsforge.pipeline.runner.write_residue_json")
def test_residue_gate_dirty_fails_before_verify(
    mock_write_residue,
    mock_scan_residue,
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_changes,
    mock_verify,
    tmp_path,
):
    """Residue present: gate writes clean=false, returns exit 1, run_verify not called."""
    mock_scan_residue.return_value = _dirty_report()
    runner = PipelineRunner(app_root=tmp_path, no_ai=True)
    code = runner.run()

    assert code == int(ExitCode.GAPS_OR_VERIFY_FAILED)
    mock_verify.assert_not_called()  # AC4: gate short-circuits before T0 compile
    mock_write_residue.assert_called_once()
    written_report, _ = mock_write_residue.call_args[0]
    assert written_report.clean is False


# ---------------------------------------------------------------------------
# AC3: clean tree -> residue.json clean=true, falls through to run_verify
# ---------------------------------------------------------------------------

@patch("strutsforge.pipeline.runner.run_verify")
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
@patch("strutsforge.pipeline.runner.scan_residue")
@patch("strutsforge.pipeline.runner.write_residue_json")
def test_residue_gate_clean_passes_through(
    mock_write_residue,
    mock_scan_residue,
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_changes,
    mock_verify,
    tmp_path,
):
    """Clean output: gate writes clean=true, does not short-circuit, run_verify IS called."""
    mock_scan_residue.return_value = _clean_report()
    mock_verify.return_value = _ok_verify()
    runner = PipelineRunner(app_root=tmp_path, no_ai=True)
    code = runner.run()

    assert code == int(ExitCode.SUCCESS)
    mock_verify.assert_called_once()  # AC3: clean path reaches run_verify
    mock_write_residue.assert_called_once()
    written_report, _ = mock_write_residue.call_args[0]
    assert written_report.clean is True  # attestation is honest


# ---------------------------------------------------------------------------
# AC7: zero residue but open gaps -> residue.json clean=false, exit 1
# ---------------------------------------------------------------------------

@patch("strutsforge.pipeline.runner.run_verify")
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
@patch("strutsforge.pipeline.runner.scan_residue")
@patch("strutsforge.pipeline.runner.write_residue_json")
def test_residue_gate_clean_residue_open_gaps_fails(
    mock_write_residue,
    mock_scan_residue,
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_changes,
    mock_verify,
    tmp_path,
):
    """Zero Struts residue but open gaps: clean=false must be written, exit 1 (AC7)."""
    mock_scan_residue.return_value = _clean_report()

    # Pre-seed the app_root manifest with one open gap.
    sf_dir = tmp_path / ".strutsforge"
    sf_dir.mkdir()
    conn = init_db(sf_dir / "manifest.sqlite")
    upsert_gap(
        conn,
        Gap(
            id="GAP-ACTION-0001",
            artifact_type=ArtifactType.ACTION,
            source_file="src/FooAction.java",
            status=GapStatus.GAP_OPEN,
        ),
    )
    conn.close()

    runner = PipelineRunner(app_root=tmp_path, no_ai=True)
    code = runner.run()

    assert code == int(ExitCode.GAPS_OR_VERIFY_FAILED)
    mock_verify.assert_not_called()
    mock_write_residue.assert_called_once()
    written_report, _ = mock_write_residue.call_args[0]
    assert written_report.clean is False  # must not attest clean while gaps are open


# ---------------------------------------------------------------------------
# Integration: real fixture with DispatchAction file -> residue.json on disk (AC2, AC4, AC6c)
# ---------------------------------------------------------------------------

@patch("strutsforge.pipeline.runner.run_verify")
@patch("strutsforge.pipeline.runner.has_uncommitted_changes", return_value=False)
@patch("strutsforge.pipeline.runner.init_if_needed")
@patch("strutsforge.pipeline.runner.run_scaffold", return_value=0)
@patch("strutsforge.pipeline.runner.run_plan", return_value=0)
@patch("strutsforge.pipeline.runner.run_scan", return_value=0)
@patch("strutsforge.pipeline.runner.run_doctor", return_value=0)
def test_integration_dispatch_action_fixture_exit1_residue_json(
    mock_doctor,
    mock_scan,
    mock_plan,
    mock_scaffold,
    mock_git_init,
    mock_no_changes,
    mock_verify,
    tmp_path,
    capsys,
):
    """Integration: output dir with an unconverted DispatchAction ->
       exit GAPS_OR_VERIFY_FAILED, residue.json written with clean=false,
       report on stdout contains residue summary.
       run_verify is never invoked (AC4: no Maven on residue-fail path).
    """
    output_dir = tmp_path / "output-migrated"
    java_dir = output_dir / "src" / "main" / "java" / "com" / "example"
    java_dir.mkdir(parents=True)
    (output_dir / "pom.xml").write_text("<project/>", encoding="utf-8")
    (java_dir / "SearchDispatchAction.java").write_text(
        "package com.example;\n"
        "import org.apache.struts.actions.DispatchAction;\n"
        "public class SearchDispatchAction extends DispatchAction {\n"
        "    public void search() {}\n"
        "}\n",
        encoding="utf-8",
    )

    runner = PipelineRunner(app_root=tmp_path, output_dir=output_dir, no_ai=True)
    code = runner.run()

    assert code == int(ExitCode.GAPS_OR_VERIFY_FAILED)
    mock_verify.assert_not_called()  # AC4: gate fired before T0 compile

    residue_json = output_dir / ".strutsforge" / "residue.json"
    assert residue_json.exists(), "residue.json must be written on the failure path"
    data = json.loads(residue_json.read_text(encoding="utf-8"))
    assert data["clean"] is False
    assert data["totalFindings"] >= 1

    captured = capsys.readouterr()
    assert "residual Struts construct" in captured.out or "Struts Residue" in captured.out
