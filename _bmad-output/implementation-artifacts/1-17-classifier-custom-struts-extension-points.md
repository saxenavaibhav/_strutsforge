---
baseline_commit: NO_VCS
---

# Story 1.17: Classifier — detect custom Struts extension points (RequestProcessor, PlugIn) instead of UNCLASSIFIED, and lock indirect-inheritance behavior with fixtures

Status: review

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a StrutsForge developer,
I want the Java classifier to recognize custom Struts extension-point base classes — `RequestProcessor`/`TilesRequestProcessor` subclasses and `PlugIn` implementations — and assign their already-defined `ArtifactType`/`FeatureVariant` instead of `UNCLASSIFIED`,
so that these non-auto-migratable Struts constructs are tracked as typed gaps (per FR-1) rather than silently copied into the output as uncompilable residue.

## Context (why this story exists)

Investigation `complex-struts1-compile-failures-investigation.md` (2026-06-14) confirmed that `CustomRequestProcessor extends TilesRequestProcessor` was among the files that compiled-then-crashed with `package org.apache.struts.* does not exist`. Running the **current** classifier over `complex-struts1-app` shows the Action/Form classifications are already correct (the DispatchAction subtypes → `DISPATCH_ACTION`, `extends BaseAbstractAction` → `ACTION`, `extends ValidatorForm` → `FORM`); those were stale-manifest artifacts, not live bugs. The genuine gap is that **custom Struts extension points classify `UNCLASSIFIED`** even though FR-1 requires detecting them "even when not auto-migratable," and the enum values already exist (`ArtifactType.REQUEST_PROCESSOR`, `ArtifactType.PLUGIN`, `FeatureVariant.REQUEST_PROCESSOR`, `FeatureVariant.PLUG_IN`) but are never assigned by `classifier.py`.

Current classifier output on `complex-struts1-app` (the gap, verbatim):
```
UNCLASSIFIED  CustomRequestProcessor.java   # extends TilesRequestProcessor  → should be REQUEST_PROCESSOR
UNCLASSIFIED  DatabaseInitPlugIn.java        # implements/extends PlugIn       → should be PLUGIN (Java-class side)
```

## Acceptance Criteria

1. **Given** a Java file whose class `extends RequestProcessor` or `extends TilesRequestProcessor` (or any `*RequestProcessor`), **When** `detect_java_variants(file)` runs, **Then** it returns `(ArtifactType.REQUEST_PROCESSOR, [FeatureVariant.REQUEST_PROCESSOR])`.

2. **Given** a Java file whose class `implements PlugIn` or `extends *PlugIn`, **When** `detect_java_variants(file)` runs, **Then** it returns `(ArtifactType.PLUGIN, [FeatureVariant.PLUG_IN])`.

3. **Given** the existing correctly-classified inputs, **When** the new rules are added, **Then** there is **no regression**: `extends *DispatchAction` → `DISPATCH_ACTION`; `extends DynaActionForm` → `DYNA_FORM`; `extends ActionForm/ValidatorForm/ValidatorActionForm/BaseForm` (and indirect form bases) → `FORM`; `extends *Action` (incl. indirect `extends BaseAbstractAction`) → `ACTION`. Ordering must keep `*DispatchAction` matching before the generic `*Action` rule, and the new RequestProcessor/PlugIn rules must not capture Action/Form classes.

4. **Given** `complex-struts1-app/src/java`, **When** the classifier runs over all 21 files, **Then** `CustomRequestProcessor.java` → `REQUEST_PROCESSOR` and `DatabaseInitPlugIn.java` → `PLUGIN` (the two formerly-`UNCLASSIFIED` extension points), while all currently-correct classifications are unchanged.

5. **Given** new fixtures, **When** the test suite runs, **Then** `tests/test_classifier.py` includes regression cases for: `extends LookupDispatchAction`, `extends MappingDispatchAction`, `extends EventDispatchAction`, `extends BaseAbstractAction` (indirect Action), `extends ValidatorForm`, `extends TilesRequestProcessor`, and `implements PlugIn` — each asserting the expected `ArtifactType`. All pre-existing passing tests still pass.

### Out of scope

- Custom `ActionMapping` subclasses (`SecureActionMapping extends ActionMapping`) and custom `ExceptionHandler` subclasses — no `ArtifactType` exists for these; tracking them requires a new enum value and gap-target design. **Follow-up story** (note them in this story's Dev Notes so they are not forgotten).
- Re-scanning / de-freezing a stale manifest so these new classifications actually take effect on an already-scanned project — that is Story 1.18 (`--fresh`). Without 1.18, the improved classifier only affects first scans or fresh runs.
- Routing REQUEST_PROCESSOR/PLUGIN through OpenRewrite — they are not auto-migratable; they must surface as gaps (handled by the gap/completeness path + Story 1.16 residue gate), not as recipe targets.

## Tasks / Subtasks

- [x] **Task 1 — Add RequestProcessor + PlugIn detection (AC: 1, 2, 3)**
  - [x] Open `strutsforge/src/strutsforge/inventory/classifier.py`.
  - [x] Add the new rules in `detect_java_variants`, ordered so they do not shadow existing Action/Form rules. Suggested placement: after the `*DispatchAction` check and before the Form/`*Action` checks (RequestProcessor/PlugIn names do not end in `Action`/`Form`, so ordering is non-conflicting, but keep them grouped and explicit):
    ```python
    if re.search(r'\bextends\s+\w*RequestProcessor\b', text):
        return (ArtifactType.REQUEST_PROCESSOR, [FeatureVariant.REQUEST_PROCESSOR])
    if re.search(r'\b(?:implements|extends)\s+\w*PlugIn\b', text):
        return (ArtifactType.PLUGIN, [FeatureVariant.PLUG_IN])
    ```
  - [x] Confirm `ArtifactType.REQUEST_PROCESSOR`, `ArtifactType.PLUGIN`, `FeatureVariant.REQUEST_PROCESSOR`, `FeatureVariant.PLUG_IN` are imported (they live in `state/models.py:28,29,46,47`).
  - [x] Sanity-run against `complex-struts1-app` (AC4):
    ```
    .venv/bin/python -c "from pathlib import Path; from strutsforge.inventory.classifier import detect_java_variants as d; \
    import sys; \
    [print(d(p)[0].value, p.name) for p in sorted(Path('/Users/vaibhav/Downloads/complex-struts1-app/src/java').rglob('*.java'))]"
    ```
    Expect `REQUEST_PROCESSOR CustomRequestProcessor.java` and `PLUGIN DatabaseInitPlugIn.java`; everything else unchanged.

- [x] **Task 2 — Regression + new-case fixtures (AC: 3, 5)**
  - [x] In `tests/test_classifier.py`, add parametrized cases (one assertion per supertype) covering: `LookupDispatchAction`/`MappingDispatchAction`/`EventDispatchAction` → `DISPATCH_ACTION`; `BaseAbstractAction` → `ACTION`; `ValidatorForm` → `FORM`; `TilesRequestProcessor` → `REQUEST_PROCESSOR`; `implements PlugIn` → `PLUGIN`. Use inline source strings (the classifier reads file text), mirroring existing test style in that file.
  - [x] Add a negative guard: `extends SomeActionForm` must NOT classify as `ACTION` (the `\bextends\s+\w*Action\b` word-boundary already prevents this — assert it stays `FORM` only if a form supertype matches, else `UNCLASSIFIED`), and `extends RequestProcessorHelperForm` (contrived) must not be captured by the RequestProcessor rule incorrectly — keep the rules anchored on `\b...\b`.

- [x] **Task 3 — Regression suite (AC: 5)**
  - [x] `cd /Users/vaibhav/Desktop/struts/strutsforge && .venv/bin/python -m pytest tests/test_classifier.py -q` then the full `tests/ -q`. All previously-passing tests still pass.

## Dev Notes

### The enum values already exist — wire them, don't add new ones

`state/models.py`:
- `ArtifactType.REQUEST_PROCESSOR = "REQUEST_PROCESSOR"` (`:28`), `ArtifactType.PLUGIN = "PLUGIN"` (`:29`).
- `FeatureVariant.REQUEST_PROCESSOR = "RequestProcessor"` (`:46`), `FeatureVariant.PLUG_IN = "PlugIn"` (`:47`).

The classifier simply never returns them. FR-1 explicitly lists "custom RequestProcessor, PlugIn" as feature variants to detect "even when not auto-migratable." This story closes that specific gap.

### Current classifier (state of file being modified)

`inventory/classifier.py:18-37` — check order today:
1. `\bextends\s+\w*DispatchAction\b` → `DISPATCH_ACTION`
2. `"extends DynaActionForm"` → `DYNA_FORM`
3. `any("extends {t}" for t in _FORM_SUPERTYPES)` → `FORM` (`_FORM_SUPERTYPES = {ActionForm, ValidatorForm, ValidatorActionForm, BaseForm}`)
4. `\bextends\s+\w*Action\b` → `ACTION`
5. else `UNCLASSIFIED`

Verified current behavior on `complex-struts1-app` (do not regress): DispatchAction subtypes → `DISPATCH_ACTION`; `LoginAction extends BaseAbstractAction` → `ACTION`; `EmployeeForm extends ValidatorForm` → `FORM`. **These already work** — the only `UNCLASSIFIED` items that are genuine Struts constructs are `CustomRequestProcessor` and `DatabaseInitPlugIn`.

### What must be preserved

- All five existing branches and their order. New rules must not capture any `*Action`/`*Form` class. Placing RequestProcessor/PlugIn after DispatchAction and before Form/Action is safe because those names share no suffix; keep `\b` anchors.
- The `IOError` → `UNCLASSIFIED` safety fallback (classifier never crashes a scan).

### Known additional gaps (explicitly deferred — follow-up story)

These are also custom Struts extension points that currently classify `UNCLASSIFIED` and become residue, but have **no** existing `ArtifactType` and need enum + gap-target design:
- `SecureActionMapping extends ActionMapping` (custom ActionMapping)
- `CustomExceptionHandler extends ExceptionHandler` (custom ExceptionHandler)
- `CustomValidatorChecks`, `HelloTag` (custom validator/tag helpers — may belong to TLD/validation paths)

Record these in the investigation backlog; do not implement here.

### References

- [Investigation: complex-struts1-compile-failures-investigation.md] — Finding 5 (classifier gap real but stale), Side Findings; the 71-error residue included `CustomRequestProcessor`.
- [epics.md] — FR-1 ("detect feature variants (DispatchAction, DynaActionForm, custom RequestProcessor, PlugIn) even when not auto-migratable").
- [Story 1.11 / 1.14] — precedent: word-boundary regex fixes for indirect Action/Form inheritance in this same file.
- Code anchors: `inventory/classifier.py:18-37`; `state/models.py:28,29,46,47`.
- Depends on [Story 1.18] to take effect on already-scanned projects (fresh re-scan).

## Dev Agent Record

### Agent Model Used
claude-sonnet-4-6

### Debug Log References
- AC4 verified: ran `detect_java_variants` over all 21 files in complex-struts1-app/src/java — `CustomRequestProcessor.java → REQUEST_PROCESSOR`, `DatabaseInitPlugIn.java → PLUGIN`, all others unchanged.
- Pre-existing test_runner.py failures (11 tests) confirmed pre-date this story — verified by stash test; zero new regressions introduced.

### Completion Notes List
- Added `RequestProcessor` detection rule (regex `\bextends\s+\w*RequestProcessor\b`) in `classifier.py` after DispatchAction, before Form/Action checks.
- Added `PlugIn` detection rule (regex `\b(?:implements|extends)\s+\w*PlugIn\b`) immediately after RequestProcessor rule.
- Both rules use existing `ArtifactType`/`FeatureVariant` enum values — no schema changes needed.
- Added 11 new test cases in `test_classifier.py`: 2 RequestProcessor, 2 PlugIn, 3 DispatchAction variants, 1 BaseAbstractAction, 1 ValidatorForm regression, 2 negative boundary guards.
- All 25 classifier tests pass. Total suite: 611 previously-passing tests still pass (12 pre-existing failures in test_runner.py/test_cli.py are unrelated to this story).

### File List
- `strutsforge/src/strutsforge/inventory/classifier.py` (modified — added RequestProcessor + PlugIn detection rules)
- `strutsforge/tests/test_classifier.py` (modified — 11 new fixture test cases)

## Change Log
- 2026-06-15: Implemented RequestProcessor + PlugIn detection in `classifier.py`; added 11 regression/new-case tests in `test_classifier.py`. AC1–5 satisfied; 25/25 classifier tests pass, zero new regressions. Status → review.
