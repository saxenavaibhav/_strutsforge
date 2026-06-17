# StrutsForge User Guide

> ⚠️ **Superseded — some commands below are out of date.** The current,
> verified, OS-specific guides live at the repo root:
> [`USER_GUIDE_MACOS.md`](../USER_GUIDE_MACOS.md) and
> [`USER_GUIDE_WINDOWS.md`](../USER_GUIDE_WINDOWS.md).
>
> In particular, the real CLI is invoked with `uv run strutsforge` (not
> `pipx install strutsforge`), uses **positional** app/output paths with
> `--output-dir` / `--in-place` / `--fresh` / `--no-ai` / `--all` (not
> `--source` / `--output` / `--with-ai-playbooks`), and requires a one-time
> `./gradlew publishToMavenLocal` to publish the recipe JAR before the first run.
> The conceptual sections (deterministic engine, gap model, output layout) below
> remain accurate.

StrutsForge migrates a Struts 1.x application to Spring Boot 4.0 (Java 21, Jakarta EE 11, WAR packaging). It runs a deterministic engine first, then optionally hands off unresolved gaps to an AI agent. The deterministic path requires no AI at all.

---

## Prerequisites

Before running any migration, confirm your environment:

| Requirement | Version |
|---|---|
| JDK | 21+ |
| Maven | 3.9+ |
| Git | any recent version |
| Python | 3.12+ |
| pipx | latest |

Install the CLI:

```bash
pipx install strutsforge
```

---

## Step-by-Step Migration Flow

### Step 1 — Run the environment preflight

```bash
strutsforge doctor
```

This checks that JDK 21, Maven, Git, and Python are all present and meet minimum versions. Fix any issues it reports before continuing. Exit code `2` means a toolchain problem.

---

### Step 2 — Scan and classify your project

```bash
strutsforge scan --source /path/to/your-struts1-app
```

StrutsForge walks the source tree, parses `struts-config.xml`, `validation.xml`, `tiles-defs.xml`, and `web.xml`, and writes a classification of every artifact into a SQLite manifest at `.strutsforge/manifest.sqlite`. Each artifact is tagged with a type (`ACTION`, `FORM`, `JSP_TAG`, `TILES`, etc.) and initial status `pending`.

A completion summary is printed to stdout; structured logs go to stderr as JSON-lines.

---

### Step 3 — Run the full migration (deterministic path)

```bash
strutsforge run --source /path/to/your-struts1-app --output /path/to/output-project
```

This is the main command. It runs the complete deterministic pipeline in order:

```
inventory → parse → plan → openrewrite-transform → jsp-transform → gap-report → verify → report
```

To skip the optional AI repair stage entirely (the default safe path):

```bash
strutsforge run --source /path/to/your-struts1-app --output /path/to/output-project --no-ai
```

**What each stage does:**

| Stage | What happens |
|---|---|
| `inventory` | Reads manifest (or re-scans if not already done) |
| `parse` | Parses all config XML with lxml |
| `plan` | Groups artifacts into Action-clusters; each cluster becomes one git commit |
| `openrewrite-transform` | Calls `mvn rewrite:run` with the StrutsForge recipe JAR — handles all Java, XML, and `.properties` files |
| `jsp-transform` | Python-side JSP tag-mapping pass — converts Struts/Tiles taglibs to Spring form + JSTL; rewrites `javax` → `jakarta` namespace |
| `gap-report` | Exports `gaps.json`; anything that could not be transformed deterministically is recorded with a `gap-open` status |
| `verify` | Runs T0 → T2 verification (see below) |
| `report` | Renders `report.html` with coverage numbers and completeness reconciliation |

The pipeline is **resumable**: if it stops partway, re-run the same command and it picks up from the last completed stage.

---

### Step 4 — Review the output project

The output project is a git working copy. Every Action-cluster was committed individually, so you can inspect the migration artifact-by-artifact:

```bash
cd /path/to/output-project
git log --oneline
```

Commit messages follow the format:
```
migrate(login): LoginAction → LoginController [auto]
```

Open `report.html` in a browser to see overall coverage, what was auto-migrated, and what gaps remain.

---

### Step 5 — Check open gaps

```bash
strutsforge analyze --output /path/to/output-project
```

This reads `gaps.json` and prints a summary of all `gap-open` entries. Each gap records:

- Which source file and line range needs attention
- The original Struts construct
- A suggested Spring equivalent
- Instructions for resolving it

---

### Step 6 — Verify the migration

```bash
strutsforge verify --output /path/to/output-project
```

Verification runs in tiers, stopping at the first failure:

| Tier | What it checks |
|---|---|
| **T0** — Compile | `mvn compile` must pass cleanly |
| **T1** — Boot smoke | Application starts without exceptions |
| **T2** — JSP render | A migrated JSP page is requested; expects HTTP 200 with no JSP/EL translation error |

Exit code `0` = all tiers passed. Exit code `1` = verification failed or open gaps remain.

---

### Step 7 (optional) — Generate the AI repair playbooks

If gaps remain after the deterministic pass, StrutsForge can generate agent instruction files:

```bash
strutsforge run --source ... --output ... --with-ai-playbooks
```

This emits into the output project:

```
AGENTS.md
CLAUDE.md
.github/copilot-instructions.md
.strutsforge/playbooks/migrate-struts-gaps.SKILL.md
```

These files tell an AI agent (Claude Code or GitHub Copilot) exactly which files to edit, what each gap requires, and how to verify the fix. The agent then calls `strutsforge verify` to confirm before marking anything resolved.

---

## Running the AI Repair Loop

The AI path is explicitly optional and layered on top of the deterministic core.

### How it works

1. After `strutsforge run` completes, `gaps.json` lists every unresolved construct with status `gap-open`.
2. An AI agent (Claude Code or Copilot) reads the gap's `instructions` field and edits only the files named in `sourceFile`/`lineRange`.
3. After each edit, the agent calls `strutsforge verify` to run T0–T2.
4. If verification passes, the gap status transitions to `resolved` in the manifest.
5. If verification fails, the gap stays `gap-open`; the agent may retry or escalate.

**The agent never self-certifies.** A gap is only `resolved` once `strutsforge verify` exits 0.

### Running AI repair with Claude Code

Open Claude Code in the output project directory. The `CLAUDE.md` file is already present with instructions. Then simply say:

```
Follow the instructions in CLAUDE.md and close the open gaps in gaps.json.
```

Claude Code will read each gap, edit the named file, run `strutsforge verify`, and loop until no `gap-open` entries remain or it escalates.

### Running AI repair with GitHub Copilot

Open the output project in VS Code with the Copilot extension. The `.github/copilot-instructions.md` and `AGENTS.md` files are already present. Open Copilot Chat and say:

```
Follow the instructions in AGENTS.md and close the open gaps in gaps.json.
```

Copilot will follow the same playbook via `.strutsforge/playbooks/migrate-struts-gaps.SKILL.md`.

---

## How the Deterministic Engine Works

The deterministic path has **two independent passes** that never touch AI:

### Pass 1 — OpenRewrite (Java and XML files)

StrutsForge shells out to Maven:

```bash
mvn org.openrewrite.maven:rewrite-maven-plugin:run \
  -Drewrite.recipeArtifactCoordinates=com.strutsforge:strutsforge-recipes:<version> \
  -Drewrite.activeRecipes=com.strutsforge.MigrateStruts1ToSpringBoot4
```

The master recipe `com.strutsforge.MigrateStruts1ToSpringBoot4` runs these recipes in order:

1. `org.openrewrite.java.migrate.jakarta.JavaxMigrationToJakarta` — rewrites all `javax.*` imports to `jakarta.*`
2. `org.openrewrite.java.spring.boot4.UpgradeSpringBoot_4_0` — applies the Spring Boot 4 baseline upgrades
3. `StrutsActionToController` — converts `Action` subclasses to `@RestController` / `@Controller` classes
4. `StrutsConfigToRouting` — converts `struts-config.xml` action mappings to Spring `@RequestMapping` annotations
5. `ActionFormToPojo` — converts `ActionForm` subclasses to plain POJOs with JSR-380 validation annotations

If a recipe cannot transform a construct with confidence, it **emits a gap entry** instead of making a speculative change. It never guesses.

### Pass 2 — Python JSP transformer (JSP and tag files)

Because OpenRewrite has no JSP parser, StrutsForge handles `.jsp` and `.tag` files in Python using a deterministic tag-mapping table (the single source of truth). It:

- Replaces Struts HTML taglib declarations with Spring form taglib (`<%@ taglib prefix="form" ... %>`)
- Replaces JSTL taglib URIs with Jakarta equivalents (`jakarta.tags.core` etc.)
- Rewrites `javax.*` taglib URIs to `jakarta.*`
- For any tag that has no deterministic mapping (e.g. `logic:forward`, `nested:*`, custom TLDs), it wraps the line with a marker:

```jsp
<%-- STRUTSFORGE-GAP:GAP-JSP-0007 --%>
<logic:forward name="dashboard"/>
```

...and emits a corresponding entry in `gaps.json`.

### What "deterministic" guarantees

- Toolchain versions are pinned in `config.py` (JDK 21, Maven, rewrite-maven-plugin, all recipe artifact versions).
- No network access during the transform pass.
- Two runs on the same input produce byte-identical output (verified by CI golden-diff tests).
- Removing or skipping the AI stage (`--no-ai`) leaves a complete, honest run — every artifact is either `auto-migrated` or has a tracked `gap-open` entry.

---

## Command Reference

```
strutsforge doctor                        Check environment prerequisites
strutsforge scan   --source <dir>         Discover and classify all artifacts
strutsforge run    --source <dir>         Run the full migration pipeline
               --output <dir>
               [--no-ai]                  Skip AI repair stage (default safe path)
               [--with-ai-playbooks]      Generate agent instruction files
strutsforge analyze --output <dir>        Show open gaps
strutsforge verify  --output <dir>        Run T0→T2 tiered verification
strutsforge report  --output <dir>        Render coverage report
```

**Exit codes:**
- `0` — success, all gaps resolved or no gaps
- `1` — completed with open gaps, or verification failed
- `2` — toolchain or environment error
- `3` — usage error (bad arguments)

---

## Output Project Layout

After a successful run, the output project contains:

```
<output-project>/
├── pom.xml                          Spring Boot 4 WAR, Tomcat 11 embed, Jakarta JSTL
├── src/main/java/
│   └── .../*Controller.java         Migrated controllers
├── src/main/webapp/WEB-INF/
│   └── **/*.jsp                     JSP files — PRESERVED (Jakarta taglibs applied)
├── src/main/resources/
│   └── messages.properties          Message keys preserved 1:1
├── AGENTS.md                        Canonical agent instructions
├── CLAUDE.md                        Claude Code wrapper
├── .github/copilot-instructions.md  Copilot wrapper
└── .strutsforge/
    ├── manifest.sqlite              Migration state (authoritative)
    ├── gaps.json                    Portable gap list for agents
    ├── report.html                  Coverage + completeness report
    └── playbooks/
        └── migrate-struts-gaps.SKILL.md  Agent playbook
```

---

## Frequently Asked Questions

**Will my JSP files be converted to Thymeleaf or React?**
No. JSP files are preserved. Only the taglib declarations and `javax` → `jakarta` namespace are updated. The view layer remains JSP throughout.

**Can I run this without any AI or internet connection?**
Yes. Use `--no-ai`. The deterministic engine runs fully offline once the recipe JAR is available locally. All gaps are recorded in `gaps.json` for later manual or AI-assisted resolution.

**What if the migration stops partway through?**
Re-run the same `strutsforge run` command. The pipeline is resumable — it reads the manifest and skips stages that already completed.

**How do I know everything was covered?**
`report.html` includes a completeness reconciliation check: the count of files scanned must equal the count of artifacts classified plus explicitly ignored files. Any remainder lands in the `UNCLASSIFIED` bucket, which is itself a tracked gap.

**Can I use both Claude Code and GitHub Copilot on the same output project?**
Yes. The `AGENTS.md`, `CLAUDE.md`, and `.github/copilot-instructions.md` files all reference the same `migrate-struts-gaps.SKILL.md` playbook and drive the same CLI binary. The agent is interchangeable.
