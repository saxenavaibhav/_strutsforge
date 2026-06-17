---
baseline_commit: NO_VCS
---

# Story 1.15: Engine — fix jar selector to exclude sources/javadoc classifier jars

Status: review

## Story

As a StrutsForge developer,
I want `get_recipe_jar_path` to return only the compiled main JAR (never `-sources.jar` or `-javadoc.jar`),
so that the logged `recipe_jar` value is always accurate and a future architecture change that passes the JAR directly does not silently use an unloadable artifact.

## Acceptance Criteria

1. **Given** `strutsforge-recipes/build/libs/` contains `strutsforge-recipes-0.1.0-SNAPSHOT.jar`, `strutsforge-recipes-0.1.0-SNAPSHOT-sources.jar`, and `strutsforge-recipes-0.1.0-SNAPSHOT-javadoc.jar`, **When** `get_recipe_jar_path(recipes_root)` is called, **Then** it returns the path ending in `strutsforge-recipes-0.1.0-SNAPSHOT.jar` (the main jar, not sources or javadoc).

2. **Given** only a `-sources.jar` exists (no main jar), **When** `get_recipe_jar_path` is called, **Then** it returns `None` (same as "not found").

3. **Given** the existing test suite, **When** the fix is applied, **Then** all tests pass (no regressions).

### Out of scope

- Changing `run_rewrite` to accept and use the JAR path directly (architectural change, out of scope).
- Rebuilding or publishing the recipe JAR.

## Tasks / Subtasks

- [x] **Task 1 — Fix `get_recipe_jar_path` (AC: 1, 2)**
  - [x] Open `strutsforge/src/strutsforge/engine/recipes.py`
  - [x] Replace lines 12-18:

    **OLD:**
    ```python
    def get_recipe_jar_path(recipes_root: Path) -> Path | None:
        """Return the most recently modified strutsforge-recipes JAR, or None if not found."""
        pattern = "strutsforge-recipes-*.jar"
        candidates = list((recipes_root / "build" / "libs").glob(pattern))
        if not candidates:
            return None
        return max(candidates, key=lambda p: p.stat().st_mtime)
    ```

    **NEW:**
    ```python
    _JAR_CLASSIFIER_SUFFIXES = ("-sources.jar", "-javadoc.jar", "-tests.jar")

    def get_recipe_jar_path(recipes_root: Path) -> Path | None:
        """Return the most recently modified strutsforge-recipes main JAR, or None if not found.

        Excludes classifier jars (-sources, -javadoc, -tests) which contain no compiled classes.
        """
        pattern = "strutsforge-recipes-*.jar"
        candidates = [
            p for p in (recipes_root / "build" / "libs").glob(pattern)
            if not any(p.name.endswith(suffix) for suffix in _JAR_CLASSIFIER_SUFFIXES)
        ]
        if not candidates:
            return None
        return max(candidates, key=lambda p: p.stat().st_mtime)
    ```

- [x] **Task 2 — Add tests (AC: 1, 2, 3)**
  - [x] In `tests/test_recipes.py` (create if absent):
    ```python
    from pathlib import Path
    import pytest
    from strutsforge.engine.recipes import get_recipe_jar_path

    def test_get_recipe_jar_path_excludes_sources_and_javadoc(tmp_path):
        libs = tmp_path / "build" / "libs"
        libs.mkdir(parents=True)
        main_jar = libs / "strutsforge-recipes-0.1.0-SNAPSHOT.jar"
        sources_jar = libs / "strutsforge-recipes-0.1.0-SNAPSHOT-sources.jar"
        javadoc_jar = libs / "strutsforge-recipes-0.1.0-SNAPSHOT-javadoc.jar"
        main_jar.touch()
        sources_jar.touch()
        javadoc_jar.touch()
        # Make sources newer (the bug: sources would have been selected by mtime)
        import time; time.sleep(0.01)
        sources_jar.touch()
        result = get_recipe_jar_path(tmp_path)
        assert result == main_jar

    def test_get_recipe_jar_path_returns_none_when_only_sources_present(tmp_path):
        libs = tmp_path / "build" / "libs"
        libs.mkdir(parents=True)
        (libs / "strutsforge-recipes-0.1.0-SNAPSHOT-sources.jar").touch()
        assert get_recipe_jar_path(tmp_path) is None

    def test_get_recipe_jar_path_returns_none_when_no_jar(tmp_path):
        (tmp_path / "build" / "libs").mkdir(parents=True)
        assert get_recipe_jar_path(tmp_path) is None
    ```
  - [x] `pytest tests/test_recipes.py -q` — all 3 tests pass.

- [x] **Task 3 — Run regression suite (AC: 3)**
  - [x] `cd /Users/vaibhav/Desktop/struts/strutsforge && .venv/bin/python -m pytest tests/ -q`
  - [x] All tests that pass before this change continue to pass.

## Dev Notes

### Why this matters despite `run_rewrite` ignoring the path

`maven.py:run_rewrite` docstring: *"The `recipe_jar` argument is accepted for logging and future CLI reporting; it does not alter the Maven command."* The logged `engine_run_start.recipe_jar` value misled early diagnosis of the conversion noop (investigation 2026-06-14 initially followed the sources-jar hypothesis). Fixing the selector ensures accurate logs and future-proofs the code if the architecture changes to use the jar path directly.

### Files to modify

```
strutsforge/
└── src/strutsforge/engine/
    └── recipes.py        ← MODIFY (classifier suffix exclusion)
tests/
└── test_recipes.py       ← CREATE (3 new tests)
```

### References

- [Sprint Change Proposal 2026-06-14] — Fix E
- [Investigation: strutsforge-conversion-noop-investigation.md] — Side Finding (Hypothesis 2 refuted)

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Debug Log References

None.

### Completion Notes List

- Added `_JAR_CLASSIFIER_SUFFIXES` module-level constant to `recipes.py` covering `-sources.jar`, `-javadoc.jar`, and `-tests.jar`.
- Replaced list-comprehension-free `glob` with a filtered list comprehension in `get_recipe_jar_path` that excludes any JAR whose name ends in a classifier suffix.
- Created `tests/test_recipes.py` with 3 tests: all-three-jars-present returns main jar (even when sources is newer), only-sources returns None, empty-libs returns None.
- All 3 new tests pass. The 11 pre-existing failures in `test_runner.py` (git-not-a-repository in tmp_path) are unrelated to this change and existed before this story.

### File List

- `strutsforge/src/strutsforge/engine/recipes.py` (modified)
- `strutsforge/tests/test_recipes.py` (created)

## Change Log

- 2026-06-14: Fix `get_recipe_jar_path` to exclude `-sources.jar`, `-javadoc.jar`, `-tests.jar` classifier jars; add 3 regression tests.
