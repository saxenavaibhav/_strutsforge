import json


def test_generate_agent_layer_creates_all_files(tmp_path):
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    generate_agent_layer(tmp_path, get_logger())
    assert (tmp_path / "AGENTS.md").exists()
    assert (tmp_path / "CLAUDE.md").exists()
    assert (tmp_path / ".github" / "copilot-instructions.md").exists()
    assert (tmp_path / ".strutsforge" / "playbooks" / "migrate-struts-gaps.SKILL.md").exists()


def test_agents_md_contains_key_instructions(tmp_path):
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    generate_agent_layer(tmp_path, get_logger())
    content = (tmp_path / "AGENTS.md").read_text()
    assert "strutsforge analyze" in content
    assert "strutsforge verify" in content
    assert "sourceFile" in content
    assert "No MCP" in content


def test_claude_md_references_playbook(tmp_path):
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    generate_agent_layer(tmp_path, get_logger())
    content = (tmp_path / "CLAUDE.md").read_text()
    assert "migrate-struts-gaps.SKILL.md" in content
    assert "strutsforge verify" in content
    # Must be SHORT — thin wrapper, not full instructions
    assert len(content.splitlines()) < 20


def test_copilot_instructions_references_playbook(tmp_path):
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    generate_agent_layer(tmp_path, get_logger())
    content = (tmp_path / ".github" / "copilot-instructions.md").read_text()
    assert "migrate-struts-gaps.SKILL.md" in content
    assert len(content.splitlines()) < 20


def test_skill_md_contains_loop_protocol(tmp_path):
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    generate_agent_layer(tmp_path, get_logger())
    content = (tmp_path / ".strutsforge" / "playbooks" / "migrate-struts-gaps.SKILL.md").read_text()
    assert "strutsforge analyze" in content
    assert "strutsforge verify" in content
    assert "gaps.json" in content
    assert "sourceFile" in content
    assert "No MCP" in content or "no mcp" in content.lower()
    assert "resolved" in content
    assert "gap-open" in content


def test_skill_md_shows_open_gap_count(tmp_path):
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    # Seed a gaps.json with 2 open gaps
    strutsforge_dir = tmp_path / ".strutsforge"
    strutsforge_dir.mkdir()
    gaps_data = {
        "schemaVersion": "1.0.0",
        "gaps": [
            {"id": "GAP-JSP-0001", "sourceFile": "a.jsp", "status": "gap-open",
             "artifactType": "JSP_TAG", "lineRange": [5, 5],
             "strutsSnippet": "", "suggestedSpringTarget": "", "instructions": ""},
            {"id": "GAP-JSP-0002", "sourceFile": "b.jsp", "status": "gap-open",
             "artifactType": "JSP_TAG", "lineRange": [10, 10],
             "strutsSnippet": "", "suggestedSpringTarget": "", "instructions": ""},
        ],
    }
    (strutsforge_dir / "gaps.json").write_text(json.dumps(gaps_data), encoding="utf-8")

    generate_agent_layer(tmp_path, get_logger())
    content = (tmp_path / ".strutsforge" / "playbooks" / "migrate-struts-gaps.SKILL.md").read_text()
    assert "2" in content  # open_gap_count rendered in template


def test_generate_agent_layer_idempotent(tmp_path):
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    generate_agent_layer(tmp_path, get_logger())
    first_skill = (tmp_path / ".strutsforge" / "playbooks" / "migrate-struts-gaps.SKILL.md").read_text()
    generate_agent_layer(tmp_path, get_logger())
    second_skill = (tmp_path / ".strutsforge" / "playbooks" / "migrate-struts-gaps.SKILL.md").read_text()
    # Check structural sameness (generated_at timestamp may differ by second)
    assert "strutsforge verify" in second_skill
    assert len(first_skill.splitlines()) == len(second_skill.splitlines())


def test_count_open_gaps_no_file(tmp_path):
    from strutsforge.agents.wrappers import _count_open_gaps

    assert _count_open_gaps(tmp_path / "nonexistent.json") == 0


def test_count_open_gaps_filters_status(tmp_path):
    from strutsforge.agents.wrappers import _count_open_gaps

    path = tmp_path / "gaps.json"
    path.write_text(json.dumps({
        "schemaVersion": "1.0.0",
        "gaps": [
            {"id": "G-1", "status": "gap-open", "sourceFile": "a.jsp",
             "artifactType": "JSP_TAG", "lineRange": [1, 1],
             "strutsSnippet": "", "suggestedSpringTarget": "", "instructions": ""},
            {"id": "G-2", "status": "resolved", "sourceFile": "b.jsp",
             "artifactType": "JSP_TAG", "lineRange": [1, 1],
             "strutsSnippet": "", "suggestedSpringTarget": "", "instructions": ""},
        ],
    }), encoding="utf-8")
    assert _count_open_gaps(path) == 1


# ---------------------------------------------------------------------------
# Story 4-4: new per-type playbook tests
# ---------------------------------------------------------------------------

def _gaps_json_with_types(tmp_path):
    """Write a gaps.json with one gap of each new type and return the path."""
    strutsforge_dir = tmp_path / ".strutsforge"
    strutsforge_dir.mkdir(parents=True, exist_ok=True)
    gaps_data = {
        "schemaVersion": "1.0.0",
        "gaps": [
            {
                "id": "GAP-VALIDATION-0001", "artifactType": "VALIDATION",
                "sourceFile": "src/main/java/UserForm.java", "status": "gap-open",
                "lineRange": [10, 12], "strutsSnippet": "<validator name='email'/>",
                "suggestedSpringTarget": "@Email", "instructions": "",
            },
            {
                "id": "GAP-TILES-0001", "artifactType": "TILES",
                "sourceFile": "src/main/webapp/views/home.jsp", "status": "gap-open",
                "lineRange": [5, 5],
                "strutsSnippet": "<tiles:insert definition='main'/>",
                "suggestedSpringTarget": "<jsp:include page='/layouts/main.jsp'/>",
                "instructions": "",
            },
            {
                "id": "GAP-MESSAGE-0001", "artifactType": "MESSAGE",
                "sourceFile": "src/main/resources/ApplicationResources.properties",
                "status": "gap-open", "lineRange": [1, 50],
                "strutsSnippet": "app.title=My App",
                "suggestedSpringTarget": "src/main/resources/messages.properties",
                "instructions": "",
            },
        ],
    }
    (strutsforge_dir / "gaps.json").write_text(json.dumps(gaps_data), encoding="utf-8")
    return strutsforge_dir / "gaps.json"


def test_generate_agent_layer_emits_three_new_playbooks(tmp_path):
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    _gaps_json_with_types(tmp_path)
    generate_agent_layer(tmp_path, get_logger())

    playbooks_dir = tmp_path / ".strutsforge" / "playbooks"
    for name in (
        "migrate-validation-gaps.SKILL.md",
        "migrate-tiles-gaps.SKILL.md",
        "migrate-message-gaps.SKILL.md",
    ):
        path = playbooks_dir / name
        assert path.exists(), f"Missing playbook: {name}"
        assert path.read_text(encoding="utf-8").strip(), f"Playbook is empty: {name}"


def test_validation_playbook_contains_jsr380_mapping(tmp_path):
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    _gaps_json_with_types(tmp_path)
    generate_agent_layer(tmp_path, get_logger())

    content = (
        tmp_path / ".strutsforge" / "playbooks" / "migrate-validation-gaps.SKILL.md"
    ).read_text(encoding="utf-8")
    assert "@NotNull" in content
    assert "@Size" in content
    assert "@Pattern" in content
    assert 'artifactType == "VALIDATION"' in content or "VALIDATION" in content
    assert "jakarta.validation.constraints" in content


def test_tiles_playbook_contains_jsp_include(tmp_path):
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    _gaps_json_with_types(tmp_path)
    generate_agent_layer(tmp_path, get_logger())

    content = (
        tmp_path / ".strutsforge" / "playbooks" / "migrate-tiles-gaps.SKILL.md"
    ).read_text(encoding="utf-8")
    assert "jsp:include" in content
    assert "NOT" in content and "Thymeleaf" in content  # prohibition stated
    assert 'artifactType == "TILES"' in content or "TILES" in content


def test_message_playbook_contains_messages_properties(tmp_path):
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    _gaps_json_with_types(tmp_path)
    generate_agent_layer(tmp_path, get_logger())

    content = (
        tmp_path / ".strutsforge" / "playbooks" / "migrate-message-gaps.SKILL.md"
    ).read_text(encoding="utf-8")
    assert "messages.properties" in content
    assert "spring.messages.basename" in content
    assert 'artifactType == "MESSAGE"' in content or "MESSAGE" in content


def test_count_open_gaps_by_type_no_file(tmp_path):
    from strutsforge.agents.wrappers import _count_open_gaps_by_type

    assert _count_open_gaps_by_type(tmp_path / "nonexistent.json", "VALIDATION") == 0


def test_count_open_gaps_by_type_filters_correctly(tmp_path):
    from strutsforge.agents.wrappers import _count_open_gaps_by_type

    path = tmp_path / "gaps.json"
    path.write_text(json.dumps({
        "schemaVersion": "1.0.0",
        "gaps": [
            {"id": "G-1", "status": "gap-open", "sourceFile": "a.java",
             "artifactType": "VALIDATION", "lineRange": [1, 1],
             "strutsSnippet": "", "suggestedSpringTarget": "", "instructions": ""},
            {"id": "G-2", "status": "gap-open", "sourceFile": "b.jsp",
             "artifactType": "TILES", "lineRange": [1, 1],
             "strutsSnippet": "", "suggestedSpringTarget": "", "instructions": ""},
            {"id": "G-3", "status": "resolved", "sourceFile": "c.java",
             "artifactType": "VALIDATION", "lineRange": [1, 1],
             "strutsSnippet": "", "suggestedSpringTarget": "", "instructions": ""},
        ],
    }), encoding="utf-8")
    assert _count_open_gaps_by_type(path, "VALIDATION") == 1
    assert _count_open_gaps_by_type(path, "TILES") == 1
    assert _count_open_gaps_by_type(path, "MESSAGE") == 0


def test_new_playbooks_show_per_type_gap_count(tmp_path):
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    _gaps_json_with_types(tmp_path)
    generate_agent_layer(tmp_path, get_logger())

    validation_content = (
        tmp_path / ".strutsforge" / "playbooks" / "migrate-validation-gaps.SKILL.md"
    ).read_text(encoding="utf-8")
    # One VALIDATION gap-open in fixture → count rendered as "1"
    assert "1" in validation_content


def test_agents_md_references_new_playbooks(tmp_path):
    from strutsforge.agents.wrappers import generate_agent_layer
    from strutsforge.logging import get_logger

    generate_agent_layer(tmp_path, get_logger())
    content = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert "migrate-validation-gaps.SKILL.md" in content
    assert "migrate-tiles-gaps.SKILL.md" in content
    assert "migrate-message-gaps.SKILL.md" in content
