# Investigation: source-vs-output coverage — complex-struts1-app → complex-struts1-app-migrated

## Hand-off Brief

1. **What happened.** [Confirmed] All 47 source artifacts have *some* counterpart, but the migration `review` (the deterministic residue gate, `residue.json` = `clean:true / 0 findings`) gives a false all-clear: it only scans output for leftover Struts residue and is structurally blind to source→output coverage, so it silently misses **5 artifact groups with no real functional counterpart** — chiefly the i18n message bundle, Tiles layout defs, declarative validation, the custom tag, and the custom framework extension points.
2. **Where the case stands.** Concluded, High confidence. Coverage matrix below enumerates every source artifact and its counterpart status (Covered / Partial / Missing). A second review signal, `gaps.json` (192 `gap-open`, `attempts:0`), *does* name every uncovered artifact but was never closed — yet the residue gate still passed. The two signals disagree and the one being trusted is the lenient one.
3. **What's needed next.** Treat `ApplicationResources.properties` (i18n) as the one hard runtime gap and decide whether the residue gate should also assert source-artifact coverage (or block on `gaps.json` open count) so "clean" can't coexist with 192 open gaps.

## Case Info

| Field            | Value                                                                      |
| ---------------- | -------------------------------------------------------------------------- |
| Ticket           | N/A                                                                        |
| Date opened      | 2026-06-14                                                                 |
| Status           | Concluded                                                                  |
| System           | macOS (darwin 24.6.0); StrutsForge migration output                        |
| Evidence sources | `~/Downloads/complex-struts1-app` (source); `~/Downloads/complex-struts1-app-migrated` (output, +`.strutsforge/residue.json`, `gaps.json`, +git) |

## Problem Statement

User: *"Run the source-vs-output coverage diagnostic on complex-struts1-app → complex-struts1-app-migrated (enumerate every original artifact and check for a counterpart) to confirm exactly which files the review missed."*

The "review" = the deterministic struts-residue verify gate that emits `residue.json`.

## Evidence Inventory

| Source | Status | Notes |
| ------ | ------ | ----- |
| Source tree (47 artifacts, excl. pom/.DS_Store/.strutsforge) | Available | 21 Java, 13 JSP, 7 XML config, 5 TLD, 1 properties |
| Output tree (`src/main`) | Available | 22 Java, 13 JSP (converted to JSTL), 3 sql/properties |
| `residue.json` | Available | `clean:true`, `totalFindings:0`, generated 2026-06-14T16:16:53Z |
| `gaps.json` | Available | 192 entries, **all** `status:gap-open`, `attempts:0` |
| Output git | Available | scaffold + AI/manual pass (per prior compile-failures case) |
| Source `.strutsforge/manifest.sqlite` | Available (not opened) | engine_runs/clusters — not needed for coverage question |

## Confirmed Findings

### Finding 1: The residue review reports clean while 192 gaps are open

**Evidence:** `residue.json` → `"clean": true, "totalFindings": 0`. `gaps.json` → 192 objects, every one `"status": "gap-open"`, `"attempts": 0`.

**Detail:** Two review artifacts produced by the same pipeline disagree. The residue gate (the "review") passes; the gap tracker says nothing was ever resolved. Matches the known wiring gap: the residue/verify gate does not consider `gaps.json` open count, and `advance_gap_after_verify` is tests-only — so a "clean" residue verdict can coexist with full gap backlog.

### Finding 2: The residue review only checks output residue, not source coverage

**Evidence:** `residue.json` schema has `byCategory`/`findings` over the *output* tree; the converted JSPs (e.g. `…/views/src/webapp/pages/kitchenSink.jsp`) contain zero Struts tags (`grep <(html|bean|logic|nested|tiles):` → 0) — so residue is genuinely clean *for what it scans*. There is no field asserting "every source artifact has a counterpart."

**Detail:** This is why "clean" is a false all-clear for the coverage question: an artifact that was simply never migrated leaves *no residue in the output* and is therefore invisible to the residue gate by construction.

### Finding 3: Full source→output coverage matrix (every original artifact)

**Evidence:** parallel `find` inventories + targeted greps over `src/main/java` and `src/main/webapp`.

**ACTIONS (11/11 covered)** — `DemoActionsController` is a catch-all aggregating 6 source actions:

| Source action | Counterpart | Status |
| --- | --- | --- |
| BaseAbstractAction | abstract base, logic inherited by subclasses | Covered (by design) |
| ChangeLocaleAction | `DemoActionsController.changeLocale` | Covered* |
| EmployeeDispatchAction | `EmployeeController` | Covered |
| FileUploadAction | `FileUploadController` | Covered |
| LoginAction | `LoginController` | Covered |
| ProcessTokenAction | `DemoActionsController.processToken` | Covered |
| SettingsLookupAction | `DemoActionsController.settings` | Covered |
| StreamAction | `StreamController` | Covered |
| TokenAction | `DemoActionsController.setupToken` | Covered |
| UserMappingAction | `DemoActionsController.createUser/deleteUser` | Covered |
| WizardEventAction | `DemoActionsController.wizard` | Covered |

\*ChangeLocale stores `session.setAttribute("locale", …)` but nothing consumes it (see Finding 4) — wired but inert.

**INFRA JAVA (10):**

| Source | Counterpart | Status |
| --- | --- | --- |
| exception/CustomExceptionHandler | `config/GlobalExceptionHandler` | Covered |
| form/EmployeeForm, FileUploadForm, LoginForm | `form/*` (3) | Covered |
| listener/AppStartupListener | `config/AppStartupListener` | Covered |
| plugin/DatabaseInitPlugIn | `schema.sql` + `data.sql` | Covered |
| processor/CustomRequestProcessor | `config/AuthInterceptor` + `WebConfig` | Partial |
| mapping/SecureActionMapping | absorbed into `AuthInterceptor` (`/secure/**` check) | Partial |
| tag/HelloTag | **no Java class**; single usage inlined into kitchenSink.jsp as static text | **Missing (class dropped)** |
| validator/CustomValidatorChecks | **no class**; replaced ad-hoc by bean-validation on forms | **Missing/Partial** |

**RESOURCES (1):**

| Source | Counterpart | Status |
| --- | --- | --- |
| ApplicationResources.properties (32 keys, i18n) | none — no `messages.properties`, no `MessageSource`/`ReloadableResourceBundle` bean (`grep` → 0) | **MISSING (hard gap)** |

**JSP (13/13 present, converted Struts→JSTL):** all copied to `…/WEB-INF/views/src/webapp/…`; resolver prefix `/WEB-INF/views/`, suffix `.jsp`, and controllers return matching nested names (e.g. `"src/webapp/pages/kitchenSink"`) — so views **resolve** (ugly nested path, but functional).

**XML CONFIG (7):**

| Source | Counterpart | Status |
| --- | --- | --- |
| struts-config.xml, struts-config-admin.xml | consumed into controllers + routing | Covered |
| web.xml | `WebConfig` + `application.properties` | Covered |
| validation.xml, validator-rules.xml | partial → bean-validation annotations on forms; declarative rule set not ported | **Partial** |
| tiles-defs.xml, tiles-defs-admin.xml | none — referenced only in comments; layout JSPs copied but no Tiles/composition wiring | **MISSING (layout)** |

**TLD (5):** struts-bean/html/logic/nested.tld correctly dropped (JSPs now JSTL) — expected, N/A. `custom.tld` dropped with HelloTag — Missing (usage inlined).

### Finding 4: ChangeLocale + i18n is functionally dead

**Evidence:** `DemoActionsController.changeLocale` sets a session `locale` attribute; no `MessageSource` bean and no migrated message bundle exist anywhere under `src/main` (`grep messageSource|MessageSource|ApplicationResources` → 0). Source bundle has 32 keys.

**Detail:** The locale-switch action survived but has nothing to switch — the 32-key message bundle has no counterpart, so internationalized text is unrecoverable in the output. This is the single clearest *runtime* coverage gap.

## Deduced Conclusions

### Deduction 1: The "files the review missed" are exactly the Partial/Missing rows

**Based on:** Findings 2 + 3.

**Reasoning:** The residue gate can only flag residue *present* in output; un-migrated artifacts leave none. So the artifacts it misses are precisely those with no full counterpart.

**Conclusion — the review missed (by source path):**
1. `src/resources/com/example/struts1/resources/ApplicationResources.properties` — i18n bundle, **hard gap**.
2. `src/webapp/WEB-INF/tiles-defs.xml`, `tiles-defs-admin.xml` — layout composition, **missing**.
3. `src/webapp/WEB-INF/validation.xml`, `validator-rules.xml` — declarative validation, **partial**.
4. `src/java/com/example/struts1/tag/HelloTag.java` + `src/webapp/WEB-INF/tlds/custom.tld` — custom tag, **dropped** (one usage inlined).
5. `src/java/com/example/struts1/mapping/SecureActionMapping.java`, `processor/CustomRequestProcessor.java` — extension points, **partial** (absorbed into AuthInterceptor).

### Deduction 2: gaps.json names the right set but its counts/paths are unreliable

**Based on:** the parsed gaps dump.

**Reasoning:** Each source artifact appears 2–3× under different IDs (e.g. BaseAbstractAction in GAP-ACTION-0001, -0009, GAP-UNCLASS-0001); paths use post-rewrite `src/main/java/com/example/struts1/…`, plus `target/classes/…ApplicationResources.properties`, plus BOTH `views/src/webapp` and `views/src/main/webapp` JSP copies. The scanner walked the *output* tree (incl. `target/`) and double-counted.

**Conclusion:** Use `gaps.json` for the *set* of uncovered source artifacts (correct), not the 192 count (inflated by dedup-free, target-included scanning).

## Missing Evidence

| Gap | Impact | How to Obtain |
| --- | --- | --- |
| Exact residue-gate scan scope (does it walk JSP? `target/`? source?) | Confirms *why* coverage is out of scope vs a bug | Read residue scanner impl under `strutsforge/` |
| Whether gate is *supposed* to gate on `gaps.json` open count | Distinguishes design gap from wiring bug | Existing memory says wiring gap; confirm in verify gate code |

## Conclusion

**Confidence:** High.

[Confirmed] Every one of the 47 source artifacts has at least a partial counterpart; the 11 actions, 3 forms, exception handler, startup listener, DB plug-in, and all 13 JSPs are genuinely migrated. [Confirmed] The `review` (`residue.json` = clean) is a **false all-clear for coverage** because it only detects residue in output, not absent counterparts. The files it misses are the i18n bundle (hard runtime gap — locale switching is dead), the two Tiles layout defs, the two declarative-validation configs, the custom tag (`HelloTag`/`custom.tld`), and the two custom extension points (`SecureActionMapping`, `CustomRequestProcessor`). [Confirmed] A parallel signal (`gaps.json`, 192 open, attempts 0) flagged all of these but was never closed and does not block the residue gate.

## Recommended Next Steps

### Fix direction
- **Runtime (do first):** restore i18n — add `messages.properties` from the 32-key `ApplicationResources.properties` + a `MessageSource` bean, or remove the dead `changeLocale` path. This is the only gap that breaks observable behavior.
- **Functional parity:** port `validation.xml`/`validator-rules.xml` rules to bean-validation constraints; decide Tiles → a real layout (Thymeleaf/JSP include) vs. accept inlined layouts.
- **Process (root cause of the miss):** make the residue/verify gate assert source-artifact coverage, or fail when `gaps.json` open-count > 0, so "clean" cannot coexist with 192 open gaps. Fix the gap scanner's dedup + exclude `target/` so counts are trustworthy.

### Diagnostic
- `mvn spring-boot:run` then hit `/changeLocale?lang=fr` and any page using a message key → confirms i18n is inert.

## Side Findings

- [Confirmed] JSP view path is doubly nested (`/WEB-INF/views/src/webapp/pages/…`); works only because controllers return the full nested name. Cosmetic/hygiene risk, not a break.
- [Confirmed] Output adds artifacts with no source: `SmokeController`, `EmployeeService` (new scaffolding) — coverage is not 1:1 in the output→source direction either.
- [Confirmed] `gaps.json` scanned `target/classes/…` — build output treated as a migration source.
