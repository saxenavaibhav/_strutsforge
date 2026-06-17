import pytest
import subprocess


def test_advance_gap_resolved_on_verify_pass(tmp_path):
    from strutsforge.state.manifest import init_db, record_gap, get_gap
    from strutsforge.pipeline.stages.ai_repair import advance_gap_after_verify
    from strutsforge.logging import get_logger
    from strutsforge.jsp.transformer import GapRecord

    conn = init_db(tmp_path / "m.sqlite")
    g = GapRecord(gap_id="GAP-JSP-0001", source_file="a.jsp", line_range="5-5",
                  struts_snippet="<logic:forward/>", suggested_spring_target="",
                  instructions="Fix it", artifact_type="JSP_TAG", status="gap-open", attempts=0)
    record_gap(conn, g)

    new_status = advance_gap_after_verify(conn, g.gap_id, verify_passed=True,
                                          output_dir=tmp_path, log=get_logger())
    assert new_status == "resolved"
    updated = get_gap(conn, g.gap_id)
    assert updated.status == "resolved"
    assert updated.attempts == 1


def test_advance_gap_failed_on_verify_fail(tmp_path):
    from strutsforge.state.manifest import init_db, record_gap, get_gap
    from strutsforge.pipeline.stages.ai_repair import advance_gap_after_verify
    from strutsforge.logging import get_logger
    from strutsforge.jsp.transformer import GapRecord

    conn = init_db(tmp_path / "m.sqlite")
    g = GapRecord(gap_id="GAP-JSP-0001", source_file="a.jsp", line_range="5-5",
                  struts_snippet="<logic:forward/>", suggested_spring_target="",
                  instructions="Fix it", artifact_type="JSP_TAG", status="gap-open", attempts=0)
    record_gap(conn, g)

    new_status = advance_gap_after_verify(conn, g.gap_id, verify_passed=False,
                                          output_dir=tmp_path, log=get_logger(),
                                          failure_note="BUILD FAILED")
    assert new_status == "failed"
    updated = get_gap(conn, g.gap_id)
    assert updated.status == "failed"
    assert updated.attempts == 1


def test_advance_gap_retry_resolves(tmp_path):
    from strutsforge.state.manifest import init_db, record_gap, update_gap_status, get_gap
    from strutsforge.pipeline.stages.ai_repair import advance_gap_after_verify
    from strutsforge.logging import get_logger
    from strutsforge.jsp.transformer import GapRecord

    conn = init_db(tmp_path / "m.sqlite")
    g = GapRecord(gap_id="GAP-JSP-0001", source_file="a.jsp", line_range="5-5",
                  struts_snippet="", suggested_spring_target="",
                  instructions="", artifact_type="JSP_TAG", status="gap-open", attempts=0)
    record_gap(conn, g)
    update_gap_status(conn, g.gap_id, "failed")

    new_status = advance_gap_after_verify(conn, g.gap_id, verify_passed=True,
                                          output_dir=tmp_path, log=get_logger())
    assert new_status == "resolved"


def test_attempts_increment_per_verify(tmp_path):
    from strutsforge.state.manifest import init_db, record_gap, get_gap
    from strutsforge.pipeline.stages.ai_repair import advance_gap_after_verify
    from strutsforge.logging import get_logger
    from strutsforge.jsp.transformer import GapRecord

    conn = init_db(tmp_path / "m.sqlite")
    g = GapRecord(gap_id="GAP-JSP-0001", source_file="a.jsp", line_range="5-5",
                  struts_snippet="", suggested_spring_target="",
                  instructions="", artifact_type="JSP_TAG", status="gap-open", attempts=0)
    record_gap(conn, g)

    advance_gap_after_verify(conn, g.gap_id, verify_passed=False,
                             output_dir=tmp_path, log=get_logger())
    advance_gap_after_verify(conn, g.gap_id, verify_passed=False,
                             output_dir=tmp_path, log=get_logger())
    advance_gap_after_verify(conn, g.gap_id, verify_passed=True,
                             output_dir=tmp_path, log=get_logger())

    updated = get_gap(conn, g.gap_id)
    assert updated.attempts == 3
    assert updated.status == "resolved"


def test_scope_checker_in_scope(tmp_path):
    from strutsforge.agents.scope_checker import check_edit_scope
    from strutsforge.logging import get_logger

    # Init a git repo so git diff works
    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, capture_output=True)
    (tmp_path / "a.jsp").write_text("original")
    subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, capture_output=True)
    (tmp_path / "a.jsp").write_text("modified")  # only the allowed file changed

    result = check_edit_scope(tmp_path, "a.jsp", "GAP-JSP-0001", get_logger())
    assert result.in_scope is True
    assert result.out_of_scope_files == []


def test_scope_checker_out_of_scope(tmp_path):
    from strutsforge.agents.scope_checker import check_edit_scope
    from strutsforge.logging import get_logger

    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, capture_output=True)
    (tmp_path / "a.jsp").write_text("original")
    (tmp_path / "b.jsp").write_text("original")
    subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, capture_output=True)
    (tmp_path / "a.jsp").write_text("modified")
    (tmp_path / "b.jsp").write_text("modified")  # VIOLATION

    result = check_edit_scope(tmp_path, "a.jsp", "GAP-JSP-0001", get_logger())
    assert result.in_scope is False
    assert "b.jsp" in result.out_of_scope_files


def test_scope_checker_no_git(tmp_path):
    from strutsforge.agents.scope_checker import check_edit_scope
    from strutsforge.logging import get_logger

    # tmp_path is not a git repo
    result = check_edit_scope(tmp_path, "a.jsp", "GAP-JSP-0001", get_logger())
    assert result.in_scope is True  # cannot detect violations; do not block


def test_update_gap_status_rejects_invalid(tmp_path):
    from strutsforge.state.manifest import init_db, update_gap_status

    conn = init_db(tmp_path / "m.sqlite")
    with pytest.raises(ValueError, match="Invalid gap status"):
        update_gap_status(conn, "GAP-JSP-0001", "not-valid")


def test_increment_gap_attempts(tmp_path):
    from strutsforge.state.manifest import init_db, record_gap, increment_gap_attempts
    from strutsforge.jsp.transformer import GapRecord

    conn = init_db(tmp_path / "m.sqlite")
    g = GapRecord(gap_id="GAP-JSP-0001", source_file="a.jsp", line_range="5-5",
                  struts_snippet="", suggested_spring_target="",
                  instructions="", artifact_type="JSP_TAG", status="gap-open", attempts=0)
    record_gap(conn, g)
    assert increment_gap_attempts(conn, g.gap_id) == 1
    assert increment_gap_attempts(conn, g.gap_id) == 2


def test_advance_gap_unknown_gap_id(tmp_path):
    from strutsforge.state.manifest import init_db
    from strutsforge.pipeline.stages.ai_repair import advance_gap_after_verify
    from strutsforge.logging import get_logger

    conn = init_db(tmp_path / "m.sqlite")
    result = advance_gap_after_verify(conn, "GAP-JSP-9999", True, tmp_path, get_logger())
    assert result == "unknown"  # graceful, no crash
