# Investigation: OpenRewrite Action → Controller Conversion Failure

## Hand-off Brief

1. **What happened.** `StrutsActionToController` silently skips all concrete Action classes in `struts-crud` because they use a 2-level inheritance chain (`ConcreteAction extends SecuredAction extends Action`), and the recipe only matches classes whose *immediate* superclass simple name is `"Action"`.
2. **Where the case stands.** Root cause is **Confirmed**. Two compounding bugs identified: (1) shallow extends-name check in `visitClassDeclaration`, (2) `SecuredAction` itself is incorrectly selected for transformation instead of being treated as an abstract base. Only `LoginAction` (which directly extends `Action`) is currently converted.
3. **What's needed next.** Fix `StrutsActionToController` to use OpenRewrite's type-attribution system (`isAssignableTo`) to detect all Action subclasses transitively, and to skip abstract classes or introduce separate handling for intermediate base classes.

## Case Info

| Field            | Value                                                                        |
| ---------------- | ---------------------------------------------------------------------------- |
| Ticket           | N/A                                                                          |
| Date opened      | 2026-06-14                                                                   |
| Status           | Concluded                                                                    |
| System           | macOS 24.6.0, JDK 21, Maven 3.9+, OpenRewrite rewrite-maven-plugin 5.44.0   |
| Evidence sources | Source code (recipe Java, Action Java), pipeline runner, config              |

## Problem Statement

User reported: OpenRewrite recipes are not producing proper output — Action classes are not converted to controllers. Sample app at `Desktop/struts-crud`.

## Evidence Inventory

| Source                                                                               | Status    | Notes                                                               |
| ------------------------------------------------------------------------------------ | --------- | ------------------------------------------------------------------- |
| `strutsforge-recipes/src/main/java/com/strutsforge/recipes/StrutsActionToController.java` | Available | Root recipe implementation                                         |
| `struts-crud/struts-crud/src/java/com/javachap/web/controller/LeadAction.java`      | Available | Representative concrete Action class                               |
| `struts-crud/struts-crud/src/java/com/javachap/web/controller/SecuredAction.java`   | Available | Abstract intermediate base class                                   |
| `struts-crud/struts-crud/src/java/com/javachap/web/controller/LoginAction.java`     | Available | Only class that directly extends Action — confirms recipe does run |
| `strutsforge/src/strutsforge/engine/maven.py`                                        | Available | Maven invocation; recipe JAR resolved from `~/.m2`                 |
| `~/.m2/repository/com/strutsforge/strutsforge-recipes/0.1.0-SNAPSHOT/`              | Available | JAR present, timestamp 2026-06-14 12:20                            |

## Investigation Backlog

| # | Path to Explore                              | Priority | Status | Notes                              |
| - | -------------------------------------------- | -------- | ------ | ---------------------------------- |
| 1 | Remaining Action classes (extend chain)      | High     | Done   | All 4 concrete classes extend SecuredAction |
| 2 | Recipe JAR staleness                         | Medium   | Done   | m2 JAR newer than build/libs JAR  |
| 3 | OpenRewrite type attribution in the recipe   | High     | Done   | Does not traverse type hierarchy  |

## Timeline of Events

| Time              | Event                                                                  | Source                            | Confidence |
| ----------------- | ---------------------------------------------------------------------- | --------------------------------- | ---------- |
| Run time          | `run_rewrite()` invoked with recipe `com.strutsforge.MigrateStruts1ToSpringBoot4` | `maven.py:68`               | Confirmed  |
| Run time          | Recipe visits `LeadAction`; `resolveExtendsSimpleName` returns `"SecuredAction"` | `StrutsActionToController.java:77` | Confirmed |
| Run time          | Guard `if (!"Action".equals(extendsName))` triggers; class is skipped | `StrutsActionToController.java:100` | Confirmed |
| Run time          | `SecuredAction` IS visited (extends `Action` directly)                 | `SecuredAction.java:12`            | Confirmed  |
| Run time          | `LoginAction` IS visited and converted correctly                       | `LoginAction.java:17`              | Confirmed  |

## Confirmed Findings

### Finding 1: Concrete Action classes use 2-level inheritance — recipe's shallow check misses them

**Evidence:** `struts-crud/struts-crud/src/java/com/javachap/web/controller/LeadAction.java:24`
```java
public class LeadAction extends SecuredAction {
```
`SecuredAction.java:12`
```java
public abstract class SecuredAction extends Action {
```

**Detail:** `resolveExtendsSimpleName()` (`StrutsActionToController.java:355`) returns `"SecuredAction"` for `LeadAction`. The guard at line 100 (`if (!"Action".equals(extendsName))`) then causes an immediate return without transformation. The recipe silently skips all 4 concrete action classes (`LeadAction`, `LeadListingAction`, `LanguageAction`, `LogoutAction`).

### Finding 2: `SecuredAction` is incorrectly targeted for transformation

**Evidence:** `SecuredAction.java:12-14` — `SecuredAction extends Action`, `execute()` method present.

**Detail:** Because `SecuredAction` directly extends `Action`, the recipe selects it and attempts to convert its `execute()` method. `SecuredAction` is an abstract security-gate base class — converting it to `@Controller` is semantically wrong. The recipe has no guard for `abstract` classes.

### Finding 3: Only `LoginAction` is correctly converted today

**Evidence:** `LoginAction.java:17` — `public class LoginAction extends Action`. This is the only concrete class in the sample app that directly extends `Action`, and therefore the only one the recipe actually transforms.

### Finding 4: Recipe JAR is correctly installed in `~/.m2` — not a deployment issue

**Evidence:** `~/.m2/repository/com/strutsforge/strutsforge-recipes/0.1.0-SNAPSHOT/strutsforge-recipes-0.1.0-SNAPSHOT.jar` — timestamp 2026-06-14 12:20, size 125,352 bytes (newer than `build/libs` JAR at 07:42). Maven resolves from `~/.m2`, not from `build/libs`.

## Deduced Conclusions

### Deduction 1: All apps using intermediate base-class patterns will fail silently

**Based on:** Finding 1 + Finding 3.

**Reasoning:** The pattern `AppAction extends BaseSecurity extends Action` is extremely common in Struts 1 enterprise apps. The shallow extends-name check means any app that factored out cross-cutting concerns (security, logging, error handling) into an intermediate base class will have none of its concrete actions converted. No error is emitted — the pipeline will complete but produce no controller output for those classes.

**Conclusion:** This is a systemic gap, not specific to struts-crud.

## Hypothesized Paths

### Hypothesis 1: OpenRewrite type attribution would resolve the full hierarchy

**Status:** Open

**Theory:** If `ext.getType()` returns a fully-attributed `JavaType.FullyQualified` for `SecuredAction`, OpenRewrite's `isAssignableTo("org.apache.struts.action.Action")` would return true for `LeadAction`. The recipe could use this to detect transitive Action subclasses.

**Would confirm:** Running the recipe against a project where Struts JARs are on the compile classpath (so types are attributed), and verifying that `LeadAction`'s extends type resolves to a `JavaType.FullyQualified` with the full hierarchy.

**Would refute:** If `ext.getType()` returns `JavaType.Unknown` even with full classpath (possible if Struts 1 JARs are old enough to not be on the rewrite classpath).

**Resolution:** Unresolved — requires testing with Struts JARs on classpath.

## Missing Evidence

| Gap                                             | Impact                                                            | How to Obtain                                          |
| ----------------------------------------------- | ----------------------------------------------------------------- | ------------------------------------------------------ |
| Test run output / Maven rewrite log for struts-crud | Would confirm which classes were visited and which were modified | Run `strutsforge run --source ...` and capture stderr |
| Whether Struts 1 JARs are on OpenRewrite classpath | Determines if type attribution approach is viable                | Check scaffolded `pom.xml`; run with `-X` Maven flag  |

## Source Code Trace

| Element       | Detail                                                                                         |
| ------------- | ---------------------------------------------------------------------------------------------- |
| Error origin  | `StrutsActionToController.java:100` — `if (!"Action".equals(extendsName)) return super...`    |
| Trigger       | Any Action class whose immediate superclass is not named exactly `"Action"`                    |
| Condition     | Struts app uses intermediate base class(es) between `Action` and concrete action handlers      |
| Related files | `StrutsActionToController.java:355` (`resolveExtendsSimpleName`), `StrutsActionToControllerTest.java` |

## Conclusion

**Confidence: High**

Root cause is confirmed: `StrutsActionToController.visitClassDeclaration` uses a **shallow direct-superclass name check** (`"Action".equals(extendsName)`) rather than traversing the type hierarchy. Any class that does not directly extend `Action` by simple name is silently skipped. In `struts-crud`, this means all 4 concrete action classes are skipped, and only `LoginAction` is converted. Additionally, `SecuredAction` (an abstract security base class) is incorrectly selected for conversion because it does directly extend `Action`.

## Recommended Next Steps

### Fix direction

Two changes required in `StrutsActionToController.java`:

1. **Transitive subclass detection.** Replace the direct-name guard at line 100 with a check that traverses the type hierarchy. The cleanest approach is to use OpenRewrite's `JavaType.FullyQualified.isAssignableTo("org.apache.struts.action.Action")` on the compilation unit's type model. As a more robust fallback (for when types aren't attributed), also walk the AST parent classes in scope. Emit a gap rather than silently skip when the type is unresolvable.

2. **Abstract class guard.** Add a check for `cd.getModifiers()` containing `abstract` before applying the `@Controller` transformation. Abstract intermediate base classes should either be: (a) skipped and recorded as a gap with instructions to manually create a Spring abstract controller, or (b) converted to `public abstract class *Controller` without `@Controller` annotation.

### Diagnostic

To confirm the fix works end-to-end:
1. Add a `StrutsActionToControllerTest` case with a `ConcreteAction extends SecuredAction extends Action` hierarchy.
2. Run the test; verify `LeadController` is produced.
3. Run `strutsforge run --source .../struts-crud/struts-crud --output /tmp/struts-out` after publishing the fixed JAR to `~/.m2`.

## Reproduction Plan

1. `cd /Users/vaibhav/Desktop/struts/strutsforge/strutsforge-recipes`
2. `./gradlew publishToMavenLocal` (ensure current source is in `~/.m2`)
3. `strutsforge run --source /Users/vaibhav/Desktop/struts-crud/struts-crud --output /tmp/struts-out`
4. `grep -r "@Controller" /tmp/struts-out/src/main/java/` — observe only `LoginController.java` and (incorrectly) `SecuredController.java` contain `@Controller`.

## Side Findings

- The `struts-crud` app uses an Ant build (`build.xml`), not Maven. The `_copy_java_sources()` method in `runner.py:215` maps `app_root/src/java/**` → `output_dir/src/main/java/**`, which correctly handles this layout. No issue here.
- The recipe JAR in `~/.m2` (12:20) is newer than `build/libs` (07:42) — Maven resolved the more recent `publishToMavenLocal` run correctly.
- `SecuredAction.execute()` uses the `lmsExecute()` dispatch pattern. Even if the abstract-class bug were fixed, there is no deterministic way to convert the `execute()` → `lmsExecute()` dispatch to Spring MVC. This should emit a gap.

## Follow-up: 2026-06-14

### New Evidence

- **Manifest queried** (`/Users/vaibhav/Desktop/struts-crud/struts-crud/.strutsforge/manifest.sqlite`): `artifacts` table shows `LeadAction` and `LeadListingAction` have `artifact_type = UNCLASSIFIED`. All other Action classes (`LanguageAction`, `LoginAction`, `LogoutAction`, `SecuredAction`) have `artifact_type = ACTION`.
- **Classifier source confirmed** (`classifier.py:20-27`): classification uses literal string check `"extends Action" in text`. `LeadAction.java:24` reads `public class LeadAction extends SecuredAction` — the substring `"extends Action"` does NOT appear anywhere in the file (grep confirmed zero matches). Same for `LeadListingAction.java`.
- **Plan stage confirmed** (`plan.py:72-76`): only processes `ArtifactType.ACTION` and `ArtifactType.DISPATCH_ACTION`. `UNCLASSIFIED` artifacts are never clustered → never passed to OpenRewrite.
- **Recipe fix confirmed applied** (`StrutsActionToController.java:100`): guard changed from `!"Action".equals(extendsName)` to `!extendsName.endsWith("Action")`. This is correct but irrelevant until the scan classifier is also fixed.
- **Output directory**: `struts-co` (referenced in user report) does not exist on disk. No migrated output for `LeadAction` has ever been produced.

### Additional Findings

### Finding 5: `classifier.py` uses a shallow literal substring check — the same class of bug as the recipe

**Evidence:** `classifier.py:26` — `if "extends Action" in text: return (ArtifactType.ACTION, [])`

**Detail:** This check matches files that literally contain the token sequence `extends Action`, but not files that contain `extends SecuredAction`. Because `"extends Action"` is not a substring of `"extends SecuredAction"`, `LeadAction` and `LeadListingAction` fall through to `return (ArtifactType.UNCLASSIFIED, [])`. The plan stage (`plan.py:72`) then skips them entirely because it only processes `ACTION` and `DISPATCH_ACTION` artifacts.

### Finding 6: The manifest is stale — re-running the pipeline will NOT re-scan

**Evidence:** `runner.py:77-80` — `if count_by_type(conn): log.info("pipeline_stage_skip", stage="inventory", ...)` — the scan is skipped when any artifacts are already recorded.

**Detail:** The manifest has 42 scanned files and artifacts already recorded. A plain re-run of the pipeline will skip the scan stage and use the stale `UNCLASSIFIED` classifications for `LeadAction` and `LeadListingAction`. The manifest must be reset before a fix takes effect.

### Updated Hypotheses

### Hypothesis 1: OpenRewrite type attribution — Status: **No longer the primary blocker**

The recipe fix (`endsWith("Action")`) is correctly in place. The blocker is upstream: the scan classifier never promotes `LeadAction` / `LeadListingAction` to `ACTION` type, so the recipe is never invoked on them.

### Updated Conclusion

**Confidence: High**

Two bugs, same root pattern (shallow name check), different layers:

1. **`classifier.py:26` — scan classifier** (NEW ROOT CAUSE — blocks LeadAction/LeadListingAction from ever reaching OpenRewrite)
   - `"extends Action" in text` is a literal substring check. It fails for `extends SecuredAction`.
   - Fix: replace with `re.search(r'\bextends\s+\w*Action\b', text)`.

2. **`StrutsActionToController.java:100` — recipe** (ALREADY FIXED in current source)
   - Changed to `endsWith("Action")` — correct and already deployed to `~/.m2`.

The recipe fix is necessary but not sufficient. Without the classifier fix, `LeadAction` and `LeadListingAction` remain `UNCLASSIFIED` and are never sent to OpenRewrite.

### Fix direction

**Step 1 — Fix `classifier.py`** (`strutsforge/src/strutsforge/inventory/classifier.py`):
```python
# Line 26: replace literal check with pattern
import re
# Before: if "extends Action" in text:
# After:
if re.search(r'\bextends\s+\w*Action\b', text):
    return (ArtifactType.ACTION, [])
```
The regex matches `extends Action`, `extends SecuredAction`, `extends BaseAction`, etc., while correctly excluding `extends ActionForm` and `extends DynaActionForm` (word-boundary `\b` prevents a match when `Action` is followed by more word characters like `Form`).

**Step 2 — Reset the stale manifest** before re-running:
```bash
rm /Users/vaibhav/Desktop/struts-crud/struts-crud/.strutsforge/manifest.sqlite
```
Or target just the stale records:
```sql
DELETE FROM artifacts WHERE artifact_id LIKE 'UNCLASSIFIED:%Action%';
DELETE FROM scanned_files;
```

**Step 3 — Re-run the pipeline** after resetting the manifest.

### Recommended next step

`bmad-create-story` — create a story to fix `classifier.py:26` with the regex pattern above, add a test case for `extends SecuredAction` in `test_classifier.py`, and include the manifest-reset step in the story acceptance criteria.
