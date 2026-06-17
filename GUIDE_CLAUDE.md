# StrutsForge with Claude Code

Migrate a Struts 1 app to Spring Boot 4. Two ways to run it:
- **Way 1 — `uv`:** run the CLI yourself.
- **Way 2 — `/strutsforge-migrate`:** let Claude Code drive the whole flow.

**Conventions:** run all CLI commands from the `strutsforge/` folder, using
**absolute paths**. `<APP>` = your Struts 1 app. `<OUT>` = output project
(`<APP>-migrated` by default, or `<APP>` itself with `--in-place`).

---

## One-time setup

| Step | Command | Purpose |
|---|---|---|
| 1 | `cd strutsforge` | Enter the CLI project folder. |
| 2 | `uv sync` | Install the CLI's Python environment. |
| 3 | `cd strutsforge-recipes && ./gradlew publishToMavenLocal && cd ..` | Publish the OpenRewrite recipe JAR to `~/.m2`. **Required** — the migration resolves it by Maven coordinates, not a file path, and fails without it. |
| 4 | `uv run strutsforge doctor` | Verify JDK 21 + Maven + git + Python. Exit `0` = ready. |

---

## What a migration actually does

`strutsforge run` executes a **deterministic** pipeline (no AI), in this order:

`scan` (classify artifacts) → `plan` (group into Action-clusters) →
`scaffold` (generate the Spring Boot project skeleton) →
`OpenRewrite` (Java/XML recipes, one commit per cluster) →
`JSP transform` (Struts/Tiles taglibs → Spring `<form:*>` + JSTL) →
`gap report` (record anything it couldn't transform as a `gap-open` in `gaps.json`) →
`verify` → `report`.

Anything the engine can't transform with confidence becomes a tracked **gap** —
it never guesses. The pipeline is **resumable**: re-run the same command and it
skips completed stages (add `--fresh` to start over).

---

## The two migration modes

| Mode | Command | What happens to your code |
|---|---|---|
| **Fresh copy** *(default)* | `uv run strutsforge run <APP>` | Your original app is **never touched**. A brand-new Spring Boot project is written to a sibling folder `<APP>-migrated` (or to `--output-dir`). Safe to throw away and re-run. |
| **Update the same code** | `uv run strutsforge run <APP> --in-place` | The migration happens **inside `<APP>` itself** — existing files are modified and new ones added. Before changing anything, StrutsForge **auto-commits a git baseline** so every change is reversible with `git reset --hard`. Cannot be combined with `--output-dir`. |

> "Fresh copy vs in-place" is about *where output goes*. The separate `--fresh`
> flag is about *cached state* — it discards StrutsForge's manifest and re-scans
> from scratch. They are independent and can be combined.

---

## Way 1 — Run with `uv`

### Commands

| Command | What it does | Example |
|---|---|---|
| `doctor` | Checks the toolchain (JDK 21, Maven, git, Python) and reports anything missing or wrong-versioned. Run before migrating. | `uv run strutsforge doctor` |
| `scan <APP>` | Walks the source tree, parses `struts-config.xml` / `validation.xml` / `tiles-defs.xml` / `web.xml`, and records every artifact (Action, Form, JSP, Tiles, …) into the manifest. | `uv run strutsforge scan /abs/app` |
| `analyze <APP>` | Reads the manifest and prints the Action-clusters (Action + Form + JSPs that migrate together) and each one's status. | `uv run strutsforge analyze /abs/app` |
| `run <APP>` | Runs the full deterministic pipeline above. Behavior is shaped by the flags in the next table. | `uv run strutsforge run /abs/app` |
| `verify <OUT>` | Runs the tiered verification gate against the migrated project, stopping at the first failure. | `uv run strutsforge verify /abs/app-migrated` |
| `review <OUT>` | Deterministic, zero-AI scan of the migrated project for **residual Struts constructs** (leftover Actions, taglibs, config). Writes `.strutsforge/residue.json`. | `uv run strutsforge review /abs/app-migrated` |
| `report <OUT>` | Renders the coverage report: what migrated, gaps remaining, completeness check. | `uv run strutsforge report /abs/app-migrated` |

### `run` flags

| Flag | What it does | Example usage |
|---|---|---|
| *(none)* | **Fresh-copy migration.** Generates a new project at `<APP>-migrated`, leaving the original untouched. | `uv run strutsforge run /abs/app` |
| `--output-dir <dir>` / `-o <dir>` | Same as default, but you choose where the new project is written instead of the `-migrated` sibling. | `uv run strutsforge run /abs/app -o /abs/out` |
| `--in-place` | **Migrates `<APP>` in place** — modifies existing files and adds new ones inside the app's own directory. Auto-commits a git baseline first so all changes are reversible. Mutually exclusive with `--output-dir`. | `uv run strutsforge run /abs/app --in-place` |
| `--no-ai` | Runs **deterministic only** — skips the AI gap-closing stage entirely. Everything the engine can't do is still recorded as a `gap-open` in `gaps.json` for later. This is the safe/offline path and is byte-for-byte reproducible. | `uv run strutsforge run /abs/app --no-ai` |
| `--fresh` | **Discards cached state** — resets the manifest and re-scans/re-plans from scratch. Use after you've changed the source app or a previous run left stale state. | `uv run strutsforge run /abs/app --fresh` |
| `--all` | **Full agent-driven flow.** Runs the deterministic pipeline, then *additionally* scans for residue, (re)generates the orchestration + reviewer playbooks into the output project, and prints an **AGENT HANDOFF** block describing how to finish (close gaps → review → build → summary). A non-zero exit here is **normal** when gaps/residue remain — that's the agent's work. Meant to be launched from a Claude/Copilot chat. | `uv run strutsforge run --all /abs/app -o /abs/out` |

> Flags combine, e.g. `uv run strutsforge run /abs/app --in-place --fresh --no-ai`.

### `verify` flags and tiers

| Flag | What it does | Example usage |
|---|---|---|
| *(none)* | Runs **all tiers** in order, stopping at the first failure (includes a doctor preflight). | `uv run strutsforge verify /abs/out` |
| `--tier <t>` / `-t <t>` | Runs a **single tier** in isolation: `t0`, `t1`, `t2`, `t3`, or `all`. | `uv run strutsforge verify /abs/out --tier t0` |

| Tier | Checks |
|---|---|
| `t0` | **Compile** — `mvn compile` passes cleanly. |
| `t1` | **Boot** — the app starts without exceptions. |
| `t2` | **JSP render** — a migrated page returns HTTP 200 with no JSP/EL error. |
| `t3` | **Characterization** — recorded request/response behavior still matches. |

### `report` flags

| Flag | What it does | Example usage |
|---|---|---|
| `--no-ai` | Marks the report as produced without AI (records the deterministic-only provenance). | `uv run strutsforge report /abs/out --no-ai` |

### Build & run the migrated app

| Action | Command |
|---|---|
| Build (WAR) | `mvn -f <OUT> clean package` |
| Run locally | `mvn -f <OUT> spring-boot:run` (then open `http://localhost:8080/`) |

### Exit codes

| Code | Meaning |
|---|---|
| `0` | Success — no gaps, verification passed. |
| `1` | Open gaps remain, or verification/review failed. |
| `2` | Toolchain / environment error. |
| `3` | Usage error (bad arguments). |

---

## Way 2 — Run with `/strutsforge-migrate`

In Claude Code (opened at this repo root), run the skill. Claude drives the entire
migration for you and gates every step on CLI exit codes (it never self-certifies).

| Action | What to type | Result |
|---|---|---|
| Fresh copy | `/strutsforge-migrate <APP>` | Drives the full flow into `<APP>-migrated`. |
| Fresh copy to a dir | `/strutsforge-migrate <APP> <OUT>` | Drives the full flow into `<OUT>`. |
| Update the same code | `/strutsforge-migrate <APP> --in-place` | Migrates `<APP>` in place. |
| Manual kickoff (same flow) | `uv run strutsforge run --all <APP> -o <OUT>` | Then follow `<OUT>/.strutsforge/playbooks/migrate-all.SKILL.md`. |

**What `/strutsforge-migrate` automates, end to end:**

| Phase | Gate (must pass before moving on) |
|---|---|
| 1. Deterministic pipeline (`run --all`) | — produces gaps + residue + playbooks |
| 2. Close gaps | edit each gap's `sourceFile` → `strutsforge verify <OUT>` |
| 3. Review residue (`struts-migration-reviewer` subagent) | `strutsforge review <OUT>` exits `0` **and** `mvn -f <OUT> clean package` passes |
| 4. Final gate | `strutsforge verify <OUT> --tier all` exits `0` |
| 5. Audit (`struts-migration-auditor` subagent) | `mvn -f <OUT> spring-boot:run` boots clean; coverage + naming correct |
| 6. Summary | `strutsforge report <OUT>` |

**Config files:** `.claude/skills/strutsforge-migrate/SKILL.md` · `AGENTS.md`.
