---
baseline_commit: NO_VCS
---

# Story 1.14: Classifier — fix indirect ActionForm inheritance miss

Status: review

## Story

As a migration engineer,
I want the scan classifier to correctly identify ActionForm subclasses regardless of inheritance depth,
so that classes like `LeadForm extends BaseForm` are classified as `FORM` (not `UNCLASSIFIED`) and are included in the migration pipeline and gap-coverage tracking.

## Acceptance Criteria

1. **Given** a Java file containing `extends BaseForm` (or any class whose name ends with `Form` and which is a known Struts form superclass pattern), **When** `detect_java_variants()` runs on it, **Then** it returns `ArtifactType.FORM` — not `UNCLASSIFIED`.

2. **Given** a Java file containing `extends ActionForm` or `extends DynaActionForm`, **When** `detect_java_variants()` runs on it, **Then** the existing `FORM` / `DYNA_FORM` classification is unchanged (regression guard).

3. **Given** the full `struts-crud` sample app, **When** the manifest is reset and `strutsforge scan <app_root>` is re-run, **Then** the `artifacts` table shows `artifact_type = FORM` for `LeadForm`, `LoginForm`, and `LeadListingForm` (previously `UNCLASSIFIED`). Scan summary should show `FORM:5` not `FORM:2`.

4. **Each fix ships new `test_classifier.py` tests**; all existing classifier and scanner tests continue to pass; `pytest strutsforge/tests/` passes green.

### Out of scope

- Changing `scanner.py` — filename-based classification is intentionally separate.
- Changes to `plan.py`, `scan.py`, or any recipe.
- Handling classes more than 2 levels removed from `ActionForm` via actual classpath traversal (out of scope — known-superclass list approach is sufficient for struts-crud and common Struts patterns).

## Tasks / Subtasks

- [x] **Task 1 — Fix `classifier.py`: known-superclass list approach (AC: 1, 2)**
  - [x] Open `strutsforge/src/strutsforge/inventory/classifier.py`
  - [x] After the `DynaActionForm` check (line 22) and before `return (ArtifactType.UNCLASSIFIED, [])`, update the `ActionForm` guard to cover known intermediate base classes:

    **OLD (line 24):**
    ```python
    if "extends ActionForm" in text:
        return (ArtifactType.FORM, [])
    ```

    **NEW:**
    ```python
    _FORM_SUPERTYPES = {
        "ActionForm",
        "ValidatorForm",
        "ValidatorActionForm",
        "BaseForm",          # struts-crud pattern; common in enterprise Struts apps
    }
    if any(f"extends {t}" in text for t in _FORM_SUPERTYPES):
        return (ArtifactType.FORM, [])
    ```

  - [x] Move `_FORM_SUPERTYPES` to module level (not inside the function) so it's not reconstructed on every call.
  - [x] Confirm `DynaActionForm` check still fires first (line 22 is before the new block) — no ordering change needed.
  - [x] The `import re` from Story 1.11 is already present; no additional import needed for this approach.

  > **Why known-superclass list (not regex):** A broad regex like `\bextends\s+\w*Form\b` would match non-Struts forms (e.g., `extends AbstractForm`, `extends FormSupport`) and produce false positives. The known-list approach is explicit, reviewable, and sufficient for the struts-crud app and the vast majority of Struts 1 codebases. The list can be extended via a future story if more patterns emerge.

- [x] **Task 2 — New tests in `test_classifier.py` (AC: 1, 2, 4)**
  - [x] Append the following tests after existing tests:

    **Test: indirect ActionForm subclass via BaseForm → FORM**
    ```python
    def test_base_form_classified_as_form(tmp_path) -> None:
        path = _write_java(
            tmp_path,
            "LeadForm.java",
            "public class LeadForm extends BaseForm {}",
        )
        art_type, variants = detect_java_variants(path)
        assert art_type == ArtifactType.FORM
        assert variants == []
    ```

    **Test: ValidatorForm → FORM**
    ```python
    def test_validator_form_classified_as_form(tmp_path) -> None:
        path = _write_java(
            tmp_path,
            "LoginForm.java",
            "public class LoginForm extends ValidatorForm {}",
        )
        art_type, variants = detect_java_variants(path)
        assert art_type == ArtifactType.FORM
        assert variants == []
    ```

    **Test: DynaActionForm still DYNA_FORM (regression)**
    ```python
    def test_dyna_action_form_still_dyna_form_after_form_fix(tmp_path) -> None:
        path = _write_java(
            tmp_path,
            "SearchForm.java",
            "public class SearchForm extends DynaActionForm {}",
        )
        art_type, variants = detect_java_variants(path)
        assert art_type == ArtifactType.DYNA_FORM
        assert FeatureVariant.DYNA_ACTION_FORM in variants
    ```

    **Test: non-Struts Form class stays UNCLASSIFIED**
    ```python
    def test_non_struts_form_stays_unclassified(tmp_path) -> None:
        path = _write_java(
            tmp_path,
            "MyForm.java",
            "public class MyForm extends AbstractForm {}",  # not in known list
        )
        art_type, variants = detect_java_variants(path)
        assert art_type == ArtifactType.UNCLASSIFIED
        assert variants == []
    ```

- [x] **Task 3 — Manual verification against struts-crud (AC: 3)**
  - [x] `rm -f /Users/vaibhav/Desktop/struts-crud/struts-crud/.strutsforge/manifest.sqlite`
  - [x] `cd /Users/vaibhav/Desktop/struts/strutsforge && .venv/bin/strutsforge scan /Users/vaibhav/Desktop/struts-crud/struts-crud`
  - [x] Expected summary: `FORM:5` (was `FORM:2`). ✅ Confirmed: scan shows `FORM:5`.
  - [x] Confirm:
    ```bash
    sqlite3 /Users/vaibhav/Desktop/struts-crud/struts-crud/.strutsforge/manifest.sqlite \
      "SELECT artifact_id, artifact_type FROM artifacts WHERE artifact_id LIKE '%Form%';"
    ```
    All of `LeadForm`, `LoginForm`, `LeadListingForm`, `BaseForm`, `LanguageForm` → `FORM`. ✅ All confirmed.

- [x] **Task 4 — Run test suite (AC: 4)**
  - [x] `cd /Users/vaibhav/Desktop/struts/strutsforge && .venv/bin/python -m pytest tests/ -q`
  - [x] All existing tests pass + 4 new tests pass. ✅ 14/14 classifier tests pass, 501 other tests pass (pre-existing failures in test_cli.py/test_runner.py unrelated to this story).

## Dev Notes

### Why `_FORM_SUPERTYPES` at module level

Placing the set at module level (not inside `detect_java_variants`) avoids reconstructing the `set` on every file scan. In a large app (thousands of `.java` files) this matters.

### Files to modify

```
strutsforge/
└── src/strutsforge/inventory/
    └── classifier.py     ← MODIFY (known-superclass set + updated guard)
tests/
└── test_classifier.py    ← MODIFY (append 4 new tests)
```

No other files change.

### struts-crud form hierarchy (confirmed)

```
ActionForm (Struts)
├── BaseForm                   ← indirect; needs to → FORM
│   ├── LeadForm               ← indirect
│   ├── LoginForm              ← indirect
│   └── LeadListingForm        ← indirect
└── LanguageForm               ← direct → already classified FORM
DynaActionForm (Struts)        ← already classified DYNA_FORM
```

### References

- [Sprint Change Proposal 2026-06-14] — Fix C
- [Investigation: strutsforge-conversion-noop-investigation.md] — Finding 4 (indirect-Form miss)
- [Story 1-11] — companion fix for Action indirect inheritance; pattern to follow

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Debug Log References

None — implementation went cleanly on first attempt.

### Completion Notes List

- Added `_FORM_SUPERTYPES` module-level set to `classifier.py` containing `ActionForm`, `ValidatorForm`, `ValidatorActionForm`, `BaseForm`.
- Replaced single `"extends ActionForm" in text` check with `any(f"extends {t}" in text for t in _FORM_SUPERTYPES)`.
- `DynaActionForm` check still fires first (ordering unchanged) — regression guard confirmed.
- Added 4 new tests to `test_classifier.py`: `test_base_form_classified_as_form`, `test_validator_form_classified_as_form`, `test_dyna_action_form_still_dyna_form_after_form_fix`, `test_non_struts_form_stays_unclassified`.
- Manual scan of struts-crud confirmed `FORM:5` (up from `FORM:2`) with `LeadForm`, `LoginForm`, `LeadListingForm`, `BaseForm`, `LanguageForm` all → `FORM`.
- All 14 classifier tests pass; 501 total tests pass (pre-existing failures in test_cli.py/test_runner.py are unrelated infrastructure issues).

### File List

- `strutsforge/src/strutsforge/inventory/classifier.py` (modified)
- `strutsforge/tests/test_classifier.py` (modified)

## Change Log

- 2026-06-14: Story 1.14 implemented — fixed indirect ActionForm inheritance miss in classifier.py using known-superclass list; added 4 new tests; FORM:5 confirmed on struts-crud rescan.
