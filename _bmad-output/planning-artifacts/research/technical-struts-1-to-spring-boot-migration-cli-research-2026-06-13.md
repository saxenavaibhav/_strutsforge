---
stepsCompleted: [1, 2, 3, 4, 5, 6]
status: complete
inputDocuments: []
workflowType: 'research'
lastStep: 1
research_type: 'technical'
research_topic: 'AI-assisted CLI tool for migrating Struts 1 applications to the latest Spring Boot (JSP preserved as the view layer; usable with both Claude Code and GitHub Copilot)'
research_goals: 'Design and build a CLI application that ingests a Struts 1 codebase and converts it to the latest Spring Boot, covering all migration cases (actions, forms, validation, configuration, tiles/JSP UI changes) while keeping JSP as the view technology, and that works with both Claude Code and GitHub Copilot coding agents.'
user_name: 'Vaibhav'
date: '2026-06-13'
web_research_enabled: true
source_verification: true
---

# Research Report: technical

**Date:** 2026-06-13
**Author:** Vaibhav
**Research Type:** technical

---

## Research Overview

This research supports building a **CLI application** that migrates legacy **Struts 1** Java web applications to the **latest Spring Boot (3.x / Jakarta EE 9+)** using a **hybrid engine** (deterministic AST/recipe passes + AI for ambiguous cases). **JSP is preserved** as the view technology, with only the minimum view-layer changes required for it to run on Spring Boot 3. The tool must be **agent-portable**, working under both **Claude Code** and **GitHub Copilot**.

---

## Technical Research Scope Confirmation

**Research Topic:** AI-assisted CLI tool for migrating Struts 1 applications to the latest Spring Boot (JSP preserved; usable with both Claude Code and GitHub Copilot)
**Research Goals:** Design and build a CLI that ingests a Struts 1 codebase and converts it to the latest Spring Boot, covering all migration cases (Actions, ActionForms, validation, configuration, Tiles/JSP UI, taglibs) while keeping JSP as the view technology, and that works with both Claude Code and GitHub Copilot.

**Confirmed Direction (user decisions, 2026-06-13):**

- **Engine model:** Hybrid — deterministic AST/recipe passes handle mechanical 1:1 conversions; AI handles ambiguous / business-logic cases.
- **Target version:** Spring Boot 3.x (Jakarta EE 9+) — includes `javax`→`jakarta` namespace migration and JSP-on-Spring-Boot-3 constraints.
- **JSP handling:** Preserve JSP files; migrate only what is required (Struts/Tiles/struts-html taglibs → JSTL/Spring form tags) with minimal UI disruption.

**Technical Research Scope:**

- Architecture Analysis - migration-tool design patterns (deterministic vs. AI-agent vs. hybrid), Struts 1 → Spring MVC mapping models
- Implementation Approaches - artifact-by-artifact conversion (Action→Controller, ActionForm→POJO, Validator→Bean Validation, Tiles/JSP, taglibs), JSP-on-SB3 namespace problem
- Technology Stack - latest Spring Boot + JSP/JSTL/Jakarta constraints, parsing tooling (OpenRewrite, JavaParser, XML), CLI frameworks
- Integration Patterns - driving both Claude Code and Copilot (agent-instruction files, AGENTS.md / copilot-instructions.md, MCP, slash commands), deterministic vs. LLM step orchestration
- Performance / Coverage - "all cases covered" guarantees: gap detection, validation, build-verification loops, large-codebase handling

**Research Methodology:**

- Current web data with rigorous source verification
- Multi-source validation for critical technical claims
- Confidence level framework for uncertain information
- Comprehensive technical coverage with architecture-specific insights

**Scope Confirmed:** 2026-06-13

---

## Technology Stack Analysis

> Confidence legend: **[H]** high (multiple corroborating sources / official docs), **[M]** medium (single authoritative source or strong consensus), **[L]** low (inference / sparse sourcing).

### Target Runtime: "Latest Spring Boot" + the JSP Reality

- **Spring Boot 3.5.x requires Java 17+ (compatible up to Java 25); embedded containers are Tomcat 10.1, Jetty 12, Undertow 2.3.** Tomcat 10.1 implements Jakarta EE 10 (Servlet 6.0, JSP 3.1); Tomcat 11 implements Jakarta EE 11 (Servlet 6.1, JSP 4.0). **[H]**
- **The single biggest UI constraint:** Spring Boot 3 runs on the **`jakarta.*`** namespace, not `javax.*`. Every JSP taglib/scriptlet import of `javax.servlet.jsp` must become `jakarta.servlet.jsp`, and JSTL moves to `jakarta.servlet.jsp.jstl`. **[H]**
- **JSP cannot run from the default fat JAR.** A JSP app on Spring Boot must be packaged as a **WAR** (or run with external Tomcat). Embedded Tomcat needs `tomcat-embed-jasper` + `jakarta.servlet.jsp.jstl` added explicitly; JSPs live under `src/main/webapp/WEB-INF/`. **[H]**
- **Known limitations to design around:** the default `/error` page cannot be a JSP (need custom error pages); **Undertow does not support JSP**; for WAR deploy the main class must extend `SpringBootServletInitializer` and override `configure()`. **[H]**
- _Source: [Spring Boot Tomcat compatibility / codeschnipsel](https://www.codeschnipsel.dev/blog/apache-tomcat-java-2026), [TheLinuxCode — Tomcat 2026](https://thelinuxcode.com/apache-tomcat-in-2026-the-web-tier-workhorse-for-java-servlets-jsp-and-spring/), [Baeldung — Spring Boot JSP](https://www.baeldung.com/spring-boot-jsp), [howtodoinjava — Serving JSP with Spring Boot 3](https://howtodoinjava.com/spring-boot/spring-boot-jsp-view-example/), [htr3n springboot3-web-war](https://github.com/htr3n/springboot3-web-war)_

**Implication for the tool:** the generated project must default to **WAR packaging + `tomcat-embed-jasper` + Jakarta JSTL**, and the JSP pass must rewrite the `javax`→`jakarta` taglib URIs. This is non-negotiable for "all cases covered."

### Deterministic Transformation Engine (the "deterministic" half of hybrid)

- **OpenRewrite (by Moderne)** is the dominant deterministic engine. It parses code into **Lossless Semantic Trees (LSTs)** — every node carries fully-qualified type info even across transitive deps, so it can find *every* reference to a type without false positives and emit output that "looks like a skilled engineer made it." Recipes are deterministic LST programs. **[H]**
- **Directly reusable recipes already exist:** `rewrite-migrate-java` (the `javax`→`jakarta` namespace migration, incl. `javax.servlet`→`jakarta.servlet`) and `rewrite-spring` (Spring Boot 2→3). Community guidance: **run the Jakarta migration first, then the Spring upgrade.** There is **no off-the-shelf Struts→Spring recipe** — that gap is exactly what this tool must fill with custom recipes. **[H]**
- **JavaParser** is the lighter alternative: classic AST + visitor pattern, no cross-file type attribution, no recipe ecosystem. Good for quick structural reads; weaker for safe whole-codebase refactors. **[H]**
- _Source: [OpenRewrite/rewrite (GitHub)](https://github.com/openrewrite/rewrite), [Moderne — OpenRewrite](https://www.moderne.ai/openrewrite), [OpenRewrite — Migrate to Spring Boot 3](https://docs.openrewrite.org/running-recipes/popular-recipe-guides/migrate-to-spring-3), [rewrite-migrate-java jakarta-ee-9.yml](https://github.com/openrewrite/rewrite-migrate-java/blob/main/src/main/resources/META-INF/rewrite/jakarta-ee-9.yml), [Baeldung — JavaParser](https://www.baeldung.com/javaparser)_

**Recommendation:** Build the deterministic core as **custom OpenRewrite recipes** (Java artifacts) layered on top of the stock `rewrite-migrate-java` + `rewrite-spring` recipes, rather than re-inventing AST handling with JavaParser. **[M]**

### JSP / View-Layer Tooling

- An existing OSS CLI — **`ThoughtProcess/StrutsToSpringToolkit` (`jspConverter [FILE]`)** — already converts ~20+ Struts 1.x tags to Spring Form Tag Library / JSTL equivalents deterministically (form elements `html:text/checkbox/radio/select/textarea`, data `bean:message/bean:write/html:options`, control flow `logic:iterate/equal/empty/present/notEmpty`, `html:errors`, `html:hidden`). Output written with `_converted` suffix or `--replace`. Explicitly incomplete ("plenty more to come"), no documented error handling. **[M]**
- Consensus mapping strategy from multiple migration guides: **`<html:form>` → `<form:form modelAttribute=...>`; `logic:iterate` → `<c:forEach>`; `logic:equal/present/empty` → `<c:if>`/`<c:choose>`; `bean:write/bean:message` → `<c:out>`/`<spring:message>` or `${...}` EL**; remove `tags-bean/tags-html/tags-logic/tags-tiles` taglib decls, add Spring + JSTL decls; where no direct equivalent exists, push logic into the controller. **[H]**
- _Source: [StrutsToSpringToolkit (GitHub)](https://github.com/ThoughtProcess/StrutsToSpringToolkit), [Dinesh on Java — Struts to Spring MVC](https://www.dineshonjava.com/struts-to-spring-mvc-migration/), [Java Developers Space — Struts to Spring migration](http://java-developers-space.blogspot.com/2013/08/struts-to-spring-migration.html)_

**Implication:** the JSP pass can be **mostly deterministic** (tag-mapping table, like StrutsToSpringToolkit but more complete + Jakarta-aware), with AI reserved for non-mappable `logic:*` constructs that need controller-side relocation.

### Existing Migration Approaches (prior art to learn from)

- **Hybrid "strangler" coexistence (parameswaranvv):** keep `struts-config.xml` and Action classes; register the Struts `ActionServlet` as a `ServletRegistrationBean` inside Spring Boot; give Actions a common `ApplicationContextAwareAction` base class that autowires Spring beans via `AutowireCapableBeanFactory`. Lets Struts and Spring run side-by-side during incremental migration — useful as an interim mode, **not** a full conversion. **[M]**
- **Commercial AI-assisted converters** (ResQSoft Engineer, Legacyleap GenAI, SoftRoad AppModernizer) report **~70–85% of routine code auto-converted**, with humans refining business logic, integrations, and workflow validation. Common pattern: analyze JSP+Java, swap Struts JARs for Spring Boot equivalents, refactor controllers/dispatchers/config, validate each controller before cutover. Confirms the **hybrid (deterministic + AI) + human-review** model and a realistic automation ceiling. **[M]**
- _Source: [parameswaranvv — Struts1 Spring Boot Migration](https://parameswaranvv.github.io/blog/struts1-spring-boot-migration/), [ResQSoft — Migrating Struts to Spring](https://www.resqsoft.com/migrating-struts-spring.html), [Legacyleap — Struts to Spring with GenAI](https://www.legacyleap.ai/blog/struts-to-spring-migration/), [mkheck/migrate-struts plan](https://github.com/mkheck/migrate-struts/blob/main/STRUTS_TO_SPRING_MIGRATION_PLAN.md)_

### Cross-Agent Integration Stack (Claude Code AND Copilot)

- **`AGENTS.md`** is now the cross-tool standard for project-specific agent instructions — originated by OpenAI, governed by the Linux Foundation's Agentic AI Foundation. **GitHub Copilot reads `AGENTS.md` natively** (added Aug 2025) **plus** `.github/copilot-instructions.md` and `.github/instructions/**.instructions.md`, and also reads `CLAUDE.md`/`GEMINI.md`. **[H]**
- **Claude Code** primarily uses **`CLAUDE.md`** (native `AGENTS.md` support still pending as of early 2026). Practical cross-tool trick: keep one canonical instruction file and **symlink** the others, since all are just natural-language Markdown. **[H]**
- **GitHub Copilot CLI** (public preview Sep 2025; headless automation + custom agents added since) ships with GitHub's **MCP server** by default and supports **custom MCP servers**; built-in slash commands (`/delegate`, `/agent`, `/mcp`) but **you cannot define custom slash commands** — you build **custom agents/skills** instead. Claude Code, by contrast, supports custom slash commands and skills. **[H]**
- _Source: [GitHub Changelog — Copilot AGENTS.md](https://github.blog/changelog/2025-08-28-copilot-coding-agent-now-supports-agents-md-custom-instructions/), [GitHub Docs — Copilot CLI custom instructions](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-custom-instructions), [deployhq — AI coding config files guide](https://www.deployhq.com/blog/ai-coding-config-files-guide), [GitHub Copilot CLI (repo)](https://github.com/github/copilot-cli), [Copilot CLI MCP config (DeepWiki)](https://deepwiki.com/github/copilot-cli/5.3-mcp-server-configuration)_

**Implication for portability:** the deterministic engine and the orchestration CLI should be **agent-agnostic executables** (they run the same regardless of which AI is present). The AI-dependent steps should be expressed as **plain-Markdown instruction files + MCP tools**, with a canonical `AGENTS.md` (+ symlinked/duplicated `CLAUDE.md` and `.github/copilot-instructions.md`). Custom *slash commands* work on Claude Code but **must degrade to custom agents/prompts on Copilot**.

### Host-Language / CLI Framework Options

- **Java/JVM CLI (recommended):** Because the deterministic core is OpenRewrite (a JVM library) and the target is Java, a JVM CLI keeps everything in one process. Pair OpenRewrite's Maven/Gradle plugins with a CLI layer (**Picocli** is the de-facto Java CLI framework). Lets the tool *run the generated Maven build* to verify compilation. **[M]**
- **Node/Python CLI alternative:** friendlier for orchestrating LLM calls and shelling out to Copilot/Claude CLIs, but then OpenRewrite must be invoked as a subprocess (Maven/Gradle/Moderne CLI). Reasonable if the orchestration layer is the priority and transformation is delegated to the OpenRewrite plugin. **[L]**
- _Source: [OpenRewrite FAQ](https://docs.openrewrite.org/reference/faq), [Moderne — OpenRewrite](https://www.moderne.ai/openrewrite)_

### Technology Adoption / Trend Notes

- OpenRewrite is described in 2026 coverage as "quietly changing how teams upgrade Java," and is the default recommendation for large-scale automated Java/Spring migrations — a stable base to build on. **[M]**
- Struts 1 reached **end-of-life in 2013**; migrations are increasingly **security-driven** (unsupported framework, CVEs), which is the dominant motivation in vendor case studies. **[M]**
- _Source: [Java Code Geeks — OpenRewrite 2026](https://www.javacodegeeks.com/2026/04/openrewrite-the-automated-migration-tool-thats-quietly-changing-how-teams-upgrade-java.html), [ResQSoft — Eliminating security risk with automation](https://www.resqsoft.com/eliminating-security-risk-with-automation.html)_

## Integration Patterns Analysis

> **⛔ Hard constraint (user, 2026-06-13): MCP is NOT available** on the target machines. The hybrid handoff therefore uses a **filesystem + plain-CLI-invocation protocol**, not MCP. This is *more* portable, not less: both Claude Code and Copilot can natively run shell commands and read/write files, and the deterministic engine still runs with **zero AI**. All MCP references below are retained only as rejected-alternative context.

> For a migration CLI, "integration" = three interoperability surfaces — **(A) CLI ↔ AI agents** (Claude Code & Copilot portability), **(B) deterministic engine ↔ AI passes** (the hybrid handoff/protocol), and **(C) the Struts dispatch model ↔ Spring MVC dispatch** (the artifact-level "API" mapping the tool must perform). Plus the build/verification integration loop.

### A. Agent-Portability Layer (Claude Code ⇄ GitHub Copilot)

- **`SKILL.md` is a shared open standard across Claude Code, GitHub Copilot, Codex, Cursor.** A "skill" is a plain-Markdown + YAML-frontmatter **playbook** for one task, invoked by the agent. **Copilot supports the `SKILL.md` standard, shared with Claude Code.** This is the single cleanest portability primitive for this tool. **[H]**
- **Architecture pattern (from real cross-compat skill repos, e.g. `arvindand/agent-skills`, `harness/harness-skills`):** *"Agents are thin wrappers with tool-specific frontmatter, pointing to shared snippets."* Write the migration playbooks **once** as shared Markdown; each agent gets a thin wrapper (`CLAUDE.md` / `AGENTS.md` / `.github/copilot-instructions.md`) referencing them. **[H]**
- **Critical division of labor:** *"Skills do not run code — they're text instructions. Skills teach the AI **how**; [tools] let the AI **access** things."* → The **migration know-how is `SKILL.md` playbooks** (agent reads them), and the **deterministic migration engine is a plain CLI binary the agent invokes via shell** (not an MCP server). Both are agent-neutral, so the same tool drives either agent. **[H]**
- _Source: [SLOPSTACK — AI Agent Skills](https://www.slopstack.dev/guides/ai-agent-skills), [arvindand/agent-skills](https://github.com/arvindand/agent-skills), [harness/harness-skills](https://github.com/harness/harness-skills), [Rafferty Uy — Claude/Copilot cross-compatibility](https://raffertyuy.com/raztype/claude-copilot-xcompatibility/)_

**Design rule:** keep the CLI + deterministic engine fully runnable **without any AI** (a normal binary). AI is an *optional accelerator* layered via portable `SKILL.md` playbooks that tell the agent which CLI commands to run and which files to edit — never a hard dependency, and **no MCP**. This guarantees it "works with Copilot also" (and even with no agent at all).

### B. Deterministic ↔ AI Handoff (the hybrid protocol — **filesystem + CLI, MCP-free**)

- **Chosen protocol = files + shell commands.** The deterministic engine writes a structured **gap report** to disk (e.g. `migration-report/gaps.json` + per-gap context files); the AI agent — driven by a `SKILL.md` playbook — runs the CLI (`migrate analyze`), reads the gap files, edits the indicated source files, then runs `migrate verify`. No protocol server, no daemon, no MCP. Works identically whether the "agent" is Claude Code, Copilot, or a human. **[M]**
- **Why this beats MCP for the requirement:** MCP would add a runtime dependency the target machines can't satisfy; the file/CLI contract uses only capabilities every coding agent already has (run a command, read a file, write a file). It also makes every step **inspectable and replayable** by hand. **[M]**
- **Apply the "filter before the model" principle anyway:** the deterministic pass should resolve everything it safely can and emit *only* the ambiguous fragments (unmapped `logic:*` tags, custom `RequestProcessor` subclasses, hand-rolled `ActionForm` logic, dynamic/computed forwards) into the gap report — keeping the AI's context small (lower token cost + hallucination risk), exactly the benefit MCP's code-execution pattern was praised for, achieved here without MCP. **[M]**
- **Handoff contract (concrete):** `gaps.json` entry = `{ id, artifactType, sourceFile, lineRange, strutsSnippet, suggestedSpringTarget, instructions, status }`. AI fills the patch → `migrate verify` compiles/tests → status flips to `resolved` or `failed` (re-queued). Deterministic re-validation is the acceptance gate. **[M]**
- _(Rejected alternative — MCP: purpose-built to bridge probabilistic LLMs and deterministic tools via a client-server tool protocol, and Anthropic's "code execution with MCP" pattern is a strong fit in principle — but excluded by the no-MCP constraint.)_
- _Source: [Anthropic — Code execution with MCP](https://www.anthropic.com/engineering/code-execution-with-mcp) (rejected-alt context), [Kong — What is MCP](https://konghq.com/blog/learning-center/what-is-mcp) (rejected-alt context)_

### C. Struts 1 → Spring MVC Dispatch Mapping (the artifact "API" the tool converts)

- **Front-controller equivalence:** Spring's `DispatcherServlet` *is* the analogue of Struts' `ActionServlet` (both are the single front controller). A Spring `@Controller` is the analogue of a Struts `Action`. URL routing moves from `struts-config.xml` `<action path="*.do">` to `@RequestMapping`/`@GetMapping`/`@PostMapping`. **[H]**
- **Threading-model change to honor:** Struts 1 Actions are **singletons** (one instance, must be thread-safe, no request state in fields). Spring `@Controller` is also singleton by default — so the tool can map straight across, but it must **not** lift per-request fields into controller state. **[H]**
- **Coexistence/bridge option (interim):** Spring provides `ServletWrappingController` and documented Struts-integration support (set the DispatcherServlet's `servletName` on a controller) so a Struts `ActionServlet` can run *inside* a Spring context during incremental migration. Useful for a **strangler-fig "phased mode"** before full cutover. **[M]**
- **Artifact mapping table the engine implements:**
  | Struts 1 artifact | Spring Boot 3 target | Pass |
  |---|---|---|
  | `ActionServlet` / `web.xml` mapping | `DispatcherServlet` (auto-configured) | deterministic |
  | `struts-config.xml <action>` | `@Controller` + `@RequestMapping` | deterministic + AI for complex routing |
  | `Action.execute()` | controller handler method returning view name | deterministic skeleton + AI for body |
  | `ActionForm` | POJO command/`@ModelAttribute` (+ Bean Validation) | deterministic |
  | `ActionForward` / `<forward>` | `String` view name / `redirect:`/`forward:` | deterministic |
  | `ActionMessages`/`ActionErrors` | `BindingResult` + `MessageSource` | deterministic + AI |
  | `validation.xml` / Validator framework | JSR-380 Bean Validation (`@NotNull` etc.) | AI-assisted (rules vary) |
  | Tiles `<definition>` | JSP includes / layout JSP (kept) | deterministic + AI |
  | `MessageResources`/`*.properties` | Spring `MessageSource` (`messages.properties`) | deterministic |
  | `struts-html`/`bean`/`logic` taglibs in JSP | Spring form taglib + JSTL (Jakarta) | deterministic (table) + AI for `logic:*` |
- _Source: [GeeksforGeeks — Struts vs Spring MVC](https://www.geeksforgeeks.org/advance-java/difference-between-struts-and-spring-mvc/), [Spring — ServletWrappingController javadoc](https://docs.spring.io/spring-framework/docs/current/javadoc-api/org/springframework/web/servlet/mvc/ServletWrappingController.html), [Dinesh on Java — DispatcherServlet](https://www.dineshonjava.com/what-is-dispatcherservlet-in-spring-and-its-uses/)_

### D. Build & Verification Integration (closing the loop)

- **OpenRewrite is invoked primarily through the Maven/Gradle plugins** (`rewrite-maven-plugin` / `org.openrewrite.rewrite` Gradle plugin) with `activeRecipes`; custom recipes extend `org.openrewrite.Recipe`. So the CLI's natural integration is to **generate the target Maven/Gradle project, drop in the recipe set, and shell out to the build** — which then both applies recipes and **compiles the result** as the verification gate. **[H]**
- **Verification loop = the "all cases covered" guarantee mechanism:** after each pass, run `mvn compile`/`test`; compile errors and unmapped-artifact reports feed back into either a deterministic fix recipe or an AI repair task, iterating until green. This mirrors the commercial converters' "validate every controller before cutover" practice. **[M]**
- _Source: [OpenRewrite — Getting started / running recipes](https://docs.openrewrite.org/running-recipes/getting-started), [OpenRewrite — Writing a Java refactoring recipe](https://docs.openrewrite.org/authoring-recipes/writing-a-java-refactoring-recipe)_

### E. Integration Security / Safety Patterns

- **Idempotent, reviewable diffs:** OpenRewrite output is designed to look hand-written with no collateral changes — emit changes as reviewable diffs/commits per artifact so humans can gate each step. **[M]**
- **Deterministic-first, AI-second ordering** minimizes the surface the LLM touches (lower hallucination + leakage risk), and the build gate prevents non-compiling AI output from being accepted. **[M]**
- _Source: [Moderne — OpenRewrite](https://www.moderne.ai/openrewrite)_

## Architectural Patterns and Design

### System Architecture Patterns

**Pattern 1 — Compiler-style multi-pass pipeline (the backbone).** Code-migration tools "follow the pipeline architecture of compilers": a **front-end** (parse + type-check source into an IR), **middle-end** passes (transform on the IR), and a **back-end** that here does **analysis + verification** instead of codegen. For this tool that maps to a fixed stage sequence, each stage inspectable and re-runnable:

```
[0 Inventory]  scan repo → classify artifacts (struts-config.xml, *Action.java,
               *Form.java, validation.xml, tiles-defs.xml, *.jsp, *.properties, web.xml)
[1 Parse]      build OpenRewrite LSTs (Java) + XML/JSP models → full type-attributed IR
[2 Plan]       resolve artifact graph (which Action↔Form↔forward↔JSP) → migration manifest
[3 Transform]  run deterministic recipe set (stock jakarta + spring + CUSTOM struts recipes)
[4 Gap report] emit gaps.json for everything not safely auto-mapped
[5 AI repair]  (optional) agent fills gaps via SKILL.md playbook (no MCP — files+CLI)
[6 Verify]     generate Maven WAR project + `mvn compile`/`test` as the acceptance gate
[7 Report]     coverage %, resolved/failed gaps, manual-review TODO list, diffs per artifact
```

Stages 3–6 form a **loop** until the build is green / gaps are exhausted. **[H]**
_Source: [Robotic Software Migration via Static Analysis (arXiv)](https://arxiv.org/pdf/2008.02164), [USPTO — Migration of application source code](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/10162610)_

**Pattern 2 — Specialized roles (reader → planner → migrator → validator).** Modern AI migration accelerators "parse existing jobs, identify dependencies, convert code, and validate outputs" using multiple specialized agents (reader/planner/migrator) plus CI checks. Here those roles are **stages**, not necessarily separate agents — but the separation keeps the deterministic core and the AI repair role cleanly decoupled. **[M]**
_Source: [Aviator — LLM Agents for Code Migration](https://www.aviator.co/blog/llm-agents-for-code-migration-a-real-world-case-study/), [AWS Transform — Analyze code for modernization](https://aws.amazon.com/blogs/migration-and-modernization/new-in-aws-transform-analyze-your-code-for-modernization-and-agentic-readiness/)_

**Pattern 3 — Strangler-fig phased mode (optional alt to big-bang).** Offer a `--phased` mode that produces the coexistence build (Struts `ActionServlet` running inside Spring Boot via `ServletRegistrationBean`, Actions autowired through `ApplicationContextAwareAction`) so large apps migrate module-by-module behind a running front controller, vs. `--full` one-shot conversion. **[M]**
_Source: [parameswaranvv — Struts1 Spring Boot Migration](https://parameswaranvv.github.io/blog/struts1-spring-boot-migration/)_

### Design Principles and Best Practices

- **Deterministic-first, AI-second, build-verified-always.** Maximize the LST-recipe surface; the LLM only sees ambiguous fragments; nothing is accepted until it compiles. Aligns with the agentic **analyze→repair→verify→iterate** self-correcting loop where "tests run, errors are caught, and the model iterates until it passes." **[H]**
- **"If your recipe can be declarative, it should be."** Compose stock recipes (`org.openrewrite.java.migrate.jakarta.JavaxMigrationToJakarta`, `org.openrewrite.java.spring.boot3.*`) in a **declarative YAML** master recipe and add only the genuinely novel Struts transforms as imperative Java recipes. Fewer bugs, less code. **[H]**
- **Distribute recipes as a JAR** with recipes under `META-INF/rewrite/` so the same recipe set is reusable across any target project / CI. **[H]**
- **Idempotent, reviewable, per-artifact diffs.** OpenRewrite output "looks like a skilled engineer made it" with no collateral changes → emit one diff/commit per migrated artifact so humans gate each step. **[M]**
- **Recipes should complete their work within a single cycle** where possible (OpenRewrite perf guidance). **[M]**
_Source: [OpenRewrite — Declarative YAML recipes](https://docs.openrewrite.org/running-recipes/popular-recipe-guides/authoring-declarative-yaml-recipes), [OpenRewrite — Recipe conventions & best practices](https://docs.openrewrite.org/authoring-recipes/recipe-conventions-and-best-practices), [MindStudio — Agentic coding](https://www.mindstudio.ai/blog/what-is-agentic-coding)_

### Scalability and Performance Patterns

- **Module/artifact-incremental execution:** process per Action-cluster (Action + its Form + forwards + JSPs) so a 10k-file legacy app migrates in reviewable units rather than one giant diff; supports resume via the migration manifest. **[M]**
- **Keep the model's context small:** emit only gap fragments (not whole files) into `gaps.json` — the "filter data before it reaches the model" principle — which bounds token cost and improves AI accuracy on large codebases. **[M]**
- **Cache LSTs / parse once:** parsing dominates cost on large repos; reuse the type-attributed IR across passes. **[L]**
_Source: [Aviator — LLM Agents for Code Migration](https://www.aviator.co/blog/llm-agents-for-code-migration-a-real-world-case-study/)_

### Integration and Communication Patterns

- Covered in **Integration Patterns Analysis** above: agent-neutral `SKILL.md` playbooks + thin wrappers for portability; **filesystem + CLI** (not MCP) handoff via `gaps.json`; Maven build as the verification channel; Struts→Spring artifact-mapping table as the core transform contract. **[H]**

### Security Architecture Patterns

- **Minimize AI exposure surface:** deterministic-first means business logic and secrets in code are mostly transformed locally; only ambiguous fragments are sent to the agent — reducing data-leakage and hallucination risk. **[M]**
- **Human-in-the-loop gating** on per-artifact diffs; **build/test gate** blocks non-compiling AI output from being committed. **[M]**
- **Migration is itself a security driver:** Struts 1 is EOL (2013) with known CVEs; the tool's value prop is removing that exposure — so it should also flag Struts CVE-prone patterns in the report. **[M]**
_Source: [ResQSoft — Eliminating security risk with automation](https://www.resqsoft.com/eliminating-security-risk-with-automation.html)_

### Data Architecture Patterns

- **Migration manifest / inventory store:** a structured record (JSON/SQLite) of every artifact, its classification, its mapping target, and status (`pending`/`auto-migrated`/`gap`/`resolved`/`failed`). Drives resume, coverage metrics, and the "all cases covered" audit. Parsing steps "update a database with relevant information for next steps and/or reporting." **[M]**
- **`gaps.json` handoff schema** (from Integration §B) is the contract between deterministic and AI stages. **[M]**
_Source: [USPTO — Migration of application source code](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/10162610)_

### Deployment and Operations Architecture

- **Artifact shape:** (1) a runnable **CLI** (JVM/Picocli) bundling the OpenRewrite recipe JAR; (2) a portable **`SKILL.md` playbook pack** + thin agent wrappers (`CLAUDE.md`, `AGENTS.md`, `.github/copilot-instructions.md`); (3) recipe JAR publishable for CI reuse. **[M]**
- **Operates two ways:** (a) **autonomous CLI** (`migrate run ./legacy-app` → deterministic + build, AI skipped); (b) **agent-driven** (Claude Code or Copilot follows the playbook, invoking the CLI and resolving gaps). Same binary, same files. **[H]**
- **CI integration:** run deterministic migration + `mvn verify` in a pipeline for repeatable, gated, reviewable conversions. **[M]**
_Source: [OpenRewrite — Recipes (distribution via JAR)](https://docs.openrewrite.org/concepts-and-explanations/recipes), [Java Code Geeks — OpenRewrite 2026](https://www.javacodegeeks.com/2026/04/openrewrite-the-automated-migration-tool-thats-quietly-changing-how-teams-upgrade-java.html)_

## Implementation Approaches and Technology Adoption

### Technology Adoption Strategies

- **Big-bang vs. phased — offer both.** Vendor case studies converge on **phased/strangler** migration for large/critical apps (migrate module-by-module behind a running front controller, validate each controller before cutover) and big-bang only for small apps. The CLI should expose `--full` and `--phased` modes (see Architecture §Pattern 3). **[H]**
- **Pilot-first rollout:** run the tool on one representative Action-cluster, measure auto-coverage %, tune custom recipes, then scale. Commercial tools report **~70–85% auto-conversion** as the realistic ceiling — plan for a human-review tail. **[M]**
- _Source: [DZone — Migrate from Struts to Spring MVC in 6 steps](https://dzone.com/articles/migrate-from-struts-to-spring-mvc-in-6-steps), [Legacyleap — Struts to Spring with GenAI](https://www.legacyleap.ai/blog/struts-to-spring-migration/)_

### Development Workflows and Tooling

**The concrete recipe set (verified recipe IDs):**

| Order | Recipe (artifact) | Purpose |
|---|---|---|
| 1 | `org.openrewrite.java.migrate.jakarta.JavaxServletToJakartaServlet` (`rewrite-migrate-java`) | `javax.servlet`→`jakarta.servlet` (run Jakarta migration **first**) |
| 2 | `org.openrewrite.java.migrate.jakarta.JavaxMigrationToJakarta` (`rewrite-migrate-java`) | full `javax.*`→`jakarta.*` namespace sweep |
| 3 | `org.openrewrite.java.spring.boot3.UpgradeSpringBoot_3_5` (`rewrite-spring`) | bring project to Spring Boot 3.5 (composes 3.2/3.3/3.4 + security + properties) |
| 4 | **custom** `com.yourorg.struts.StrutsActionToController` | Action→`@Controller` skeletons (novel — you author this) |
| 5 | **custom** `com.yourorg.struts.StrutsConfigToRouting` | parse `struts-config.xml` → `@RequestMapping` + view names |
| 6 | **custom** `com.yourorg.struts.ActionFormToPojo` | ActionForm/DynaActionForm → command POJO + Bean Validation |

Compose 1–6 in a **declarative `rewrite.yml` master recipe**; only 4–6 are imperative Java recipes you write (extend `org.openrewrite.Recipe`, distribute under `META-INF/rewrite/` in a JAR). **[H]**
_Source: [OpenRewrite — JavaxServletToJakartaServlet](https://docs.openrewrite.org/recipes/java/migrate/jakarta/javaxservlettojakartaservlet), [OpenRewrite — Migrate to Spring Boot 3.5](https://docs.openrewrite.org/recipes/java/spring/boot3/upgradespringboot_3_5-community-edition), [OpenRewrite — Migrate to Spring 3 guide](https://docs.openrewrite.org/running-recipes/popular-recipe-guides/migrate-to-spring-3)_

**JSP view-layer tag-mapping table (deterministic core of the JSP pass — JSP preserved):**

| Struts 1 tag | Spring/JSTL (Jakarta) replacement | Notes |
|---|---|---|
| `<%@ taglib uri="/WEB-INF/struts-html.tld" %>` | `<%@ taglib uri="http://www.springframework.org/tags/form" prefix="form" %>` + JSTL core | swap declarations |
| `<html:form action="x">` | `<form:form modelAttribute="xForm" action="x">` | bind to command POJO |
| `<html:text property="p"/>` | `<form:input path="p"/>` | |
| `<html:password/>`/`checkbox`/`radio`/`select`/`textarea` | `<form:password/>`/`checkbox`/`radiobutton`/`select`/`textarea` | 1:1 |
| `<html:options collection.../>` | `<form:options items="${...}"/>` | |
| `<html:errors/>` | `<form:errors path="*"/>` | maps to `BindingResult` |
| `<html:link>` | `<a href>` + `<c:url>` | |
| `<bean:write name="b" property="p"/>` | `<c:out value="${b.p}"/>` or `${b.p}` | |
| `<bean:message key="k"/>` | `<spring:message code="k"/>` (or `<fmt:message>`) | needs `MessageSource` |
| `<logic:iterate id="i" name="list">` | `<c:forEach var="i" items="${list}">` | |
| `<logic:equal>`/`notEqual`/`greaterThan` | `<c:if test="${...}">` / `<c:choose>` | |
| `<logic:present>`/`notPresent`/`empty`/`notEmpty` | `<c:if test="${not empty ...}">` | |
| `<logic:forward>`/`redirect` | controller-side `redirect:`/`forward:` | **gap → AI/manual** (move to controller) |
| `<html:javascript>` (Validator JS) | manual/AI — re-derive or use client lib | **gap** |
| `<nested:*>` tags | Spring `form:` with nested path | **gap → AI** (path rewriting) |

The first ~14 are deterministic table lookups (extend the `StrutsToSpringToolkit` approach + Jakarta namespace); the bottom rows are **gaps** routed to AI/manual. **[H]**
_Source: [StrutsToSpringToolkit](https://github.com/ThoughtProcess/StrutsToSpringToolkit), [Dinesh on Java — Struts to Spring MVC](https://www.dineshonjava.com/struts-to-spring-mvc-migration/), [Baeldung — Spring Boot JSP](https://www.baeldung.com/spring-boot-jsp)_

**"All cases covered" — Struts feature coverage matrix (the completeness contract):**

| Struts 1 feature | Target | Handling |
|---|---|---|
| `Action` / `execute()` | `@Controller` method | deterministic skeleton + AI body |
| `DispatchAction` / `LookupDispatchAction` | one `@RequestMapping(params=...)` per dispatch method | **AI-assisted** (no direct equivalent; map `parameter`/keyed methods) |
| `ActionForm` | command POJO | deterministic |
| `DynaActionForm` / dynamic `form-bean` | generated POJO from `struts-config.xml` `<form-property>` | deterministic (codegen) |
| `ActionForward` (static/dynamic) | view name / `redirect:`/`forward:` | deterministic (static), **AI** (computed) |
| `validation.xml` + Validator rules | JSR-380 Bean Validation annotations | **AI-assisted** (rule semantics vary) |
| custom `Validator` methods | `@Constraint` validators or controller checks | **AI/manual** |
| `RequestProcessor` subclass | `HandlerInterceptor` / filter | **AI/manual** (custom lifecycle) |
| Struts `PlugIn` | `@Component`/`ApplicationListener`/`@PostConstruct` | **AI/manual** |
| Tiles `<definition>` + layout | JSP layout include (Tiles 3 optional, but prefer plain JSP includes) | deterministic + AI |
| `MessageResources` / `*.properties` | `MessageSource` (`messages.properties`) | deterministic |
| `web.xml` ActionServlet mapping | auto-config `DispatcherServlet` (full) / `ServletRegistrationBean` (phased) | deterministic |
| global/exception `<forward>` | `@ExceptionHandler`/`@ControllerAdvice` | deterministic + AI |

Anything not deterministically mappable becomes a **typed entry in `gaps.json`** — so "covered" means *every artifact is either auto-migrated or explicitly tracked as a gap with instructions*, never silently dropped. **[H]**
_Source: [Coderanch — DispatchAction equivalent in Spring](https://coderanch.com/t/485868/frameworks/Dispatch-Action-Equivalent-Spring), [Apache Struts — Bean Validation Plugin](https://struts.apache.org/plugins/bean-validation/), [howtodoinjava — Spring JSR-303 validation](https://howtodoinjava.com/spring-mvc/spring-bean-validation-example-with-jsr-303-annotations/)_

**The agent-portable AI layer (no MCP):**

- `gaps.json` entry schema: `{ id, artifactType, sourceFile, lineRange, strutsSnippet, suggestedSpringTarget, instructions, status, attempts }`.
- A **`SKILL.md` playbook** (`migrate-struts-gaps`) tells *either* agent: run `migrate analyze` → open `gaps.json` → for each `pending` gap, apply `instructions` to `sourceFile` → run `migrate verify` → on green set `resolved`, on failure leave notes and re-queue. Same file works in Claude Code (`CLAUDE.md` reference) and Copilot (`AGENTS.md` + `.github/copilot-instructions.md`). **[H]**
_Source: [SLOPSTACK — AI Agent Skills](https://www.slopstack.dev/guides/ai-agent-skills), [GitHub Changelog — Copilot AGENTS.md](https://github.blog/changelog/2025-08-28-copilot-coding-agent-now-supports-agents-md-custom-instructions/)_

### Testing and Quality Assurance

- **Build gate (level 1):** `mvn compile` after every pass — non-compiling output is never accepted; drives the analyze→repair→verify loop. **[H]**
- **Characterization / golden-master tests (level 2):** the hardest part of any migration is *behavioral* equivalence. Recommended: capture request→response fixtures from the **legacy** app (URL, params, expected rendered HTML / forward) and replay against the migrated app (`MockMvc`/`@WebMvcTest`) to catch logic drift the compiler can't. **[M]**
- **Migrated-code unit tests:** generate `@WebMvcTest` skeletons per controller; AI fills assertions. **[M]**
- _Source: [Aviator — LLM Agents for Code Migration (CI validation)](https://www.aviator.co/blog/llm-agents-for-code-migration-a-real-world-case-study/), [howtodoinjava — Serving JSP with Spring Boot 3](https://howtodoinjava.com/spring-boot/spring-boot-jsp-view-example/)_

### Deployment and Operations Practices

- **Generated project defaults:** WAR packaging, `spring-boot-starter-web`, `tomcat-embed-jasper`, `jakarta.servlet.jsp.jstl`, `SpringBootServletInitializer` subclass, JSPs under `src/main/webapp/WEB-INF/`, `spring.mvc.view.prefix/suffix` configured. (Hard requirements from Tech-Stack §JSP.) **[H]**
- **CI pipeline:** deterministic migration + `mvn verify` runs headless; per-artifact commits enable PR review. The CLI itself runs headless (no agent) in CI; agent mode is for interactive gap-closing. **[M]**
- _Source: [Baeldung — Spring Boot JSP](https://www.baeldung.com/spring-boot-jsp), [htr3n/springboot3-web-war](https://github.com/htr3n/springboot3-web-war)_

### Team Organization and Skills

- **Skills needed:** OpenRewrite recipe authoring (LST/`JavaTemplate`), Struts 1 domain knowledge (to encode mappings), Spring Boot 3 + JSP/Jakarta packaging, and prompt/playbook design for the AI gap-closing. **[M]**
- **Operating model:** one engineer can drive the tool per app; the deterministic recipes are the reusable IP, written once and shared via the recipe JAR. **[L]**
- _Source: [OpenRewrite — Writing a Java refactoring recipe](https://docs.openrewrite.org/authoring-recipes/writing-a-java-refactoring-recipe)_

### Cost Optimization and Resource Management

- **Deterministic-first slashes AI cost:** only gap-fragments hit the model, not whole files → bounded tokens. The biggest spend is one-time recipe authoring; per-app runs are cheap and repeatable. **[M]**
- **Reusability compounds:** each new Struts idiom encoded as a recipe reduces the gap rate (and AI cost) for every future app. **[M]**

### Risk Assessment and Mitigation

| Risk | Mitigation |
|---|---|
| JSP won't run on SB3 (Jakarta/fat-jar) | Bake WAR + jasper + Jakarta JSTL defaults; validate by booting the app |
| AI hallucinates business logic | Deterministic-first; build+characterization-test gate; per-artifact human review |
| Silent loss of an edge-case feature | Coverage matrix + `gaps.json` — nothing untracked; report shows coverage % |
| `DispatchAction`/Validator/custom `RequestProcessor` complexity | Explicit AI-assisted gap categories with templates; phased mode for incremental risk |
| Copilot/no-MCP environment | Files+CLI handoff, `SKILL.md` + `AGENTS.md`; zero-AI deterministic fallback |
| Large codebase blow-up | Action-cluster-incremental processing + resumable manifest |

_Source: [ResQSoft — Eliminating security risk with automation](https://www.resqsoft.com/eliminating-security-risk-with-automation.html), [parameswaranvv — phased migration](https://parameswaranvv.github.io/blog/struts1-spring-boot-migration/)_

## Technical Research Recommendations

### Implementation Roadmap

- **Phase 0 — Inventory & parser (weeks 1–2):** repo scanner + artifact classifier; parse `struts-config.xml`, `validation.xml`, `tiles-defs.xml`, `web.xml`; build the migration manifest. Picocli CLI skeleton (`migrate scan/analyze/run/verify/report`).
- **Phase 1 — Deterministic Java pipeline (weeks 3–6):** wire stock recipes 1–3; author custom recipes 4–6 (Action→Controller, struts-config→routing, ActionForm→POJO); generate the SB3 WAR scaffold; `mvn compile` gate.
- **Phase 2 — JSP pass (weeks 5–7, parallel):** implement the tag-mapping table + Jakarta taglib rewrite; emit JSP gaps for `logic:forward`/`nested:*`/Validator-JS.
- **Phase 3 — Gap report + agent layer (weeks 7–9):** `gaps.json` schema + `migrate verify`; author `SKILL.md` playbook + `CLAUDE.md`/`AGENTS.md`/`copilot-instructions.md` wrappers; test the loop under both Claude Code and Copilot.
- **Phase 4 — Verification & edge cases (weeks 9–12):** characterization-test harness; tackle DispatchAction/Validator/RequestProcessor/PlugIn categories; coverage reporting; pilot on a real app and tune.
- **Phase 5 — Hardening:** `--phased` strangler mode, CI integration, recipe JAR publishing.

### Technology Stack Recommendations

- **CLI/engine:** Java 17+ • **Picocli** • **OpenRewrite** (`rewrite-migrate-java`, `rewrite-spring` + custom recipe module) • Maven for the generated project's build/verify.
- **Target output:** Spring Boot 3.5.x • WAR • `tomcat-embed-jasper` • `jakarta.servlet.jsp.jstl` • JSP (preserved) • Bean Validation (Hibernate Validator) • `MessageSource`.
- **AI layer:** agent-neutral `SKILL.md` + `AGENTS.md`/`CLAUDE.md`/`copilot-instructions.md`; **no MCP**; files+CLI handoff.

### Skill Development Requirements

- OpenRewrite recipe authoring (LST, `JavaTemplate`, visitors), Struts 1 internals, Spring Boot 3 JSP/Jakarta packaging, and AI-playbook authoring. Start by completing OpenRewrite's "writing a Java refactoring recipe" tutorial, then encode the Action→Controller recipe as the reference implementation.

### Success Metrics and KPIs

- **Auto-coverage %** (artifacts auto-migrated ÷ total) — target ≥70–80% to match industry tools.
- **Build-green rate** after deterministic pass; **gap-closure rate** after AI pass.
- **Behavioral parity** (% characterization tests passing).
- **Manual-review hours per KLOC** (should fall as recipe library grows).
- **Zero untracked artifacts** (every artifact auto-migrated or in `gaps.json`) — the "all cases covered" guarantee.

# StrutsForge: A Hybrid, Agent-Portable CLI for Migrating Struts 1 to Spring Boot 3 (JSP Preserved)
### Comprehensive Technical Research

## Executive Summary

Apache Struts 1 has been **end-of-life since April 2013** (last release December 2008), yet thousands of enterprise apps still run on it. The pressure to migrate is now financial as well as technical: in 2026 cyber-insurers are treating unsupported Java frameworks as uninsurable, with **40–60% premium increases or policy non-renewal**, while legacy systems carry ~3× the vulnerability surface. The destination of choice is **Spring Boot** — but the migration is mechanically large and historically manual. This research designs **StrutsForge**, a CLI that automates the conversion to **Spring Boot 3.5 (Jakarta EE 9+)** with a **hybrid engine**: deterministic OpenRewrite recipes do the high-volume, type-safe structural conversion, and AI closes the ambiguous "long tail" — **keeping JSP as the view layer** throughout.

The central architectural insight is that this problem is a **compiler pipeline**, not a chatbot task: *inventory → parse to a type-attributed IR → plan → deterministic transform → gap report → AI repair → build-verify → report*, looping until the generated Maven WAR compiles green. Determinism does ~70–85% (the industry-observed ceiling) with reviewable, hand-quality diffs; AI is invoked only on small, isolated fragments, which bounds both cost and hallucination risk. Crucially for the user's constraints, the AI layer is **agent-portable and MCP-free**: migration know-how lives in shared `SKILL.md` playbooks (an open standard both **Claude Code and GitHub Copilot** read), the engine is a plain CLI the agent drives via **shell + files** (`gaps.json`), and the entire deterministic core runs with **zero AI** — so it works identically under Copilot, Claude Code, or no agent at all.

"All cases covered" is made a concrete contract rather than a hope: a **Struts feature coverage matrix** classifies every artifact (Actions, `DispatchAction`/`LookupDispatchAction`, `ActionForm`/`DynaActionForm`, Validator framework, `RequestProcessor`, `PlugIn`, Tiles, message resources, and all `struts-html`/`bean`/`logic` JSP taglibs) as deterministic, AI-assisted, or manual — and anything not auto-migrated becomes a **typed, tracked `gaps.json` entry**, never silently dropped.

**Key Technical Findings:**

- **JSP-on-Spring-Boot-3 has hard, non-obvious constraints** that must be defaults: WAR packaging (not fat-JAR), `tomcat-embed-jasper` + `jakarta.servlet.jsp.jstl`, `SpringBootServletInitializer`, JSPs under `src/main/webapp/WEB-INF/`, and a mandatory `javax`→`jakarta` taglib namespace rewrite. Undertow can't serve JSP; `/error` can't be JSP.
- **OpenRewrite (LST-based) is the right deterministic engine** — full cross-file type attribution and a reusable recipe ecosystem (`rewrite-migrate-java` for Jakarta, `rewrite-spring` for Boot 2→3); the Struts→Spring gap is filled with ~3 custom recipes composed declaratively.
- **The JSP view migration is mostly deterministic** — a ~14-row Struts-tag → Spring-form/JSTL mapping table (extending the existing OSS `StrutsToSpringToolkit`), Jakarta-aware, with only `logic:forward`/`nested:*`/Validator-JS as gaps.
- **Portability is solved by `SKILL.md` + files + CLI, not MCP** — the single cleanest way to satisfy "must work with Copilot too" without a runtime dependency the target machines lack.
- **A build/characterization-test loop is the completeness guarantee** — `mvn compile` gates every pass; replayed legacy request→response fixtures catch behavioral drift.

**Technical Recommendations:**

1. Build the deterministic core as **custom OpenRewrite recipes** layered on stock Jakarta + Spring Boot 3 recipes; distribute as a JAR under `META-INF/rewrite/`.
2. Make the engine a **zero-AI-capable Picocli CLI**; expose AI only via portable `SKILL.md` playbooks driving it through `gaps.json` (no MCP).
3. Bake the **JSP-on-SB3 hard requirements** into the generated project scaffold as defaults.
4. Enforce "all cases covered" via the **coverage matrix + `gaps.json` + migration manifest** — zero untracked artifacts.
5. Ship **`--full` and `--phased` (strangler-fig)** modes; close the loop with a **build + characterization-test** harness.

## Table of Contents

1. Technical Research Introduction and Methodology
2. Technical Landscape and Architecture Analysis
3. Implementation Approaches and Best Practices
4. Technology Stack Evolution and Current Trends
5. Integration and Interoperability Patterns
6. Coverage, Verification & Scalability Analysis
7. Security and Compliance Considerations
8. Strategic Technical Recommendations
9. Implementation Roadmap and Risk Assessment
10. Future Outlook and Extension Opportunities
11. Research Methodology and Source Verification
12. Appendices: Reference Tables

> **Note:** Sections 2–9 synthesize the detailed analyses already captured above (Technology Stack Analysis, Integration Patterns Analysis, Architectural Patterns and Design, Implementation Approaches and Technology Adoption). This synthesis is the navigational + strategic layer; the deep tables (recipe set, JSP tag map, coverage matrix, roadmap) live in those sections.

## 1. Technical Research Introduction and Methodology

### Technical Research Significance

Struts 1 is a textbook "frozen liability": EOL since 2013, no security fixes, and increasingly **uninsurable** in 2026. Migrating to Spring Boot is well-trodden manually but expensive and error-prone at scale; the opportunity is to make it **repeatable, auditable, and largely automated** while honoring two real-world constraints most tools ignore — **keep the JSP UI** (minimize retraining/UI risk) and **run under whatever agent the shop has** (often only Copilot, often no MCP).
_Business Impact: modernization cohorts report 20–40% TCO reduction over three years, 40–60% faster releases, and ~50% lower breach risk._
_Source: [Apache — Struts 1 EOL announcement](https://struts.apache.org/struts1eol-announcement.html), [HeroDevs — Struts EOL dates](https://www.herodevs.com/blog-posts/apache-struts-end-of-life-dates-you-need-to-know), [BayOne — Business case for legacy modernization](https://bayone.com/business-case-for-legacy-application-modernization-2025/), [CTO Accelerator — Legacy modernization business case](https://ctoaccelerator.com/resources/decision-frameworks/legacy-modernization-business-case)_

### Technical Research Methodology

- **Technical Scope:** target runtime + JSP constraints, deterministic transformation engines, JSP/taglib migration, Struts→Spring artifact mapping, cross-agent portability, completeness/verification.
- **Data Sources:** official docs (Spring, OpenRewrite, Apache Struts, GitHub), practitioner write-ups, existing OSS tools (`StrutsToSpringToolkit`), and vendor case studies — all cited inline.
- **Analysis Framework:** five-stage BMad technical workflow (scope → tech stack → integration → architecture → implementation) with confidence-graded claims **[H]/[M]/[L]**.
- **Time Period:** verified against June 2026 current sources.

### Technical Research Goals and Objectives

**Original Technical Goals:** Build a CLI that ingests a Struts 1 codebase and converts it to the latest Spring Boot, covering all migration cases including JSP UI changes, with JSP preserved, working under both Claude Code and GitHub Copilot.

**Achieved Technical Objectives:**
- ✅ Defined a concrete, buildable architecture (hybrid compiler pipeline) and a verified tooling stack.
- ✅ Produced the artifact-level Struts→Spring mapping, the JSP tag-mapping table, and a full feature coverage matrix ("all cases").
- ✅ Solved the Copilot/no-MCP portability requirement (shared `SKILL.md` + files/CLI).
- ✅ Specified the completeness guarantee (manifest + `gaps.json` + build/characterization gates) and a phased delivery roadmap.

## 2. Technical Landscape and Architecture Analysis
See **Architectural Patterns and Design** above. Core: compiler-style multi-pass pipeline (inventory→parse→plan→transform→gap→AI-repair→verify→report) with a deterministic-first loop; optional strangler-fig phased mode; migration-manifest data architecture. _Source: [Robotic Software Migration (arXiv)](https://arxiv.org/pdf/2008.02164), [OpenRewrite — recipe best practices](https://docs.openrewrite.org/authoring-recipes/recipe-conventions-and-best-practices)._

## 3. Implementation Approaches and Best Practices
See **Implementation Approaches and Technology Adoption** above. Core: verified recipe set (Jakarta → Spring Boot 3.5 → 3 custom Struts recipes), JSP tag-mapping table, feature coverage matrix, `gaps.json` + `SKILL.md` playbook, build + characterization testing, 12-week roadmap. _Source: [OpenRewrite — Migrate to Spring 3](https://docs.openrewrite.org/running-recipes/popular-recipe-guides/migrate-to-spring-3), [StrutsToSpringToolkit](https://github.com/ThoughtProcess/StrutsToSpringToolkit)._

## 4. Technology Stack Evolution and Current Trends
See **Technology Stack Analysis** above. Core: Spring Boot 3.5/Java 17+/Tomcat 10.1 (Jakarta EE); JSP requires WAR + jasper + Jakarta JSTL; OpenRewrite LST vs JavaParser; `AGENTS.md`/`SKILL.md` as the cross-agent standard. _Source: [Baeldung — Spring Boot JSP](https://www.baeldung.com/spring-boot-jsp), [OpenRewrite/rewrite](https://github.com/openrewrite/rewrite), [GitHub — Copilot AGENTS.md](https://github.blog/changelog/2025-08-28-copilot-coding-agent-now-supports-agents-md-custom-instructions/)._

## 5. Integration and Interoperability Patterns
See **Integration Patterns Analysis** above. Core: agent-portability via shared playbooks + thin wrappers; **MCP-free** filesystem/CLI handoff; Struts→Spring dispatch equivalence (`ActionServlet`→`DispatcherServlet`, `Action`→`@Controller`); Maven build as the verification channel. _Source: [Struts vs Spring MVC](https://www.geeksforgeeks.org/advance-java/difference-between-struts-and-spring-mvc/), [Anthropic — Code execution with MCP](https://www.anthropic.com/engineering/code-execution-with-mcp) (rejected-alt)._

## 6. Coverage, Verification & Scalability Analysis

- **Coverage ("all cases"):** every Struts artifact is classified in the coverage matrix and is either auto-migrated or a tracked `gaps.json` entry — **zero untracked artifacts** is the measurable definition of completeness.
- **Verification:** two levels — compile gate (`mvn compile` per pass) and behavioral parity (characterization/golden-master replay via `MockMvc`).
- **Scalability:** Action-cluster-incremental processing + resumable manifest handle large codebases; LSTs cached; AI sees only gap-fragments to bound tokens.
_Source: [Aviator — LLM Agents for Code Migration](https://www.aviator.co/blog/llm-agents-for-code-migration-a-real-world-case-study/), [howtodoinjava — Spring Boot 3 JSP](https://howtodoinjava.com/spring-boot/spring-boot-jsp-view-example/)._

## 7. Security and Compliance Considerations

- **Driver:** Struts 1 EOL/CVE exposure and 2026 cyber-insurance pressure make migration a compliance event, not just modernization. The tool should **flag Struts CVE-prone patterns** in its report.
- **Tool-internal safety:** deterministic-first minimizes AI exposure of business logic/secrets; per-artifact human-review gating; build/test gate blocks non-compiling AI output.
_Source: [TuxCare — Apache Struts vulnerabilities](https://tuxcare.com/blog/apache-struts-vulnerability/), [ResQSoft — Eliminating security risk with automation](https://www.resqsoft.com/eliminating-security-risk-with-automation.html)._

## 8. Strategic Technical Recommendations

- **Architecture:** compiler-style hybrid pipeline; deterministic OpenRewrite core + AI gap-closing; JSP preserved with Jakarta-aware tag rewriting.
- **Technology selection:** Java 17 + Picocli + OpenRewrite (`rewrite-migrate-java`, `rewrite-spring`, custom recipe JAR) → Spring Boot 3.5 WAR with jasper + Jakarta JSTL.
- **Portability:** `SKILL.md` playbooks + `AGENTS.md`/`CLAUDE.md`/`copilot-instructions.md`; **no MCP**; zero-AI fallback.
- **Differentiation vs. existing tools:** JSP-preserving + agent-portable + completeness-guaranteed (coverage matrix/manifest) — a combination not offered by current OSS or most commercial converters.

## 9. Implementation Roadmap and Risk Assessment

Full roadmap (Phases 0–5, ~12 weeks) and the risk/mitigation table are in **Implementation Approaches** above. Top risks: JSP-on-SB3 packaging (mitigate via baked-in WAR/Jakarta defaults), AI hallucination (deterministic-first + build/characterization gates), silent feature loss (coverage matrix + `gaps.json`), and Copilot/no-MCP environment (files/CLI + zero-AI fallback).

## 10. Future Outlook and Extension Opportunities

- **Near-term:** grow the custom-recipe library so the gap rate (and AI cost) falls with every app migrated; add a Struts CVE-pattern reporter.
- **Medium-term:** optional Struts-2 and JSF source adapters reusing the same pipeline; pluggable view targets while keeping JSP the default; Spring Boot version-target switch (3.x ↔ future).
- **Long-term:** a general "legacy-Java-MVC → Spring Boot" framework where Struts 1 is the first front-end adapter.

## 11. Research Methodology and Source Verification

**Web Search Queries (representative):** latest Spring Boot + JSP/Jakarta constraints; Struts 1→Spring Boot migration tools; OpenRewrite Jakarta/Spring recipes; Spring Boot 3 JSP/JSTL/WAR; JavaParser vs OpenRewrite LST; AGENTS.md/Copilot/Claude Code compatibility; Struts taglib→Spring/JSTL mapping; Copilot CLI MCP/slash commands; MCP for deterministic+LLM orchestration; Struts vs Spring dispatch; OpenRewrite programmatic/declarative recipes; agentic analyze-repair-verify loops; exact recipe IDs; Struts Validator→Bean Validation; DispatchAction/DynaActionForm/RequestProcessor mapping; Struts 1 EOL/security business case.

**Quality Assurance:** claims graded **[H]/[M]/[L]**; primary/official sources preferred; conflicting or rejected options (e.g., MCP) noted explicitly; verified against June 2026 sources.

**Limitations:** no off-the-shelf Struts→Spring OpenRewrite recipe exists (custom recipes are net-new engineering); the ~70–85% auto-coverage figure is vendor-reported and will vary by codebase idiosyncrasy; characterization-test coverage depends on the legacy app's testability.

## 12. Appendices: Reference Tables

- **Recipe set table** → Implementation §Development Workflows and Tooling.
- **JSP tag-mapping table** → Implementation §Development Workflows and Tooling.
- **Struts feature coverage matrix** → Implementation §Development Workflows and Tooling.
- **Struts→Spring artifact mapping table** → Integration §C.
- **Risk/mitigation table** → Implementation §Risk Assessment and Mitigation.

---

## Technical Research Conclusion

### Summary of Key Technical Findings
A Struts 1 → Spring Boot 3 migration CLI is best built as a **deterministic-first hybrid compiler pipeline** on **OpenRewrite**, emitting a **JSP-preserving Spring Boot 3.5 WAR** with Jakarta-correct taglibs, and closing the ambiguous long tail with an **agent-portable, MCP-free AI layer** (`SKILL.md` + `gaps.json` + CLI). Completeness is guaranteed structurally (coverage matrix + manifest + build/characterization gates), satisfying "all cases covered" and "works with Copilot too" without compromising the "JSP stays" requirement.

### Strategic Technical Impact Assessment
The design turns a risky, manual, one-off migration into a **repeatable, auditable, mostly-automated** pipeline whose reusable recipe IP improves with each app — directly addressing the 2026 security/insurance pressure to retire Struts 1.

### Next Steps Technical Recommendations
1. Stand up the Picocli CLI skeleton + repo inventory/parser (Phase 0).
2. Wire stock Jakarta + Spring Boot 3.5 recipes and author the `StrutsActionToController` reference recipe (Phase 1).
3. Implement the JSP tag-mapping pass (Phase 2) and the `gaps.json` + `SKILL.md` agent loop (Phase 3); validate under both Claude Code and Copilot.
4. Add the characterization-test harness and pilot on a real Struts 1 app (Phase 4), tuning recipes against measured coverage.

> **Suggested next BMad step:** turn this research into a build plan via `bmad-create-architecture` (solution design) or a `bmad-prd` for StrutsForge.

---

**Technical Research Completion Date:** 2026-06-13
**Source Verification:** All technical facts cited with current (June 2026) sources
**Technical Confidence Level:** High — multiple authoritative sources; uncertain points graded [M]/[L] inline

_This document is an authoritative technical reference for building StrutsForge, an AI-assisted, JSP-preserving, Copilot- and Claude-Code-compatible CLI for migrating Struts 1 applications to the latest Spring Boot._
