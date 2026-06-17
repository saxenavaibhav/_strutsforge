# Investigation: StrutsForge conversion is a silent no-op — no Action→Controller or Form conversion is applied

## Hand-off Brief

1. **What happened.** A full `strutsforge run` on `struts-crud` → `struts-va` produces an output project where **not a single Java file is transformed** (every Action still `extends Action/SecuredAction`, every `javax.*`/`org.apache.struts.*` import intact); the OpenRewrite engine reports `changed_files: 0` on all 6 clusters yet the pipeline records them as `AUTO_MIGRATED`. **[Confirmed]**
2. **Where the case stands.** Root cause **Confirmed**: the master declarative recipe `com.strutsforge.MigrateStruts1ToSpringBoot4` references two recipes (`JavaxMigrationToJakarta`, `UpgradeSpringBoot_4_0`) whose modules (`rewrite-migrate-java`, `rewrite-spring`) are **not on the engine classpath**, so OpenRewrite fails recipe validation, leaves the whole `DeclarativeRecipe` uninitialized, applies **zero** edits, and still exits 0 — which the runner treats as success. Two secondary defects (false-success accounting; indirect-Form misclassification) compound it.
3. **What's needed next.** Add the missing recipe modules to the engine classpath (recipe project deps + verify resolution), then make the runner fail/flag a cluster when `changed_files == 0`. Recommended action: `bmad-create-story` for the dependency fix (highest value, unblocks all conversion).

## Case Info

| Field            | Value                                                                      |
| ---------------- | -------------------------------------------------------------------------- |
| Ticket           | N/A                                                                         |
| Date opened      | 2026-06-14                                                                  |
| Status           | Active                                                                      |
| System           | macOS (darwin 24.6.0); JDK 21.0.8; Maven 3.9.16; rewrite-maven-plugin 5.44.0 (pinned); Python 3.13 |
| Evidence sources | Live pipeline run (struts-crud → struts-va); Maven/OpenRewrite stdout; source code; git history of struts-va |

## Problem Statement

User report (Hypothesis #1, verbatim): *"Conversion is not proper. … All Action Classes must be converted to Spring Controllers, Struts forms also need conversion."* Investigated independently by executing the tool end-to-end and inspecting output + engine logs. **The premise is confirmed and is in fact more severe than reported: nothing is converted at all.**

## Evidence Inventory

| Source   | Status     | Notes     |
| -------- | ---------- | --------- |
| Live pipeline run | Available | `strutsforge run struts-crud --no-ai -o struts-va` executed twice; deterministic identical result |
| OpenRewrite engine output (plugin 5.44.0) | Available | `/tmp/rw544.log` — recipe validation errors + BUILD SUCCESS + empty diff |
| Output project `struts-va` | Available | Inspected; all Java verbatim-copied, unconverted |
| Source app `struts-crud` | Available | 6 Action classes, 5 Form classes inventoried |
| Recipe project deps | Available | `strutsforge-recipes/build.gradle.kts` |
| git history of struts-va | Available | 6 empty `migrate(...)` commits on top of scaffold commit |

## Timeline of Events (single pipeline run)

| Time (UTC) | Event | Source | Confidence |
| ---------- | ----- | ------ | ---------- |
| 10:53:18 | `scan_complete artifact_count=42 {ACTION:6, FORM:2, JSP_TAG:6, MESSAGE:4, UNCLASSIFIED:23, WEB_XML:1}` | pipeline log | Confirmed |
| 10:53:18 | `plan_complete clusters_created=6 artifacts_assigned=8` | pipeline log | Confirmed |
| 10:55:21–11:00:38 | 6× `engine_run_complete success=true exit_code=0 changed_files=0` | pipeline log | Confirmed |
| (each) | `git_commit … "migrate(cluster-*): … → SpringController [auto]"` on an empty tree | pipeline log + `git diff --stat 2f3863c 2a19573` (empty) | Confirmed |
| 11:00:47 | `verify_tier_passed T0` (compile) — compiles because scaffold pom ships `struts-core`+`javax.servlet-api` | pipeline log | Confirmed |
| 11:01:01 | `verify_tier_passed T1` (boot) — minimal Spring Boot app boots | pipeline log | Confirmed |
| 11:01:16 | `verify_tier_failed T2` 404 at `/` — no real controllers mapped | pipeline log | Confirmed |

## Confirmed Findings

### Finding 1: The OpenRewrite engine applies ZERO transformations (master recipe is disabled by missing sub-recipes)

**Evidence:** `/tmp/rw544.log` (plugin 5.44.0, the pinned version), exact pipeline flags:
```
[ERROR] Recipe validation error in initialization: DeclarativeRecipe must not contain uninitialized recipes...
[ERROR] ...recipe 'org.openrewrite.java.migrate.jakarta.JavaxMigrationToJakarta' does not exist.
[ERROR] ...recipe 'org.openrewrite.java.spring.boot4.UpgradeSpringBoot_4_0' does not exist.
[ERROR] Recipe validation errors detected as part of one or more activeRecipe(s). Execution will continue regardless.
[INFO] BUILD SUCCESS
```
`git diff` after the run: **empty** (0 files changed). Maven exit code: **0**.

**Detail:** `strutsforge-recipes/src/main/resources/META-INF/rewrite/strutsforge.yml` defines `com.strutsforge.MigrateStruts1ToSpringBoot4` with `recipeList[0]=JavaxMigrationToJakarta` and `recipeList[1]=UpgradeSpringBoot_4_0`. The recipe project (`strutsforge-recipes/build.gradle.kts:34-38`) declares only `rewrite-java`, `rewrite-java-dependencies`, `rewrite-yaml`, `rewrite-xml`, `rewrite-analysis`, `rewrite-templating`. It does **not** declare `org.openrewrite.recipe:rewrite-migrate-java` (provides `JavaxMigrationToJakarta`) or `org.openrewrite.recipe:rewrite-spring` (provides `UpgradeSpringBoot_4_0`). When the plugin resolves `recipeArtifactCoordinates=com.strutsforge:strutsforge-recipes`, those two recipes are absent from the classpath → validation fails → the entire `DeclarativeRecipe` (including the *valid* custom recipes `StrutsActionToController`, `ActionFormToPojo`, `StrutsConfigToRouting`, `MessageResourcesToSource`) stays uninitialized and produces **no edits**. This is the primary root cause.

### Finding 2: Output project is 100% unconverted (verbatim copy)

**Evidence:** `struts-va/src/main/java/com/javachap/web/controller/LeadAction.java:24` → `public class LeadAction extends SecuredAction {`; imports still `org.apache.struts.action.*` and `javax.servlet.http.*`. Only Spring-annotated files in the whole tree are the scaffold stubs `StrutsCrudApplication.java` and `controller/SmokeController.java`. 8 Java files retain `org.apache.struts` imports.

**Detail:** Direct consequence of Finding 1. No Action became a `@Controller`; no Form became a POJO.

### Finding 3: The runner records false success — never checks `changed_files`

**Evidence:** `strutsforge/src/strutsforge/pipeline/runner.py:119-150`. The per-cluster loop calls `run_rewrite(...)`, branches only on `rewrite_result.success` (= maven exit 0 per `engine/maven.py:119`), then unconditionally `commit_cluster(... "SpringController", "auto")` and `update_cluster_status(... AUTO_MIGRATED)`. `rewrite_result.changed_files` is collected (`maven.py:120`) but never inspected by the runner.

**Detail:** Because OpenRewrite exits 0 even when the recipe is fully disabled (Finding 1), all 6 clusters are marked `AUTO_MIGRATED` with **empty git commits** (`git diff --stat 2f3863c..2a19573` = empty). This masks the failure: the coverage report shows success, and T0/T1 verification passes (the unconverted Struts code compiles because the scaffold pom ships `struts-core`+`javax.servlet-api` — `pom.xml.j2:46-56` — and the Spring Boot app boots). Only T2 (404) hints at the problem.

### Finding 4: Classifier misclassifies indirectly-inherited Forms as UNCLASSIFIED

**Evidence:** `scan_complete` summary shows `FORM:2` though the app has 5 form classes. `strutsforge-crud` forms: `BaseForm extends ActionForm`, `LanguageForm extends ActionForm` (direct → classified FORM); `LeadForm`, `LoginForm`, `LeadListingForm` all `extends BaseForm` (indirect → fall through to UNCLASSIFIED). Root: `strutsforge/src/strutsforge/inventory/classifier.py:24` uses literal `if "extends ActionForm" in text`.

**Detail:** Same bug class as Story 1.11 (which fixed `Action`/`DispatchAction` via word-boundary regex but **explicitly left** the `ActionForm` guard as a literal substring — see 1.11 Dev Notes pitfall #1). Independent of Findings 1–3: even with a working engine, indirect forms would be absent from coverage/gap tracking and from form→action assignment (`plan.py:138`).

## Deduced Conclusions

### Deduction 1: This regression would survive the entire test suite and verify gate

**Based on:** Findings 1, 3.

**Reasoning:** The recipe runs at the OpenRewrite *engine* layer; unit tests exercise recipes via `rewrite-test` with `testRuntimeOnly` deps (`build.gradle.kts:51-59`) that DO include `rewrite-java-21/25`, so recipe unit tests pass in isolation. The pipeline only asserts maven exit 0, and the scaffold pom makes unconverted code compile + boot. Nothing in the automated chain compares input vs. output semantics.

**Conclusion:** A "green" pipeline run is not evidence of conversion. A diff-based or annotation-presence assertion is required.

## Hypothesized Paths

### Hypothesis 1 (user premise): "Conversion is not proper; Actions/Forms not converted"

**Status:** **Confirmed** (and escalated — nothing is converted, not just some).

**Resolution:** Confirmed by Findings 1–4 via live run + engine logs + output inspection.

### Hypothesis 2: The recipe-jar selector picking the `-sources.jar` is the cause

**Status:** **Refuted** (as the active cause; real latent bug).

**Theory:** `engine/recipes.py:14-18` globs `strutsforge-recipes-*.jar` and returns `max(..., key=mtime)`, which can select `-sources.jar`/`-javadoc.jar`.

**Resolution:** Refuted as the cause because `run_rewrite` (`maven.py:71-83`) ignores the passed `recipe_jar` entirely and resolves the artifact from `~/.m2` by Maven coordinates (docstring confirms). I tested via the real code path (`touch`ed the main jar so the selector returned it) — `changed_files` stayed 0. The `.m2` artifact is the correct compiled jar (71 `.class` files). So jar selection is a **latent/misleading** bug (Side Finding), not the root cause.

### Hypothesis 3: `StrutsActionToController` crashes constructing a Java25 parser

**Status:** **Refuted under the pinned plugin (5.44.0); real under 6.18.0.**

**Theory:** `StrutsActionToController.java:161,265` build `JavaTemplate.javaParser(JavaParser.fromJavaVersion()...)`; under plugin 6.18.0 this throws `IllegalStateException: Unable to construct Java25Parser` at `:163`.

**Resolution:** Reproduced only with plugin **6.18.0**, not with the pinned **5.44.0** (which exits 0 with the validation errors of Finding 1). Since the recipe never initializes under 5.44.0, this crash is currently unreached. **Risk flag:** once Finding 1 is fixed and the recipe begins executing, this parser-construction path will run and must be validated under JDK 21 (ensure `rewrite-java-21` runtime is resolved, not `rewrite-java-25`).

## Missing Evidence

| Gap | Impact | How to Obtain |
| --- | ------ | ------------- |
| Whether adding `rewrite-spring` + `rewrite-migrate-java` fully resolves the recipe and yields edits | Confirms the fix end-to-end | Add deps, rebuild+publishToMavenLocal, re-run; assert `git diff` non-empty + `@Controller` present |
| Behavior of `StrutsActionToController`/`ActionFormToPojo` on indirect inheritance (`extends SecuredAction`/`extends BaseForm`) once the engine runs | Determines if a second recipe-logic fix (à la Story 1.10) is needed | Run recipe against fixtures after Finding 1 fix |

## Source Code Trace

| Element | Detail |
| ------- | ------ |
| Error origin | `strutsforge-recipes/src/main/resources/META-INF/rewrite/strutsforge.yml` (recipeList[0,1]) + `strutsforge-recipes/build.gradle.kts:34-38` (missing deps) |
| Trigger | `engine/maven.py:run_rewrite` invokes `rewrite-maven-plugin:5.44.0:run -Drewrite.activeRecipes=com.strutsforge.MigrateStruts1ToSpringBoot4` |
| Condition | Plugin resolves `recipeArtifactCoordinates`; `rewrite-migrate-java`/`rewrite-spring` not transitively present → `JavaxMigrationToJakarta`/`UpgradeSpringBoot_4_0` "do not exist" → DeclarativeRecipe uninitialized → 0 edits, exit 0 |
| Masking layer | `pipeline/runner.py:125-150` treats exit 0 as success; `changed_files` ignored → false `AUTO_MIGRATED` commits |
| Related files | `inventory/classifier.py:24` (Finding 4); `engine/recipes.py:14-18` (Side Finding); `pom.xml.j2:46-56` (why unconverted code still compiles) |

## Conclusion

**Confidence:** **High.**

**Confirmed root cause:** StrutsForge produces unconverted output because the master OpenRewrite recipe `com.strutsforge.MigrateStruts1ToSpringBoot4` references two recipes whose modules (`rewrite-migrate-java`, `rewrite-spring`) are absent from the engine classpath. OpenRewrite fails recipe validation, disables the entire declarative recipe, applies zero edits, and exits 0. The pipeline runner only checks the exit code (never `changed_files`), so it falsely commits all 6 clusters as `AUTO_MIGRATED`. A separate, independent defect misclassifies indirectly-inherited Form classes (`extends BaseForm`) as `UNCLASSIFIED`. Two prior hypotheses (sources-jar selection; Java25 parser crash) were investigated and refuted as the active cause but retained as a latent bug and a post-fix risk respectively.

## Recommended Next Steps

### Fix direction (categorized by mechanism)

**A. Engine classpath — PRIMARY, unblocks all conversion (High).**
- Add `implementation("org.openrewrite.recipe:rewrite-spring")` and `implementation("org.openrewrite.recipe:rewrite-migrate-java")` to `strutsforge-recipes/build.gradle.kts` (versions via the existing `rewrite-recipe-bom`), and mirror in `strutsforge-recipes/pom.xml`. Rebuild + `publishToMavenLocal`.
- Verify the recipe names/versions exist in the BOM: `UpgradeSpringBoot_4_0` and `JavaxMigrationToJakarta` (confirm exact recipe IDs for the pinned rewrite line; Spring Boot 4 recipe may live under a specific `rewrite-spring` version).
- Re-run; assert `git diff` is non-empty and `@Controller`/`@RequestMapping` appear; assert no `org.apache.struts` imports remain in Action classes.

**B. Fail-loud accounting — prevents silent regressions (High).**
- In `pipeline/runner.py`, after `run_rewrite`, treat `rewrite_result.success and not rewrite_result.changed_files` for a cluster expected to change as a failure or explicit gap (do not mark `AUTO_MIGRATED` on an empty diff). At minimum, log a `cluster_noop` warning and set status accordingly.
- Add a recipe-validation guard: detect OpenRewrite "recipe … does not exist" / "uninitialized recipes" in engine output (or pre-validate the active recipe) and abort with a clear error instead of exiting 0.

**C. Classifier indirect-Form fix — coverage correctness (Medium).**
- Apply the Story 1.11 pattern to forms: replace `classifier.py:24` literal `"extends ActionForm"` with a word-boundary regex (e.g. `\bextends\s+\w*Form\b` with appropriate ordering against `DynaActionForm`), or resolve the local supertype chain. Add fixtures for `extends BaseForm`. Note: needs ordering care so `DynaActionForm` still maps to `DYNA_FORM`.

**D. Post-fix risk — parser construction (Medium, verify after A).**
- After A, exercise `StrutsActionToController` end-to-end and confirm `JavaParser.fromJavaVersion()` resolves a JDK-21 parser; pin `rewrite-java-21` at engine runtime if `Java25Parser` construction recurs (the 6.18.0 failure mode).

**E. Latent jar selector — hygiene (Low).**
- Fix `engine/recipes.py:get_recipe_jar_path` to exclude `-sources`/`-javadoc` classifier jars (filter the glob), even though `run_rewrite` currently ignores the path — the logged jar misleads diagnosis.

### Diagnostic (to confirm fix A before committing)

```bash
# after adding deps + ./gradlew publishToMavenLocal
cd /Users/vaibhav/Desktop/struts-va && git reset --hard <scaffold-commit>
mvn org.openrewrite.maven:rewrite-maven-plugin:5.44.0:run \
  -Drewrite.recipeArtifactCoordinates=com.strutsforge:strutsforge-recipes:0.1.0-SNAPSHOT \
  -Drewrite.activeRecipes=com.strutsforge.MigrateStruts1ToSpringBoot4 -B --no-transfer-progress
git diff --stat            # MUST be non-empty
grep -rl "@Controller" src/main/java/com/javachap/web/controller   # MUST list the action classes
```

## Reproduction Plan

1. `rm -rf /Users/vaibhav/Desktop/struts-va; rm -f /Users/vaibhav/Desktop/struts-crud/struts-crud/.strutsforge/manifest.sqlite`
2. `cd /Users/vaibhav/Desktop/struts/strutsforge && .venv/bin/strutsforge run /Users/vaibhav/Desktop/struts-crud/struts-crud --no-ai -o /Users/vaibhav/Desktop/struts-va`
3. Observe: every `engine_run_complete` logs `changed_files=0`; `git -C struts-va log --oneline` shows 6 empty `migrate(...)` commits.
4. Confirm engine cause: `cd struts-va && git reset --hard <scaffold-commit>` then run the plugin 5.44.0 command above → `recipe … does not exist` validation errors + empty diff + exit 0.

## Side Findings

- **[Confirmed]** `engine/recipes.py:14-18` `get_recipe_jar_path` can return `-sources.jar`/`-javadoc.jar` (glob `strutsforge-recipes-*.jar`, `max` by mtime). Currently inert because `run_rewrite` resolves from `.m2` by coordinates and ignores the path — but the value is logged (`engine_run_start.recipe_jar`) and actively misled early diagnosis. (Hypothesis 2.)
- **[Confirmed]** Scaffold pom (`pom.xml.j2:46-56`) ships `struts-core` + `javax.servlet-api`, which is why the unconverted output still passes T0 compile and T1 boot — directly contributing to the failure being silent.
- **[Confirmed]** Story 1.11's classifier fix is real and applied (`LeadAction`/`LeadListingAction` now classify as `ACTION`, contributing to `ACTION:6`), but it does not help conversion because the engine never runs (Finding 1). The 1.11 fix value is currently unobservable end-to-end.
- **[Confirmed]** T2 verify fails with 404 at `/` — correct behavior given no controllers exist, but it is the *only* signal in the gate that surfaces the problem.
