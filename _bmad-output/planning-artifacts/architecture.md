---
stepsCompleted: [1, 2, 3, 4, 5, 6, 7, 8]
lastStep: 8
status: 'complete'
completedAt: '2026-06-13'
inputDocuments:
  - _bmad-output/planning-artifacts/prds/prd-struts-migration-2026-06-13/prd.md
  - _bmad-output/planning-artifacts/prds/prd-struts-migration-2026-06-13/addendum.md
  - _bmad-output/planning-artifacts/research/technical-struts-1-to-spring-boot-migration-cli-research-2026-06-13.md
  - memory:struts-migration-tool-constraints
workflowType: 'architecture'
project_name: 'StrutsForge'
user_name: 'Vaibhav'
date: '2026-06-13'
---

# Architecture Decision Document — StrutsForge

_This document builds collaboratively through step-by-step discovery. Sections are appended as we work through each architectural decision together._

## Inputs & Foundational Constraints

**Source documents:**
- **PRD (final):** `_bmad-output/planning-artifacts/prds/prd-struts-migration-2026-06-13/prd.md` (+ `addendum.md`)
- **Technical research:** `_bmad-output/planning-artifacts/research/technical-struts-1-to-spring-boot-migration-cli-research-2026-06-13.md`
- **Project memory:** hard constraints

**Hard constraints carried into every decision:**
- JSP stays JSP (only required taglib/namespace migration).
- Must work under both GitHub Copilot and Claude Code; **no MCP**.
- Deterministic engine must run with **zero AI**; AI is optional accelerator for the ambiguous tail.
- **Target = Spring Boot 4.0 / Java 21 / Jakarta EE 11 / Tomcat 11, WAR packaging.**
- **Orchestrator host = Node.js or Python** (final choice is an architecture decision), shelling to OpenRewrite via the Maven rewrite plugin.
- Ship a **v1 starter recipe library** (custom OpenRewrite recipes authored in Java, packaged as a JAR).
- Completeness contract: every artifact auto-migrated or a tracked `gaps.json` entry.

## Project Context Analysis

### Requirements Overview

**Functional Requirements:** 13 FRs across 8 features forming a staged, resumable pipeline: Inventory/Classification (FR-1,2) → Deterministic Java Migration (FR-3,4) → JSP View Migration (FR-5) → SB4 WAR Scaffolding (FR-6) → Gap Detection/Reporting (FR-7,8) → Build-Verification loop (FR-9,10) → Agent-Portable AI gap-closing + zero-AI fallback (FR-11,12), driven by a Node/Python CLI (FR-13).

**Non-Functional Requirements:** Determinism/reproducibility, reviewability (per-artifact diffs), portability (no-MCP, dual-agent), large-codebase performance (incremental + resumable), AI-safety (only gap-fragments exposed; build gate), observability/audit.

**Scale & Complexity:**
- Primary domain: developer tooling — static analysis + AST code transformation + AI orchestration CLI.
- Complexity level: medium-high (polyglot process boundary, completeness guarantee, dual-agent portability).
- Estimated architectural components: ~7 (orchestrator CLI, inventory/parser, deterministic engine adapter, custom recipe JAR, scaffolder, state store, agent-portability layer) + build-verify harness.

### Technical Constraints & Dependencies
- Hard: JSP preserved; SB4/Java 21/Jakarta EE 11/Tomcat 11/WAR; Node OR Python orchestrator; no MCP; zero-AI deterministic core; ship v1 starter recipe library.
- Dependencies: OpenRewrite (rewrite-migrate-java, rewrite-spring incl. boot4) + custom recipe module; Maven + JDK 21; Node/Python runtime; Copilot & Claude Code as consumers.

### Completeness Invariant (precisely framed)
"All cases covered" = **every *statically discovered* artifact ends in a terminal tracked state (auto-migrated OR a gaps.json entry).** Bounded by static discoverability — dynamic/string-built forwards, reflection, runtime-only wiring, and custom TLDs are NOT statically guaranteed. Mitigation: an explicit **"unclassified" catch-all** bucket (itself a gap) + a **discovery-completeness reconciliation check** (files-scanned ≡ artifacts-classified + explicitly-ignored) + a manual/runtime audit checklist in the report.

### Cross-Cutting Concerns Identified
- **Hermetic, version-pinned toolchain** (OpenRewrite + recipe set + JDK) — the true basis of "deterministic/reproducible," beyond merely "no AI." Verifiable: run-twice-identical-output; runs network-disabled. AI strictly out-of-band (gaps deferred, never blocking).
- **Transactional file mutation** — operate on a git working copy; commit-per-artifact; rollback on failure.
- **Structured cross-process contract** (orchestrator ↔ JVM) — JSON results + error files + exit codes; never scrape OpenRewrite stdout; pin OpenRewrite version.
- **State & manifest management** — atomic writes, schema versioning, validator (resume/coverage/audit).
- **Verification depth** — tiered: compile → boot → smoke-render a JSP → characterization. (See top risk R1.)
- **Agent-instruction generation** (SKILL.md + wrappers) and the files/CLI handoff contract; CI runs `--no-ai` as the primary path so the fallback never rots.
- Packaging/distribution (npm/pip CLI + recipe JAR).

### Top Architectural Risks (named)
- **R1 — "build-green ≠ behaviorally-correct":** compilation is a weak gate; a mis-applied recipe can compile yet drift in behavior. Response: recipes prefer emitting a gap over guessing; tiered verification with characterization tests as the real net.
- **R2 — undiscovered artifacts** break the completeness claim. Response: unclassified catch-all + reconciliation check (above).
- **R3 — polyglot boundary fragility** (toolchain/version/format drift, partial mutation). Response: hermetic pinning, structured contract, transactional mutation, `doctor` preflight.

### Open Architectural Challenges (to decide in later steps)
1. Node vs Python for the orchestrator.
2. Orchestrator ↔ JVM invocation strategy (Maven plugin vs Moderne CLI vs embedded) + result/error contract.
3. Manifest & gaps.json schemas as versioned contracts.
4. Recipe module layout + composition with stock boot4/jakarta recipes.
5. Toolchain-pinning & environment-preflight strategy (`doctor` command).

## Starter Template Evaluation

### Primary Technology Domain
Polyglot developer CLI tool: a **Python orchestrator** driving a **JVM (OpenRewrite) deterministic engine** via a Maven subprocess. Two foundations are needed — the orchestrator CLI and the custom-recipe module — plus the generated *target* project (a Spring Boot 4 WAR, produced at runtime, not a starter we adopt).

### Starter Options Considered

**Orchestrator CLI (language decided: Python):**
- **Typer (selected)** — type-hint-based, minimal boilerplate; vendors Click since 0.26.0; 2026 default for new Python CLIs. Best fit for a glue + codegen + reporting tool.
- Click — more verbose/declarative; chosen only if deep custom param types are needed.
- Node + oclif 4.23.0 — feature-rich/plugin-extensible, but heavier; rejected (team/scope favored Python). Node was the runner-up.

**Custom-recipe module (Java, required regardless of orchestrator):**
- **`moderneinc/rewrite-recipe-starter` (selected)** — the official forkable Gradle starter for building custom OpenRewrite recipe JARs (sample recipe + test harness; publishes to Maven Central / internal repo). The recipe JAR is then consumed by the **Maven** rewrite plugin in the generated target project.

### Selected Starters & Rationale

**Orchestrator:** Python 3.12+ + **Typer**, with **Jinja2** (scaffold/report/playbook templating), **pydantic** (manifest + gaps.json schemas as versioned models), **lxml** (struts-config.xml/validation.xml/tiles parsing), **pytest** (tests). Distribution via **pipx**. Chosen for lowest ceremony on orchestration/codegen/reporting and broad availability alongside the mandatory JDK 21 + Maven.

**Recipe module:** fork of **`moderneinc/rewrite-recipe-starter`** → the v1 starter recipe library JAR (custom `StrutsActionToController`, `StrutsConfigToRouting`, `ActionFormToPojo`, JSP tag recipes) composed with stock `rewrite-migrate-java` (Jakarta) + `rewrite-spring` boot4 recipes.

**Initialization Commands:**

```bash
# --- Orchestrator (Python) ---
uv init strutsforge && cd strutsforge          # modern Python project init
uv add typer jinja2 pydantic lxml              # core deps
uv add --dev pytest                            # test dep
# entry point exposed as `strutsforge` console script in pyproject.toml

# --- Custom recipe module (Java/OpenRewrite) ---
git clone https://github.com/moderneinc/rewrite-recipe-starter strutsforge-recipes
# then: rename root project in settings.gradle.kts, set group in build.gradle.kts,
#       change package com.yourorg -> com.strutsforge.recipes
```

### Architectural Decisions Provided by the Starters

- **Language & Runtime:** Python 3.12+ (orchestrator) · Java 21 (recipe module) · target output Java 21 / Spring Boot 4.
- **CLI framework:** Typer (subcommands: scan/analyze/run/verify/report/doctor).
- **Templating/Codegen:** Jinja2 — SB4 WAR scaffold, gap report, SKILL.md + agent wrappers.
- **Schemas:** pydantic models for migration manifest + gaps.json (versioned contracts).
- **Engine integration:** orchestrator shells to Maven `rewrite:run`; recipe JAR built by the recipe-starter (Gradle), consumed via the Maven rewrite plugin.
- **Testing:** pytest (orchestrator) + OpenRewrite `RewriteTest`/JUnit 5 (recipes).
- **Distribution:** pipx/pip (orchestrator CLI) · Maven Central or internal Artifactory (recipe JAR).

**Note:** Project initialization using these commands should be the first implementation story (two sub-stories: orchestrator skeleton, recipe-module fork).

_Sources: oclif 4.23.0 (github.com/oclif/oclif); Typer (typer.tiangolo.com); Click vs Typer 2026 (devtoolbox.dedyn.io); moderneinc/rewrite-recipe-starter (github.com)._

## Core Architectural Decisions

### Decision Priority Analysis

**Already decided (not re-litigated):** Python+Typer orchestrator; `moderneinc/rewrite-recipe-starter` recipe module; SB4/Java 21/Jakarta EE 11/Tomcat 11/WAR target; JSP preserved; no MCP; zero-AI deterministic core; ship v1 starter recipe library.

**Critical (block implementation):** D1 engine invocation contract, D2 split deterministic engine, D3 state store, D4 versioned schemas, D5 recipe module layout/composition.

**Important (shape architecture):** D6 transactional mutation, D7 tiered verification, D8 agent-portability layout, D9 pipeline orchestration model.

**Deferred (post-MVP):** Moderne CLI for multi-repo/perf (LST caching); `--phased` strangler mode; advanced characterization auto-capture (T3 full).

### D1 — Engine Invocation Contract *(Critical)*
- **Decision:** Orchestrator invokes OpenRewrite via `mvn org.openrewrite.maven:rewrite-maven-plugin:run -Drewrite.recipeArtifactCoordinates=<strutsforge-recipes-jar> -Drewrite.activeRecipes=<master recipe>` against the generated project — **no modification of the target pom required** (`recipeArtifactCoordinates` loads the custom recipe JAR at runtime).
- **Contract:** results = mutated files on disk; success/failure = Maven exit code + parsed build log captured to a structured JSON run summary/error file (never scrape free-text stdout for state).
- **Versions:** pin rewrite-maven-plugin, stock recipe artifacts, and the custom recipe JAR.
- **Rejected:** Moderne CLI (extra install; custom-recipe runtime classpath is fragile) — revisit for multi-repo/perf in v2; in-JVM embedding called from Python (no clean Python↔JVM bridge — it is a subprocess either way).
- **Affects:** orchestrator engine adapter, recipe module, `doctor` preflight.
- _Source: [OpenRewrite — running without modifying the build](https://docs.openrewrite.org/running-recipes/running-rewrite-on-a-maven-project-without-modifying-the-build), [rewrite-maven-plugin reference](https://docs.openrewrite.org/reference/rewrite-maven-plugin)._

### D2 — Split Deterministic Engine (Java vs JSP) *(Critical)*
- **Decision:** The deterministic engine is **two passes**: (a) **OpenRewrite** handles Java + `struts-config.xml` + `validation.xml` + `web.xml` + `*.properties`; (b) a **Python-side deterministic JSP tag-mapping pass** (lxml + targeted text rewrite) handles `.jsp`/`.tag` files — because **OpenRewrite has no first-class JSP LST**. Both passes are zero-AI.
- **Rationale:** correctly placing JSP transformation avoids forcing JSP into a tool that cannot parse it; mirrors the proven `StrutsToSpringToolkit` deterministic approach, extended with the Jakarta namespace rewrite.
- **Affects:** deterministic engine adapter, JSP transformer module, recipe module scope, completeness accounting (JSP gaps vs Java gaps).

### D3 — State Store / Data Architecture *(Critical)*
- **Decision:** **SQLite** single-file DB as the migration manifest (artifact inventory, classification, mapping target, status state-machine, coverage) — ACID + atomic writes + queryable + resumable. **`gaps.json`** is exported from it as the portable, agent-facing handoff contract; the human/agent **coverage report** is rendered from it too.
- **Rejected:** JSON-only state (simpler but weaker atomicity/concurrency/queryability) — insufficient for the resume + completeness-reconciliation guarantees.
- **Affects:** all pipeline stages, resume, coverage/completeness invariant, reporting.

### D4 — Schemas as Versioned Contracts *(Critical)*
- **Decision:** **pydantic** models define the migration manifest and `gaps.json`; both carry a `schemaVersion`; JSON Schema is exported for external/agent-side validation; semver governs them (breaking change → major bump).
- **`gaps.json` entry:** `{ id, artifactType, sourceFile, lineRange, strutsSnippet, suggestedSpringTarget, instructions, status, attempts }` (+ `schemaVersion` at file root).
- **Affects:** agent-portability layer, gap emitter, external automation.

### D5 — Recipe Module Layout & Composition *(Critical)*
- **Decision:** fork `rewrite-recipe-starter`; package `com.strutsforge.recipes`; a single **declarative master recipe** `com.strutsforge.MigrateStruts1ToSpringBoot4` in `META-INF/rewrite/strutsforge.yml` composes, **in order**: `org.openrewrite.java.migrate.jakarta.JavaxMigrationToJakarta` → `org.openrewrite.java.spring.boot4.UpgradeSpringBoot_4_0` → custom `StrutsActionToController` / `StrutsConfigToRouting` / `ActionFormToPojo`. Each custom recipe is imperative Java (`extends Recipe`) with `RewriteTest` JUnit 5 unit tests.
- **Principle:** "if a recipe can be declarative, it should be" — only the novel Struts transforms are imperative.
- **Affects:** recipe module, engine invocation (active recipe id), starter recipe library scope.

### D6 — Transactional Mutation & Reviewability *(Important)*
- **Decision:** operate on a **git working copy** of the output project (init git if absent); **commit per Action-cluster**; on a failed pass, **roll back via git**. Yields per-artifact reviewable diffs (NFR) + safe recovery (failure mode mitigation).
- **Affects:** pipeline runner, verification loop, reviewability NFR.

### D7 — Tiered Verification *(Important — mitigates risk R1 "build-green ≠ correct")*
- **Decision:** `doctor` preflight (env: JDK 21 / Maven / git / Python) → **T0** `mvn compile` → **T1** app boot smoke → **T2** JSP smoke-render (request a migrated page; assert HTTP 200 + no JSP/EL/translation error) → **T3** characterization replay (`MockMvc` fixtures). **v1 automates T0–T2**; T3 harness is basic (manual fixtures).
- **Rationale:** compilation alone is a weak correctness gate; booting + rendering a JSP catches the Jakarta-EE-11 JSTL/TLD runtime failures that compile-clean.
- **Affects:** verify command, scaffolder (needs a smoke endpoint), CI.

### D8 — Agent-Portability Layout (no MCP) *(Important)*
- **Decision:** emit into the output project: `AGENTS.md` (canonical) + thin `.github/copilot-instructions.md` + `CLAUDE.md`, all referencing `.strutsforge/playbooks/*.SKILL.md`. Gap-closing handoff is **files + CLI** (`gaps.json` + `strutsforge analyze`/`verify`); the CLI is the source of truth; agents only edit named files. No MCP, no daemon.
- **Affects:** agent-portability layer, codegen (Jinja2 templates), dual-agent portability NFR.

### D9 — Pipeline Orchestration Model *(Important)*
- **Decision:** a **manifest-driven stage runner**; stages = `inventory → parse → plan → openrewrite-transform → jsp-transform → gap-report → (ai-repair) → verify → report`; each stage **idempotent + resumable** from manifest state; **Action-cluster** is the unit of work and commit. `--no-ai` runs every stage except `ai-repair` (gaps left `pending`).
- **Affects:** CLI command structure, state store, resume, zero-AI fallback.

### Decision Impact Analysis

**Implementation sequence:** D5 recipe module + D1 invocation (engine works headless) → D3/D4 state+schemas → D2 JSP pass → D9 pipeline runner → D6 git mutation → D7 verification → D8 agent layer.

**Cross-component dependencies:** D3 (SQLite manifest) underpins D9 (resume), D7 (coverage), and the completeness invariant; D2's split means completeness accounting must reconcile **both** Java (OpenRewrite) and JSP (Python) artifacts; D1's structured contract feeds D7's failure attribution; D4 schemas are the seam between D3 (state) and D8 (agent handoff).

## Implementation Patterns & Consistency Rules

### Critical Conflict Points Identified
8 areas where agents/recipes could diverge: (1) generated Spring code shape, (2) JSP rewrite conventions, (3) recipe authoring, (4) gaps.json/manifest contract, (5) Python orchestrator style, (6) agent gap-closing behavior, (7) determinism rules, (8) git commit conventions.

### 1. Generated Spring Code Conventions (so every recipe & agent emits the SAME shape)
- **Controller naming:** `LoginAction` → `LoginController` (suffix `Action`→`Controller`).
- **Package mapping:** preserve original package; map a trailing `.action`/`.actions` segment → `.controller`/`.controllers`; `*Form` classes stay in their package. Never relocate arbitrarily.
- **Handler methods:** one per Struts mapping; method name derived from the mapping (`path`/`parameter`), e.g. `/login.do` → `login()`; `DispatchAction` method names preserved.
- **Form POJOs:** keep the original name (`LoginForm`); bind as `@ModelAttribute("loginForm")` (lowerCamel of class name). Validation scope: **simple** field rules (`required`, `mask`, `minlength`/`maxlength`, `range`, type) → deterministic JSR-380 annotations on the field; **complex/declarative** rules (custom validators, multi-field, Validator JS) and the `validation.xml`/`validator-rules.xml` wiring → recorded as `VALIDATION` gaps and closed via the `migrate-validation-gaps` playbook (Story 4.4). This supersedes the blanket "deferred to AI/manual" wording in Story 1.7's AC, which is hereby narrowed to the complex subset.
- **View names:** returned as `String`; redirects use `redirect:`/`forward:` prefixes verbatim.
- **Messages:** `MessageResources` keys preserved 1:1 in `messages.properties` via `MessageSource`.

### 2. JSP Rewrite Conventions (JSP preserved)
- **Standard taglib prefixes (mandatory, no synonyms):** `form` (Spring form), `c` (JSTL core), `spring` (Spring), `fmt` (JSTL fmt). Jakarta URIs only (`jakarta.tags.core` etc.).
- **Deterministic tag map is the single source of truth** (one mapping table; agents never invent ad-hoc mappings).
- **Unmapped constructs** (`logic:forward`, `nested:*`, Validator JS, custom TLDs) are left in place wrapped with a `<%-- STRUTSFORGE-GAP:<id> --%>` marker and emitted to gaps.json — never silently deleted or guessed.

### 3. Recipe Authoring Conventions (Java/OpenRewrite)
- Package `com.strutsforge.recipes`; **one transform per recipe class**; mandatory `getDisplayName()` + `getDescription()`.
- **Prefer-gap-over-guess:** if a recipe cannot transform deterministically with confidence, it emits a gap (data table / marker) instead of a speculative change.
- **Idempotent + single-cycle + no collateral edits;** every recipe ships a `RewriteTest` before/after unit test. Composition only via the declarative master recipe (§D5).

### 4. gaps.json / Manifest Contract (the cross-component seam)
- **Gap id:** `GAP-<TYPE>-<NNNN>` zero-padded, e.g. `GAP-JSP-0007`, `GAP-ACTION-0012`.
- **artifactType enum:** `ACTION | DISPATCH_ACTION | FORM | DYNA_FORM | FORWARD | VALIDATION | TILES | MESSAGE | JSP_TAG | TLD | REQUEST_PROCESSOR | PLUGIN | WEB_XML | UNCLASSIFIED`.
- **status state-machine (closed set):** `pending → auto-migrated | gap-open`; `gap-open → resolved | failed`; `failed → gap-open` (retry); plus terminal `ignored`. No other strings permitted.
- **Field naming: lowerCamelCase** in JSON; `schemaVersion` at file root (semver).

### 5. Python Orchestrator Conventions
- snake_case; **full type hints**; pydantic models for all structured data.
- **Structured logging** (JSON-lines to stderr); stdout reserved for machine-readable command output. Never `print()` for state.
- **Exit codes (fixed):** `0` success · `1` completed-with-open-gaps/verification-failed · `2` toolchain/environment error · `3` usage error.
- All subprocess (Maven) calls go through one adapter that captures structured results (§D1).

### 6. Agent Gap-Closing Behavior (Copilot AND Claude Code — identical)
- Agents **only edit files named in a gap's `sourceFile`/`lineRange`**; out-of-scope edits are a violation.
- A gap may be set `resolved` **only after `strutsforge verify` passes**; agents never self-certify.
- Agents follow `.strutsforge/playbooks/*.SKILL.md` verbatim; the CLI is the source of truth.
- **Verify gate asserts source→output artifact coverage by artifactType** (not only output residue): a "clean"/success verdict requires zero open gaps, so an un-migrated artifact that leaves no Struts residue is still caught. Every artifactType the engine can detect MUST have a closer — a deterministic recipe/transform **or** a generated playbook; detection without a closer is a planning defect.
- **Playbook library:** `migrate-struts-gaps` (general) plus `migrate-validation-gaps`, `migrate-tiles-gaps`, and `migrate-message-gaps` (Story 4.4), one per closeable gap-type family.

### 7. Determinism Rules
- Pinned versions for JDK, Maven, rewrite-maven-plugin, all recipe artifacts, and the custom JAR. **No network access in the deterministic path.** Output must be byte-identical across two runs on the same input (golden-diff test in CI).

### 8. Git Commit Conventions (per Action-cluster)
- Message: `migrate(<cluster>): <artifact> → <target> [auto|ai|manual]` e.g. `migrate(login): LoginAction → LoginController [auto]`.

### Enforcement Guidelines
**All agents/recipes MUST:** use the standard taglib prefixes & status/artifactType enums verbatim; prefer-gap-over-guess; never mark `resolved` without a green `verify`; never edit outside a gap's scope; keep output deterministic.
**Enforced by:** schema validation (pydantic/JSON Schema) on every manifest/gaps.json write; recipe `RewriteTest`s + golden-diff in CI; `strutsforge verify` gate; CI runs `--no-ai` as the primary path so the deterministic contract can't rot.

**Anti-patterns:** inventing ad-hoc JSP tag mappings; speculative recipe transforms that compile but drift; free-text status values; agents editing unrelated files or self-marking gaps resolved; scraping Maven stdout for state.

## Project Structure & Boundaries

### Complete Project Directory Structure

```
strutsforge/                                  # monorepo root
├── README.md
├── pyproject.toml                            # Typer/Jinja2/pydantic/lxml deps, `strutsforge` entry point
├── uv.lock
├── .gitignore
├── .github/workflows/ci.yml                  # runs --no-ai golden-diff + recipe tests (primary CI path)
│
├── src/strutsforge/                          # ── PYTHON ORCHESTRATOR ──
│   ├── __init__.py
│   ├── cli.py                                # Typer app: scan/analyze/run/verify/report/doctor (FR-13)
│   ├── config.py                             # PINNED versions (JDK/Maven/plugin/recipes) — determinism
│   ├── doctor.py                             # env preflight: JDK21/Maven/git/python (D7 T-1)
│   ├── logging.py                            # structured JSON-lines logging (§Patterns 5)
│   ├── git_ops.py                            # transactional working-copy + commit-per-cluster (D6)
│   │
│   ├── pipeline/                             # ── D9 manifest-driven stage runner ──
│   │   ├── runner.py                         # idempotent/resumable stage orchestration
│   │   └── stages/
│   │       ├── inventory.py                  # FR-1,2  scan + classify
│   │       ├── plan.py                       # build manifest, Action-clusters
│   │       ├── openrewrite.py                # FR-3,4  invoke engine (D1)
│   │       ├── jsp_transform.py              # FR-5    JSP pass (D2)
│   │       ├── scaffold.py                   # FR-6    SB4 WAR codegen
│   │       ├── gap_report.py                 # FR-7,8  emit gaps.json + report
│   │       ├── ai_repair.py                  # FR-11   optional agent loop (skipped in --no-ai)
│   │       ├── verify.py                     # FR-9,10 tiered verification (D7)
│   │       └── report.py                     # FR-8    coverage report render
│   │
│   ├── inventory/
│   │   ├── scanner.py                        # file discovery incl. includes/.tag (R2 mitigation)
│   │   ├── classifier.py                     # artifactType enum + UNCLASSIFIED catch-all
│   │   └── parsers/                          # lxml parsers
│   │       ├── struts_config.py
│   │       ├── validation_xml.py
│   │       ├── tiles_defs.py
│   │       └── web_xml.py
│   │
│   ├── engine/                               # ── deterministic Java engine adapter (D1) ──
│   │   ├── maven.py                          # single subprocess adapter → structured JSON result
│   │   └── recipes.py                        # recipeArtifactCoordinates + active recipe id
│   │
│   ├── jsp/                                  # ── deterministic JSP engine (D2) ──
│   │   ├── tag_map.py                        # THE tag-mapping table (single source of truth)
│   │   ├── transformer.py                    # rewrite engine; marks gaps with STRUTSFORGE-GAP
│   │   └── namespace.py                      # javax→jakarta taglib URIs
│   │
│   ├── state/                               # ── D3/D4 ──
│   │   ├── manifest.py                       # SQLite store (atomic writes, resume, coverage)
│   │   ├── models.py                         # pydantic: Artifact, Gap, RunSummary (schemaVersion)
│   │   └── schema/                           # exported JSON Schemas for external validation
│   │
│   ├── gaps/exporter.py                      # gaps.json emitter from manifest (D4)
│   │
│   ├── scaffolding/                          # ── FR-6 ──
│   │   ├── generator.py
│   │   └── templates/                        # Jinja2: pom.xml.j2, Application.java.j2,
│   │                                         #   application.properties.j2, smoke-endpoint
│   │
│   ├── agents/                               # ── D8 portability layer ──
│   │   ├── wrappers.py                       # emits AGENTS.md / CLAUDE.md / copilot-instructions
│   │   └── playbooks/                        # SKILL.md templates (migrate-struts-gaps)
│   │
│   └── verify/
│       ├── tiers.py                          # T0 compile → T1 boot → T2 JSP render
│       └── characterization.py               # T3 MockMvc fixture replay (basic in v1)
│
├── tests/                                    # pytest
│   ├── unit/
│   ├── integration/                          # end-to-end on a sample app, --no-ai
│   └── fixtures/sample-struts1-app/          # golden-master input
│
└── strutsforge-recipes/                      # ── JAVA RECIPE MODULE (fork of rewrite-recipe-starter) ──
    ├── build.gradle.kts                      # group com.strutsforge, publishes recipe JAR
    ├── settings.gradle.kts
    ├── src/main/java/com/strutsforge/recipes/
    │   ├── StrutsActionToController.java
    │   ├── StrutsConfigToRouting.java
    │   ├── ActionFormToPojo.java
    │   └── support/                          # shared visitors/helpers
    ├── src/main/resources/META-INF/rewrite/
    │   └── strutsforge.yml                   # declarative master recipe (D5)
    └── src/test/java/com/strutsforge/recipes/  # RewriteTest per recipe

# ── RUNTIME OUTPUT (generated per migration; not in this repo) ──
<output-project>/                             # git working copy (D6)
├── pom.xml                                   # WAR · SB4 · tomcat-embed-jasper · jakarta JSTL
├── src/main/java/.../Application.java         # extends SpringBootServletInitializer
├── src/main/java/.../*Controller.java
├── src/main/webapp/WEB-INF/**/*.jsp           # PRESERVED JSP (Jakarta taglibs)
├── src/main/resources/messages.properties
├── AGENTS.md · CLAUDE.md · .github/copilot-instructions.md
└── .strutsforge/
    ├── manifest.sqlite · gaps.json · report.html
    └── playbooks/migrate-struts-gaps.SKILL.md
```

### Architectural Boundaries

- **The polyglot boundary (most important):** `engine/maven.py` is the ONLY place the Python side crosses into the JVM. Everything JVM-specific (recipe ids, coordinates, build parsing) is contained there; the rest of the orchestrator is pure Python. Contract = structured JSON in/out + exit codes (never stdout scraping).
- **The deterministic↔AI boundary:** `pipeline/stages/ai_repair.py` is the ONLY AI-touching stage; everything before it is zero-AI. Removing/`--no-ai`-skipping it must leave a complete, honest run. Handoff is files only (`gaps.json`), never in-process.
- **The state boundary:** `state/manifest.py` (SQLite) is the single writer of truth; `gaps/` and `report.py` are read-only projections; agents consume `gaps.json` (a projection), never the SQLite file.
- **The Java/JSP engine split (D2):** `engine/` (OpenRewrite) and `jsp/` (Python) are independent deterministic passes; the manifest reconciles both into one coverage number.

### Requirements → Structure Mapping
- Inventory/Classification (FR-1,2) → `inventory/`, `pipeline/stages/inventory.py`
- Deterministic Java migration (FR-3,4) → `engine/`, `strutsforge-recipes/`
- JSP migration (FR-5) → `jsp/`
- SB4 scaffolding (FR-6) → `scaffolding/`
- Gap detection/report (FR-7,8) → `gaps/`, `pipeline/stages/gap_report.py`, `report.py`
- Build-verify loop (FR-9,10) → `verify/`
- Agent-portable AI layer + zero-AI (FR-11,12) → `agents/`, `pipeline/stages/ai_repair.py`
- CLI (FR-13) → `cli.py`

### Integration Points & Data Flow
1. `cli.py` → `pipeline/runner.py` reads/writes `state/manifest.py`.
2. `inventory` populates manifest → `plan` forms clusters.
3. `engine/maven.py` shells `mvn rewrite:run` with the recipe JAR coords; results recorded.
4. `jsp/transformer.py` rewrites JSP, marks gaps.
5. `gaps/exporter.py` projects manifest → `gaps.json`; `agents/wrappers.py` emits instruction files.
6. (optional) external agent edits files per `gaps.json`; `verify/tiers.py` gates; manifest updated.
7. `report.py` renders coverage + completeness reconciliation.

### Development Workflow Integration
- **Dev:** `uv run strutsforge ...`; recipe module built via `./gradlew build` → local JAR.
- **Build/dist:** orchestrator → pipx/pip; recipe JAR → Maven Central/internal Artifactory.
- **CI:** `--no-ai` end-to-end on `tests/fixtures/sample-struts1-app/` + golden-diff + recipe `RewriteTest`s.

## Architecture Validation Results

### Coherence Validation ✅
**Decision Compatibility:** All decisions interlock without conflict. Python+Typer (orchestrator) drives JVM OpenRewrite (D1) via a single contained adapter; the SQLite manifest (D3) underpins resume (D9), coverage, and completeness; the split engine (D2) is reconciled by the manifest; versions are mutually compatible (Java 21 ↔ SB4 ↔ Tomcat 11 ↔ Jakarta EE 11 ↔ rewrite-spring boot4). No contradictory decisions found.
**Pattern Consistency:** §Patterns enums/conventions (status, artifactType, taglib prefixes, exit codes, commit format) are referenced consistently by D3/D4/D8/D9 and the structure.
**Structure Alignment:** Every component in the tree maps to a decision and a boundary; the four boundaries (polyglot, deterministic↔AI, state, Java/JSP split) are physically enforced by module location.

### Requirements Coverage Validation ✅
**Functional Requirements (13/13 supported):**
- FR-1,2 → inventory/ + SQLite manifest (resumable). FR-3,4 → engine/ + strutsforge-recipes (D1,D5).
- FR-5 → jsp/ (D2, JSP preserved). FR-6 → scaffolding/ (WAR+jasper+Jakarta JSTL).
- FR-7,8 → gaps/ + report (D3,D4, completeness invariant). FR-9,10 → verify/ tiers (D7).
- FR-11,12 → agents/ + ai_repair + --no-ai (D8,D9). FR-13 → cli.py.
**NFR Coverage:** Determinism (D1 contract + §Patterns 7 pinning + golden-diff) ✅ · Reviewability (D6 commit-per-cluster) ✅ · Portability/no-MCP (D8 files+CLI) ✅ · Performance (D9 cluster-incremental + resumable) ✅ · AI-safety (gap-fragments only + build gate) ✅ · Observability (SQLite + report) ✅.

### Implementation Readiness Validation ✅
**Decision Completeness:** 9 decisions documented with rationale, rejected alternatives, and verified versions/recipe ids. **Structure Completeness:** complete tree, every FR mapped, four boundaries defined. **Pattern Completeness:** 8 conflict categories closed with enums + examples + enforcement.

### Gap Analysis Results
**Critical gaps:** none (no blocker to starting implementation).
**Important gaps (scoped, not blocking):**
- Behavioral parity (R1): T3 characterization harness is *basic* in v1 → residual correctness risk; mitigated by T0–T2 (compile/boot/JSP-render) but not eliminated.
- Complex edge cases (DispatchAction multi-method, Validator framework, RequestProcessor, PlugIn): v1 *detects and routes to gaps* (AI/manual); deep auto-conversion is v2 per PRD §6.2.
**Nice-to-have gaps:**
- Moderne CLI LST-caching perf path (very large/multi-repo) → v2.
- JSP smoke-render target convention (which page T2 hits) → fix a scaffolder convention (index/known mapping).
- Carry-over PRD open questions (exact SB4 patch, schema-version policy detail, v1 idiom list) → detail-level, non-blocking.

### Validation Issues Addressed
The "build-green ≠ correct" risk surfaced in elicitation is addressed structurally by tiered verification (D7) and prefer-gap-over-guess (§Patterns 3); the completeness-vs-discovery limit is addressed by the UNCLASSIFIED catch-all + reconciliation check (Context Analysis).

### Architecture Completeness Checklist
**Requirements Analysis**
- [x] Project context thoroughly analyzed
- [x] Scale and complexity assessed
- [x] Technical constraints identified
- [x] Cross-cutting concerns mapped

**Architectural Decisions**
- [x] Critical decisions documented with versions
- [x] Technology stack fully specified
- [x] Integration patterns defined
- [x] Performance considerations addressed

**Implementation Patterns**
- [x] Naming conventions established
- [x] Structure patterns defined
- [x] Communication patterns specified
- [x] Process patterns documented

**Project Structure**
- [x] Complete directory structure defined
- [x] Component boundaries established
- [x] Integration points mapped
- [x] Requirements to structure mapping complete

### Architecture Readiness Assessment
**Overall Status:** READY FOR IMPLEMENTATION (all 16 items ✓; no critical gaps — deferred items are v2-scoped by the PRD, not blockers).
**Confidence Level:** High.
**Key Strengths:** deterministic-first hybrid with hard AI/deterministic boundary; portability without MCP; completeness made structurally verifiable; clean polyglot containment; correctly placed JSP engine (not forced into OpenRewrite).
**Areas for Future Enhancement:** full characterization auto-capture; v2 edge-case auto-conversion; Moderne CLI perf path; phased strangler mode.

### Implementation Handoff
**AI Agent Guidelines:** follow decisions D1–D9 exactly; use §Patterns enums/conventions verbatim; respect the four boundaries; CLI is source of truth; prefer-gap-over-guess; never mark resolved without a green verify.
**First Implementation Priority:** project init (orchestrator skeleton via `uv init strutsforge` + recipe-module fork of `moderneinc/rewrite-recipe-starter`), then the D1 engine adapter + D5 master recipe so the deterministic path runs headless end-to-end on the sample fixture.
