# Sprint Change Proposal — 2026-06-14
# StrutsForge: OpenRewrite conversion is a silent no-op (total-conversion failure)

**Status:** Approved for implementation  
**Scope classification:** Major  
**Triggered by:** Investigation `strutsforge-conversion-noop-investigation.md`  
**Handoff:** PM review of story resets → Developer agent for Stories 1.12–1.15

---

## Section 1: Issue Summary

### Problem Statement

The StrutsForge migration pipeline has never converted a single Java file. Every `strutsforge run` invocation applies OpenRewrite, receives exit code 0, records `AUTO_MIGRATED` on all clusters with empty git commits, and passes T0/T1 verification — but the output project is a verbatim copy of the original Struts 1 source.

### Root Cause (Confirmed)

`strutsforge-recipes/src/main/resources/META-INF/rewrite/strutsforge.yml` defines the master recipe `com.strutsforge.MigrateStruts1ToSpringBoot4` with:
```yaml
recipeList:
  - org.openrewrite.java.migrate.jakarta.JavaxMigrationToJakarta   # needs rewrite-migrate-java
  - org.openrewrite.java.spring.boot4.UpgradeSpringBoot_4_0        # needs rewrite-spring
  - com.strutsforge.recipes.StrutsActionToController                # present ✓
  - com.strutsforge.recipes.ActionFormToPojo                        # present ✓
  - com.strutsforge.recipes.StrutsConfigToRouting                   # present ✓
  - com.strutsforge.recipes.MessageResourcesToSource                # present ✓
```

`strutsforge-recipes/build.gradle.kts:34-38` declares only `rewrite-java`, `rewrite-yaml`, `rewrite-xml`, `rewrite-analysis`, `rewrite-templating`. **It does not declare `org.openrewrite.recipe:rewrite-migrate-java` or `org.openrewrite.recipe:rewrite-spring`.** OpenRewrite's recipe validation marks the entire `DeclarativeRecipe` as uninitialized (because two of its sub-recipes don't exist), continues with exit 0, and applies zero edits — disabling even the valid custom Struts transforms.

### Compounding Defects

1. **False-success accounting** (`pipeline/runner.py:119-150`): Runner branches on maven exit code only; `changed_files` is collected but never inspected. All 6 clusters recorded as `AUTO_MIGRATED` despite empty diffs. Scaffold pom ships `struts-core`+`javax.servlet-api` so unconverted code still compiles (T0) and boots (T1) — masking the failure until T2 (404).
2. **Indirect-Form misclassification** (`inventory/classifier.py:24`): `"extends ActionForm"` is a literal substring; `LeadForm/LoginForm/LeadListingForm extends BaseForm` → UNCLASSIFIED. Only 2 of 5 Forms tracked for conversion.

### Evidence

- `mvn rewrite-maven-plugin:5.44.0:run` (exact pipeline flags): `[ERROR] recipe 'JavaxMigrationToJakarta' does not exist` + `BUILD SUCCESS` (exit 0) + `git diff --stat` = empty
- `struts-va/src/main/java/com/javachap/web/controller/LeadAction.java:24`: `public class LeadAction extends SecuredAction {` — unconverted verbatim
- 6 empty `migrate(cluster-*): → SpringController [auto]` commits in `struts-va` git history
- Pipeline log: all 6 `engine_run_complete` events show `changed_files=0`

---

## Section 2: Impact Analysis

### Story Status Corrections

The following statuses are false positives and must be corrected:

| Story | Current | Corrected | Reason |
|-------|---------|-----------|--------|
| 1-5 openrewrite-engine-adapter | `done` | **needs-rework** | AC1 explicitly requires `JavaxMigrationToJakarta → UpgradeSpringBoot_4_0` composition — never actually applied. The engine adapter exists but the recipe it calls is broken. |
| 1-6 custom-recipe-action-controller | `done` | **blocked** | Recipe code correct and unit-tested; end-to-end AC (`@Controller` output) never validated. Unblocked by Fix A. |
| 1-7 custom-recipe-actionform-pojo | `done` | **blocked** | Same as 1-6 for `ActionFormToPojo`. |
| 1-9 transactional-mutation-e2e | `review` | **needs-rework** | AC1 requires pipeline commits per cluster with actual migration; AC2 requires compile gate. All clusters committed as AUTO_MIGRATED on empty diffs — the `changed_files==0` guard is missing (Fix B). |
| 1-10 fix-action-controller-indirect | `review` | **blocked** | Recipe fix correct; end-to-end value unobservable until Fix A. |
| 1-11 fix-scan-classifier-indirect | `review` | **blocked** | Classifier fix correct; value unobservable until Fix A. |

**Stories 2-1 through 5-3 (all `review`):** The JSP transform, gap report, agent layer, and coverage report stages operate independently of the Java conversion and their logic is likely sound. However, **their end-to-end verification was performed on an unconverted output**, meaning the fixture captures (5-1), golden diffs (5-3), and T2/T3 verification results (5-2, 2-3) are all built against Struts-1-intact source. These must be re-validated after Fix A is applied. Status: retain `review`, flagged for re-validation.

### Epic Impact

| Epic | Impact |
|------|--------|
| Epic 1 (Core pipeline) | Core delivery is broken. Stories 1-5, 1-9 need rework. New stories 1.12–1.15 added. |
| Epic 2 (JSP transforms) | Logic independent; re-validation needed after Fix A. |
| Epic 3 (Gap/coverage reports) | Logic independent; gap counts will shift after Fix A (actual conversion changes what's a gap). |
| Epic 4 (Agent layer) | Playbooks/wrappers still valid; AI-repair loop untested on real output. |
| Epic 5 (Characterization/CI) | Golden fixtures captured against unconverted state; must be regenerated after Fix A. |

### PRD Impact

- FR-3 (OpenRewrite engine adapter): AC on actual `javax→jakarta` namespace migration was never met.
- FR-6/7 (Recipe suite): Recipe unit tests pass; system-level behavior never verified.
- NFR-3 (Exit codes / failure transparency): The runner's false-success on empty rewrite violates the explicit "no stdout scraping" + "structured result" requirement of FR-3.

### Architecture Impact

- `D1` (Maven boundary): `maven.py:run_rewrite` correctly exits only on maven exit code, but the architecture requires the structured `changed_files` result to be actionable. The runner violates this by ignoring it.
- `D9` (Pipeline orchestration): The `AUTO_MIGRATED` status is architecturally supposed to mean "OpenRewrite applied and committed"; its misuse breaks the resumability invariant.

---

## Section 3: Recommended Approach

**Direct Adjustment** — no rollback or MVP reduction required. The existing recipe code, classpath, and scaffolding are correct. The fix is additive:

1. Add two missing Maven/Gradle dependencies to the recipe project → rebuild → publish to local Maven
2. Add a `changed_files > 0` guard in the runner to fail-loud on noop rewrites
3. Fix the indirect-Form classifier (same pattern as Story 1.11)
4. Re-run end-to-end and re-validate Epics 2–5 outputs

**Effort estimate:** ~3–4 dev stories. Fix A (Story 1.12) is the blocker; B/C/D/E are parallelizable after it.

---

## Section 4: Detailed Change Proposals

### 4A — Story 1.12: Fix recipe engine classpath (Primary blocker)

**Artifact:** `strutsforge-recipes/build.gradle.kts` + `strutsforge-recipes/pom.xml`

**OLD (`build.gradle.kts:34-38`):**
```kotlin
implementation("org.openrewrite:rewrite-java")
implementation("org.openrewrite.recipe:rewrite-java-dependencies")
implementation("org.openrewrite:rewrite-yaml")
implementation("org.openrewrite:rewrite-xml")
implementation("org.openrewrite.meta:rewrite-analysis")
```

**NEW (add after line 35):**
```kotlin
implementation("org.openrewrite:rewrite-java")
implementation("org.openrewrite.recipe:rewrite-java-dependencies")
implementation("org.openrewrite.recipe:rewrite-migrate-java")   // provides JavaxMigrationToJakarta
implementation("org.openrewrite.recipe:rewrite-spring")         // provides UpgradeSpringBoot_4_0
implementation("org.openrewrite:rewrite-yaml")
implementation("org.openrewrite:rewrite-xml")
implementation("org.openrewrite.meta:rewrite-analysis")
```

**Rationale:** Versions are managed by the existing `rewrite-recipe-bom:latest.release` (line 32) — no version pins needed. The `pom.xml` already references the BOM via `<dependencyManagement>`; add matching `<dependency>` entries without `<version>`.

**Verification AC:** After `./gradlew publishToMavenLocal`, run the exact pipeline command. Assert: `git diff --stat` is non-empty; `grep -rl "@Controller" struts-va/src/main/java` lists the Action files; no `org.apache.struts` imports remain in converted Actions. Assert `changed_files > 0` in pipeline log.

**Also covers Fix D (Java25 parser risk):** The test must be run on JDK 21. If `IllegalStateException: Unable to construct Java25Parser` recurs, add `testRuntimeOnly("org.openrewrite:rewrite-java-21")` to explicit runtime (already present in `build.gradle.kts:57`) and add a `javaVersion()` guard in `StrutsActionToController.java`.

---

### 4B — Story 1.13: Runner fail-loud on noop rewrite

**Artifact:** `strutsforge/src/strutsforge/pipeline/runner.py:119-150`

**OLD (around line 126):**
```python
rewrite_result = run_rewrite(self.output_dir, recipe_jar, self.log)
if not rewrite_result.success:
    ...
    update_cluster_status(conn, cluster.cluster_id, ClusterStatus.FAILED)
    any_failed = True
    continue
```

**NEW:**
```python
rewrite_result = run_rewrite(self.output_dir, recipe_jar, self.log)
if not rewrite_result.success:
    ...
    update_cluster_status(conn, cluster.cluster_id, ClusterStatus.FAILED)
    any_failed = True
    continue

if not rewrite_result.changed_files:
    self.log.error(
        "pipeline_cluster_noop",
        cluster_id=cluster.cluster_id,
        stage="openrewrite",
        reason="no_files_changed",
    )
    update_cluster_status(conn, cluster.cluster_id, ClusterStatus.FAILED)
    any_failed = True
    continue
```

**Rationale:** A cluster that runs OpenRewrite successfully but changes nothing means either the recipe is disabled (validation failure) or the source already matches the target. Both should be treated as failures for a cluster expecting transformation. Logging `pipeline_cluster_noop` makes the failure loud and attributable.

**Also add pre-validation guard in `engine/maven.py`:** Capture stderr output and fail if it contains `"recipe validation error"` or `"does not exist"` before exit-code check.

---

### 4C — Story 1.14: Classifier indirect-Form inheritance fix

**Artifact:** `strutsforge/src/strutsforge/inventory/classifier.py`

**OLD (line 22-25):**
```python
if "extends DynaActionForm" in text:       # correct — no known subclass variants
    return (ArtifactType.DYNA_FORM, [FeatureVariant.DYNA_ACTION_FORM])
if "extends ActionForm" in text:           # BUG — misses BaseForm, ValidatorForm, etc.
    return (ArtifactType.FORM, [])
```

**NEW:**
```python
if "extends DynaActionForm" in text:       # literal — correct, no known subclass variants
    return (ArtifactType.DYNA_FORM, [FeatureVariant.DYNA_ACTION_FORM])
if re.search(r'\bextends\s+\w*ActionForm\b', text):   # regex — catches BaseForm? NO — see below
    return (ArtifactType.FORM, [])
```

**⚠️ Ordering constraint:** `"extends ActionForm"` catches the literal case; `BaseForm` doesn't contain the word `ActionForm` at all — it inherits it. The correct fix for `extends BaseForm → FORM` requires inspecting the class name suffix or maintaining a known-form-superclass set. Two options:
  - **Option 1 (simpler):** Regex `\bextends\s+\w*Form\b` — matches anything ending in `Form`. Risk: catches non-Struts forms. Add a guard: only if `org.apache.struts` import also present. 
  - **Option 2 (more precise):** Known-superclass list (`ActionForm`, `DynaActionForm`, `ValidatorForm`, `ValidatorActionForm`, `BaseForm`). Matches the struts-crud app exactly.

**Recommended:** Option 2 — explicit list avoids false positives. Story must specify which option and add regression tests covering all 5 forms.

**Also add tests:** `test_base_form_classified_as_form`, `test_login_form_classified_as_form`, `test_lead_listing_form_classified_as_form`.

---

### 4D/E — Story 1.15: Jar selector hygiene

**Artifact:** `strutsforge/src/strutsforge/engine/recipes.py:12-18`

**OLD:**
```python
def get_recipe_jar_path(recipes_root: Path) -> Path | None:
    pattern = "strutsforge-recipes-*.jar"
    candidates = list((recipes_root / "build" / "libs").glob(pattern))
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)
```

**NEW:**
```python
def get_recipe_jar_path(recipes_root: Path) -> Path | None:
    pattern = "strutsforge-recipes-*.jar"
    candidates = [
        p for p in (recipes_root / "build" / "libs").glob(pattern)
        if not any(p.name.endswith(s) for s in ("-sources.jar", "-javadoc.jar"))
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)
```

**Rationale:** Sources and javadoc classifier jars contain zero `.class` files. While `run_rewrite` currently ignores the path and resolves from `.m2`, the logged `recipe_jar` value misleads diagnosis. Filtering also future-proofs the selector if the architecture changes to pass the jar directly.

---

## Section 5: Implementation Handoff

### New Stories to Create

| Story | Title | Priority | Blocks |
|-------|-------|----------|--------|
| **1.12** | Fix recipe engine classpath — add `rewrite-spring` + `rewrite-migrate-java` | **Critical** | All end-to-end conversion |
| **1.13** | Runner: fail-loud on noop rewrite (no `changed_files`) | **High** | Regression prevention |
| **1.14** | Classifier: fix indirect-Form inheritance miss | **High** | Form conversion coverage |
| **1.15** | Engine: fix jar selector to exclude sources/javadoc classifier jars | **Low** | Diagnostic clarity |

### Story Sequence

```
1.12 (Fix A — engine classpath)
  → 1.13 (Fix B — runner guard)  [can develop in parallel with 1.12]
  → 1.14 (Fix C — classifier forms)  [independent, can start now]
  → 1.15 (Fix E — jar selector)  [independent, lowest priority]
  → Re-validate stories 1-6, 1-7, 1-9 end-to-end after 1.12 merges
  → Regenerate Epic 5 golden fixtures after 1.12 + 1.13 merge
```

### Sprint Status Changes

| Story | Current Status | New Status | Reason |
|-------|---------------|------------|--------|
| 1-5 | done | needs-rework | AC1 (recipe composition) never satisfied |
| 1-6 | done | blocked | End-to-end AC unverifiable until 1.12 |
| 1-7 | done | blocked | End-to-end AC unverifiable until 1.12 |
| 1-9 | review | needs-rework | Missing `changed_files` guard (Fix B = Story 1.13) |
| 1-10 | review | blocked | Value unobservable until 1.12 |
| 1-11 | review | blocked | Value unobservable until 1.12 |
| 2-1 through 5-3 | review | review (flagged) | Logic likely sound; re-validate outputs after 1.12 |

### Success Criteria

After Stories 1.12–1.15 are implemented and verified:
1. `strutsforge run struts-crud --no-ai -o struts-va` produces `changed_files > 0` for each cluster
2. `grep -rl "@Controller" struts-va/src/main/java/com/javachap/web/controller` lists all 6 Action classes
3. `grep -rl "org.apache.struts" struts-va/src/main/java` returns empty (no residual Struts imports)
4. Forms (`LeadForm`, `LoginForm`, `LeadListingForm`) classify as `FORM`, not `UNCLASSIFIED`
5. A noop rewrite (e.g., running twice) is detected and logged as `pipeline_cluster_noop` with exit 1
6. Epic 5 golden fixtures are regenerated and CI passes on the converted output

### Change Scope Classification: **Major**

Requires PM visibility (core delivery was never working), backlog addition of 4 new stories, and re-validation of Epics 2–5 outputs. Epic 1 retrospective should be deferred until after Stories 1.12–1.15 close.
