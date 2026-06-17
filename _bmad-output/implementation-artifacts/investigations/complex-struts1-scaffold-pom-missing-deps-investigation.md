# Investigation: Scaffold pom omits source Struts deps → compile fails → OpenRewrite never runs

## Hand-off Brief

1. **What happened.** The deterministic OpenRewrite flow changes no code on `complex-struts1-app` because the scaffolded output `pom.xml` hardcodes only 3 Struts/servlet dependencies (`struts-core`, `javax.servlet-api`, `hibernate-core`) and omits the ones this app actually uses (`struts-extras`, `struts-tiles`, `struts-taglib`, `javax.servlet.jsp-api`); `mvn rewrite:run` triggers a project compile to build the LST, that compile fails project-wide, and the recipe therefore never executes on **any** file.
2. **Where the case stands.** Root cause is **Confirmed** with a deterministic repro: re-running `rewrite:run` after adding the four missing deps exits 0 and produces `@Controller` classes for all `extends Action` handlers. The fix site is a single hardcoded template.
3. **What's needed next.** Make `pom.xml.j2` emit the source project's actual third-party dependencies (parse the source `pom.xml`, or copy its `<dependencies>` with `provided` scope) instead of a fixed 3-dep list. Track via `bmad-create-story`.

## Case Info

| Field            | Value                                                                       |
| ---------------- | --------------------------------------------------------------------------- |
| Ticket           | N/A                                                                         |
| Date opened      | 2026-06-15                                                                  |
| Status           | Concluded                                                                   |
| System           | macOS 24.6.0, JDK 21, Maven, OpenRewrite rewrite-maven-plugin 6.23.0, recipe `com.strutsforge.MigrateStruts1ToSpringBoot4` |
| Evidence sources | Source/migrated app trees, SQLite manifest, scaffold template, live `mvn rewrite:run` reproduction |

## Problem Statement

User: "Still the deterministic flow is not changing my code. Action classes are not converted to Controllers etc. OpenRewrite recipes must run and change code. It is not doing it." Source: `/Users/Vaibhav/Downloads/complex-struts1-app`; migrated: `/Users/Vaibhav/Downloads/complex-struts1-app-migrated`.

This is a **new app**, distinct from the prior (concluded) `struts-crud` cases — the classifier bug from those is already fixed here.

## Evidence Inventory

| Source                                                                 | Status    | Notes                                                                 |
| ---------------------------------------------------------------------- | --------- | --------------------------------------------------------------------- |
| `complex-struts1-app-migrated/src/main/java/com/example/struts1/action/*.java` | Available | 11 Action classes copied **verbatim**, still `import org.apache.struts.*` |
| `complex-struts1-app-migrated/src/main/java/com/migrated/controller/SmokeController.java` | Available | Only `@Controller` in output — a scaffold placeholder, not a conversion |
| `complex-struts1-app/.strutsforge/manifest.sqlite`                     | Available | 7 ACTION + 4 DISPATCH_ACTION correctly classified; all clusters `failed` |
| `complex-struts1-app/pom.xml`                                          | Available | Declares struts-core, struts-taglib, struts-tiles, struts-extras, javax.servlet.jsp-api, commons-validator, jstl |
| `complex-struts1-app-migrated/pom.xml`                                 | Available | Hardcoded to only struts-core, javax.servlet-api, hibernate-core      |
| `strutsforge/src/strutsforge/scaffolding/templates/pom.xml.j2`         | Available | **Root cause** — fixed 3-dep block, lines 44-63                        |
| `strutsforge/src/strutsforge/pipeline/runner.py:136-186`               | Available | Per-cluster rewrite loop; marks cluster `failed` on rewrite failure/noop |
| `strutsforge/src/strutsforge/engine/maven.py:68`                       | Available | `run_rewrite` — exit code is the only success signal                  |
| Live `mvn rewrite:run` in output dir                                   | Available | Exit 1 (compile failure) as-is; exit 0 + controllers after deps added |

## Investigation Backlog

| # | Path to Explore                                  | Priority | Status | Notes                                          |
| - | ------------------------------------------------ | -------- | ------ | ---------------------------------------------- |
| 1 | Verify classifier handles dispatch/intermediate  | High     | Done   | All 11 actions classified ACTION/DISPATCH_ACTION — classifier OK |
| 2 | Confirm whether rewrite ran (engine_runs)        | High     | Done   | engine_runs empty (written by verify, not rewrite loop); clusters `failed` is the signal |
| 3 | Reproduce `mvn rewrite:run` directly             | High     | Done   | Exit 1, compile failure before recipe          |
| 4 | Confirm fix by adding missing deps               | High     | Done   | Exit 0, controllers produced                   |
| 5 | Scaffold pom generator reads source deps?        | High     | Done   | No — `pom.xml.j2` hardcodes 3 deps             |

## Timeline of Events

| Time                | Event                                                                       | Source                                 | Confidence |
| ------------------- | --------------------------------------------------------------------------- | -------------------------------------- | ---------- |
| 2026-06-15 01:40:48 | All 11 clusters created `pending`                                            | `manifest.sqlite` clusters             | Confirmed  |
| 2026-06-15 01:40-43 | Each cluster processed ~13s apart, all transition to `failed`               | `manifest.sqlite` clusters.updated_at  | Confirmed  |
| Investigation       | `mvn rewrite:run` in output dir → exit 1, `maven-compiler-plugin:compile` failure | `/tmp/rewrite_out.txt`            | Confirmed  |
| Investigation       | Compile errors: `package org.apache.struts.actions/.tiles does not exist`, `package javax.servlet.jsp does not exist` | `/tmp/rewrite_out.txt` | Confirmed  |
| Investigation       | After adding struts-extras/taglib/tiles + javax.servlet.jsp-api → exit 0, controllers created | `/tmp/rw2.txt`, `git status` | Confirmed  |

## Confirmed Findings

### Finding 1: Output Action classes are copied verbatim, not transformed

**Evidence:** `complex-struts1-app-migrated/src/main/java/com/example/struts1/action/` — all 11 files still contain `org.apache.struts` imports and original `extends Action`/`extends DispatchAction` declarations. The only `@Controller` in the whole output tree is `com/migrated/controller/SmokeController.java`, a scaffold placeholder.

**Detail:** Even the 5 plain `extends Action` classes (TokenAction, ChangeLocaleAction, StreamAction, FileUploadAction, ProcessTokenAction) are untouched — a *stronger* failure than the prior `struts-crud` case where direct-Action `LoginAction` did convert. Nothing converted at all.

### Finding 2: Classification and clustering succeeded — the upstream bugs are already fixed

**Evidence:** `manifest.sqlite` `artifacts`: 7 `ACTION` + 4 `DISPATCH_ACTION` covering all 11 action files; `clusters`: 11 clusters created. The shallow-substring classifier bug documented in `openrewrite-action-conversion-investigation.md` does **not** recur here.

**Detail:** This rules out the classifier (`classifier.py`) and plan stage as the cause for this app. The failure is strictly downstream, in the OpenRewrite execution.

### Finding 3: `mvn rewrite:run` aborts at the compile phase before the recipe runs

**Evidence:** Reproduced live in the output dir (`/tmp/rewrite_out.txt`), exit code 1:
```
[ERROR] Failed to execute goal org.apache.maven.plugins:maven-compiler-plugin:3.14.1:compile ... Compilation failure
[ERROR] .../action/EmployeeDispatchAction.java:[7,33] package org.apache.struts.actions does not exist
[ERROR]   symbol: class DispatchAction
[ERROR] .../processor/CustomRequestProcessor.java:[3,31] package org.apache.struts.tiles does not exist
[ERROR] .../tag/HelloTag.java:[3,25] package javax.servlet.jsp does not exist
```
`run_rewrite` returns `success=False` because exit code ≠ 0 (`maven.py:68`). Maven compiles all sources as a unit, so a single uncompilable file aborts the whole compile and the OpenRewrite LST is never built — hence **no** file is visited, including the ones that would compile on their own.

### Finding 4: The scaffolded output pom omits dependencies the source app actually declares

**Evidence:** Source `complex-struts1-app/pom.xml` declares `struts-core`, `struts-taglib`, `struts-tiles`, `struts-extras`, `javax.servlet.jsp-api`, `commons-validator`, `jstl`. Output `complex-struts1-app-migrated/pom.xml` declares only `struts-core` (1.3.10), `javax.servlet-api` (3.1.0), `hibernate-core` (5.6.15.Final).

**Detail:** The dispatch-action family (`org.apache.struts.actions.DispatchAction`, `LookupDispatchAction`, `MappingDispatchAction`, `EventDispatchAction`) lives in **`struts-extras`**, the request processor uses `org.apache.struts.tiles.TilesRequestProcessor` from **`struts-tiles`**, and `HelloTag` uses `javax.servlet.jsp.tagext.TagSupport` from **`javax.servlet.jsp-api`** — all absent from the output.

### Finding 5: The omission originates in a hardcoded template, not source-pom parsing

**Evidence:** `strutsforge/src/strutsforge/scaffolding/templates/pom.xml.j2:44-63` — the "Struts 1 source dependencies (provided)" block is a literal fixed list of exactly three `<dependency>` entries. No loop over source dependencies; the generator never reads the source project's `pom.xml`.

**Detail:** The template comment states these deps are "required for OpenRewrite to compile and type-resolve the migrated source files" — the authors knew compile is a precondition, but the static list only covers the simplest Struts apps.

## Deduced Conclusions

### Deduction 1: Any Struts 1 app beyond the simplest shape fails silently to convert

**Based on:** Finding 3 + Finding 4 + Finding 5.

**Reasoning:** DispatchAction, Tiles, custom JSP tags, and the commons-validator/taglib artifacts are pervasive in real Struts 1 apps. A hardcoded 3-dep pom cannot compile any app that uses them; the project-wide compile abort then blocks conversion of every file, not just the unsupported ones.

**Conclusion:** This is a systemic scaffold gap, not specific to `complex-struts1-app`. The "deterministic flow doesn't change code" symptom will reproduce on essentially any non-trivial Struts 1 application.

### Deduction 2: The pipeline reports per-cluster failure but produces a "successful-looking" partial output

**Based on:** `runner.py:142-167` + observed output.

**Reasoning:** On each cluster, `run_rewrite` fails (exit 1) → rollback → cluster `failed` → `continue`. The loop exhausts all clusters, then proceeds to JSP transform, gap-report, agent-layer, completeness. The run emits gaps.json/playbooks and exits without a loud "0/N clusters converted" signal, so the user sees an output tree that looks migrated but contains zero converted controllers.

**Conclusion:** A no-op/all-clusters-failed condition should fail loud (cf. story `1-13-runner-fail-loud-on-noop-rewrite`), but the compile-failure path is swallowed as ordinary per-cluster failure.

## Hypothesized Paths

### Hypothesis 1: OpenRewrite recipes are not running / are broken

**Status:** Refuted

**Theory:** (User's premise) The recipes themselves don't run or don't change code.

**Resolution:** Refuted. The recipe is correct and runs successfully once the project compiles — adding the four missing deps yields exit 0 and produces `@Controller` classes for all `extends Action` handlers (TokenAction, ChangeLocaleAction, StreamAction, FileUploadAction, ProcessTokenAction, LoginAction moved to `controller/` package; dispatch actions transformed in place). The recipe was being blocked upstream by the compile failure, not malfunctioning.

## Missing Evidence

| Gap                                              | Impact                                              | How to Obtain                                        |
| ------------------------------------------------ | --------------------------------------------------- | ---------------------------------------------------- |
| Original run's stdout/stderr (no log persisted)  | Would have shown the compile error without repro    | Logger writes to stdout at runtime; persist run logs to `.strutsforge/` |
| Dispatch/Tiles conversion correctness after fix  | Whether dispatch actions fully convert or emit gaps | Inspect the `M` (modified-in-place) dispatch files after a deps-complete run |

## Source Code Trace

| Element       | Detail                                                                                              |
| ------------- | --------------------------------------------------------------------------------------------------- |
| Error origin  | `strutsforge/src/strutsforge/scaffolding/templates/pom.xml.j2:44-63` — hardcoded 3-dep Struts block |
| Trigger       | `mvn rewrite:run` (`maven.py:68` `run_rewrite`) compiling sources whose deps aren't in the pom      |
| Condition     | Source app uses any artifact beyond struts-core/servlet-api/hibernate (struts-extras, struts-tiles, struts-taglib, jsp-api, commons-validator) |
| Related files | `runner.py:136-186` (cluster loop swallows the failure), `scaffolding/generator.py` (pom rendering) |

## Conclusion

**Confidence: High**

Confirmed root cause with deterministic repro: the scaffolded output `pom.xml` (from the hardcoded `pom.xml.j2`) omits the Struts/servlet dependencies the source app actually uses. `mvn rewrite:run` must compile the project to build the OpenRewrite LST; the missing deps make that compile fail project-wide, so the recipe never executes on any file and every cluster is marked `failed`. Action classes are left as verbatim copies. Adding `struts-extras`, `struts-tiles`, `struts-taglib`, and `javax.servlet.jsp-api` makes the same command exit 0 and convert the actions to `@Controller` classes. The user's premise ("recipes don't run/change code") is **refuted** — the recipes work; the scaffold starves them of a compilable project.

## Recommended Next Steps

### Fix direction

1. **Primary — make the scaffold pom carry the source app's real dependencies.** In the scaffold generator (`scaffolding/generator.py` + `pom.xml.j2`), parse the source project's `pom.xml` `<dependencies>` and emit each third-party dependency with `provided` scope (preserving groupId/artifactId/version), rather than a fixed 3-dep list. For Ant/non-Maven apps, fall back to a broadened default set (add struts-extras, struts-tiles, struts-taglib, commons-validator, javax.servlet.jsp-api) plus a scan-driven addition for any `org.apache.struts.*` package seen during inventory.
2. **Secondary — fail loud on whole-project compile failure / all-clusters-failed.** In `runner.py`, distinguish a compile-failure `run_rewrite` result from a legitimate per-cluster noop, and abort with a `TOOLCHAIN_ERROR`-style exit (and a persisted log) when the project does not compile, instead of silently producing a zero-controller output. Aligns with story `1-13-runner-fail-loud-on-noop-rewrite`.
3. **Tertiary — persist the `mvn` stdout/stderr** to `.strutsforge/` so this class of failure is diagnosable without manual reproduction.

### Diagnostic

To confirm the fix end-to-end: after generator change, re-scaffold `complex-struts1-app`, run the deterministic flow, and assert `git -C <out> grep -l "@Controller"` lists a controller per concrete Action, and that `mvn -q compile` on the output exits 0.

## Reproduction Plan

1. `cd /Users/Vaibhav/Downloads/complex-struts1-app-migrated`
2. `mvn -q org.openrewrite.maven:rewrite-maven-plugin:6.23.0:run -Drewrite.recipeArtifactCoordinates=com.strutsforge:strutsforge-recipes:0.1.0-SNAPSHOT -Drewrite.activeRecipes=com.strutsforge.MigrateStruts1ToSpringBoot4 -B --no-transfer-progress` → **exit 1**, compile failure (baseline reproduction of the bug).
3. Add `struts-extras`, `struts-tiles`, `struts-taglib` (all 1.3.10) and `javax.servlet.jsp-api` (2.3.3), all `provided`, to the pom; re-run step 2 → **exit 0**, `src/main/java/com/example/struts1/controller/*.java` created with `@Controller`. (Working tree was restored to baseline after this proof.)

## Side Findings

- `engine_runs` is empty in the manifest; it is written by the **verify** stage (`verify.py:108`), not the rewrite loop. An empty table is therefore *not* evidence the rewrite never ran — the `clusters.status='failed'` rows are the correct signal. Worth a code comment to prevent future mis-diagnosis.
- The output git repo had **two** identical "scaffold: initial Spring Boot project + source copy" commits — possible double-commit in the scaffold path; minor, not root-caused here.
- After a deps-complete run, dispatch actions (EmployeeDispatchAction, SettingsLookupAction, UserMappingAction, WizardEventAction) were modified **in place** (not moved to `controller/`), unlike plain Action classes — suggests the recipe handles the dispatch family differently or partially; verify conversion completeness separately.
