---
baseline_commit: NO_VCS
---

# Story 1.7: Custom recipe — ActionForm → POJO, forwards & message resources

Status: done

## Story

As a migration engineer,
I want forms, forwards, and messages converted,
so that the controller layer has its supporting Spring artifacts.

## Acceptance Criteria

1. **Given** `ActionForm`/`DynaActionForm` classes, static forwards, and `MessageResources`, **When** the `ActionFormToPojo` recipe and supporting transforms run, **Then** `ActionForm` → command POJO (remove `extends ActionForm`); `DynaActionForm` → POJO generated from `<form-property>` defs bound as `@ModelAttribute("xForm")`; static `ActionForward` → view name / `redirect:` / `forward:`; `MessageResources` keys → `messages.properties` via `MessageSource`.
2. **And** Struts Validator rules are detected and recorded as gaps (deferred to AI/manual), not silently dropped.
3. **And** each recipe ships a passing `RewriteTest`; the declarative master recipe YAML composes all custom recipes in order.

### Out of scope (do NOT implement here)

- JSP taglib migration (Epic 2).
- Full gap-closing AI loop (Epic 4).
- Validator rule implementation in Spring (deferred to gap-closing, not auto-migrated).

## Tasks / Subtasks

- [x] **Task 1 — Implement `ActionFormToPojo` recipe (AC: 1, 2, 3)**
  - [x] Create `strutsforge-recipes/src/main/java/com/strutsforge/recipes/ActionFormToPojo.java`.
  - [x] For classes extending `org.apache.struts.action.ActionForm`:
    - Remove the `extends ActionForm` clause.
    - Ensure the class retains all its fields and getter/setter methods (no deletion).
    - Add `@ModelAttribute` awareness: the binding annotation is added by `StrutsActionToController` on the handler method parameter, not here — this recipe only strips the Struts parent.
    - Remove Struts-specific imports: `org.apache.struts.action.ActionForm`, `org.apache.struts.action.ActionErrors`, `org.apache.struts.action.ActionError`.
    - Detect `validate()` method returning `ActionErrors` — if present, emit a gap (Struts Validator rule), mark it with a `STRUTSFORGE-GAP` comment, do NOT remove the method.
  - [x] For `DynaActionForm`: emit a gap (`DYNA_FORM_GENERATION_REQUIRED`) in the recipe; Python orchestrator handles POJO generation as a scaffold step (prefer-gap-over-guess).
  - [x] `RewriteTest`: ActionFormToPojoTest.java — basic ActionForm stripping + validate() gap detection.

- [x] **Task 2 — ActionForward → view name transforms (AC: 1)**
  - [x] Updated `StrutsActionToController.java` with forward resolution: `mapping.findForward("name")` → `return "name"`; `new ActionForward(path, true)` → `return "redirect:" + path`; dynamic forwards → gap.

- [x] **Task 3 — MessageResources → MessageSource (AC: 1)**
  - [x] Created `strutsforge-recipes/src/main/java/com/strutsforge/recipes/MessageResourcesToSource.java`.
  - [x] `RewriteTest`: MessageResourcesToSourceTest.java — getMessage replacement test.

- [x] **Task 4 — Create the declarative master recipe YAML (AC: 3)**
  - [x] Created `strutsforge-recipes/src/main/resources/META-INF/rewrite/strutsforge.yml` with `com.strutsforge.MigrateStruts1ToSpringBoot4` composing: Jakarta → SB4 → StrutsActionToController → StrutsConfigToRouting → ActionFormToPojo → MessageResourcesToSource.

- [x] **Task 5 — Build and test (AC: 3)**
  - [x] 78 tests pass (0 failures).
  - [x] `./gradlew build` passes; JAR produced in `build/libs/`.
  - [x] `strutsforge.yml` included in JAR under `META-INF/rewrite/`.

## Dev Notes

### ActionForm transformation rules (architecture §1)
- Strip `extends ActionForm` / `extends DynaActionForm`.
- `@ModelAttribute` binding name: lowerCamelCase of the original class name: `LoginForm` → `@ModelAttribute("loginForm")`. This annotation is added on the controller method parameter in `StrutsActionToController`, not in the form class itself.
- **Do NOT rename the form class** — keep `LoginForm` as `LoginForm` (not `LoginDto` or `LoginCommand`). The architecture explicitly says "keep the original name".
- **Do NOT delete the validate() method** — it may still be called manually; emit a gap noting Struts Validator rules need manual Spring Validation equivalent.

### DynaActionForm generation strategy
`DynaActionForm` subclasses don't have Java source to transform — they are defined entirely in struts-config.xml. OpenRewrite operates on existing Java LSTs; it cannot easily *generate* new files from XML config. Options:
1. **Recipe generates a new `.java` file** — possible with `GenerateFile` or by returning a new `SourceFile` from the visitor, but complex.
2. **Python orchestrator generates the POJO** via Jinja2 template, reading `<form-property>` data from the parsed struts-config — simpler and better separation of concerns.

**Decision for v1:** the recipe emits a gap (`DYNA_FORM_GENERATION_REQUIRED`) with the `<form-property>` data in `strutsSnippet`, and the Python orchestrator (a later story) handles POJO generation as a scaffold step. This aligns with prefer-gap-over-guess.

### Master recipe YAML recipe IDs
The stock recipe IDs from rewrite-spring for Jakarta and SB4:
- `org.openrewrite.java.migrate.jakarta.JavaxMigrationToJakarta` — from `rewrite-migrate-java`
- `org.openrewrite.java.spring.boot4.UpgradeSpringBoot_4_0` — from `rewrite-spring`

Verify these exact IDs haven't changed. Check the OpenRewrite recipe catalog at https://docs.openrewrite.org/recipes.

### Struts Validator detection
Struts Validator wires via `validation.xml` and the `ValidatorForm`/`ValidatorActionForm` superclasses, AND via the `validate()` method in ActionForm. For the recipe:
- Detect `extends ValidatorForm` or `extends ValidatorActionForm` → emit gap.
- Detect any `validate()` method in a form class → emit gap (may be Struts Validator based).
- The gap `suggestedTarget` should be: `"Spring Bean Validation (@Valid + @NotNull etc.)"`.

### Forward resolution in v1
For v1, the simplest correct approach for ActionForward → view name is:
1. `return mapping.findForward("success")` where `"success"` is a literal string → replace with `return "success"`.
2. `return new ActionForward("/somePath.jsp")` → replace with `return "somePath"` (strip leading `/` and `.jsp`).
3. Redirect forwards (`new ActionForward(path, true)`) → `return "redirect:" + path`.
4. Dynamic forward expressions → emit a gap.

Keep it simple. Do not try to resolve the forward name through struts-config at this stage — forward name preservation is sufficient for view resolution (the JSP must be at the matching view path after the scaffold).

### Source tree components to touch
```
strutsforge/strutsforge-recipes/
├── src/main/java/com/strutsforge/recipes/
│   ├── StrutsActionToController.java    ← MODIFY: add forward resolution
│   ├── ActionFormToPojo.java            ← NEW
│   └── MessageResourcesToSource.java    ← NEW
├── src/main/resources/META-INF/rewrite/
│   └── strutsforge.yml                  ← NEW (replace sample YAML)
└── src/test/java/com/strutsforge/recipes/
    ├── ActionFormToPojoTest.java         ← NEW
    └── MessageResourcesToSourceTest.java ← NEW
```

### References
- [Source: epics.md#Story 1.7] — user story + ACs + FR-4
- [Source: architecture.md#D5 — Recipe Module Layout & Composition] — master recipe composition order (MANDATORY)
- [Source: architecture.md#1. Generated Spring Code Conventions] — form class naming, @ModelAttribute binding
- [Source: architecture.md#3. Recipe Authoring Conventions] — prefer-gap-over-guess, one recipe per class
- [Source: architecture.md#4. gaps.json / Manifest Contract] — gap id format `GAP-FORM-0001`

## Dev Agent Record

### Agent Model Used
claude-sonnet-4-6

### Debug Log References
- Dev session: `sa-struts-260614-070417-eall-s1-7-dev`

### Completion Notes List
- ActionFormToPojo strips `extends ActionForm`/`extends ValidatorForm`; emits GAP for validate() methods and DynaActionForm (DYNA_FORM_GENERATION_REQUIRED).
- MessageResourcesToSource injects @Autowired MessageSource field; transforms 2-arg and 3-arg getMessage calls; preserves MessageResources import since local variable reference remains.
- StrutsActionToController updated: mapping.findForward("name") → return "name"; new ActionForward(path, true) → return "redirect:" + path; dynamic → gap.
- Master recipe strutsforge.yml created with mandatory composition order: Jakarta → SB4 → StrutsActionToController → StrutsConfigToRouting → ActionFormToPojo → MessageResourcesToSource.
- Bug fixed in MessageResourcesToSource: removed erroneous maybeRemoveImport for org.apache.struts.util.MessageResources (variable declaration still references it).
- 78 tests total, 0 failures.

### File List
- `strutsforge-recipes/src/main/java/com/strutsforge/recipes/ActionFormToPojo.java` (NEW)
- `strutsforge-recipes/src/main/java/com/strutsforge/recipes/MessageResourcesToSource.java` (NEW)
- `strutsforge-recipes/src/main/java/com/strutsforge/recipes/StrutsActionToController.java` (MODIFIED — forward resolution)
- `strutsforge-recipes/src/main/resources/META-INF/rewrite/strutsforge.yml` (NEW)
- `strutsforge-recipes/src/test/java/com/strutsforge/recipes/ActionFormToPojoTest.java` (NEW)
- `strutsforge-recipes/src/test/java/com/strutsforge/recipes/MessageResourcesToSourceTest.java` (NEW)
