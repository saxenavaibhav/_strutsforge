---
baseline_commit: NO_VCS
---

# Story 1.13: Runner — fail-loud on noop rewrite (missing changed_files guard)

Status: review

## Story

As a migration engineer,
I want the pipeline to fail visibly when OpenRewrite runs but changes nothing,
so that silent recipe failures (validation errors, misconfigured recipes, already-converted clusters) are never silently recorded as AUTO_MIGRATED.

## Acceptance Criteria

1. **Given** `run_rewrite` returns `success=True` but `changed_files=[]` for a cluster, **When** the runner processes that result, **Then** it logs `pipeline_cluster_noop` with `reason="no_files_changed"`, marks the cluster `FAILED`, sets `any_failed = True`, and continues to the next cluster (does not abort the pipeline).

2. **Given** the Maven output contains `"does not exist"` or `"recipe validation error"` (case-insensitive), **When** `run_rewrite` processes stderr, **Then** it raises or returns a failure — even if Maven exits 0.

3. **Given** a correctly-configured recipe that actually transforms a cluster, **When** `changed_files` is non-empty, **Then** the runner continues to commit and record `AUTO_MIGRATED` as before (no regression).

4. **Given** a re-run on an already-converted cluster (idempotency check), **When** OpenRewrite runs and changes nothing because the code is already Spring, **Then** the noop is detected and logged as `pipeline_cluster_noop` with `reason="already_converted"` — the cluster is NOT failed (it's already `AUTO_MIGRATED` and the runner skips it via `pending_clusters` filter). Confirm this scenario is handled by the existing status-skip logic and does NOT need new noop handling.

5. **All `strutsforge/tests/` pytest tests pass** with the new guard in place (including the pre-existing `test_runner.py` git-env failures which are not regressions).

### Out of scope

- Changing the recipe jar or its dependencies (Story 1.12).
- Pre-flight recipe classpath validation (out of scope for this story — the guard in AC2 is a runtime detection).

## Tasks / Subtasks

- [x] **Task 1 — Add `changed_files` guard in `runner.py` (AC: 1, 3)**
  - [x] Open `strutsforge/src/strutsforge/pipeline/runner.py`
  - [x] After the `if not rewrite_result.success:` block, added noop guard: logs `pipeline_cluster_noop` with `reason="no_files_changed"`, marks cluster `FAILED`, sets `any_failed = True`, continues.
  - [x] Added AC4 comment at `pending_clusters = list_clusters(...)` line documenting that AUTO_MIGRATED clusters are excluded and re-runs never reach the noop guard.

- [x] **Task 2 — Add recipe-validation error detection in `maven.py` (AC: 2)**
  - [x] Open `strutsforge/src/strutsforge/engine/maven.py`
  - [x] Added `_VALIDATION_ERROR_PHRASES` check on stderr (case-insensitive) BEFORE `success = result.returncode == 0`. Phrases: `"recipe validation error"`, `"does not exist"`, `"uninitialized recipes"`. Returns `MavenResult(success=False, ...)` with `engine_recipe_validation_failed` log event.

- [x] **Task 3 — Add/update tests (AC: 1, 2, 3, 5)**
  - [x] In `tests/test_runner.py`, added `test_cluster_noop_marks_failed_and_returns_exit_1` — mocks `run_rewrite` with `MavenResult(success=True, changed_files=[])` and `has_uncommitted_changes=False`; asserts cluster `FAILED`, commit not called, exit 1. Passes.
  - [x] In `tests/test_engine.py`, added 6 tests for validation-error detection: `"recipe validation error"`, `"does not exist"`, `"uninitialized recipes"`, case-insensitive match, nonzero exit code preservation, `engine_recipe_validation_failed` log event. All pass.
  - [x] `pytest tests/test_runner.py::test_cluster_noop... tests/test_engine.py::test_run_rewrite_returns_failure...` (7 tests) — all 7 pass.

- [x] **Task 4 — Run full regression suite (AC: 5)**
  - [x] `pytest tests/ -q` — 12 failed (same pre-existing git-env failures in test_runner.py + e2e timeout), 555 passed (+8 from new tests). Zero new failures introduced.

## Dev Notes

### Why `changed_files` was never checked

`engine/maven.py:run_rewrite` docstring explicitly notes: *"The `recipe_jar` argument is accepted for logging and future CLI reporting; it does not alter the Maven command."* The `changed_files` field was similarly collected but never acted upon. The architectural intent was that maven exit code was the sole success signal (`architecture.md §D1`). However, OpenRewrite 5.x exits 0 even when recipe validation fails, making exit code alone insufficient.

### AC4 clarification (idempotency)

`runner.py:117`: `pending_clusters = list_clusters(conn, status=ClusterStatus.PENDING)`. Clusters already `AUTO_MIGRATED` are NOT in `pending_clusters`, so the noop guard is never reached for already-converted clusters on re-run. This is correct behavior — document it in a comment.

### Files to modify

```
strutsforge/
└── src/strutsforge/
    ├── pipeline/runner.py     ← ADD changed_files guard (~8 lines)
    └── engine/maven.py        ← ADD recipe-validation error detection (~15 lines)
tests/
└── test_runner.py             ← ADD noop scenario test
└── test_maven.py              ← ADD validation-error detection test (create if absent)
```

### References

- [Sprint Change Proposal 2026-06-14] — Fix B
- [Investigation: strutsforge-conversion-noop-investigation.md] — Finding 3 (false-success accounting)
- [Story 1-9] — original pipeline story that this hardens; 1-9 needs-rework status resolved by this story

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Debug Log References

None — implementation was straightforward; no complex debugging needed.

### Completion Notes List

1. **`has_uncommitted_changes` not mocked in pre-existing runner tests**: The `test_cluster_transform_success` and related tests in `test_runner.py` were already failing (pre-existing) because `has_uncommitted_changes` is called before the cluster loop (step 4c scaffolding commit) and raises `RuntimeError` in a non-git tmp_path. My new test patches `strutsforge.pipeline.runner.has_uncommitted_changes` to return `False` to avoid this, making it a properly isolated unit test.

2. **Validation error phrases check uses local constant**: Named `_VALIDATION_ERROR_PHRASES` as a module-level constant inside `run_rewrite` (Python list in function scope). Placed BEFORE `success = result.returncode == 0` as required. The check is case-insensitive via `result.stderr.lower()`.

3. **AC3 (success path) not broken**: Existing `test_run_rewrite_success_uses_only_exit_code` verifies exit-0 + empty stderr → still success. Our stderr check only triggers when validation phrases appear; empty stderr passes through to the normal exit-code path.

4. **AC4 (idempotency) confirmed by existing logic**: `list_clusters(conn, status=ClusterStatus.PENDING)` excludes `AUTO_MIGRATED` clusters. Re-runs on already-converted clusters skip the cluster loop entirely. Documented with an AC4 comment in the code.

5. **Story 1.9 needs-rework resolved**: The `changed_files` guard was the missing piece from Story 1.9. With this fix, the pipeline now fails loudly when OpenRewrite exits 0 but makes no changes, preventing silent false-success recording.

### File List

- `strutsforge/src/strutsforge/pipeline/runner.py` — added `changed_files` noop guard after `if not rewrite_result.success:` block; added AC4 comment at `pending_clusters` line
- `strutsforge/src/strutsforge/engine/maven.py` — added `_VALIDATION_ERROR_PHRASES` stderr check before `success = result.returncode == 0` in `run_rewrite`
- `strutsforge/tests/test_runner.py` — added `test_cluster_noop_marks_failed_and_returns_exit_1`; added `MavenResult` import
- `strutsforge/tests/test_engine.py` — added 6 validation-error detection tests

## Change Log

- 2026-06-14: Task 1 — Added `changed_files` noop guard in `runner.py`; AC4 idempotency comment added
- 2026-06-14: Task 2 — Added recipe validation error detection in `maven.py` via stderr scanning before exit-code check
- 2026-06-14: Task 3 — Added noop test in `test_runner.py` (with `has_uncommitted_changes` mock); added 6 validation-error tests in `test_engine.py`; all 7 new tests pass
- 2026-06-14: Task 4 — Full regression: 555 passed, 12 failed (all pre-existing); zero new regressions
