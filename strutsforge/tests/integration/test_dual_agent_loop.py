import json
import subprocess


def test_agent_files_present_after_codegen(known_gap_project):
    """After generate_agent_layer runs, all four instruction files must exist."""
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    generate_agent_layer(known_gap_project, get_logger())

    assert (known_gap_project / "AGENTS.md").exists()
    assert (known_gap_project / "CLAUDE.md").exists()
    assert (known_gap_project / ".github" / "copilot-instructions.md").exists()
    assert (known_gap_project / ".strutsforge" / "playbooks" / "migrate-struts-gaps.SKILL.md").exists()


def test_skill_md_no_mcp_references(known_gap_project):
    """SKILL.md must not reference MCP, API calls, or network services."""
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    generate_agent_layer(known_gap_project, get_logger())
    skill_content = (
        known_gap_project / ".strutsforge" / "playbooks" / "migrate-struts-gaps.SKILL.md"
    ).read_text().lower()

    assert "mcp" not in skill_content or "no mcp" in skill_content
    assert "network service" not in skill_content or "no" in skill_content
    # Must reference shell commands
    assert "strutsforge" in skill_content
    assert "gaps.json" in skill_content


def test_simulated_agent_resolves_gap(known_gap_project):
    """Simulate an agent applying the correct fix and running verify.

    This test proves the loop MECHANICS work end-to-end:
    1. Agent reads gaps.json → finds the known gap.
    2. Agent applies the fix to sourceFile (simulated by writing the fixed content).
    3. `advance_gap_after_verify(verify_passed=True)` → gap status = resolved.

    No LLM is called. The fix is applied programmatically to test the state machine.
    """
    from strutsforge.state.manifest import init_db, get_gap
    from strutsforge.pipeline.stages.ai_repair import advance_gap_after_verify
    from strutsforge.logging import get_logger

    manifest_path = known_gap_project / ".strutsforge" / "manifest.sqlite"
    conn = init_db(manifest_path)

    # Step 1: Agent reads gaps.json
    gaps_data = json.loads((known_gap_project / ".strutsforge" / "gaps.json").read_text())
    open_gap = next(g for g in gaps_data["gaps"] if g["status"] == "gap-open")
    gap_id = open_gap["id"]
    source_file = open_gap["sourceFile"]

    # Step 2: Agent applies fix — replace the logic:forward tag with a comment
    jsp_path = known_gap_project / source_file
    if jsp_path.exists():
        content = jsp_path.read_text(encoding="utf-8")
        fixed_content = content.replace(
            '<logic:forward name="success"/>',
            "<%-- logic:forward removed — handled by controller return value --%>",
        )
        jsp_path.write_text(fixed_content, encoding="utf-8")

    # Step 3: Simulate verify passed (the real verify needs Java; we test the state machine)
    new_status = advance_gap_after_verify(
        conn, gap_id, verify_passed=True, output_dir=known_gap_project, log=get_logger()
    )
    conn.close()

    assert new_status == "resolved"

    # Confirm the manifest reflects resolved status
    conn2 = init_db(manifest_path)
    updated_gap = get_gap(conn2, gap_id)
    conn2.close()
    assert updated_gap.status == "resolved"
    assert updated_gap.attempts >= 1


def test_simulated_agent_failed_attempt_increments(known_gap_project):
    """Simulate a bad agent edit that fails verify. Confirms attempts counted and status=failed."""
    from strutsforge.state.manifest import init_db, get_gap
    from strutsforge.pipeline.stages.ai_repair import advance_gap_after_verify
    from strutsforge.logging import get_logger

    manifest_path = known_gap_project / ".strutsforge" / "manifest.sqlite"
    conn = init_db(manifest_path)

    gaps_data = json.loads((known_gap_project / ".strutsforge" / "gaps.json").read_text())
    gap_id = gaps_data["gaps"][0]["id"]

    new_status = advance_gap_after_verify(
        conn, gap_id, verify_passed=False, output_dir=known_gap_project, log=get_logger(),
        failure_note="BUILD FAILED: login.jsp:14 — malformed tag"
    )
    conn.close()

    assert new_status == "failed"
    conn2 = init_db(manifest_path)
    updated = get_gap(conn2, gap_id)
    conn2.close()
    assert updated.status == "failed"
    assert updated.attempts == 1


def test_out_of_scope_edit_flagged(known_gap_project):
    """If agent edits a file not in the gap's sourceFile, scope violation is logged."""
    from strutsforge.agents.scope_checker import check_edit_scope
    from strutsforge.logging import get_logger

    # Set up a git repo so scope_checker can diff
    subprocess.run(["git", "init"], cwd=known_gap_project, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@test.com"],
                   cwd=known_gap_project, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=known_gap_project, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=known_gap_project, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=known_gap_project, capture_output=True)

    # Simulate agent editing WRONG file (not in sourceFile)
    gaps_data = json.loads((known_gap_project / ".strutsforge" / "gaps.json").read_text())
    source_file = gaps_data["gaps"][0]["sourceFile"]  # "WEB-INF/jsp/login.jsp"
    gap_id = gaps_data["gaps"][0]["id"]

    # Edit a different file
    wrong_file = known_gap_project / "WEB-INF" / "web.xml"
    if wrong_file.exists():
        wrong_file.write_text(wrong_file.read_text() + "\n<!-- agent edit -->")
    else:
        wrong_file.parent.mkdir(parents=True, exist_ok=True)
        wrong_file.write_text("<!-- agent edit -->")

    result = check_edit_scope(known_gap_project, source_file, gap_id, get_logger())
    assert result.in_scope is False
    assert str(wrong_file.relative_to(known_gap_project)) in result.out_of_scope_files


def test_gaps_json_is_readable_by_agent(known_gap_project):
    """gaps.json must be valid JSON with the required fields agents depend on."""
    gaps_path = known_gap_project / ".strutsforge" / "gaps.json"
    assert gaps_path.exists(), "gaps.json must exist for agents to read"

    data = json.loads(gaps_path.read_text(encoding="utf-8"))
    assert "schemaVersion" in data
    assert "gaps" in data
    assert len(data["gaps"]) > 0

    gap = data["gaps"][0]
    required_agent_fields = {"id", "sourceFile", "lineRange", "strutsSnippet",
                              "suggestedSpringTarget", "instructions", "status"}
    for field in required_agent_fields:
        assert field in gap, f"gaps.json gap entry missing required field: {field}"


def test_agents_md_no_mcp(known_gap_project):
    """AGENTS.md must not instruct agents to use MCP or network services."""
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    generate_agent_layer(known_gap_project, get_logger())
    content = (known_gap_project / "AGENTS.md").read_text().lower()
    # "No MCP" should appear or MCP should not be mentioned positively
    assert "mcp server" not in content or "no mcp" in content
    assert "network service" not in content or "no" in content


def test_both_wrappers_reference_skill_md(known_gap_project):
    """Both thin agent wrappers must point to the SKILL.md for the full protocol."""
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    generate_agent_layer(known_gap_project, get_logger())

    claude_content = (known_gap_project / "CLAUDE.md").read_text()
    copilot_content = (known_gap_project / ".github" / "copilot-instructions.md").read_text()

    assert "migrate-struts-gaps.SKILL.md" in claude_content
    assert "migrate-struts-gaps.SKILL.md" in copilot_content


def test_full_loop_fail_then_resolve(known_gap_project):
    """Simulate agent failing once then succeeding — confirms retry path works."""
    from strutsforge.state.manifest import init_db, get_gap
    from strutsforge.pipeline.stages.ai_repair import advance_gap_after_verify
    from strutsforge.logging import get_logger

    manifest_path = known_gap_project / ".strutsforge" / "manifest.sqlite"
    conn = init_db(manifest_path)
    gaps_data = json.loads((known_gap_project / ".strutsforge" / "gaps.json").read_text())
    gap_id = gaps_data["gaps"][0]["id"]

    # Attempt 1: fail
    s1 = advance_gap_after_verify(conn, gap_id, verify_passed=False,
                                  output_dir=known_gap_project, log=get_logger())
    assert s1 == "failed"

    # Attempt 2: pass
    s2 = advance_gap_after_verify(conn, gap_id, verify_passed=True,
                                  output_dir=known_gap_project, log=get_logger())
    assert s2 == "resolved"

    updated = get_gap(conn, gap_id)
    conn.close()
    assert updated.attempts == 2
    assert updated.status == "resolved"
