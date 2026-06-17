# StrutsForge PRD — Addendum

Depth that belongs downstream (architecture / solution design), preserved here so the PRD body stays capability-focused. The authoritative source for all of this is the technical research at `_bmad-output/planning-artifacts/research/technical-struts-1-to-spring-boot-migration-cli-research-2026-06-13.md`.

## Technical-how (architecture inputs)

- **Target updated to Spring Boot 4.0 / Java 21** (research doc assumed 3.5/17). SB4 = Jakarta EE 11, Servlet 6.1, Tomcat 11; Undertow removed. JSP still served via `tomcat-embed-jasper` (Tomcat 11) + `jakarta.servlet.jsp.jstl`.
- **Recipe set (verified IDs), run in order:** `org.openrewrite.java.migrate.jakarta.JavaxServletToJakartaServlet` → `…jakarta.JavaxMigrationToJakarta` → `org.openrewrite.java.spring.boot4.UpgradeSpringBoot_4_0` (rewrite-spring 6.32.1+; composes all prior Boot upgrades) → custom `StrutsActionToController`, `StrutsConfigToRouting`, `ActionFormToPojo`. Composed via declarative `rewrite.yml`; custom recipes extend `org.openrewrite.Recipe`, distributed under `META-INF/rewrite/` in a JAR (the v1 starter recipe library).
- **Host language = Node.js or Python orchestrator** (research assumed JVM/Picocli). OpenRewrite (JVM) is invoked as a Maven-rewrite-plugin subprocess; custom recipes remain Java. Implication: machine needs Node/Python **and** JDK 21 + Maven.
- **Pipeline stages:** inventory → parse to LST/IR → plan (manifest) → deterministic transform → gap report → (optional) AI repair → build-verify → report; stages 3–6 loop until green.
- **`gaps.json` entry schema:** `{ id, artifactType, sourceFile, lineRange, strutsSnippet, suggestedSpringTarget, instructions, status, attempts }`.
- **JSP tag-mapping table** (deterministic core) and **Struts feature coverage matrix** (deterministic / AI-assisted / manual classification) — see research doc, Implementation section.
- **Struts→Spring artifact mapping** (`ActionServlet`→`DispatcherServlet`, `Action`→`@Controller`, etc.) — research doc, Integration §C.
- **Generated project defaults:** WAR, `spring-boot-starter-web`, `tomcat-embed-jasper`, `jakarta.servlet.jsp.jstl`, `SpringBootServletInitializer`, JSPs under `src/main/webapp/WEB-INF/`.

## Options considered / rejected alternatives

- **MCP for the deterministic↔AI handoff — REJECTED** (hard constraint: MCP unavailable on target machines). Chosen instead: filesystem + plain CLI invocation (`gaps.json` + `strutsforge analyze`/`verify`), which needs only capabilities every agent already has and keeps the deterministic core fully AI-free.
- **JavaParser instead of OpenRewrite — REJECTED** for the core: no cross-file type attribution, no recipe ecosystem; OpenRewrite's LST gives type-safe, hand-quality, collateral-free transforms.
- **Spring Boot 2.7 (javax) / Spring Boot 3.x targets — REJECTED** as default: 2.7 is EOL/maintenance-only; 3.x is no longer "latest". **Spring Boot 4.0 / Java 21** chosen despite the Jakarta EE 11/JSP packaging complexity (mitigated by baked-in scaffolding defaults). JSP support confirmed present on SB4 (Tomcat 11 + jasper).
- **Rewriting JSP to Thymeleaf/SPA — REJECTED** (hard constraint: JSP stays).

## Completeness invariant (strengthened — 2026-06-14)

Triggered by the source-vs-output coverage investigation on `complex-struts1-app`:

- Every artifactType the engine can **detect** and mark as a gap MUST have a defined **closer** — either a deterministic recipe/transform or a generated gap-closing playbook. A detected gap type with no closer is a planning defect, not an acceptable deferral.
- A "clean"/success verdict requires **zero open gaps** (not merely zero leftover Struts residue). The residue signal and the open-gap count are reconciled into one verdict (Story 1.16, AC7).
- i18n `MessageResources` conversion (FR-4) is **verified end-to-end on real input** (output has a non-empty `messages.properties` ⊇ source keys + a `MessageSource` bean), not by unit test alone (Stories 1.7, 1.19).
- This clarification does not change MVP scope: i18n was already in scope via FR-4; validation/Tiles closures strengthen the FR-7/FR-8 completeness guarantee.

## Downstream depth notes

- Phased strangler-fig coexistence mode (`ServletRegistrationBean` + `ApplicationContextAwareAction`) is a v2 candidate — architecture should leave room for it without building it.
- Host-language decision (JVM/Picocli vs. Node/Python orchestrator) is an open architecture question; PRD assumes JVM/Picocli.
- Reusable recipe JAR is the compounding IP — recipe-authoring workflow (LST/`JavaTemplate`) is an architecture/dev concern.
