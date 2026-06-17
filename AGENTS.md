# AGENTS.md — Driving StrutsForge

> Canonical instructions for any AI coding agent (GitHub Copilot, Claude Code, etc.)
> working in **this repository**. This file describes how to *run the StrutsForge
> migration tool*. It is **not** the same as the `AGENTS.md` that StrutsForge
> generates *inside a migrated output project* (that one is about closing gaps in
> the generated Spring Boot app).

## What this repo is

StrutsForge is a **deterministic Struts 1 → Spring Boot 4 migration CLI**
(`strutsforge/`). It runs a deterministic engine first (OpenRewrite recipes +
a Python JSP transformer), records anything it can't transform with confidence
as a tracked **gap**, and only then optionally hands the gaps to an AI agent to
close. The deterministic core runs with **zero AI**.

## Hard constraints (never violate)

- **JSP stays JSP.** Convert taglibs to Spring `<form:*>` + JSTL. Never rewrite
  views to Thymeleaf, React, or anything else.
- **No MCP, no network service, no external API.** Shell + file I/O only.
- **Never self-certify.** A gap/step is only "done" when its gating CLI command
  exits `0` (e.g. `strutsforge verify`, `strutsforge review`, `mvn ... clean package`).
- **Never hand-edit tool state**: `gaps.json`, `residue.json`, `manifest.sqlite`,
  or the generated `AGENTS.md` / `CLAUDE.md` / `copilot-instructions.md` inside an
  output project. The CLI owns that state.
- The deterministic path must stay byte-for-byte reproducible — don't introduce
  timestamps, randomness, or network calls into the transform pass.

## One-time environment setup (required before any migration)

Run from the **`strutsforge/` directory**:

```bash
cd strutsforge

# 1. Sync the Python CLI environment (uv project)
uv sync

# 2. Publish the OpenRewrite recipe JAR to the local Maven repo (~/.m2).
#    The OpenRewrite pass resolves the recipe by Maven coordinates, NOT by file
#    path, so this step is mandatory — the migration WILL fail without it.
cd strutsforge-recipes
./gradlew publishToMavenLocal          # Windows: .\gradlew.bat publishToMavenLocal
cd ..

# 3. Toolchain preflight — must pass before continuing
uv run strutsforge doctor              # needs JDK 21+, Maven, git, Python 3.12+
```

If `strutsforge doctor` exits non-zero, stop and report what to install. Do not
continue.

## Running a migration

All commands run from inside `strutsforge/`. Use **absolute paths** for the
Struts app and output project.

```bash
# Fresh copy (default): writes a sibling project at <APP>-migrated, original untouched
uv run strutsforge run /abs/path/to/struts-app

# Fresh copy at a custom location
uv run strutsforge run /abs/path/to/struts-app --output-dir /abs/path/to/output

# Update the same code in place (modifies the app dir; auto-commits a git baseline first)
uv run strutsforge run /abs/path/to/struts-app --in-place
```

Key `run` flags:

| Flag | Meaning |
|---|---|
| `--output-dir, -o <dir>` | Output project directory. Mutually exclusive with `--in-place`. |
| `--in-place` | Migrate inside the app's own directory. Auto-commits a git baseline so changes are reversible. |
| `--fresh` | Reset the manifest and re-scan/re-plan from scratch (discard cached state). |
| `--no-ai` | Deterministic only — skip AI gap-closing. Every gap is still tracked in `gaps.json`. |
| `--all` | Full agent-driven flow: run deterministic pipeline, scan residue, emit orchestration + reviewer playbooks, then print an AGENT HANDOFF block. **Use this when driving from a Copilot/Claude chat.** |

## Full agent-driven flow (what to do in a chat window)

This is the flow `/strutsforge-migrate` (see `.github/prompts/strutsforge-migrate.prompt.md`)
automates. `<OUT>` below is the output project dir (`<APP>-migrated` by default,
or `<APP>` itself when `--in-place`).

1. **Preflight** — `uv run strutsforge doctor`. Stop on failure.
2. **Deterministic phase + handoff** —
   `uv run strutsforge run --all /abs/path/to/struts-app --output-dir <OUT>`
   (or `--in-place`). A non-zero exit here is expected when gaps/residue remain —
   that's your work, not a failure.
3. **Follow the generated orchestration playbook**, in order:
   `<OUT>/.strutsforge/playbooks/migrate-all.SKILL.md`. Announce each phase with a
   banner. It directs you through:
   - **Close gaps** — for each `gap-open` in `<OUT>/.strutsforge/gaps.json`, edit
     **only** its `sourceFile`, then gate with `uv run strutsforge verify <OUT>`.
     Repeat until none remain.
   - **Review for residue** — follow
     `<OUT>/.strutsforge/playbooks/review-spring-migration.SKILL.md`. Loop
     `uv run strutsforge review <OUT>` → fix each finding by category → `mvn -f <OUT>
     clean package` → repeat until `review` exits `0` and the build is green.
   - **Final gate** — `uv run strutsforge verify <OUT> --tier all`.
   - **Final audit** — follow `<OUT>/.strutsforge/playbooks/audit-migration.SKILL.md`:
     prove coverage, correct naming/structure, and that the app boots
     (`mvn -f <OUT> spring-boot:run`, then `http://localhost:8080/` responds non-5xx).
4. **Summary** — `uv run strutsforge report <OUT>`. Present a Phase Summary table,
   a Files Modified table, and any human follow-ups.

## Done criteria (all gated by CLI exit codes / observed runtime)

1. No `gap-open` gaps in `gaps.json`.
2. `strutsforge review <OUT>` exits `0` (residue clean).
3. `mvn -f <OUT> clean package` succeeds.
4. `strutsforge verify <OUT> --tier all` exits `0`.
5. Final audit passes: coverage complete, controllers correctly named/placed, and
   `mvn -f <OUT> spring-boot:run` boots with no runtime errors.

## Command & exit-code reference

```
strutsforge doctor                         Toolchain preflight (JDK 21 / Maven / git / Python)
strutsforge scan    <app>                  Discover + classify artifacts into the manifest
strutsforge analyze <app|out>              List Action-clusters and status
strutsforge run     <app> [flags]          Run the full migration pipeline
strutsforge verify  <out> [--tier t0|t1|t2|t3|all]   Tiered verification (default: all)
strutsforge review  <out>                  Deterministic Struts-residue scan (zero AI)
strutsforge report  <out> [--no-ai]        Render the coverage report
```

Exit codes: `0` success · `1` open gaps / verification failed · `2` toolchain or
environment error · `3` usage error (bad arguments).

## More detail

- macOS walkthrough: `USER_GUIDE_MACOS.md`
- Windows walkthrough: `USER_GUIDE_WINDOWS.md`
- Copilot entry point: `.github/copilot-instructions.md` and the
  `/strutsforge-migrate` prompt (`.github/prompts/strutsforge-migrate.prompt.md`).
- Claude Code entry point: the `strutsforge-migrate` skill
  (`.claude/skills/strutsforge-migrate/SKILL.md`).
