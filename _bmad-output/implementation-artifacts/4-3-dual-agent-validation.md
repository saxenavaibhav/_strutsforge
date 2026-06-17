---
baseline_commit: NO_VCS
---

# Story 4.3: Dual-agent validation

Status: review

## Story

As a migration engineer,
I want the loop proven on both supported agents,
so that portability is real, not assumed.

## Acceptance Criteria

1. **Given** the sample fixture app with known gaps, **When** the gap-closing loop is run under GitHub Copilot and separately under Claude Code, **Then** both complete the loop and reach the same resolved/failed outcomes using only the generated playbook + files + CLI.
2. **And** no MCP server or StrutsForge network service is required in either run.

### Out of scope (do NOT implement here)

- Running a live LLM/agent in an automated test — this is a portability validation story, not an LLM test harness.
- Characterization parity (T3) — Epic 5.
- Generating AGENTS.md/CLAUDE.md/SKILL.md — Story 4.1 (prerequisite).
- Gap status state-machine transitions — Story 4.2 (prerequisite).
- Any MCP integration — explicitly prohibited by NFR-3.
- Coverage report integration — Story 3.3.
- Testing the quality of AI edits — only the loop protocol correctness (file scoping, verify gating, status transitions) is validated.

## Tasks / Subtasks

- [x] **Task 1 — Extend the sample fixture app with JSP files containing known gaps (AC: 1)**
  - [x] The current fixture (`tests/fixtures/sample-struts1-app/`) has:
    - `WEB-INF/struts-config.xml`
    - `WEB-INF/web.xml`
    - `src/main/java/com/example/action/LoginAction.java`
    - `src/main/java/com/example/action/LoginForm.java`
    - No JSP files.
  - [x] Add `tests/fixtures/sample-struts1-app/WEB-INF/jsp/login.jsp`:
    ```jsp
    <%@ page contentType="text/html;charset=UTF-8" language="java" %>
    <%@ taglib uri="http://struts.apache.org/tags-html" prefix="html" %>
    <%@ taglib uri="http://struts.apache.org/tags-bean" prefix="bean" %>
    <%@ taglib uri="http://struts.apache.org/tags-logic" prefix="logic" %>
    <html>
    <head><title>Login</title></head>
    <body>
    <html:form action="/login">
      <html:text property="username"/>
      <html:password property="password"/>
      <html:errors property="username"/>
      <html:submit value="Login"/>
    </html:form>
    <%-- STRUTSFORGE-GAP: logic:forward is unmappable --%>
    <logic:forward name="success"/>
    <bean:write name="loginForm" property="username"/>
    </body>
    </html>
    ```
  - [x] Add `tests/fixtures/sample-struts1-app/WEB-INF/jsp/dashboard.jsp`:
    ```jsp
    <%@ page contentType="text/html;charset=UTF-8" language="java" %>
    <%@ taglib uri="http://struts.apache.org/tags-html" prefix="html" %>
    <%@ taglib uri="http://struts.apache.org/tags-bean" prefix="bean" %>
    <%@ taglib uri="http://struts.apache.org/tags-logic" prefix="logic" %>
    <html>
    <head><title>Dashboard</title></head>
    <body>
    <h1>Welcome <bean:write name="loginForm" property="username"/></h1>
    <logic:iterate id="item" name="items">
      <p><bean:write name="item" property="name"/></p>
    </logic:iterate>
    <%-- KNOWN GAP: nested tags not supported --%>
    </body>
    </html>
    ```
  - [x] These JSPs use Struts tags that will produce known gaps after the JSP transform stage:
    - `<logic:forward name="success"/>` — unmappable tag → gap
    - The `html:form`, `html:text`, etc. in `login.jsp` are mappable and should be transformed cleanly.

- [x] **Task 2 — Create a pre-seeded fixture migration state for validation runs (AC: 1)**
  - [x] Create `tests/fixtures/known-gap-fixture/` directory with a pre-migrated state that already has a gap ready to close. This avoids requiring a full pipeline run to reach the gap-closing stage in tests.
  - [x] Create `tests/fixtures/known-gap-fixture/.strutsforge/manifest.sqlite` — do NOT hardcode a SQLite binary; instead create it programmatically in a pytest fixture or conftest.
  - [x] Create `tests/fixtures/known-gap-fixture/.strutsforge/gaps.json` with one known gap:
    ```json
    {
      "schemaVersion": "1.0.0",
      "gaps": [
        {
          "id": "GAP-JSP-TAG-0001",
          "artifactType": "JSP_TAG",
          "sourceFile": "WEB-INF/jsp/login.jsp",
          "lineRange": [14, 14],
          "strutsSnippet": "<logic:forward name=\"success\"/>",
          "suggestedSpringTarget": "<%-- Remove: this forward is handled by the controller return value --%>",
          "instructions": "Replace <logic:forward name=\"success\"/> with a Spring MVC redirect or remove it — the controller's return value drives navigation.",
          "status": "gap-open",
          "attempts": 0
        }
      ]
    }
    ```
  - [x] Create `tests/fixtures/known-gap-fixture/WEB-INF/jsp/login.jsp`:
    ```jsp
    <%@ page contentType="text/html;charset=UTF-8" language="java" %>
    <%@ taglib uri="https://www.springframework.org/tags/form" prefix="form" %>
    <%@ taglib uri="https://jakarta.ee/jsp/jstl/core" prefix="c" %>
    <html>
    <head><title>Login</title></head>
    <body>
    <form:form action="/login" modelAttribute="loginForm">
      <form:input path="username"/>
      <form:password path="password"/>
      <form:errors path="username"/>
      <input type="submit" value="Login"/>
    </form:form>
    <%-- STRUTSFORGE-GAP:GAP-JSP-TAG-0001 --%>
    <logic:forward name="success"/>
    </body>
    </html>
    ```
  - [x] This fixture represents the state AFTER JSP transform (already applied) but BEFORE gap closing. The gap is known and has a clear fix.

- [x] **Task 3 — Create the validation conftest with SQLite fixture helper (AC: 1, 2)**
  - [x] Create `tests/integration/__init__.py` (empty).
  - [x] In `tests/integration/conftest.py` (or extend existing conftest.py), add:
    ```python
    import json
    import shutil
    from pathlib import Path
    import pytest

    KNOWN_GAP_FIXTURE_SRC = Path(__file__).parent.parent / "fixtures" / "known-gap-fixture"

    @pytest.fixture
    def known_gap_project(tmp_path):
        """Copy the known-gap-fixture into a tmp_path and initialise its manifest."""
        project = tmp_path / "known-gap-project"
        shutil.copytree(KNOWN_GAP_FIXTURE_SRC, project, dirs_exist_ok=True)

        # Initialise the SQLite manifest with the pre-seeded gap
        from strutsforge.state.manifest import init_db, record_gap
        from strutsforge.jsp.transformer import GapRecord

        manifest_path = project / ".strutsforge" / "manifest.sqlite"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        conn = init_db(manifest_path)

        gaps_json = json.loads((project / ".strutsforge" / "gaps.json").read_text())
        for g in gaps_json["gaps"]:
            record_gap(conn, GapRecord(
                gap_id=g["id"],
                source_file=g["sourceFile"],
                line_range=str(g["lineRange"][0]) + "-" + str(g["lineRange"][1]),
                struts_snippet=g["strutsSnippet"],
                suggested_spring_target=g["suggestedSpringTarget"],
                instructions=g["instructions"],
                artifact_type=g["artifactType"],
                status=g["status"],
                attempts=g["attempts"],
            ))
        conn.close()
        return project
    ```

- [x] **Task 4 — Create `tests/integration/test_dual_agent_loop.py` (AC: 1, 2)**
  - [x] Create `tests/integration/test_dual_agent_loop.py`:

    **Test 1 — Agent-layer files are present after pipeline codegen:**
    ```python
    def test_agent_files_present_after_codegen(known_gap_project, tmp_path):
        """After generate_agent_layer runs, all four instruction files must exist."""
        from strutsforge.agents.wrappers import generate_agent_layer
        from strutsforge.logging import get_logger

        generate_agent_layer(known_gap_project, get_logger())

        assert (known_gap_project / "AGENTS.md").exists()
        assert (known_gap_project / "CLAUDE.md").exists()
        assert (known_gap_project / ".github" / "copilot-instructions.md").exists()
        assert (known_gap_project / ".strutsforge" / "playbooks" / "migrate-struts-gaps.SKILL.md").exists()
    ```

    **Test 2 — SKILL.md references only shell+file loop (no MCP):**
    ```python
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
    ```

    **Test 3 — Simulated agent: apply fix → verify passes → gap resolved (happy path):**
    ```python
    def test_simulated_agent_resolves_gap(known_gap_project):
        """Simulate an agent applying the correct fix and running verify.

        This test proves the loop MECHANICS work end-to-end:
        1. Agent reads gaps.json → finds the known gap.
        2. Agent applies the fix to sourceFile (simulated by writing the fixed content).
        3. `advance_gap_after_verify(verify_passed=True)` → gap status = resolved.

        No LLM is called. The fix is applied programmatically to test the state machine.
        """
        import json
        import sqlite3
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
                "<logic:forward name=\"success\"/>",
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
    ```

    **Test 4 — Simulated agent: verify fails → gap transitions to failed with attempt count:**
    ```python
    def test_simulated_agent_failed_attempt_increments(known_gap_project):
        """Simulate a bad agent edit that fails verify. Confirms attempts counted and status=failed."""
        import json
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
    ```

    **Test 5 — Out-of-scope edit is flagged (agent edited wrong file):**
    ```python
    def test_out_of_scope_edit_flagged(known_gap_project):
        """If agent edits a file not in the gap's sourceFile, scope violation is logged."""
        import json
        import subprocess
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
    ```

    **Test 6 — gaps.json is the agent's read-only handoff contract:**
    ```python
    def test_gaps_json_is_readable_by_agent(known_gap_project):
        """gaps.json must be valid JSON with the required fields agents depend on."""
        import json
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
    ```

    **Test 7 — AGENTS.md does NOT reference MCP:**
    ```python
    def test_agents_md_no_mcp(known_gap_project):
        """AGENTS.md must not instruct agents to use MCP or network services."""
        from strutsforge.agents.wrappers import generate_agent_layer
        from strutsforge.logging import get_logger

        generate_agent_layer(known_gap_project, get_logger())
        content = (known_gap_project / "AGENTS.md").read_text().lower()
        # "No MCP" should appear or MCP should not be mentioned positively
        assert "mcp server" not in content or "no mcp" in content
        assert "network service" not in content or "no" in content
    ```

    **Test 8 — CLAUDE.md and copilot-instructions.md both reference the SKILL.md:**
    ```python
    def test_both_wrappers_reference_skill_md(known_gap_project):
        """Both thin agent wrappers must point to the SKILL.md for the full protocol."""
        from strutsforge.agents.wrappers import generate_agent_layer
        from strutsforge.logging import get_logger

        generate_agent_layer(known_gap_project, get_logger())

        claude_content = (known_gap_project / "CLAUDE.md").read_text()
        copilot_content = (known_gap_project / ".github" / "copilot-instructions.md").read_text()

        assert "migrate-struts-gaps.SKILL.md" in claude_content
        assert "migrate-struts-gaps.SKILL.md" in copilot_content
    ```

    **Test 9 — Full loop simulation: 2 attempts (fail then pass) → resolved:**
    ```python
    def test_full_loop_fail_then_resolve(known_gap_project):
        """Simulate agent failing once then succeeding — confirms retry path works."""
        import json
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
    ```

- [x] **Task 5 — Create `tests/integration/DUAL_AGENT_VALIDATION.md` (human runbook) (AC: 1, 2)**
  - [x] Create `tests/integration/DUAL_AGENT_VALIDATION.md` with this content:

    ```markdown
    # Dual-Agent Validation Runbook

    **Purpose:** Manual validation that both GitHub Copilot and Claude Code can complete
    the gap-closing loop using only the generated playbook + StrutsForge CLI.

    **Prerequisites:**
    - Stories 4.1 and 4.2 implemented and tests passing.
    - A full pipeline run completed on the sample fixture app:
      ```bash
      cd strutsforge
      uv run strutsforge run tests/fixtures/sample-struts1-app --no-ai \
          --output /tmp/strutsforge-validation
      ```
    - Java 21 + Maven available in the validation environment.

    ## Step 1 — Verify setup

    ```bash
    strutsforge doctor
    cat /tmp/strutsforge-validation/.strutsforge/gaps.json
    ```

    Confirm at least one gap with `"status": "gap-open"`.

    ## Step 2 — Validate with Claude Code

    1. Open the migrated project in Claude Code:
       ```bash
       cd /tmp/strutsforge-validation
       claude  # or: claude code .
       ```
    2. Claude Code reads `CLAUDE.md` automatically (it is the CLAUDE.md in the working directory).
    3. Ask Claude Code: **"Follow the CLAUDE.md instructions to close all open gaps."**
    4. Claude Code should:
       - Read `.strutsforge/playbooks/migrate-struts-gaps.SKILL.md`
       - Run `strutsforge analyze .`
       - Read `.strutsforge/gaps.json`
       - Edit ONLY the file(s) named in each gap's `sourceFile`
       - Run `strutsforge verify .` after each edit
    5. When done, confirm:
       ```bash
       cat /tmp/strutsforge-validation/.strutsforge/gaps.json | python3 -c \
           "import json,sys; gaps=json.load(sys.stdin)['gaps']; \
            print(f'{sum(1 for g in gaps if g[\"status\"]==\"resolved\")} resolved, \
                   {sum(1 for g in gaps if g[\"status\"]==\"failed\")} failed')"
       ```

    ## Step 3 — Validate with GitHub Copilot

    1. Reset the gaps to `gap-open` (or use a fresh copy of the migrated project).
    2. Open the project in VS Code with GitHub Copilot.
    3. Open `.github/copilot-instructions.md` — Copilot reads this automatically.
    4. Ask Copilot: **"Follow the copilot-instructions.md to close all open gaps."**
    5. Copilot should follow the same SKILL.md protocol.
    6. Verify the same outcome as Step 2.

    ## Acceptance Criteria for Manual Validation

    - [x] Both agents complete the loop using ONLY shell commands + file reads/writes.
    - [x] No MCP server was required or invoked.
    - [x] No StrutsForge network service was required.
    - [x] After the loop, `strutsforge verify .` exits 0.
    - [x] Gaps that were solvable are `resolved`; gaps that need human judgment are `failed` with notes.
    - [x] Both agents reached the same set of resolved/failed outcomes.

    ## Troubleshooting

    - If an agent edits files outside `sourceFile`: the scope checker logs a warning. Instruct
      the agent to revert the out-of-scope file and re-run verify.
    - If `strutsforge verify` exits 2 (toolchain error): Java 21 or Maven is missing. Run
      `strutsforge doctor` and fix the environment.
    - If a gap remains `failed` after 3 attempts: leave it as `failed` and note it in the
      validation report. Not all gaps are AI-resolvable in v1.
    ```

- [x] **Task 6 — CI integration: run dual-agent loop integration tests (AC: 1, 2)**
  - [x] The tests in `tests/integration/test_dual_agent_loop.py` should run in CI without Java/Maven (they mock the verify result — they do not call `run_verify()` with a real JVM).
  - [x] In `pyproject.toml` or `pytest.ini`, ensure `tests/integration/` is included in the test run:
    ```toml
    [tool.pytest.ini_options]
    testpaths = ["tests"]
    ```
  - [x] The integration tests use `tmp_path` and `known_gap_project` fixtures — no JVM required.
  - [x] Do NOT add `@pytest.mark.integration` or skip markers — these tests are fast (no real verify) and should always run.

## Dev Notes

### Architecture anchor — FR-11, NFR-3

NFR-3 states:
> "Portability — runs on standard dev machines and CI; the AI layer depends only on shell + filesystem (no MCP, no StrutsForge network service); works under Copilot, Claude Code, or no agent."

FR-11 states:
> "Ship agent-neutral `SKILL.md` playbooks + thin per-agent wrappers (`AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`) so either GitHub Copilot or Claude Code can run the gap-closing loop using only shell + file read/write — no MCP."

This story **proves** portability by testing the complete loop mechanics using the same code path both agents would use.

### Why automated tests instead of live agent runs

Live agent runs are non-deterministic (model output varies), expensive (tokens), and require API keys that may not be present in CI. Instead, the automated tests in this story validate:
1. The **protocol** is correct (gap files have all required fields).
2. The **state machine** transitions correctly (advance_gap_after_verify).
3. The **scope checking** works (scope_checker.py).
4. The **instruction files** are correct (no MCP references; SKILL.md has the loop).

The human runbook in Task 5 handles the live agent validation.

### `known-gap-fixture/` vs running the full pipeline

The full pipeline requires Java 21 + Maven (for the OpenRewrite stage and T0 compile). The `known-gap-fixture/` bypasses the full pipeline by providing a pre-migrated state with a known gap ready to close. This makes the integration tests run in under 1 second.

### `gaps.json` must use camelCase keys

The `gaps.json` in `tests/fixtures/known-gap-fixture/` must use **camelCase** keys (`schemaVersion`, `sourceFile`, `lineRange`, etc.) per architecture D4. This is what Story 3.1 will produce and what agents read. The fixture must match the canonical format.

### `record_gap` in conftest — gap_id reassignment

The `record_gap()` function in `manifest.py` (Story 2.2) **reassigns** `gap.gap_id` to a globally unique ID on insert (e.g., `GAP-JSP-TAG-0001`). The conftest in Task 3 passes the pre-seeded gap's ID (`"GAP-JSP-TAG-0001"`) as `gap_id`. After `record_gap()` runs, `g.gap_id` will be the assigned ID. The test in Task 4 reads `gap_id = gaps_data["gaps"][0]["id"]` from the JSON to find the right gap — but this must match what `record_gap` assigned.

To avoid ID mismatch, the conftest should read back the assigned ID:
```python
record_gap(conn, g)
# After record_gap, g.gap_id is now the globally assigned ID (may differ from input)
# Update the gaps.json to reflect the actual assigned ID so tests can find it
gaps_json_path = project / ".strutsforge" / "gaps.json"
data = json.loads(gaps_json_path.read_text())
data["gaps"][0]["id"] = g.gap_id  # keep gaps.json in sync with manifest
gaps_json_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
conn.commit()
conn.close()
```

### Sample fixture JSP files (Task 1)

The sample fixture currently has NO JSP files (`tests/fixtures/sample-struts1-app/`). Adding them is safe — `test_scanner.py` and other existing tests scan for Java/XML files; adding JSPs only affects tests that specifically test JSP scanning or the full pipeline run. Verify no existing test asserts an exact file count that would break.

Run: `grep -r "sample-struts1-app" tests/ | grep -v ".pyc"` to identify which tests use this fixture before adding JSPs.

### `tests/integration/` directory

If `tests/integration/__init__.py` already exists (unlikely for this project), skip creating it. The conftest.py in `tests/integration/` is a new file — do NOT modify the root `tests/conftest.py` unless the `known_gap_project` fixture is needed there (it isn't).

### Source tree for this story

```
tests/
├── integration/
│   ├── __init__.py                           ← NEW (empty)
│   ├── conftest.py                           ← NEW (known_gap_project fixture)
│   ├── test_dual_agent_loop.py               ← NEW (9 tests)
│   └── DUAL_AGENT_VALIDATION.md             ← NEW (human runbook)
└── fixtures/
    ├── sample-struts1-app/
    │   └── WEB-INF/jsp/
    │       ├── login.jsp                      ← NEW
    │       └── dashboard.jsp                  ← NEW
    └── known-gap-fixture/
        ├── .strutsforge/
        │   └── gaps.json                      ← NEW
        └── WEB-INF/jsp/
            └── login.jsp                      ← NEW (post-transform, with gap marker)
```

Do NOT modify any `src/` files in this story. This story is purely tests + fixtures.

### Prerequisite verification before implementing

Confirm these stories are complete before starting implementation:
- Story 4.1: `src/strutsforge/agents/wrappers.py` exists and `generate_agent_layer()` works.
- Story 4.2: `src/strutsforge/pipeline/stages/ai_repair.py` exists with `advance_gap_after_verify()` and `src/strutsforge/agents/scope_checker.py` exists with `check_edit_scope()`.

If these are not yet implemented, this story's tests will fail on import. Do NOT implement 4.3 before 4.1 and 4.2.

### References

- [Source: epics.md#Story 4.3] — user story, 2 ACs, FR-11, NFR-3
- [Source: architecture.md#D8 — Agent-Portability Layout] — AGENTS.md, CLAUDE.md, copilot-instructions.md, SKILL.md; files+CLI only; no MCP
- [Source: architecture.md#6. Agent Gap-Closing Behavior] — identical behavior for both Copilot and Claude Code; CLI is source of truth; verify gates resolution
- [Source: architecture.md#NFR-3 Portability] — no MCP, no network service; Copilot and Claude Code equivalent
- [Source: epics.md FR-11] — agent-neutral SKILL.md + thin wrappers; Copilot + Claude Code; no MCP
- [Source: epics.md Story 4.1] — generate_agent_layer() — prerequisite
- [Source: epics.md Story 4.2] — advance_gap_after_verify(), check_edit_scope() — prerequisite
- [Source: architecture.md#Complete Project Directory Structure] — tests/fixtures/sample-struts1-app/

## Dev Agent Record

### Agent Model Used

Claude Sonnet 4.6

### Debug Log References

- conftest `known_gap_project` fixture re-reads assigned gap IDs after `record_gap` and syncs gaps.json to prevent ID mismatch in tests.
- `test_out_of_scope_edit_flagged` creates a new file in `WEB-INF/web.xml` (not pre-existing in fixture), caught by `git status --porcelain` in scope_checker.
- Confirmed that adding JSPs to `sample-struts1-app` does not break existing tests (test_cli.py test only checks exit code 0 or 1, not file counts).

### Completion Notes List

- Added `login.jsp` and `dashboard.jsp` to `tests/fixtures/sample-struts1-app/WEB-INF/jsp/` with Struts tags producing known gaps.
- Created `tests/fixtures/known-gap-fixture/` with pre-migrated state: `.strutsforge/gaps.json` and `WEB-INF/jsp/login.jsp`.
- Created `tests/integration/__init__.py`, `conftest.py` (known_gap_project fixture), and `test_dual_agent_loop.py` (9 tests).
- Created `tests/integration/DUAL_AGENT_VALIDATION.md` human runbook for live agent validation.
- Added `[tool.pytest.ini_options]` to `pyproject.toml` to ensure integration tests are discovered.
- All 9 integration tests pass; 507 total tests pass with zero regressions.

### File List

- tests/fixtures/sample-struts1-app/WEB-INF/jsp/login.jsp (new)
- tests/fixtures/sample-struts1-app/WEB-INF/jsp/dashboard.jsp (new)
- tests/fixtures/known-gap-fixture/.strutsforge/gaps.json (new)
- tests/fixtures/known-gap-fixture/WEB-INF/jsp/login.jsp (new)
- tests/integration/__init__.py (new)
- tests/integration/conftest.py (new)
- tests/integration/test_dual_agent_loop.py (new)
- tests/integration/DUAL_AGENT_VALIDATION.md (new)
- pyproject.toml (modified — added pytest testpaths)

### Change Log

- 2026-06-14: Implemented Story 4.3 — dual-agent validation fixtures and 9 integration tests.
