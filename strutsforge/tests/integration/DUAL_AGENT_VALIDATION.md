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

- [ ] Both agents complete the loop using ONLY shell commands + file reads/writes.
- [ ] No MCP server was required or invoked.
- [ ] No StrutsForge network service was required.
- [ ] After the loop, `strutsforge verify .` exits 0.
- [ ] Gaps that were solvable are `resolved`; gaps that need human judgment are `failed` with notes.
- [ ] Both agents reached the same set of resolved/failed outcomes.

## Troubleshooting

- If an agent edits files outside `sourceFile`: the scope checker logs a warning. Instruct
  the agent to revert the out-of-scope file and re-run verify.
- If `strutsforge verify` exits 2 (toolchain error): Java 21 or Maven is missing. Run
  `strutsforge doctor` and fix the environment.
- If a gap remains `failed` after 3 attempts: leave it as `failed` and note it in the
  validation report. Not all gaps are AI-resolvable in v1.
