---
title: StrutsForge
status: final
created: 2026-06-13
updated: 2026-06-13
---

# PRD: StrutsForge
*Working title — confirm.*

## 0. Document Purpose

This PRD defines **StrutsForge**, an internal command-line tool that migrates legacy **Struts 1** Java web applications to the **latest Spring Boot (4.0)** while **preserving JSP** as the view layer. It is written for the engineering team building the tool and the migration engineers who will operate it. It is structured Glossary-first, with features grouped and Functional Requirements (FR-N) nested under them, cross-cutting NFRs in their own section, and assumptions tagged inline (`[ASSUMPTION]`) and indexed in §9. It builds directly on the technical research at `_bmad-output/planning-artifacts/research/technical-struts-1-to-spring-boot-migration-cli-research-2026-06-13.md` (verified tooling, recipe set, JSP tag-mapping table, feature coverage matrix, roadmap) and does not duplicate it — that document is the architecture-input reference. **Two decisions in this PRD supersede the research baseline:** the target is **Spring Boot 4.0 / Java 21** (research assumed 3.5/17) and the orchestrator host is **Node/Python** (research assumed JVM/Picocli); where the two disagree, this PRD wins. Deep mechanism (recipe internals, schemas, rejected alternatives) lives in `addendum.md`.

## 1. Vision

Thousands of enterprises still run business-critical applications on Struts 1, a framework that has been **end-of-life since 2013** with no security patches. The risk is no longer abstract: in 2026, cyber-insurers are treating unsupported Java frameworks as uninsurable, imposing 40–60% premium increases or outright non-renewal. The standard remedy — rewrite onto Spring Boot — is mechanically enormous and, done by hand, slow and error-prone.

StrutsForge turns that migration into a **repeatable, auditable, mostly-automated pipeline**. It ingests a Struts 1 codebase and emits a compiling **Spring Boot 4 WAR** project, converting Actions, forms, validation, configuration, and JSP taglibs through a **hybrid engine**: deterministic OpenRewrite recipes do the high-volume, type-safe structural work; an optional AI layer closes the ambiguous long tail. Critically, it **keeps JSP as the UI** (no rewrite to Thymeleaf/SPA), so teams don't retrain or re-test their entire front end.

What makes StrutsForge viable where generic tools fail is its operating model: the deterministic engine runs with **zero AI dependency**, and the AI assistance is **agent-portable** — driven by plain-Markdown playbooks and a files+CLI handoff that work identically under **GitHub Copilot, Claude Code, or no agent at all**, with **no MCP** required. Completeness is a contract, not a hope: every Struts artifact is either auto-migrated or recorded as a tracked gap — nothing is silently dropped.

## 2. Target User

### 2.1 Jobs To Be Done

- **Migration engineer (primary):** "Convert this Struts 1 app to a supported Spring Boot stack with the least manual rework, while I keep control and can review every change."
- **Migration engineer:** "Show me exactly what was converted automatically and what still needs my attention — I must be able to prove nothing was missed."
- **Engineering lead:** "De-risk an unsupported, increasingly-uninsurable framework on a predictable, repeatable basis across many apps."
- **Engineer on a constrained machine:** "Run the whole thing where I only have GitHub Copilot (no Claude Code, no MCP) — or in CI with no AI at all."
- **Tool-building team:** "Encode each Struts idiom once as a reusable recipe so every future app migrates with less effort."

### 2.2 Non-Users (v1)

- Teams wanting to **replace JSP** with a modern front end (explicitly out of scope — JSP is preserved).
- **Struts 2 / JSF / Spring MVC (pre-Boot)** source apps (v1 targets Struts 1 only).
- Non-technical stakeholders — StrutsForge is an engineer-operated CLI, not a managed service or GUI.

### 2.3 Key User Journeys

*Single operator role; journeys kept light per internal-tooling scope.*

- **UJ-1. Maya migrates an app under Copilot (no MCP).** Maya, a migration engineer on a corporate laptop with only GitHub Copilot available, runs `strutsforge run ./legacy-app`. The deterministic pipeline converts the bulk of the app and produces a Spring Boot 4 WAR project plus a `gaps.json` and a coverage report. Copilot, following the bundled `SKILL.md` playbook, walks each gap — editing the indicated files and re-running `strutsforge verify` until the build is green. **Climax:** the migrated app compiles and boots, serving the original JSP pages. **Resolution:** Maya reviews per-artifact diffs and a report showing 78% auto-coverage with every remaining item tracked. **Edge case:** a gap fails verification twice → it stays `failed` with notes for manual handling, and the run still completes with an honest coverage number.

- **UJ-2. The team runs StrutsForge headless in CI.** A pipeline runs `strutsforge run ./app --no-ai` on every candidate app. The deterministic engine + `mvn verify` produce a repeatable, reviewable conversion and a coverage report as a build artifact — zero AI involved — so leads can triage migration effort across a portfolio. **Resolution:** each app gets a PR of per-artifact commits plus a gap list.

## 3. Glossary

- **Struts 1 app** — the input: a Java web application using the Apache Struts 1.x framework (`ActionServlet`, `struts-config.xml`, `Action`/`ActionForm` classes, JSP views with Struts taglibs).
- **Artifact** — a single migratable unit of the input: an Action, ActionForm, config mapping, validation rule, message bundle, JSP, etc.
- **Action-cluster** — a cohesive group of related artifacts processed together: an Action plus its ActionForm, forwards, and the JSPs it renders.
- **Deterministic pass** — transformation performed by rule/recipe engines (OpenRewrite) with no AI; reproducible and type-safe.
- **Recipe** — a deterministic OpenRewrite transformation program (stock or custom-authored) that participates in the migration pipeline.
- **AI gap-closing** — optional resolution of un-auto-mappable fragments by an AI coding agent following a playbook.
- **Gap** — an artifact (or fragment) the deterministic pass could not safely convert; recorded as a typed entry in `gaps.json`.
- **`gaps.json`** — the structured handoff file listing all gaps with context and instructions; the contract between deterministic and AI stages.
- **Migration manifest** — the persisted inventory of every artifact, its classification, target mapping, and status (`pending`/`auto-migrated`/`gap`/`resolved`/`failed`); drives resume and the coverage audit.
- **Coverage** — proportion of artifacts auto-migrated vs. total; the completeness metric. "All cases covered" = every artifact is auto-migrated **or** a tracked gap.
- **Playbook** — a `SKILL.md` file: agent-neutral Markdown instructions telling an AI agent how to close gaps using the CLI and files.
- **Agent** — an AI coding assistant that can run shell commands and edit files (GitHub Copilot or Claude Code).
- **Jakarta namespace** — the `jakarta.*` package namespace required by Spring Boot 4 / Jakarta EE 11 (replacing `javax.*`).
- **Build-verify** — running the generated project's Maven build (`compile`/`test`) as the acceptance gate for a migration pass.
- **Characterization test** — a captured legacy request→response fixture replayed against the migrated app to check behavioral parity.

## 4. Features

### 4.1 Codebase Inventory & Classification

**Description:** StrutsForge scans an input Struts 1 app and builds a complete inventory of every migratable artifact, classifying each by type and recording it in the migration manifest. This is the foundation of the "nothing silently dropped" guarantee. Realizes UJ-1, UJ-2. Uses Glossary terms exactly.

#### FR-1: Scan and classify the input codebase

A migration engineer can point StrutsForge at a Struts 1 app directory and receive a complete classified inventory of artifacts. Realizes UJ-1.

**Consequences (testable):**
- Parses `struts-config.xml` (action mappings, form-beans, forwards, global-forwards, plug-ins), `validation.xml`, `tiles-defs.xml`, `web.xml`, `*.properties` message bundles, `*Action.java`, `*Form.java`, and `*.jsp`.
- Every discovered artifact is written to the migration manifest with a type and initial status `pending`.
- Detects and records Struts feature variants present (e.g. `DispatchAction`, `DynaActionForm`, custom `RequestProcessor`, `PlugIn`) even when v1 cannot auto-migrate them.
- Produces a machine-readable manifest and a human-readable inventory summary (counts by type).

#### FR-2: Resumable, incremental processing unit

The system processes work in Action-clusters so large apps migrate in reviewable units and runs are resumable. Realizes UJ-2.

**Consequences (testable):**
- Re-running after interruption resumes from manifest status without re-doing completed artifacts.
- Artifacts can be grouped and reported per Action-cluster.

### 4.2 Deterministic Migration Pipeline (Java)

**Description:** The core engine converts Struts 1 Java artifacts to Spring Boot 4 equivalents using composed OpenRewrite recipes (stock Jakarta + Spring Boot 4 recipes plus custom Struts recipes), with no AI involved. Realizes UJ-1, UJ-2.

#### FR-3: Apply Jakarta + Spring Boot 4 baseline migration

The system migrates the codebase to the `jakarta.*` namespace and Spring Boot 4 baseline deterministically. Realizes UJ-2.

**Consequences (testable):**
- `javax.*` → `jakarta.*` namespace migration is applied before the Spring Boot upgrade.
- Output targets **Spring Boot 4.0.x on Java 21** (Jakarta EE 11, Servlet 6.1, Tomcat 11). `[ASSUMPTION: target is Spring Boot 4.0.x latest patch and Java 21; Undertow is not an option (removed in SB4 and never supported JSP).]`
- The upgrade composes the stock `UpgradeSpringBoot_4_0` recipe (which chains all prior Boot upgrades) after the Jakarta namespace migration; only novel Struts transforms are custom code.

#### FR-4: Convert core Struts artifacts to Spring MVC

The system converts Actions, ActionForms, forwards, configuration routing, and message resources to their Spring equivalents. Realizes UJ-1.

**Consequences (testable):**
- `struts-config.xml` action mappings → `@Controller` classes with `@RequestMapping`/`@GetMapping`/`@PostMapping`.
- `Action.execute()` → a controller handler method skeleton returning a view name.
- `ActionForm` and dynamic `DynaActionForm` form-beans → command POJOs (generated from `<form-property>` definitions where dynamic).
- Static `ActionForward`/`<forward>` → view names / `redirect:` / `forward:` prefixes.
- `MessageResources`/`*.properties` → Spring `MessageSource` (`messages.properties`).
- Per-artifact changes are emitted as reviewable diffs/commits with no collateral edits to unrelated code.

**Out of Scope (v1):**
- `DispatchAction`/`LookupDispatchAction` multi-method dispatch, Struts Validator framework rules, custom `RequestProcessor`, and Struts `PlugIn` lifecycle conversion are detected and routed to gaps (see §6.2), not auto-converted in v1.

### 4.3 JSP View Migration Pass

**Description:** StrutsForge rewrites Struts JSP taglibs to Spring form / JSTL equivalents and corrects the taglib namespace for Jakarta — **keeping the files as JSP**. The bulk is a deterministic tag-mapping table; constructs with no clean equivalent become gaps. Realizes UJ-1.

#### FR-5: Deterministically rewrite Struts JSP taglibs (JSP preserved)

The system converts mapped Struts tags to Spring/JSTL tags and updates taglib declarations to the Jakarta namespace, leaving JSP as the view technology. Realizes UJ-1.

**Consequences (testable):**
- `<html:form>`→`<form:form modelAttribute>`, `<html:text>`→`<form:input>`, and the full mapped tag set (form inputs, `bean:write`/`bean:message`, `logic:iterate`/`equal`/`present`/`empty`, `html:errors`) are converted per the research tag-mapping table.
- Struts taglib declarations are replaced with Spring form + JSTL declarations; `javax` JSP/JSTL taglib URIs are rewritten to `jakarta`.
- No JSP file is converted to a non-JSP technology.
- Tags with no safe deterministic mapping (`logic:forward`/`redirect`, `nested:*`, Validator JavaScript) are recorded as gaps, not guessed.

### 4.4 Spring Boot 4 Project Scaffolding (JSP-ready)

**Description:** StrutsForge generates a runnable Spring Boot 4 project pre-configured for the non-obvious requirements of serving JSP on Spring Boot 4 (Tomcat 11 / Servlet 6.1 / Jakarta EE 11). Realizes UJ-1, UJ-2.

#### FR-6: Generate a JSP-serving Spring Boot 4 WAR project

The system scaffolds a Spring Boot 4 project (Tomcat 11 / Servlet 6.1) that can actually serve the preserved JSPs. Realizes UJ-1.

**Consequences (testable):**
- Project is **WAR-packaged** (not fat-JAR), includes `spring-boot-starter-web`, `tomcat-embed-jasper` (Tomcat 11), and `jakarta.servlet.jsp.jstl`.
- Main application class extends `SpringBootServletInitializer`; JSPs are placed under `src/main/webapp/WEB-INF/`; view prefix/suffix configured.
- The generated `pom.xml` builds successfully with `mvn package` on Java 21.

### 4.5 Gap Detection, Manifest & Reporting

**Description:** Everything not auto-migrated becomes a typed, tracked gap; StrutsForge reports coverage and produces the handoff file for AI/manual resolution. This is the "all cases covered" mechanism. Realizes UJ-1, UJ-2.

#### FR-7: Emit a typed gap report

The system writes every un-auto-migrated fragment to `gaps.json` with enough context to resolve it. Realizes UJ-1.

**Consequences (testable):**
- Each gap entry includes: id, artifact type, source file, line range, the original Struts snippet, the suggested Spring target, resolution instructions, and status.
- No artifact is in a terminal state that is neither `auto-migrated` nor present in `gaps.json` (the completeness invariant).

#### FR-8: Produce a coverage report

The system reports auto-coverage and per-category status. Realizes UJ-2.

**Consequences (testable):**
- Report shows total artifacts, auto-migrated count/percentage, gap count by category, and failed-verification items.
- Report is produced even when AI is disabled.

### 4.6 Build-Verification Loop

**Description:** After each migration pass, StrutsForge runs the generated project's Maven build as the acceptance gate, feeding failures back into the gap/repair cycle. Realizes UJ-1, UJ-2.

#### FR-9: Gate every pass on a real build

The system compiles (and optionally tests) the generated project and uses the result as the acceptance gate. Realizes UJ-2.

**Consequences (testable):**
- `strutsforge verify` runs `mvn compile` (and `test` when tests exist) against the generated project.
- Compilation failures are surfaced and associated with the artifacts/gaps that caused them.
- A gap marked `resolved` only if the build passes after its change; otherwise it returns to `failed`/`pending`.

#### FR-10: Behavioral parity harness (characterization tests)

The system supports capturing legacy request→response fixtures and replaying them against the migrated app. `[ASSUMPTION: v1 ships a basic harness; comprehensive auto-capture of legacy traffic may be partial in v1.]`

**Consequences (testable):**
- Engineers can record fixtures (URL, params, expected forward/rendered output) and replay them via `MockMvc`-style tests against the migrated controllers.
- Parity failures are reported distinctly from compilation failures.

### 4.7 Agent-Portable AI Gap-Closing Layer (no MCP)

**Description:** The optional AI layer lets a coding agent close gaps by following bundled playbooks and driving the CLI through files and shell — identical under Copilot or Claude Code, with no MCP. Thin but functional in v1. Realizes UJ-1.

#### FR-11: Ship agent-neutral playbooks + wrappers

The system bundles `SKILL.md` playbooks and thin per-agent wrapper files so either supported agent can run the gap-closing loop. Realizes UJ-1.

**Consequences (testable):**
- A `SKILL.md` playbook instructs an agent to run `strutsforge analyze`, read `gaps.json`, apply each gap's instructions to the named file, and run `strutsforge verify`.
- Wrapper instruction files are generated for both agents (`CLAUDE.md` and `.github/copilot-instructions.md` / `AGENTS.md`) referencing the shared playbook.
- The loop uses only shell + file read/write — **no MCP server and no MCP dependency**.

#### FR-12: Zero-AI fallback

The system performs a complete deterministic migration and produces all outputs with AI disabled. Realizes UJ-2.

**Consequences (testable):**
- `strutsforge run --no-ai` (or running with no agent present) completes inventory → deterministic passes → scaffold → gaps.json → build-verify → report without any AI call.
- Gaps remain `pending` for later human/agent resolution; the run still reports honest coverage.

### 4.8 CLI Interface

**Description:** A single self-documenting CLI is the entire interface, runnable interactively or headless. Realizes UJ-1, UJ-2.

#### FR-13: Provide a coherent command surface

A user can drive the full migration through documented subcommands.

**Consequences (testable):**
- Provides at minimum: `scan` (inventory), `analyze` (deterministic passes + gaps), `run` (end-to-end), `verify` (build gate), `report` (coverage), with `--no-ai` and an output-directory option.
- Each command exits non-zero on failure and prints actionable messages; `--help` documents all commands.
- Runs headless (CI-friendly) and on developer machines with no interactive-only dependencies.
- The CLI is a **Node.js or Python orchestrator** (final choice in architecture) that invokes the deterministic engine — OpenRewrite — by shelling out to the **Maven rewrite plugin** as a subprocess; the orchestrator itself contains no AI and no MCP. `[ASSUMPTION: a JDK 21 + Maven toolchain is available on the machine for the OpenRewrite subprocess; the Node/Python orchestrator manages invocation.]`

## 5. Non-Goals (Explicit)

- **Not replacing JSP.** StrutsForge never converts JSP to Thymeleaf, React, or any other view technology.
- **Not a runtime/framework.** It is a one-shot migration tool, not a compatibility shim that keeps Struts running in production long-term (a phased coexistence mode is a v2 consideration, not the product's purpose).
- **Not multi-source.** v1 does not migrate Struts 2, JSF, or other frameworks.
- **Not an MCP-based tool.** No feature may depend on MCP.
- **Not a behavior re-designer.** It migrates existing behavior; it does not refactor business logic or redesign the UX.
- **Not a managed service / GUI.** No web console in v1.

## 6. MVP Scope

### 6.1 In Scope

- Codebase inventory & classification with a resumable manifest (§4.1).
- Deterministic Jakarta + Spring Boot 4.0 baseline migration (§4.2, FR-3).
- Deterministic conversion of core artifacts: Actions→Controllers, ActionForm/DynaActionForm→POJOs, static forwards, config routing, message resources (§4.2, FR-4).
- Deterministic JSP taglib rewrite with Jakarta namespace, JSP preserved (§4.3).
- JSP-ready Spring Boot 4 WAR scaffolding (§4.4).
- Typed `gaps.json`, coverage report, completeness invariant (§4.5).
- Build-verification loop with `mvn compile`; basic characterization-test harness (§4.6).
- Thin agent-portable AI gap-closing layer + **zero-AI fallback**, working under Copilot and Claude Code (§4.7).
- CLI (Node/Python orchestrator) with `scan`/`analyze`/`run`/`verify`/`report` and `--no-ai` (§4.8).
- **Starter recipe library** covering the most common Struts 1 idioms, shipped as a reusable OpenRewrite recipe JAR (the compounding IP). `[ASSUMPTION: the exact idiom list for the v1 starter set is finalized in architecture/build; it covers the core Action/Form/forward/config/message + the deterministic JSP tag set.]`

### 6.2 Out of Scope for MVP

- **AI-assisted conversion of complex edge cases** — `DispatchAction`/`LookupDispatchAction`, Struts **Validator framework** → Bean Validation, custom `RequestProcessor`, Struts `PlugIn` lifecycle. v1 *detects and tracks* these as gaps with instructions; deep auto-conversion is **v2**. `[NOTE FOR PM: these are the highest-value AI targets — prioritize for v2.]`
- **Phased / strangler-fig coexistence mode** (`--phased`) — v2.
- **Tiles** advanced layout auto-restructuring beyond basic include mapping — v2.
- **Comprehensive automatic legacy-traffic capture** for characterization tests — v1 harness is basic (FR-10).
- **Recipe-library breadth beyond the v1 starter set** — additional/rarer Struts idioms grow the library over time (the starter library itself is in scope, §6.1).
- Multi-framework sources, GUI, managed service — see Non-Goals.

## 7. Success Metrics

**Primary**
- **SM-1: Auto-coverage rate** — median % of artifacts auto-migrated (deterministic) across pilot apps. Target ≥ 70%. Validates FR-3, FR-4, FR-5.
- **SM-2: Build-green rate** — % of migrations whose generated project compiles after the deterministic pass (+ gap closure). Target: 100% compile-green at end of a completed run. Validates FR-6, FR-9.
- **SM-3: Completeness invariant** — % of artifacts that are either auto-migrated or a tracked gap. Target: 100% (zero untracked). Validates FR-1, FR-7.

**Secondary**
- **SM-4: Agent portability** — gap-closing loop completes successfully under both Copilot and Claude Code on the same fixture app. Target: pass on both. Validates FR-11, FR-12.
- **SM-5: Manual-review effort** — engineer hours per KLOC to finish a migration; should trend down as the recipe library grows. Validates FR-4, FR-5.

**Counter-metrics (do not optimize)**
- **SM-C1: Coverage honesty** — do **not** inflate SM-1 by marking ambiguous artifacts "auto-migrated." A higher gap count with correct conversions beats a higher coverage number with silent errors. Counterbalances SM-1.
- **SM-C2: Diff cleanliness** — do **not** chase coverage with broad, unreviewable edits. Per-artifact diffs must stay reviewable; collateral changes are a regression. Counterbalances SM-1/SM-5.

## 8. Why Now

Struts 1 has been EOL since 2013 with no security fixes, and in 2026 the cost of inaction changed shape: cyber-insurers now treat unsupported Java frameworks as uninsurable risks, with 40–60% premium hikes or non-renewal, while legacy systems carry ~3× the vulnerability surface. Simultaneously, the enabling technology matured — OpenRewrite's type-aware recipes make deterministic Java migration reliable, and agent coding tools (Copilot, Claude Code) standardized on plain-Markdown playbooks (`SKILL.md`/`AGENTS.md`) that make a portable AI layer possible without bespoke integration. The combination — sharp business pressure + mature deterministic + portable AI — is what makes StrutsForge timely and feasible now rather than a year ago.

## 9. Cross-Cutting NFRs

- **Determinism & reproducibility:** the deterministic pipeline must produce identical output for identical input; no run-to-run variance in the non-AI path.
- **Reviewability:** all changes emitted as per-artifact diffs/commits with no collateral edits; a human must be able to gate each step.
- **Portability:** runs on standard developer machines and CI; AI layer depends only on shell + filesystem (no MCP, no network service of StrutsForge's own).
- **Performance:** large codebases (10k+ files) handled via incremental Action-cluster processing and parse caching; the tool must not require loading the whole codebase into an AI context.
- **Safety of AI use:** only ambiguous gap-fragments are exposed to an AI agent, never whole-codebase dumps; build/test gate blocks non-compiling AI output from acceptance.
- **Observability:** every artifact's status and every pass's build result are recorded in the manifest/report for audit.

## 10. Constraints & Guardrails

*Hard constraints (from project memory; non-negotiable):*
- **JSP stays JSP.** View files remain JSP; only required taglib/namespace migration is performed.
- **Dual-agent support.** Must work under both GitHub Copilot and Claude Code via shared `SKILL.md` + thin wrappers.
- **No MCP.** No capability may depend on MCP being available.
- **Zero-AI deterministic core.** The deterministic engine must fully run and produce outputs with AI disabled.
- **Hybrid engine.** Deterministic-first; AI only for the ambiguous tail.
- **Target = Spring Boot 4.0.x, Java 21, Jakarta EE 11 (Servlet 6.1 / Tomcat 11), WAR packaging.**

## 11. Developer-Product Surface

- **Public surface = the CLI** (`scan`/`analyze`/`run`/`verify`/`report` + flags) and the generated artifacts (`gaps.json` schema, migration manifest schema, `SKILL.md` playbook contract). These are the stable contracts downstream automation and agents depend on. `[ASSUMPTION: schemas are versioned; breaking changes to gaps.json/manifest require a version bump.]`
- **Host language:** the orchestrator CLI is **Node.js or Python** (decided in architecture), shelling out to OpenRewrite via the Maven rewrite plugin. Custom recipes are still authored in **Java** and shipped as a recipe JAR — so the build team needs JVM/OpenRewrite skills even though the CLI is Node/Python.
- **Runtime/target policy:** the machine needs a **Node or Python runtime** (for the orchestrator) **plus a JDK 21 + Maven toolchain** (for the OpenRewrite subprocess and the generated build). Generated projects target **Spring Boot 4.0.x / Java 21 / Tomcat 11 (Jakarta EE 11)**.
- **Distribution:** the orchestrator as an npm/pip-installable CLI; custom OpenRewrite recipes packaged as a reusable JAR (recipes under `META-INF/rewrite/`) — the **v1 starter recipe library** — for CI reuse.

## 12. Integration & Dependencies

- **OpenRewrite** (`rewrite-migrate-java`, `rewrite-spring` incl. `boot4`) + custom recipe module — the deterministic engine, invoked by the Node/Python orchestrator via the Maven rewrite plugin (subprocess).
- **Maven + JDK 21** — runs the OpenRewrite recipes and builds the generated target project; the build is the verification channel.
- **Node.js or Python runtime** — hosts the orchestrator CLI.
- **Coding agents** — GitHub Copilot (primary, per target-machine constraint) and Claude Code; integrated via `SKILL.md`/`AGENTS.md`/`CLAUDE.md`/`.github/copilot-instructions.md`, shell, and files only.
- **No external network services** of StrutsForge's own; no MCP servers.

## 13. Risk and Mitigations

- **JSP fails to run on Spring Boot 4** (Jakarta EE 11/fat-jar pitfalls) → bake WAR + jasper (Tomcat 11) + Jakarta JSTL defaults; gate on the app building (FR-6, FR-9).
- **AI hallucinates business logic** → deterministic-first; build + characterization gates; per-artifact human review (FR-9, FR-10).
- **Silent loss of an edge-case feature** → completeness invariant: coverage matrix + `gaps.json` + manifest (FR-1, FR-7); SM-3/SM-C1.
- **Complex Struts idioms underestimated** (DispatchAction, Validator, RequestProcessor) → explicitly deferred to v2 as tracked gaps with instructions, not silently mis-converted (§6.2).
- **Copilot-only / no-MCP environment breaks the AI loop** → files+CLI handoff + zero-AI fallback (FR-11, FR-12); SM-4.
- **Large codebase performance** → Action-cluster incremental processing + resumable manifest (FR-2).

## 14. Open Questions

1. Exact Spring Boot 4.0.x patch (and managed Tomcat 11 / Hibernate 7 / Bean Validation 3.1 versions) to pin as the default target at build time.
2. **Node.js vs. Python** for the orchestrator CLI (host language resolved to Node/Python; the specific one is decided in architecture).
3. Depth of the v1 characterization-test harness — how much legacy-traffic capture is automated vs. manual fixture authoring?
4. Versioning policy specifics for `gaps.json` / manifest schemas.
5. Which Struts idioms make the **v1 starter recipe library** cut (the library is in scope; the exact idiom list is finalized in architecture/build).

*Resolved during PRD review (2026-06-13): host language → Node/Python (not JVM); target → Spring Boot 4.0.x + Java 21; starter recipe library → ship in v1.*

## 15. Assumptions Index

- §4.2 FR-3 — target is Spring Boot 4.0.x latest patch, Java 21; Undertow is not an option.
- §4.6 FR-10 — v1 ships a basic characterization harness; comprehensive auto-capture may be partial.
- §4.8 FR-13 — a JDK 21 + Maven toolchain is available alongside the Node/Python runtime for the OpenRewrite subprocess.
- §6.1 — the v1 starter recipe-library idiom list is finalized in architecture/build; covers core Action/Form/forward/config/message + the deterministic JSP tag set.
- §11 — gaps.json/manifest schemas are versioned; breaking changes require a version bump.
- §11 — orchestrator CLI is Node.js or Python (specific choice deferred to architecture); custom recipes authored in Java.
