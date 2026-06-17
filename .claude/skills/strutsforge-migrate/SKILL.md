---
name: strutsforge-migrate
description: 'Run the full StrutsForge migration of a Struts 1 app to Spring Boot — deterministic OpenRewrite pipeline, AI gap-closing, migration review (no Struts residue), build, and summary. Use when the user says "/strutsforge-migrate", "migrate this Struts app", or "run the StrutsForge migration".'
---

# StrutsForge — Full Migration

## Purpose

Drive a complete Struts 1 → Spring Boot 4 migration end to end from this chat
window: deterministic OpenRewrite + scaffold → AI gap-closing → migration review
(prove no Struts traces remain) → build & iterate → summary. This is the single
trigger for the whole flow; it shells out to the `strutsforge` CLI and follows the
playbooks the CLI generates into the migrated project.

Honors the project's hard constraints: JSP stays JSP, no MCP / no network
(shell + file I/O only), deterministic core runs with zero AI.

## Arguments

`/strutsforge-migrate <STRUTS_APP_PATH> [OUTPUT_PATH] [--in-place]`

- `STRUTS_APP_PATH` (required) — path to the Struts 1 app to migrate.
- `OUTPUT_PATH` (optional) — output project dir. Default: `<STRUTS_APP_PATH>-migrated`.
- `--in-place` (optional) — migrate the app **inside its own working directory**
  (modify existing files + add new ones) instead of generating a separate project.
  Mutually exclusive with `OUTPUT_PATH`. The CLI auto-commits a git baseline first
  (and gitignores `.strutsforge/`) so every change is reversible. When this is
  used, treat `<OUTPUT_PATH>` in every command below as `<STRUTS_APP_PATH>` — the
  app dir *is* the migrated project.

If `STRUTS_APP_PATH` is missing, ask for it before doing anything.

## Procedure

### Step 0 — Preflight

```bash
strutsforge --help      # CLI must be on PATH (no --version flag exists)
strutsforge doctor      # JDK 21 + Maven + git + Python; fix any failure first
```

If `doctor` exits non-zero, stop and report what to install — do not continue.

### Step 1 — Deterministic phase + handoff

```bash
strutsforge run --all <STRUTS_APP_PATH> --output-dir <OUTPUT_PATH>
# …or, to migrate the app in its own working directory:
strutsforge run --all <STRUTS_APP_PATH> --in-place
```

This runs the deterministic pipeline (scan → plan → scaffold → OpenRewrite per
cluster → JSP transform → gap report → verify), scans for Struts residue, emits
the orchestration + reviewer playbooks, and prints an AGENT HANDOFF block. A
non-zero exit here is expected when gaps/residue remain — that is your work
below, not a failure.

### Step 2 — Follow the generated orchestration playbook

Read and follow, in order:

```
<OUTPUT_PATH>/.strutsforge/playbooks/migrate-all.SKILL.md
```

**Announce every phase** as you enter it with a clear banner so the user can
follow along, e.g. `━━━ PHASE 3/5 · Migration Review ━━━`. The playbook directs
you through these phases:

1. **Deterministic** (Phase 1) — OpenRewrite recipes + scaffold; already done by
   Step 1's `run --all`.
2. **Close gaps** (Phase 2) — `<OUTPUT_PATH>/.strutsforge/playbooks/migrate-struts-gaps.SKILL.md`.
   For each `gap-open` gap in `gaps.json`, edit ONLY its `sourceFile`, then gate
   with `strutsforge verify <OUTPUT_PATH>`. Repeat until none remain.
3. **Review for residue** (Phase 3) — invoke the `struts-migration-reviewer` subagent
   (`<OUTPUT_PATH>/.claude/agents/struts-migration-reviewer.md`). It loops
   `strutsforge review <OUTPUT_PATH>` → fix by category (Action→@Controller,
   ActionForm→POJO+JSR-380, struts-config/tiles/validation XML→Java @Configuration,
   RequestProcessor/PlugIn→HandlerInterceptor/Filter, Struts/Tiles JSP tags→Spring
   `<form:*>`+JSTL) → `mvn -f <OUTPUT_PATH> clean package` → repeat until
   `review` exits 0 and the build is green.
4. **Final gate** — `strutsforge verify <OUTPUT_PATH> --tier all`.
5. **Final AI audit** (Phase 4) — invoke the `struts-migration-auditor` subagent
   (`<OUTPUT_PATH>/.claude/agents/struts-migration-auditor.md`). It proves
   coverage (no file left behind, no open gaps, residue clean), correct
   naming/structure (every Action is a `*Controller` in a `*.controller` package
   with a matching file name), and that the app **actually boots**: it runs
   `mvn -f <OUTPUT_PATH> spring-boot:run` and fixes any runtime failure until the
   app starts clean and `http://localhost:8080/` responds. Do not finish until
   this passes.

### Step 3 — Summary (Phase 5)

```bash
strutsforge report <OUTPUT_PATH>
```

Present the wrap-up as TWO tables drawn from the report, plus follow-ups:

- **Phase Summary** — one row per phase (Deterministic OpenRewrite recipes, AI
  Gap-Closing, Migration Review, AI Audit) with status and what it produced (use
  the report's `## Phase Summary` rows plus gap/residue/audit outcomes).
- **Files Modified** — one row per artifact type with counts, from the report's
  `## Files Modified` section (e.g. "40 Action classes → @Controller (38
  deterministic, 2 AI)").

Then list anything the report's Manual / Runtime Audit Checklist leaves for a human.

## Done criteria (all gated by CLI exit codes / observed runtime — never self-certify)

1. No `gap-open` gaps in `gaps.json`.
2. `strutsforge review <OUTPUT_PATH>` exits 0 (residue.json `clean`).
3. `mvn -f <OUTPUT_PATH> clean package` succeeds.
4. `strutsforge verify <OUTPUT_PATH> --tier all` exits 0.
5. The AI audit passes: coverage complete, controllers correctly named/placed, and
   `mvn -f <OUTPUT_PATH> spring-boot:run` boots the app with no runtime errors.

## Invariants

- Keep JSP as JSP — convert taglibs to Spring `<form:*>` + JSTL; never rewrite to Thymeleaf/React.
- Never edit `gaps.json`, `residue.json`, `manifest.sqlite`, or the generated
  `AGENTS.md`/`CLAUDE.md`/`copilot-instructions.md` — the CLI owns that state.
- No MCP, no external API, no network service. Shell + file I/O only.
- Resumable: re-running `/strutsforge-migrate` on an existing output dir skips
  completed stages and continues where it left off.
