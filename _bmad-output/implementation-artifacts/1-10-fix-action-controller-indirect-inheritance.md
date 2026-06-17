---
baseline_commit: NO_VCS
---

# Story 1.10: Fix StrutsActionToController — indirect Action inheritance and abstract base-class guard

Status: review

## Story

As a migration engineer,
I want StrutsActionToController to correctly convert concrete Action classes regardless of inheritance depth,
so that apps using an intermediate security or base Action class are not silently skipped.

## Acceptance Criteria

1. **Given** a concrete (non-abstract) class that extends an intermediate base class that itself ultimately extends `Action` (e.g. `LeadAction extends SecuredAction extends Action`), **When** `StrutsActionToController` runs, **Then** the concrete class is renamed `*Controller`, has `extends` removed, and gets `@Controller` — even though its immediate superclass is not named exactly `"Action"`.

2. **Given** an abstract class that extends `Action` (directly or indirectly) — e.g. `abstract class SecuredAction extends Action` — **When** the recipe runs, **Then** the abstract class is left **untransformed** and a `StrutsGapTable` row is emitted with issue containing `"Abstract Action subclass"`.

3. **Given** a concrete indirect Action subclass that has NO `execute()` method in its own class body (the method is in the base class, e.g. `SecuredAction.execute()` delegates to `lmsExecute()`), **When** the recipe runs, **Then** the class-level transformation (rename, @Controller, remove extends) still applies, **and** a `StrutsGapTable` row is emitted noting that no `execute()` method was found for automatic handler-method generation, so the method conversion requires manual implementation.

4. **Given** a class that extends a DispatchAction variant (e.g. `extends BaseDispatchAction` — any superclass whose name **ends with** `"DispatchAction"`), **When** the recipe runs, **Then** it is left untransformed and a gap row is emitted (same as the existing `"DispatchAction"` guard, now extended to subclass names).

5. **Each fix ships a new `RewriteTest` before/after unit test** covering the scenario; all existing 11 tests continue to pass; `./gradlew build` in `strutsforge-recipes/` passes with all tests green.

### Out of scope

- Converting the `lmsExecute()` dispatch pattern to a Spring handler method (this requires AI/manual intervention — the gap entry covers it).
- Converting `SecuredAction.execute()` security logic to a Spring `HandlerInterceptor` — this is a deliberate gap, not auto-migrated.
- Any changes outside `strutsforge-recipes/` (no Python orchestrator changes).

## Tasks / Subtasks

- [x] **Task 1 — Fix `visitClassDeclaration`: indirect-subclass detection (AC: 1, 2, 4)**
  - [x] Change the direct-name guard at line 100 of `StrutsActionToController.java`:
    - OLD: `if (!"Action".equals(extendsName)) { return super.visitClassDeclaration(cd, ctx); }`
    - NEW: any class whose immediate superclass name **ends with** `"Action"` (including `"Action"` itself) is a candidate. If the superclass name ends with `"DispatchAction"`, the existing DispatchAction guard has already handled it above this check — do not duplicate that logic.
    - Concrete implementation: `if (!extendsName.endsWith("Action")) { return super.visitClassDeclaration(cd, ctx); }`  
      (The `DispatchAction` guard runs first at line 89 and returns early; `"DispatchAction".endsWith("Action")` is true but never reaches this check.)
  - [x] Add **abstract class guard** immediately after the new `endsWith` check (before any transformations):
    ```java
    boolean isAbstract = cd.getModifiers().stream()
            .anyMatch(m -> m.getType() == J.Modifier.Type.Abstract);
    if (isAbstract) {
        gapTable.insertRow(ctx, new StrutsGapTable.Row(
                cu.getSourcePath().toString(),
                cd.getName().getSimpleName(),
                "Abstract Action subclass: intermediate base class cannot be deterministically converted.",
                "abstract class " + cd.getName().getSimpleName() + " extends " + extendsName,
                "Manually convert to an abstract Spring MVC base controller or extract shared security/utility logic into a HandlerInterceptor or @ControllerAdvice."
        ));
        return cd;
    }
    ```
  - [x] Extend the DispatchAction guard from line 89 to cover subclass names:
    - OLD: `if ("DispatchAction".equals(extendsName))`
    - NEW: `if (extendsName.endsWith("DispatchAction"))`

- [x] **Task 2 — Fix `visitMethodDeclaration`: match same indirect-subclass condition (AC: 1)**
  - [x] At line 172 of `StrutsActionToController.java`, the method visitor has its own guard:
    - OLD: `if (!"Action".equals(enclosingExtendsName)) { return super.visitMethodDeclaration(method, ctx); }`
    - NEW: `if (enclosingExtendsName == null || !enclosingExtendsName.endsWith("Action")) { return super.visitMethodDeclaration(method, ctx); }`
  - [x] This ensures that if a concrete indirect subclass DOES have an `execute()` method in its own body (rare, but valid), it is still converted.

- [x] **Task 3 — Emit gap when no `execute()` method found after child processing (AC: 3)**
  - [x] In `visitClassDeclaration`, after `cd = super.visitClassDeclaration(cd, ctx)` (which processes all children including methods) and **before** the class-level transformations (rename, @Controller, etc.), check whether any method in `cd.getBody().getStatements()` already has a `@RequestMapping` annotation (i.e. whether `visitMethodDeclaration` produced a handler method):
    ```java
    boolean hasHandlerMethod = cd.getBody().getStatements().stream()
            .filter(s -> s instanceof J.MethodDeclaration)
            .map(s -> (J.MethodDeclaration) s)
            .flatMap(m -> m.getLeadingAnnotations().stream())
            .anyMatch(a -> "RequestMapping".equals(a.getSimpleName()));
    ```
  - [x] If `!hasHandlerMethod`, emit a gap row:
    ```java
    if (!hasHandlerMethod) {
        gapTable.insertRow(ctx, new StrutsGapTable.Row(
                cu.getSourcePath().toString(),
                oldSimpleName,   // the original class name (captured before rename)
                "No execute() method found in class body: handler method requires manual conversion. " +
                "The class may use a non-standard dispatch pattern (e.g. lmsExecute()) inherited from a base class.",
                "extends " + extendsName + " (no execute() in class body)",
                "Add a @RequestMapping handler method that contains or delegates to the business logic " +
                "previously invoked by the base class execute() dispatcher."
        ));
    }
    ```
  - [x] Capture `oldSimpleName` **before** the rename step, as it's needed in the gap row: `String oldSimpleName = cd.getName().getSimpleName();`

- [x] **Task 4 — New `RewriteTest` cases (AC: 5)**
  - [x] Add the following tests to `StrutsActionToControllerTest.java` (append after existing test 11):
  
    **Test 12 — concrete indirect subclass is class-transformed; gap emitted for missing execute()**
    ```java
    @Test
    void concreteIndirectActionSubclassIsTransformed() {
        rewriteRun(
            spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                assertThat(rows).hasSize(1)
                    .first()
                    .satisfies(row -> {
                        assertThat(row.getArtifactId()).isEqualTo("LeadAction");
                        assertThat(row.getIssue()).contains("execute()");
                    })
            ),
            java(
                """
                package com.example.controller;
                import org.apache.struts.action.ActionErrors;
                import org.apache.struts.action.ActionForm;
                import org.apache.struts.action.ActionForward;
                import org.apache.struts.action.ActionMapping;
                import javax.servlet.http.HttpServletRequest;
                import javax.servlet.http.HttpServletResponse;
                public class LeadAction extends SecuredAction {
                    public ActionForward lmsExecute(ActionMapping mapping, ActionForm form,
                            HttpServletRequest request, HttpServletResponse response) {
                        return mapping.findForward("home");
                    }
                }
                """,
                """
                package com.example.controller;
                import org.springframework.stereotype.Controller;
                import org.springframework.web.bind.annotation.RequestMapping;

                import org.apache.struts.action.ActionErrors;
                import org.apache.struts.action.ActionForward;
                import org.apache.struts.action.ActionMapping;
                import javax.servlet.http.HttpServletRequest;
                import javax.servlet.http.HttpServletResponse;

                @Controller
                public class LeadController {
                    public ActionForward lmsExecute(ActionMapping mapping, ActionForm form,
                            HttpServletRequest request, HttpServletResponse response) {
                        return mapping.findForward("home");
                    }
                }
                """
            )
        );
    }
    ```
  
    **Test 13 — abstract Action subclass is untransformed; gap emitted**
    ```java
    @Test
    void abstractActionSubclassLeftUntransformedWithGap() {
        rewriteRun(
            spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                assertThat(rows).hasSize(1)
                    .first()
                    .satisfies(row -> {
                        assertThat(row.getArtifactId()).isEqualTo("SecuredAction");
                        assertThat(row.getIssue()).contains("Abstract Action subclass");
                    })
            ),
            java(
                """
                package com.example.action;
                import org.apache.struts.action.Action;
                import org.apache.struts.action.ActionForm;
                import org.apache.struts.action.ActionForward;
                import org.apache.struts.action.ActionMapping;
                import javax.servlet.http.HttpServletRequest;
                import javax.servlet.http.HttpServletResponse;
                public abstract class SecuredAction extends Action {
                    public final ActionForward execute(ActionMapping mapping, ActionForm form,
                            HttpServletRequest request, HttpServletResponse response) {
                        return lmsExecute(mapping, form, request, response);
                    }
                    public abstract ActionForward lmsExecute(ActionMapping mapping, ActionForm form,
                            HttpServletRequest request, HttpServletResponse response);
                }
                """
                // No "after" — file must remain unchanged
            )
        );
    }
    ```
  
    **Test 14 — DispatchAction subclass (non-literal `"DispatchAction"` name) is untransformed**
    ```java
    @Test
    void dispatchActionSubclassLeftUntransformed() {
        rewriteRun(
            spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                assertThat(rows).hasSize(1)
                    .first()
                    .satisfies(row -> assertThat(row.getIssue()).contains("DispatchAction"))
            ),
            java(
                """
                package com.example.action;
                import org.apache.struts.action.DispatchAction;
                import org.apache.struts.action.ActionForm;
                import org.apache.struts.action.ActionForward;
                import org.apache.struts.action.ActionMapping;
                import javax.servlet.http.HttpServletRequest;
                import javax.servlet.http.HttpServletResponse;
                public class ProductAction extends BaseDispatchAction {
                    public ActionForward list(ActionMapping mapping, ActionForm form,
                            HttpServletRequest request, HttpServletResponse response) {
                        return mapping.findForward("list");
                    }
                }
                """
                // No "after" — file must remain unchanged
            )
        );
    }
    ```
    
    > **Note:** In Test 14, `BaseDispatchAction` is not imported from Struts — the test verifies the naming-convention guard (`endsWith("DispatchAction")`). Because `hasStrutsActionImport` checks for any `org.apache.struts` import (and the file imports `DispatchAction`), the class will pass the import guard. The `endsWith("DispatchAction")` guard then catches it.

- [x] **Task 5 — Build verification (AC: 5)**
  - [x] Run `./gradlew build` in `strutsforge-recipes/` — all tests pass (existing 11 + new 3 = 14 total), `recipeCsvValidate` passes.
  - [x] Republish to local Maven repo: `./gradlew publishToMavenLocal`.

## Dev Notes

### File to modify

```
strutsforge/strutsforge-recipes/
└── src/main/java/com/strutsforge/recipes/
    └── StrutsActionToController.java       ← MODIFY (3 targeted changes)
└── src/test/java/com/strutsforge/recipes/
    └── StrutsActionToControllerTest.java   ← MODIFY (add 3 tests, append after test 11)
```

No other files need to change. Do NOT modify Python orchestrator code, the master recipe YAML, or any other recipe.

### Exact locations in `StrutsActionToController.java`

The three code changes are surgical — do NOT refactor surrounding logic.

**Change 1 — line ~89: DispatchAction guard (extend to subclass names)**
```java
// OLD:
if ("DispatchAction".equals(extendsName)) {

// NEW:
if (extendsName.endsWith("DispatchAction")) {
```

**Change 2 — line ~100: indirect-subclass gate**
```java
// OLD:
if (!"Action".equals(extendsName)) {
    return super.visitClassDeclaration(cd, ctx);
}

// NEW:
if (!extendsName.endsWith("Action")) {
    return super.visitClassDeclaration(cd, ctx);
}

// ADD immediately after (before idempotency check):
boolean isAbstract = cd.getModifiers().stream()
        .anyMatch(m -> m.getType() == J.Modifier.Type.Abstract);
if (isAbstract) {
    gapTable.insertRow(ctx, new StrutsGapTable.Row(
            cu.getSourcePath().toString(),
            cd.getName().getSimpleName(),
            "Abstract Action subclass: intermediate base class cannot be deterministically converted.",
            "abstract class " + cd.getName().getSimpleName() + " extends " + extendsName,
            "Manually convert to an abstract Spring MVC base controller or extract shared security/utility logic into a HandlerInterceptor or @ControllerAdvice."
    ));
    return cd;
}
```

**Change 3 — inside visitClassDeclaration, after `cd = super.visitClassDeclaration(cd, ctx)` and BEFORE `String oldSimpleName = ...`**

Capture `oldSimpleName` FIRST (it moves to before `super.visitClassDeclaration` to also serve the gap emission):
```java
// Capture BEFORE super.visitClassDeclaration call, so it's available for the gap row:
String oldSimpleName = cd.getName().getSimpleName();

// Visit children (handles execute() method transformation if present):
cd = super.visitClassDeclaration(cd, ctx);

// After child processing: if no handler method was generated, emit a gap
boolean hasHandlerMethod = cd.getBody().getStatements().stream()
        .filter(s -> s instanceof J.MethodDeclaration)
        .map(s -> (J.MethodDeclaration) s)
        .flatMap(m -> m.getLeadingAnnotations().stream())
        .anyMatch(a -> "RequestMapping".equals(a.getSimpleName()));
if (!hasHandlerMethod) {
    gapTable.insertRow(ctx, new StrutsGapTable.Row(
            cu.getSourcePath().toString(),
            oldSimpleName,
            "No execute() method found in class body: handler method requires manual conversion. " +
            "The class may use a non-standard dispatch pattern (e.g. lmsExecute()) inherited from a base class.",
            "extends " + extendsName + " (no execute() in class body)",
            "Add a @RequestMapping handler method that contains or delegates to the business logic " +
            "previously invoked by the base class execute() dispatcher."
    ));
}

// Class-level transformations follow (rename, @Controller, remove extends, imports, package rename)...
// NOTE: The existing code already declares `String oldSimpleName = cd.getName().getSimpleName();`
// at this location. Move that declaration UP to before super.visitClassDeclaration (done above),
// so the gap row can reference the pre-rename name.
```

**Change 4 — line ~172: visitMethodDeclaration guard (match same condition)**
```java
// OLD:
if (!"Action".equals(enclosingExtendsName)) {

// NEW:
if (enclosingExtendsName == null || !enclosingExtendsName.endsWith("Action")) {
```

### Critical pitfalls to avoid

1. **Do NOT change `"DispatchAction".equals(extendsName)` for the method visitor** — `visitMethodDeclaration` is only called on concrete methods, and since abstract classes return early before children are visited (due to the new abstract guard), DispatchAction subclasses also return early at the class level. The method visitor's only job is to process `execute()` methods in classes that passed the class-level checks.

2. **`oldSimpleName` is currently declared after `super.visitClassDeclaration(cd, ctx)`** in the existing code (line ~113). You must move it to BEFORE the `super` call so it's available for both the gap row AND the rename logic. Verify the existing code's line placement before applying the change.

3. **Test 12 expected "after" output**: When `LeadAction extends SecuredAction` is transformed:
   - The `ActionForm` import is removed (`maybeRemoveImport` for `ActionForm` in existing code)
   - The `ActionForward` and `ActionMapping` imports are also removed by existing code
   - Only struts imports referenced in the remaining method body survive (none in this case since `lmsExecute` still uses `ActionForward` and `ActionMapping`)
   - **Re-verify the exact expected output by running the test once and observing the diff.** Do NOT guess the "after" content. The `ActionForm` import removal is unconditional; `ActionForward`/`ActionMapping` removals use `maybeRemoveImport` (reference-based). Since `lmsExecute` still references these types, `maybeRemoveImport` may NOT remove them.
   - If the test fails on the expected output, adjust the "after" to match what OpenRewrite actually produces and re-run. The test logic (gap row assertion + class-level transformation) is what matters; the exact import ordering is secondary.

4. **`hasStrutsActionImport` check**: `LeadAction` imports from `org.apache.struts.action.*` (ActionErrors, ActionForm, etc.) so `hasStrutsActionImport` returns true. The check is package-prefix-based (`startsWith("org.apache.struts")`), not import-of-Action-specifically. No change needed here.

5. **TypeValidation.none()** is already set in test defaults — Struts 1 JARs are not on classpath. The `SecuredAction` type in Test 12 will be an unresolved type. This is fine; the recipe uses AST/naming checks, not type attribution.

### Architecture compliance

- **One recipe per class** (arch §3): Only `StrutsActionToController.java` is modified — no new recipe class.
- **Prefer-gap-over-guess** (arch §3): abstract classes → gap; missing execute → gap; DispatchAction subclasses → gap. Never speculative transformation.
- **Idempotent** (arch §3): The abstract-class guard emits a gap but leaves the tree unchanged. The indirect-subclass path produces the same `@Controller` class on re-run (idempotency check at line ~105 catches the `@Controller` already present). Verify idempotency by running the existing Test 3 — it should still pass.
- **No collateral edits** (arch §3): Changes are scoped to the single class being visited.
- **RewriteTest required** (arch §3): Tests 12, 13, 14 satisfy this for the new branches.
- **Gap id format** (arch §4): Gap rows emitted via `StrutsGapTable.insertRow` — IDs are auto-assigned by the data table mechanism. No manual ID management needed.

### Context from story 1.6 dev notes (do NOT repeat these mistakes)

- `JavaType.Unknown` implements `JavaType.FullyQualified` and returns `"<unknown>"` as FQN. `resolveExtendsSimpleName` already handles this correctly via J.Identifier-first AST check. Do NOT change this method.
- `maybeAddImport` with `onlyIfReferenced=true` (default) may silently skip `@RequestMapping`. The existing workaround (`doAfterVisit(new AddImport<>(..., false))`) is already in place — do not remove it.
- Import ordering in test "after": OpenRewrite places new Spring imports before existing `javax.*` imports. Test 12's expected output must reflect this.

### Struts-crud app mapping (why this fix matters)

From the investigation (`_bmad-output/implementation-artifacts/investigations/openrewrite-action-conversion-investigation.md`):
- `LeadAction`, `LeadListingAction`, `LanguageAction`, `LogoutAction` all extend `SecuredAction` → currently skipped silently.
- `SecuredAction extends Action` (abstract) → currently incorrectly transformed.
- `LoginAction extends Action` (direct, concrete) → already works correctly.
- After this fix: 4 concrete classes will be transformed; `SecuredAction` will emit a gap; `LoginAction` behaviour unchanged.

### References

- [Source: investigations/openrewrite-action-conversion-investigation.md] — root cause analysis, confirmed findings
- [Source: strutsforge-recipes/src/main/java/com/strutsforge/recipes/StrutsActionToController.java] — file being modified; read fully before editing
- [Source: architecture.md#3. Recipe Authoring Conventions] — prefer-gap-over-guess, idempotent, RewriteTest required
- [Source: architecture.md#D5 — Recipe Module Layout & Composition] — one recipe per class

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Debug Log References

- Test 12 ("after" content): First run failed because OpenRewrite removes `ActionForm`/`ActionForward`/`ActionMapping` imports via `maybeRemoveImport` even when referenced in an unresolved method signature (TypeValidation.none() + Struts not on classpath). `ActionErrors` is NOT in the `maybeRemoveImport` list so it survives. Import order: remaining Struts import first, then Spring imports, blank line, then javax. Corrected the expected "after" to match actual OpenRewrite output.

### Completion Notes List

- Task 1: Extended DispatchAction guard from exact-match `"DispatchAction".equals(extendsName)` to `extendsName.endsWith("DispatchAction")`. Changed indirect-subclass gate from `!"Action".equals(extendsName)` to `!extendsName.endsWith("Action")`. Added abstract-class guard immediately after the endsWith check — emits a gap row and returns the class unchanged.
- Task 2: Updated `visitMethodDeclaration` guard from `!"Action".equals(enclosingExtendsName)` to `enclosingExtendsName == null || !enclosingExtendsName.endsWith("Action")`, matching the class-level condition.
- Task 3: Moved `oldSimpleName` capture to before `super.visitClassDeclaration`. After child processing, checks `hasHandlerMethod` via stream over body statements looking for `@RequestMapping` annotation. Emits a gap row if no handler method was produced.
- Task 4: Added Tests 12, 13, 14 to `StrutsActionToControllerTest.java`. All 14 tests pass (81 total including parameterized variants).
- Task 5: `./gradlew build` → BUILD SUCCESSFUL. `./gradlew publishToMavenLocal` → BUILD SUCCESSFUL.

### File List

- strutsforge/strutsforge-recipes/src/main/java/com/strutsforge/recipes/StrutsActionToController.java
- strutsforge/strutsforge-recipes/src/test/java/com/strutsforge/recipes/StrutsActionToControllerTest.java

## Change Log

- 2026-06-14: Story 1.10 implemented. Extended `StrutsActionToController` with indirect inheritance support (`endsWith("Action")` / `endsWith("DispatchAction")` guards), abstract-class gap emission, missing-execute-method gap emission, and `visitMethodDeclaration` parity fix. Added 3 new `RewriteTest` cases (Tests 12–14); all 14 tests pass.
