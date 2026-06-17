# GitHub Copilot Instructions — StrutsForge

These are repository-wide custom instructions. GitHub Copilot loads this file
automatically for every Copilot Chat request in this workspace.

## What this repo is

StrutsForge is a **deterministic Struts 1 → Spring Boot 4 migration CLI**
(in `strutsforge/`). It transforms what it can deterministically (OpenRewrite
recipes + a Python JSP pass), records the rest as tracked **gaps**, then lets an
AI agent close those gaps. **You (Copilot) are that agent.**

The full operating manual is in **`AGENTS.md`** at the repo root — read it before
driving a migration. To run an end-to-end migration, use the
**`/strutsforge-migrate`** prompt (`.github/prompts/strutsforge-migrate.prompt.md`).

## Hard constraints (never violate)

- **JSP stays JSP** — convert taglibs to Spring `<form:*>` + JSTL; never rewrite
  views to Thymeleaf/React.
- **No MCP, no network service, no external API** — shell + file I/O only.
- **Never self-certify** — a gap or step is "done" only when its gating CLI
  command exits `0` (`strutsforge verify`, `strutsforge review`, `mvn ... clean
  package`).
- **Never hand-edit tool state** — `gaps.json`, `residue.json`,
  `manifest.sqlite`, or generated `AGENTS.md`/`CLAUDE.md`/`copilot-instructions.md`
  inside an output project. The CLI owns these.
- Keep the deterministic pass reproducible — no timestamps, randomness, or
  network in the transform.

## How to run the CLI

The CLI is a `uv` project under `strutsforge/`. Run commands from there:

```bash
cd strutsforge
uv run strutsforge <command> [args]
```

(Equivalently from the workspace root: `uv run --project strutsforge strutsforge ...`.)

**Before the first migration**, do the one-time setup (see `AGENTS.md` for the
full version):

```bash
cd strutsforge
uv sync
cd strutsforge-recipes && ./gradlew publishToMavenLocal && cd ..   # publishes recipe JAR to ~/.m2 — REQUIRED
uv run strutsforge doctor
```

## End-to-end migration

```bash
# Fresh copy (default → <APP>-migrated, original untouched):
uv run strutsforge run --all /abs/path/to/struts-app --output-dir /abs/path/to/output

# Update the same code in place (auto-commits a git baseline first):
uv run strutsforge run --all /abs/path/to/struts-app --in-place
```

`run --all` prints an **AGENT HANDOFF** block. After it finishes, follow the
playbooks it generated into the output project, in order:

1. `<OUT>/.strutsforge/playbooks/migrate-all.SKILL.md` — orchestration.
2. Close every `gap-open` in `<OUT>/.strutsforge/gaps.json` by editing only each
   gap's `sourceFile`; gate with `uv run strutsforge verify <OUT>`.
3. `<OUT>/.strutsforge/playbooks/review-spring-migration.SKILL.md` — loop
   `uv run strutsforge review <OUT>` + `mvn -f <OUT> clean package` until both pass.
4. `<OUT>/.strutsforge/playbooks/audit-migration.SKILL.md` — final audit
   (coverage, naming, `mvn -f <OUT> spring-boot:run` boots clean).
5. `uv run strutsforge report <OUT>` — summary.

> Copilot has no "subagents". Where the Claude path uses the
> `struts-migration-reviewer` / `struts-migration-auditor` subagents, you follow
> the equivalent `review-spring-migration.SKILL.md` / `audit-migration.SKILL.md`
> playbooks yourself.

## Done criteria

No `gap-open` gaps · `strutsforge review <OUT>` exits 0 · `mvn -f <OUT> clean
package` green · `strutsforge verify <OUT> --tier all` exits 0 · app boots via
`mvn -f <OUT> spring-boot:run`. Gate everything on exit codes — never self-certify.
