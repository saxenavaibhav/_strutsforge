---
mode: agent
description: Run the full StrutsForge migration of a Struts 1 app to Spring Boot 4 — deterministic OpenRewrite pipeline, AI gap-closing, migration review (no Struts residue), build, and summary.
---

# StrutsForge — Full Migration (GitHub Copilot)

Drive a complete **Struts 1 → Spring Boot 4** migration end to end from this chat:
deterministic OpenRewrite + scaffold → AI gap-closing → migration review (prove no
Struts traces remain) → build & iterate → final audit → summary. Shell out to the
`strutsforge` CLI and follow the playbooks the CLI generates into the migrated
project.

Honor the project's hard constraints: **JSP stays JSP**, **no MCP / no network**
(shell + file I/O only), the **deterministic core runs with zero AI**, and **never
self-certify** — every step is gated on a CLI exit code.

## Inputs

- **Struts app path** (required): `${input:strutsApp:Absolute path to the Struts 1 app to migrate}`
- **Output path** (optional): `${input:outputPath:Output project dir — leave blank for <app>-migrated, or type --in-place to migrate in place}`

If the Struts app path is missing, ask for it before doing anything.

Resolve the output target:
- blank → default sibling `<APP>-migrated` (call it `<OUT>` below).
- a path → use it as `--output-dir <path>` (= `<OUT>`).
- the literal `--in-place` → pass `--in-place`; then `<OUT>` is the app path itself
  (the app dir becomes the migrated project; the CLI auto-commits a git baseline first).

All CLI commands run from the `strutsforge/` directory (`cd strutsforge` once, or
prefix with `uv run --project strutsforge`). Use absolute paths.

## Step 0 — Preflight

```bash
cd strutsforge
uv run strutsforge --help        # CLI must be available (no --version flag exists)
uv run strutsforge doctor        # JDK 21 + Maven + git + Python; fix any failure first
```

If `doctor` exits non-zero, stop and report what to install — do not continue.
(First time only: `uv sync`, and publish the recipe JAR with
`cd strutsforge-recipes && ./gradlew publishToMavenLocal && cd ..` — the
OpenRewrite pass resolves the recipe from `~/.m2` and fails without it.)

## Step 1 — Deterministic phase + handoff

```bash
uv run strutsforge run --all <STRUTS_APP> --output-dir <OUT>
# …or, to migrate the app in its own working directory:
uv run strutsforge run --all <STRUTS_APP> --in-place
```

This runs the deterministic pipeline (scan → plan → scaffold → OpenRewrite per
cluster → JSP transform → gap report → verify), scans for Struts residue, emits the
orchestration + reviewer playbooks, and prints an **AGENT HANDOFF** block. A
non-zero exit here is **expected** when gaps/residue remain — that is your work
below, not a failure.

## Step 2 — Follow the generated orchestration playbook

Read and follow, in order:

```
<OUT>/.strutsforge/playbooks/migrate-all.SKILL.md
```

**Announce every phase** with a clear banner (e.g. `━━━ PHASE 3/5 · Migration
Review ━━━`). The playbook walks you through:

1. **Deterministic** — already done by Step 1.
2. **Close gaps** — `<OUT>/.strutsforge/playbooks/migrate-struts-gaps.SKILL.md`.
   For each `gap-open` gap in `<OUT>/.strutsforge/gaps.json`, edit **only** its
   `sourceFile`, then gate with `uv run strutsforge verify <OUT>`. Repeat until
   none remain. (Type-specific playbooks exist for VALIDATION / TILES / MESSAGE
   gaps in the same folder.)
3. **Review for residue** — follow
   `<OUT>/.strutsforge/playbooks/review-spring-migration.SKILL.md`. Loop
   `uv run strutsforge review <OUT>` → read `<OUT>/.strutsforge/residue.json` → fix
   each finding by category (Action→@Controller after extracting business logic to
   a @Service; ActionForm→POJO+JSR-380; struts-config/tiles/validation XML→Java
   @Configuration; RequestProcessor/PlugIn→HandlerInterceptor/Filter; Struts/Tiles
   JSP tags→Spring `<form:*>`+JSTL) → `mvn -f <OUT> clean package` → repeat until
   `review` exits 0 **and** the build is green.
4. **Final gate** — `uv run strutsforge verify <OUT> --tier all`.
5. **Final audit** — follow `<OUT>/.strutsforge/playbooks/audit-migration.SKILL.md`.
   Prove coverage (no file left behind, no open gaps, residue clean), correct
   naming/structure (every former Action is a `*Controller` in a `*.controller`
   package, file named after the class), and that the app **actually boots**: run
   `mvn -f <OUT> spring-boot:run`, fix every runtime failure until it starts clean
   and `http://localhost:8080/` responds non-5xx, then stop the process. Don't
   finish until this passes.

> Copilot has no subagents: where the Claude path invokes the
> `struts-migration-reviewer` / `struts-migration-auditor` subagents, you follow
> the `review-spring-migration.SKILL.md` / `audit-migration.SKILL.md` playbooks
> directly.

## Step 3 — Summary

```bash
uv run strutsforge report <OUT>
```

Present a **Phase Summary** table (one row per phase with status + what it
produced), a **Files Modified** table (one row per artifact type with counts), and
then list anything the report's Manual / Runtime Audit Checklist leaves for a human.

## Done criteria (all gated by CLI exit codes / observed runtime — never self-certify)

1. No `gap-open` gaps in `gaps.json`.
2. `uv run strutsforge review <OUT>` exits 0 (residue clean).
3. `mvn -f <OUT> clean package` succeeds.
4. `uv run strutsforge verify <OUT> --tier all` exits 0.
5. The audit passes: coverage complete, controllers correctly named/placed, and
   `mvn -f <OUT> spring-boot:run` boots the app with no runtime errors.

## Invariants

- Keep JSP as JSP — taglibs → Spring `<form:*>` + JSTL; never Thymeleaf/React.
- Never edit `gaps.json`, `residue.json`, `manifest.sqlite`, or generated
  `AGENTS.md`/`CLAUDE.md`/`copilot-instructions.md` — the CLI owns that state.
- No MCP, no external API, no network service. Shell + file I/O only.
- Resumable: re-running on an existing output dir skips completed stages and
  continues where it left off (add `--fresh` to discard cached state and restart).
