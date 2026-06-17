---
stepsCompleted: [1, 2, 3, 4]
status: complete
completedAt: '2026-06-13'
inputDocuments:
  - _bmad-output/planning-artifacts/prds/prd-struts-migration-2026-06-13/prd.md
  - _bmad-output/planning-artifacts/prds/prd-struts-migration-2026-06-13/addendum.md
  - _bmad-output/planning-artifacts/architecture.md
---

# StrutsForge - Epic Breakdown

## Overview

This document provides the complete epic and story breakdown for StrutsForge, decomposing the requirements from the PRD and Architecture decisions into implementable stories. (No UX Design document — StrutsForge is an engineer-operated CLI.)

## Requirements Inventory

### Functional Requirements

FR-1: Scan an input Struts 1 app and produce a complete, classified artifact inventory (struts-config.xml, validation.xml, tiles-defs.xml, web.xml, *.properties, *Action.java, *Form.java, *.jsp, .tag) recorded in the migration manifest with status `pending`; detect feature variants (DispatchAction, DynaActionForm, custom RequestProcessor, PlugIn) even when not auto-migratable.
FR-2: Process work in resumable, incremental Action-clusters (Action + its Form + forwards + JSPs); re-running resumes from manifest state without redoing completed artifacts.
FR-3: Apply the Jakarta (`javax`→`jakarta`) + Spring Boot 4.0 baseline migration deterministically (Java 21; Jakarta EE 11 / Servlet 6.1 / Tomcat 11), Jakarta-first then the Spring Boot upgrade, composed via a declarative recipe.
FR-4: Deterministically convert core Struts artifacts to Spring MVC — `struts-config.xml` mappings → `@Controller`+`@RequestMapping`; `Action.execute()` → handler method skeleton; ActionForm/DynaActionForm → command POJOs; static forwards → view names/`redirect:`/`forward:`; MessageResources → `MessageSource` — emitting per-artifact reviewable diffs with no collateral edits.
FR-5: Deterministically rewrite mapped Struts JSP taglibs to Spring form/JSTL equivalents and update taglib URIs to the Jakarta namespace, keeping files as JSP; unmappable constructs (logic:forward, nested:*, Validator JS, custom TLDs) are marked and emitted as gaps, never guessed.
FR-6: Generate a runnable, JSP-serving Spring Boot 4 WAR project (WAR packaging, `spring-boot-starter-web`, `tomcat-embed-jasper` for Tomcat 11, `jakarta.servlet.jsp.jstl`, `SpringBootServletInitializer`, JSPs under `src/main/webapp/WEB-INF/`, view prefix/suffix) that builds with `mvn package` on Java 21.
FR-7: Emit a typed `gaps.json` report — each entry with id, artifactType, sourceFile, lineRange, strutsSnippet, suggestedSpringTarget, instructions, status — upholding the completeness invariant (no artifact in a terminal state that is neither auto-migrated nor a tracked gap).
FR-8: Produce a coverage report (total artifacts, auto-migrated count/%, gap count by category, failed-verification items) — produced even with AI disabled.
FR-9: Gate every migration pass on a real build (`mvn compile`, plus `test` when tests exist); a gap is `resolved` only after the build passes, else returns to `failed`/`pending`; build failures are attributed to the causing artifacts/gaps.
FR-10: Provide a behavioral-parity (characterization) harness — capture legacy request→response fixtures and replay them against the migrated app (MockMvc-style); parity failures reported distinctly from compilation failures. (v1 basic.)
FR-11: Ship agent-neutral `SKILL.md` playbooks + thin per-agent wrappers (`AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`) so either GitHub Copilot or Claude Code can run the gap-closing loop using only shell + file read/write — no MCP.
FR-12: Provide a zero-AI fallback — `run --no-ai` (or no agent present) completes inventory→deterministic passes→scaffold→gaps.json→build-verify→report with no AI call; gaps remain `pending`; honest coverage still reported.
FR-13: Provide a coherent CLI command surface — at minimum `scan`, `analyze`, `run`, `verify`, `report` (+ `doctor`), with `--no-ai` and an output-directory option; non-zero exit on failure; `--help` documents all commands; runs headless (CI) and on dev machines.

### NonFunctional Requirements

NFR-1: Determinism & reproducibility — the deterministic path produces byte-identical output for identical input (golden-diff verifiable); requires a hermetic, version-pinned toolchain (JDK 21, Maven, rewrite-maven-plugin, recipe artifacts, custom JAR); no network access in the deterministic path.
NFR-2: Reviewability — all changes emitted as per-artifact diffs/commits (commit-per-Action-cluster) with no collateral edits; humans can gate each step.
NFR-3: Portability — runs on standard dev machines and CI; the AI layer depends only on shell + filesystem (no MCP, no StrutsForge network service); works under Copilot, Claude Code, or no agent.
NFR-4: Large-codebase performance — 10k+ files handled via Action-cluster-incremental processing, resumable manifest, parse/LST caching; AI never receives whole-codebase dumps (only gap fragments).
NFR-5: AI-safety — only ambiguous gap-fragments exposed to an agent; build/test gate blocks non-compiling AI output from acceptance.
NFR-6: Observability/audit — every artifact status and every pass's build result recorded in the manifest/report.
NFR-7: Target runtime — Spring Boot 4.0.x / Java 21 / Jakarta EE 11 / Servlet 6.1 / Tomcat 11 / WAR packaging (Undertow not an option).
NFR-8: JSP preserved — the view layer remains JSP; only required taglib/namespace migration is performed.

### Additional Requirements

*(From Architecture decisions D1–D9, patterns, and structure.)*

- **STARTER TEMPLATES (→ Epic 1, Story 1):** (a) Python orchestrator init — `uv init strutsforge` + `uv add typer jinja2 pydantic lxml` + `uv add --dev pytest`, `strutsforge` console-script entry point; (b) recipe module — fork `moderneinc/rewrite-recipe-starter`, package `com.strutsforge.recipes`.
- Engine invocation (D1): orchestrator runs `mvn org.openrewrite.maven:rewrite-maven-plugin:run -Drewrite.recipeArtifactCoordinates=<jar> -Drewrite.activeRecipes=<master>` against the target (no target-pom modification); results consumed as structured JSON + exit codes (never stdout scraping); pinned versions.
- Split deterministic engine (D2): OpenRewrite handles Java/XML/properties; a Python JSP tag-mapping pass handles `.jsp`/`.tag` (OpenRewrite has no JSP LST). Both zero-AI; manifest reconciles both into one coverage number.
- State store (D3): SQLite single-file migration manifest (ACID, atomic writes, resume, coverage); `gaps.json` + report are read-only projections.
- Versioned schemas (D4): pydantic models for manifest + gaps.json with `schemaVersion`; JSON Schema exported; semver (breaking → major).
- Recipe composition (D5): one declarative master recipe `com.strutsforge.MigrateStruts1ToSpringBoot4` in `META-INF/rewrite/strutsforge.yml` composing JavaxMigrationToJakarta → UpgradeSpringBoot_4_0 → custom Struts recipes; each custom recipe has RewriteTest unit tests; ship a v1 starter recipe library.
- Transactional mutation (D6): operate on a git working copy; commit per Action-cluster; rollback via git on failed pass.
- Tiered verification (D7): `doctor` preflight (JDK21/Maven/git/python) → T0 compile → T1 boot smoke → T2 JSP smoke-render → T3 characterization replay (T0–T2 automated v1; T3 basic).
- Agent-portability layout (D8): emit AGENTS.md (canonical) + thin CLAUDE.md + .github/copilot-instructions.md referencing `.strutsforge/playbooks/*.SKILL.md`; CLI is source of truth; agents only edit named files; resolved only after green verify.
- Pipeline orchestration (D9): manifest-driven, idempotent, resumable stage runner; `--no-ai` runs all stages except ai-repair.
- Consistency rules (Patterns): fixed status state-machine + artifactType enum; standard JSP taglib prefixes (form/c/spring/fmt); fixed exit codes (0/1/2/3); commit message format `migrate(<cluster>): <artifact> → <target> [auto|ai|manual]`; structured JSON-lines logging; STRUTSFORGE-GAP markers; prefer-gap-over-guess.
- CI: `--no-ai` end-to-end on a sample fixture app + golden-diff + recipe RewriteTests (primary CI path); UNCLASSIFIED catch-all + discovery-reconciliation check for the completeness invariant.

### UX Design Requirements

_None — StrutsForge is a CLI tool with no graphical UI. (The migrated app's UI remains the original JSP, preserved unchanged in technology.)_

### FR Coverage Map

- FR-1: Epic 1 — scan/classify codebase into the migration manifest
- FR-2: Epic 1 — resumable, incremental Action-cluster processing
- FR-3: Epic 1 — Jakarta + Spring Boot 4 baseline deterministic migration
- FR-4: Epic 1 — convert core Struts artifacts to Spring MVC
- FR-5: Epic 2 — deterministic JSP taglib rewrite (JSP preserved)
- FR-6: Epic 1 — generate JSP-serving Spring Boot 4 WAR project
- FR-7: Epic 3 — typed gaps.json + completeness invariant
- FR-8: Epic 3 — coverage report
- FR-9: Epic 1 (compile tier) → Epic 2 (boot + JSP-render tiers) → Epic 5 (full/characterization)
- FR-10: Epic 5 — behavioral-parity (characterization) harness
- FR-11: Epic 4 — agent-portable playbooks + wrappers (Copilot + Claude Code, no MCP)
- FR-12: Epic 1 — zero-AI fallback (deterministic core)
- FR-13: Epic 1 — coherent CLI command surface

## Epic List

### Epic 1: Foundation & Deterministic Java Migration
Run StrutsForge on a Struts 1 app and get a compiling Spring Boot 4 WAR with the Java + config layer migrated — fully deterministic, no AI. Establishes the project foundations (orchestrator + recipe-module starters), CLI + `doctor`, inventory/classification + SQLite manifest + resume, the OpenRewrite engine adapter, custom recipes + declarative master recipe, the SB4 WAR scaffold, git transactional mutation, and compile-tier verification.
**FRs covered:** FR-1, FR-2, FR-3, FR-4, FR-6, FR-9 (compile tier), FR-12, FR-13

### Epic 2: JSP View Migration (JSP preserved)
The migrated app's JSP views render correctly — Struts taglibs rewritten to Spring form/JSTL equivalents with Jakarta namespaces, files stay JSP. Adds the Python JSP engine (tag-mapping table, namespace rewrite, JSP gap-marking) and the boot + JSP-smoke-render verification tiers.
**FRs covered:** FR-5, FR-9 (boot + JSP-render tiers)

### Epic 3: Completeness — Gaps, Reporting & Coverage Guarantee
Proof that nothing was silently dropped — a typed `gaps.json` plus a coverage report, with the completeness invariant enforced. Adds the gap exporter + versioned schemas, the UNCLASSIFIED catch-all + discovery-reconciliation check, and the coverage report.
**FRs covered:** FR-7, FR-8

### Epic 4: Agent-Portable Gap Closing (Copilot + Claude Code)
Close the remaining gaps using either GitHub Copilot or Claude Code, guided by playbooks over a files+CLI loop — no MCP. Adds the `SKILL.md` playbooks + thin agent wrappers, the ai-repair stage, the gap-closing loop, and dual-agent validation.
**FRs covered:** FR-11

### Epic 5: Behavioral Parity & Verification Hardening
Trust that the migration is behaviorally correct, not just compiling — characterization tests + full tiered verification + golden-diff CI. Adds the T3 characterization harness, full verify-tier integration, and the golden-diff + recipe-test CI pipeline.
**FRs covered:** FR-10, FR-9 (full)

## Epic 1: Foundation & Deterministic Java Migration

Run StrutsForge on a Struts 1 app and get a compiling Spring Boot 4 WAR with the Java + config layer migrated — fully deterministic, no AI.

### Story 1.1: Project & CLI skeleton (starter init)

As a StrutsForge developer,
I want the orchestrator and recipe-module projects scaffolded with a working CLI skeleton,
So that there is an installable `strutsforge` command to build every later capability on.

**Acceptance Criteria:**

**Given** a clean repo
**When** the orchestrator is initialized (`uv init strutsforge`, deps `typer jinja2 pydantic lxml`, dev dep `pytest`)
**Then** a `strutsforge` console-script entry point exists and `strutsforge --help` lists stub subcommands `scan`, `analyze`, `run`, `verify`, `report`, `doctor`
**And** the recipe module exists as a fork of `moderneinc/rewrite-recipe-starter` with package `com.strutsforge.recipes` and `./gradlew build` produces a recipe JAR
**And** the structured JSON-lines logger and the fixed exit-code convention (0/1/2/3) are in place; unknown commands exit `3`.

### Story 1.2: Environment preflight (`doctor`)

As a migration engineer,
I want `strutsforge doctor` to verify my toolchain,
So that runs fail fast with a clear message instead of deep in a subprocess.

**Acceptance Criteria:**

**Given** a machine that may lack required tools
**When** I run `strutsforge doctor`
**Then** it checks JDK 21, Maven, git, and the Python runtime and reports each as present/absent with detected versions
**And** it exits `0` when all present and `2` (toolchain/environment error) when any required tool is missing, naming the missing tool.

### Story 1.3: Codebase inventory, classification & SQLite manifest

As a migration engineer,
I want StrutsForge to scan my Struts 1 app and record every artifact,
So that nothing is missed and progress can be tracked. (FR-1)

**Acceptance Criteria:**

**Given** a Struts 1 app directory
**When** I run `strutsforge scan ./app`
**Then** struts-config.xml, validation.xml, tiles-defs.xml, web.xml, *.properties, *Action.java, *Form.java, *.jsp and .tag files are discovered (including JSP includes) and classified into the artifactType enum, with anything unrecognized classified `UNCLASSIFIED`
**And** every artifact is persisted to a SQLite migration manifest with status `pending` and detected feature variants (DispatchAction, DynaActionForm, RequestProcessor, PlugIn) flagged
**And** a human-readable inventory summary (counts by type) is printed; manifest writes are atomic.

### Story 1.4: Action-cluster planning & resumable runs

As a migration engineer,
I want work organized into resumable Action-clusters,
So that large apps migrate in reviewable units and interrupted runs resume. (FR-2)

**Acceptance Criteria:**

**Given** a populated manifest
**When** the plan stage runs
**Then** artifacts are grouped into Action-clusters (Action + its Form + forwards + JSPs) recorded in the manifest
**And** re-running after an interruption resumes from manifest state without reprocessing artifacts already in a terminal state
**And** clusters and their statuses can be listed.

### Story 1.5: OpenRewrite engine adapter + Jakarta/Spring Boot 4 baseline

As a migration engineer,
I want the deterministic Jakarta + Spring Boot 4 baseline migration applied,
So that the codebase moves to the jakarta namespace and SB4 with no AI. (FR-3, D1)

**Acceptance Criteria:**

**Given** a target project and the recipe JAR
**When** the engine adapter runs `mvn org.openrewrite.maven:rewrite-maven-plugin:run` with `-Drewrite.recipeArtifactCoordinates=<jar>` and the master active recipe
**Then** the declarative master recipe composes `JavaxMigrationToJakarta` → `UpgradeSpringBoot_4_0` (Jakarta first) and applies them without modifying the target pom for invocation
**And** the adapter consumes a structured JSON result + Maven exit code (no stdout scraping) and records success/failure per artifact in the manifest
**And** all tool/recipe versions are read from the pinned config; no network access occurs beyond Maven dependency resolution.

### Story 1.6: Custom recipe — Action → Controller + config routing

As a migration engineer,
I want Struts Actions and their config routing converted to Spring controllers,
So that request handling runs on Spring MVC. (FR-4)

**Acceptance Criteria:**

**Given** `*Action.java` classes and `struts-config.xml` mappings
**When** the `StrutsActionToController` + `StrutsConfigToRouting` recipes run
**Then** each Action becomes a `@Controller` (suffix `Action`→`Controller`, package `.action`→`.controller`) with `@RequestMapping`/`@GetMapping`/`@PostMapping` per mapping and one handler method per mapping (method name from path/parameter)
**And** ambiguous cases (DispatchAction multi-method, computed forwards) are left untransformed and recorded as gaps (prefer-gap-over-guess), never speculatively changed
**And** each recipe ships a passing `RewriteTest` before/after unit test; diffs are per-artifact with no collateral edits.

### Story 1.7: Custom recipe — ActionForm → POJO, forwards & message resources

As a migration engineer,
I want forms, forwards, and messages converted,
So that the controller layer has its supporting Spring artifacts. (FR-4)

**Acceptance Criteria:**

**Given** ActionForm/DynaActionForm classes, static forwards, and MessageResources
**When** the `ActionFormToPojo` recipe and supporting transforms run
**Then** ActionForm → command POJO (DynaActionForm generated from `<form-property>` defs), bound as `@ModelAttribute("xForm")`; static `ActionForward` → view name / `redirect:` / `forward:`; MessageResources keys → `messages.properties` via `MessageSource`
**And** simple Struts Validator field rules (`required`, `mask`, `minlength`/`maxlength`, `range`, type) are converted to JSR-380 annotations on the form POJO; complex/declarative rules (custom validators, multi-field, Validator JS) and the `validation.xml`/`validator-rules.xml` wiring are recorded as VALIDATION gaps (closed via the migrate-validation-gaps playbook, Story 4.4), not silently dropped
**And** end-to-end verification asserts that when the source app contains a MessageResources bundle (`*.properties` under a resources package), the migrated output contains a non-empty `messages.properties` AND a `MessageSource` bean — the run fails loud if the bundle is present in source but absent in output (closes the i18n conformance gap where `MessageResourcesToSource` passed unit tests but emitted nothing on complex-struts1-app)
**And** each recipe ships a passing `RewriteTest`.

### Story 1.8: Spring Boot 4 WAR scaffolding (JSP-ready)

As a migration engineer,
I want a runnable Spring Boot 4 WAR project generated,
So that the migrated code actually builds and can serve JSPs. (FR-6)

**Acceptance Criteria:**

**Given** a migration run
**When** the scaffold stage runs
**Then** a WAR-packaged SB4 project is generated via Jinja2 templates with `spring-boot-starter-web`, `tomcat-embed-jasper` (Tomcat 11), `jakarta.servlet.jsp.jstl`, a `SpringBootServletInitializer` main class, JSPs under `src/main/webapp/WEB-INF/`, and configured view prefix/suffix
**And** the generated `pom.xml` builds with `mvn package` on Java 21
**And** a known smoke endpoint is included for later verification tiers.

### Story 1.9: Transactional mutation + compile-verify + end-to-end `run --no-ai`

As a migration engineer,
I want the whole deterministic pipeline to run end-to-end and be gated by a real build,
So that I get a compiling SB4 WAR with reviewable history and no AI. (FR-9 compile, FR-12, FR-13, D6)

**Acceptance Criteria:**

**Given** a Struts 1 app
**When** I run `strutsforge run ./app --no-ai`
**Then** the pipeline executes inventory → plan → openrewrite-transform → scaffold on a git working copy, committing per Action-cluster with message `migrate(<cluster>): <artifact> → <target> [auto]`
**And** `strutsforge verify` runs `mvn compile` as the gate; on failure the offending artifacts/gaps are identified and the run exits `1`
**And** no AI call is made and the run completes with a manifest reflecting auto-migrated and pending artifacts.

### Story 1.19: i18n migration coverage assertion in verify gate

As a migration engineer,
I want the verify gate to fail when a source MessageResources bundle has no counterpart in the output,
So that the deterministic i18n promise is actually enforced, not just unit-tested. (FR-4, FR-9)

**Acceptance Criteria:**

**Given** a source app whose inventory contains ≥1 MESSAGE artifact (MessageResources bundle)
**When** `strutsforge verify` runs
**Then** it asserts the output project has a non-empty `messages.properties` whose key set is a superset of the source bundle keys, AND a registered `MessageSource` bean
**And** on any missing key or missing bean the gate exits `1` (`GAPS_OR_VERIFY_FAILED`) with the offending MESSAGE gap id(s) listed — never masked-green
**And** a `RewriteTest` plus an integration fixture (source bundle → asserted output) ship with it.

_Sequenced after Story 1.16 (gap-count gate). Triggered by the source-vs-output coverage investigation (2026-06-14): the 32-key bundle on complex-struts1-app produced no `messages.properties`/`MessageSource` and nothing caught it._

## Epic 2: JSP View Migration (JSP preserved)

The migrated app's JSP views render correctly — Struts taglibs rewritten to Spring/JSTL with Jakarta namespaces, files stay JSP.

### Story 2.1: JSP tag-mapping engine & Jakarta namespace rewrite

As a migration engineer,
I want a deterministic JSP transformer with the tag-mapping table,
So that Struts taglibs and namespaces are converted without touching Java. (FR-5, D2)

**Acceptance Criteria:**

**Given** JSP files with Struts taglib declarations
**When** the JSP transform stage runs
**Then** Struts taglib declarations are replaced with Spring form + JSTL declarations using the standard prefixes (`form`/`c`/`spring`/`fmt`) and `javax` JSP/JSTL URIs are rewritten to the Jakarta namespace
**And** files remain `.jsp` (no conversion to another view technology)
**And** the tag-mapping table is the single source of truth and is covered by unit tests.

### Story 2.2: Struts tag transforms & gap-marking

As a migration engineer,
I want mapped Struts tags rewritten and unmappable ones flagged,
So that the view migrates as far as is safely possible. (FR-5)

**Acceptance Criteria:**

**Given** JSPs using `html:*`, `bean:*`, `logic:*` tags
**When** the transformer runs
**Then** mapped tags are converted per the table (`html:form`→`form:form modelAttribute`, `html:text`→`form:input`, `logic:iterate`→`c:forEach`, `logic:equal/present/empty`→`c:if`/`c:choose`, `bean:write`→`c:out`, `bean:message`→`spring:message`, `html:errors`→`form:errors`)
**And** unmappable constructs (`logic:forward`/`redirect`, `nested:*`, Validator JS, custom TLDs) are left in place wrapped with a `<%-- STRUTSFORGE-GAP:<id> --%>` marker and recorded as gaps — never deleted or guessed.

### Story 2.3: Boot-smoke + JSP-render verification tiers

As a migration engineer,
I want the migrated app to boot and actually render a JSP,
So that runtime Jakarta-JSTL/TLD failures are caught, not just compile errors. (FR-9 boot/JSP tiers, D7)

**Acceptance Criteria:**

**Given** a scaffolded, migrated project
**When** `strutsforge verify` runs tiers T1 and T2
**Then** T1 boots the app and confirms it starts; T2 requests a migrated JSP page and asserts HTTP 200 with no JSP/EL/translation error
**And** a render/boot failure is reported distinctly from a compile failure and attributed to the relevant JSP artifact.

## Epic 3: Completeness — Gaps, Reporting & Coverage Guarantee

Proof that nothing was silently dropped — a typed `gaps.json` plus a coverage report, with the completeness invariant enforced.

### Story 3.1: Versioned gaps.json exporter

As a migration engineer,
I want a typed gap report,
So that everything not auto-migrated is captured with enough context to resolve. (FR-7, D4)

**Acceptance Criteria:**

**Given** a manifest containing gaps from the Java and JSP passes
**When** the gap-report stage runs
**Then** `gaps.json` is written from pydantic models with a root `schemaVersion`, each entry having `{id (GAP-<TYPE>-<NNNN>), artifactType, sourceFile, lineRange, strutsSnippet, suggestedSpringTarget, instructions, status, attempts}`
**And** a JSON Schema is exported for external validation and every write is schema-validated; status values are restricted to the closed state-machine set.

### Story 3.2: Completeness invariant — catch-all & reconciliation

As a migration engineer,
I want a guarantee that no artifact is silently dropped,
So that "all cases covered" is verifiable. (FR-7)

**Acceptance Criteria:**

**Given** a completed run
**When** the completeness check executes
**Then** every artifact is in a terminal state that is either `auto-migrated` or a tracked gap; any otherwise-unhandled artifact is classified `UNCLASSIFIED` and emitted as a gap
**And** a reconciliation check asserts files-scanned ≡ artifacts-classified + explicitly-ignored, failing the run if they diverge.

### Story 3.3: Coverage report

As a migration engineer,
I want a coverage report,
So that I can see auto-coverage and where manual work remains. (FR-8)

**Acceptance Criteria:**

**Given** a completed run (with or without AI)
**When** `strutsforge report` runs
**Then** it renders total artifacts, auto-migrated count and percentage, gap counts by category, and failed-verification items
**And** the report enumerates every SOURCE artifact and flags any with no output counterpart (source→output coverage, not just output-residue), grouped by artifactType, so an un-migrated artifact that leaves no residue is still surfaced
**And** the report is produced even with AI disabled and includes a manual/runtime audit checklist for non-statically-discoverable risks.

## Epic 4: Agent-Portable Gap Closing (Copilot + Claude Code)

Close the remaining gaps using either GitHub Copilot or Claude Code, guided by playbooks over a files+CLI loop — no MCP.

### Story 4.1: Playbook & agent-wrapper generation

As a migration engineer,
I want StrutsForge to emit agent instructions,
So that either Copilot or Claude Code can drive the gap-closing loop. (FR-11, D8)

**Acceptance Criteria:**

**Given** a project with a `gaps.json`
**When** the agent-layer codegen runs
**Then** it emits `.strutsforge/playbooks/migrate-struts-gaps.SKILL.md` plus a canonical `AGENTS.md` and thin `CLAUDE.md` and `.github/copilot-instructions.md` that reference the playbook
**And** the playbook instructs the agent to run `strutsforge analyze`, read `gaps.json`, edit only the files named in each gap, and run `strutsforge verify` — using only shell + file I/O, with no MCP.

### Story 4.2: AI-repair loop & status transitions

As a migration engineer,
I want the gap-closing loop enforced by the CLI,
So that agent edits are validated, not trusted. (FR-11, D8/D9)

**Acceptance Criteria:**

**Given** open gaps and a coding agent following the playbook
**When** the agent applies a gap's instructions and runs `strutsforge verify`
**Then** a gap moves to `resolved` only after the build passes, otherwise it returns to `failed`/`gap-open` with notes; attempts are counted
**And** edits outside a gap's `sourceFile`/`lineRange` are flagged as out-of-scope; the CLI remains the source of truth for state.

### Story 4.3: Dual-agent validation

As a migration engineer,
I want the loop proven on both supported agents,
So that portability is real, not assumed. (FR-11, NFR-3)

**Acceptance Criteria:**

**Given** the sample fixture app with known gaps
**When** the gap-closing loop is run under GitHub Copilot and separately under Claude Code
**Then** both complete the loop and reach the same resolved/failed outcomes using only the generated playbook + files + CLI
**And** no MCP server or StrutsForge network service is required in either run.

### Story 4.4: Gap-closing playbooks for VALIDATION and TILES (+ i18n fallback)

As a migration engineer,
I want SKILL.md playbooks that let Copilot or Claude Code close VALIDATION, TILES, and (when the deterministic recipe can't fire) MESSAGE gaps over the files+CLI loop,
So that every gap type the engine detects has a defined closer — no artifact class is silently deferred forever. (FR-11, FR-7)

**Acceptance Criteria:**

**Given** open gaps of type VALIDATION, TILES, or MESSAGE in `gaps.json`
**When** the playbook generator runs
**Then** `.strutsforge/playbooks/` gains `migrate-validation-gaps.SKILL.md`, `migrate-tiles-gaps.SKILL.md`, and `migrate-message-gaps.SKILL.md`, each scoped to its artifactType, prefer-gap-over-guess, editing only named files, and marking `resolved` ONLY after a green `strutsforge verify` (per architecture D8 / §6 rules)
**And** the VALIDATION playbook targets JSR-380 annotations on form POJOs (architecture §1); the TILES playbook targets a Spring layout (JSP include/fragment) composition; the MESSAGE playbook ports the bundle + `MessageSource`
**And** behavior is identical under GitHub Copilot and Claude Code (no MCP); dual-agent validation (Story 4.3) covers at least one VALIDATION and one TILES fixture.

_Triggered by the source-vs-output coverage investigation (2026-06-14): VALIDATION and TILES were detected but had no closer; MESSAGE needs an AI fallback when the deterministic recipe cannot fire._

## Epic 5: Behavioral Parity & Verification Hardening

Trust that the migration is behaviorally correct, not just compiling — characterization tests + full tiered verification + golden-diff CI.

### Story 5.1: Characterization fixture capture & replay

As a migration engineer,
I want to replay legacy request/response fixtures against the migrated app,
So that behavioral drift the compiler can't see is caught. (FR-10, D7 T3)

**Acceptance Criteria:**

**Given** captured fixtures (URL, params, expected forward/rendered output)
**When** the characterization tier runs
**Then** each fixture is replayed against the migrated controllers via a MockMvc-style harness and pass/fail recorded
**And** parity failures are reported distinctly from compile and boot/render failures.

### Story 5.2: Full tiered-verification integration & failure attribution

As a migration engineer,
I want `verify` to run the full tier ladder with clear attribution,
So that I know exactly what failed and why. (FR-9 full, D7)

**Acceptance Criteria:**

**Given** a migrated project
**When** `strutsforge verify` runs
**Then** it executes doctor preflight → T0 compile → T1 boot → T2 JSP render → T3 characterization in order, stopping/reporting per tier
**And** each failure is attributed to the causing artifact/gap and surfaced in the manifest and report.

### Story 5.3: Golden-diff & recipe-test CI pipeline

As a StrutsForge developer,
I want CI to guarantee determinism and recipe correctness,
So that the deterministic contract cannot silently rot. (NFR-1)

**Acceptance Criteria:**

**Given** the repo and a sample fixture app
**When** CI runs
**Then** it executes `strutsforge run --no-ai` end-to-end on the fixture as the primary path, asserts byte-identical output across two runs (golden-diff), and runs all recipe `RewriteTest`s
**And** the pipeline fails if output is non-deterministic, any recipe test fails, or the completeness reconciliation fails.
