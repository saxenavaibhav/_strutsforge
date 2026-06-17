---
title: 'Wire artifact-status reconciliation after OpenRewrite so converted artifacts are not mislabeled as unprocessed gaps'
type: 'bugfix'
created: '2026-06-15'
status: 'done'
baseline_commit: '7bb4400f0e7caea5ff90c618dd42a5539781860d'
context: ['{project-root}/_bmad-output/implementation-artifacts/investigations/noai-action-conversion-gaps-investigation.md']
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** `pipeline/runner.py` updates only *cluster* status after OpenRewrite; it never reconciles per-*artifact* status, so every artifact stays `PENDING`. The completeness sweep then promotes all of them — including Action classes that were actually converted to `@Controller`s — to `UNCLASSIFIED` gaps reading "was not processed by any migration pass," making a successful migration look like it did nothing.

**Approach:** After the per-cluster OpenRewrite loop, reconcile the files OpenRewrite actually changed back to their manifest **Action** artifacts and mark those `AUTO_MIGRATED` (via the existing, already-tested `mark_artifacts_auto_migrated`), so completeness no longer mislabels converted controllers as gaps. The conversion signal is the **controller-package move**: `StrutsActionToController` relocates a converted Action to a `controller`/`controllers` package, whereas by-design gaps (DispatchAction-family / abstract) stay in their original `action` package. So an ACTION/DISPATCH_ACTION artifact is marked migrated only when a changed `.java` file with its basename appears in a controller-package path. Basename-only matching is NOT sufficient because `JavaxMigrationToJakarta` (part of the master recipe) rewrites `javax`→`jakarta` in *every* `.java` file, putting even by-design-gap files into `changed_files`.

## Boundaries & Constraints

**Always:** Mark an artifact `AUTO_MIGRATED` only when a file OpenRewrite *actually changed* corresponds to it. Preserve `mark_artifacts_auto_migrated`'s existing contract (exact `source_file` match, only transitions `PENDING`, never downgrades terminal statuses). Keep all existing tests green.

**Ask First:** Changing the matching semantics of the shared `mark_artifacts_auto_migrated` function itself (vs. doing reconciliation in the runner). Touching the completeness sweep logic.

**Never:** Do NOT mark by-design gaps (`DispatchAction`-family or abstract Action subclasses) as migrated — even though `JavaxMigrationToJakarta` touches their files, they are NOT moved to a controller package, so they must remain `PENDING` and surface as gaps. Do NOT mark FORM (or other non-Action) artifacts via this reconciliation — forms are not repackaged on conversion, so there is no path signal to distinguish a converted form from a jakarta-only-touched one; leaving them PENDING is the safe direction (a false gap, never a false "done"). Do NOT mark artifacts by cluster membership. Do NOT fix the separate file-rename or datatable-ingestion defects here (out of scope; forms ride on the datatable-ingestion item).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Converted action | ACTION artifact `src/java/.../action/LoginAction.java` (PENDING); changed file `src/main/java/.../controller/LoginAction.java` (controller-package path) | artifact → `AUTO_MIGRATED`; not promoted to UNCLASSIFIED gap | N/A |
| By-design gap, jakarta-touched | DISPATCH_ACTION/abstract artifact `.../action/EmployeeDispatchAction.java` (PENDING); changed file `src/main/java/.../action/EmployeeDispatchAction.java` (still in `action` package — only `javax`→`jakarta` rewritten) | stays `PENDING` → becomes a gap (NOT marked) | N/A |
| Form (any state) | FORM artifact whose `.java` file changed | NOT marked by this reconciliation (left PENDING) | N/A |
| Non-Java changed file | changed file is `.xml`/`.properties`/`.jsp` | ignored (only controller-path `.java` files considered) | no-op |
| No controller-path changes | changed_files empty, or none in a controller package | no artifact transitions | no-op |
| Already terminal | artifact already `GAP_OPEN`/`RESOLVED` matched by signal | stays as-is (`mark_artifacts_auto_migrated` only transitions PENDING) | N/A |
| Duplicate basename across packages | two PENDING ACTION artifacts share a basename in different packages, only one converted | matching is package-relative (controller→action inversion + source-root-stripped path), so ONLY the converted one is marked; the same-named sibling stays a gap | N/A |
| Action outside an `action` package | converted action whose package has no `action`/`actions` segment | no controller-path signal → left PENDING → surfaces as a (safe, false) gap | known limitation (deferred) |

</frozen-after-approval>

## Code Map

- `src/strutsforge/pipeline/runner.py` -- engine post-processing loop (~130-200); add changed-file accumulation + post-loop reconciliation/mark call; add imports.
- `src/strutsforge/state/manifest.py` -- `mark_artifacts_auto_migrated` (line 326, reused as-is), `list_artifacts` (reused to build basename→source_file map).
- `src/strutsforge/engine/maven.py` -- `MavenResult.changed_files` (source of changed paths; post-scaffold, git-diff derived).
- `src/strutsforge/gaps/completeness.py` -- consumer that sweeps remaining `PENDING` (no change; behavior validated downstream).
- `tests/test_runner.py` -- add runner-level regression test for the reconciliation.

## Tasks & Acceptance

**Execution:**
- [x] `src/strutsforge/pipeline/runner.py` -- Accumulate `rewrite_result.changed_files` ONLY on the commit-success path (after `commit_cluster` returns) into a set. After the loop (before JSP transform), derive the basenames of changed `.java` files that live in a controller-package path (`/controller/` or `/controllers/`, separator-normalized); select PENDING artifacts of type `ACTION`/`DISPATCH_ACTION` whose `source_file` basename is in that set; call `mark_artifacts_auto_migrated(conn, [matched source_files])`. Log the matched count; warn when one controller basename maps to >1 artifact. Add `ArtifactType, ArtifactStatus`, `list_artifacts, mark_artifacts_auto_migrated` to the imports.
- [x] `tests/test_runner.py` -- Add a test: mocked `run_rewrite` returns a controller-path changed file for a converted Action AND an `action`-path changed file for a DispatchAction (simulating jakarta-only touch). Assert the converted Action → `AUTO_MIGRATED` and the DispatchAction → stays a gap (`GAP_OPEN` after the real completeness sweep). Also fix the 4 pre-existing mocks that supply a non-iterable `changed_files`.

**Acceptance Criteria:**
- Given a `--no-ai --fresh` run where OpenRewrite converts an Action class (moving it to a controller package), when the pipeline finishes, then that Action's artifact is `AUTO_MIGRATED` and does NOT appear in `gaps.json` as an `UNCLASSIFIED` "not processed by any migration pass" gap.
- Given an Action left unconverted by design (DispatchAction-family / abstract) whose file is nonetheless `javax`→`jakarta`-rewritten (still in the `action` package), when the pipeline finishes, then its artifact remains a gap.
- Given a converted FORM, when the pipeline finishes, then this reconciliation does not mark it (left for the deferred datatable-ingestion work) — no false "done".
- Given the full existing suite, when `uv run pytest` runs, then no new failures are introduced versus the baseline commit.

## Spec Change Log

### 2026-06-15 — iteration 4 (patch, end-to-end verification fix)
- **Triggering finding:** Running the real `--no-ai --fresh` migration showed the iteration-3 code marked 0 artifacts — converted controllers still appeared as UNCLASSIFIED gaps. Root cause: `engine/maven._detect_changed_files` uses `git diff --name-only`, which reports the **deleted** `action/X.java` path of a moved file but NOT the **untracked** new `controller/X.java`. So `changed_files` never contains controller paths.
- **Amended:** Detect the controller-package move from the **output filesystem** (ground truth) instead of `changed_files`: for each PENDING `ACTION` artifact, compute its expected controller path under `output_dir/src/main/java` (invert `action`→`controller`) and mark it migrated iff that file exists. Dropped the `all_changed_files` accumulation entirely. This also handles rollback for free (a rolled-back cluster's untracked controller file is removed by `git clean`).
- **Verified end-to-end:** real run on `complex-struts1-app` → `pipeline_artifacts_reconciled marked=6`; the 6 converted actions left `gaps.json` (UNCLASSIFIED 48→41); the 5 by-design gaps (incl. `BaseAbstractAction`, `EmployeeDispatchAction`) correctly remain.
- **KEEP:** filesystem existence check; ACTION-only; package-relative path mapping; both regression tests (now create real on-disk controller files).

### 2026-06-15 — iteration 3 (patch, post-review hardening)
- **Triggering finding:** Re-review found basename-only matching (even with the controller-path filter) still cross-marks when two actions share a filename across packages — one converted, one a by-design gap → gap re-hidden. Violates the frozen "Never mark by-design gaps".
- **Amended:** Matching is now **package-relative**: invert the recipe's `controller`→`action` move on each changed controller file, strip the Java source root, and compare against the artifact's source-root-stripped path. Restricted to `ArtifactType.ACTION` only (DispatchAction is never repackaged). Removed the now-unnecessary ambiguity warning. Updated the I/O Matrix duplicate-basename row.
- **Known-bad state avoided:** a by-design gap with the same filename as a converted action being silently marked done.
- **Deferred (safe-direction limitations, no false "done"):** (a) actions using a fully-qualified `extends` clause are mis-typed by the classifier → under-marked as a false gap; (b) actions not in an `action`/`actions` package get no controller-path signal → under-marked. Both recorded in deferred-work.
- **KEEP:** package-collision regression test (`test_reconcile_same_basename_different_packages_does_not_cross_mark`); accumulate-on-commit-success; ACTION-only + controller-path discriminator.

### 2026-06-15 — iteration 2 (bad_spec loopback)
- **Triggering finding:** Review (edge-case + blind hunter) showed the original **basename-only** matching would mark by-design gaps `AUTO_MIGRATED`. Confirmed against the real run: `JavaxMigrationToJakarta` rewrites `javax`→`jakarta` in `EmployeeDispatchAction.java` / `BaseAbstractAction.java`, so they appear in `changed_files`; basename matching would re-hide the very gaps the user reported. Also flagged: accumulating `changed_files` before commit leaves rolled-back artifacts wrongly marked.
- **Amended:** Approach + Boundaries + I/O Matrix (frozen, amended with user approval) and Tasks + Design Notes (non-frozen). New mechanism: mark only `ACTION`/`DISPATCH_ACTION` artifacts whose converted file is a `.java` in a **controller-package path**; accumulate only on commit success.
- **Known-bad state avoided:** converted controllers mislabeled as gaps (original bug) AND by-design gaps silently marked done (would-be regression from the first attempt).
- **KEEP:** runner-localized reconciliation; reuse of unchanged `mark_artifacts_auto_migrated`; regression test that uses divergent pre/post-scaffold paths and runs the real completeness sweep, asserting both directions; the accumulate-on-success ordering.
- **Deferred:** FORM reconciliation (needs recipe gap-datatable ingestion) → appended to deferred-work.

## Design Notes

The conversion signal is the **controller-package move**, detected from the **output filesystem** (ground truth) — NOT from `rewrite_result.changed_files`. `StrutsActionToController` repackages a converted Action (`.action`→`.controller`); by-design gaps (DispatchAction-family / abstract) are left in place. We cannot use `changed_files`: it comes from `git diff`, which reports the moved file's **deleted** `action/` path but not the **untracked** new `controller/` file, and `JavaxMigrationToJakarta` edits every `.java` file in place. So for each PENDING `ACTION` artifact we compute its expected controller path under `output_dir/src/main/java` (package-relative path with `action`→`controller` swapped) and mark it migrated iff that file exists on disk. This separates converted Actions from jakarta-only-touched gaps, is robust to same-basename actions across packages, and handles rollback for free (a rolled-back cluster's untracked controller file is removed by `git clean`).

Forms are deliberately out of this reconciliation: `ActionFormToPojo` removes `extends ActionForm` but does NOT repackage the form, so a converted form and a jakarta-only-touched form are path-indistinguishable. Distinguishing them needs the recipe gap datatable → deferred. Leaving forms PENDING yields a (safe) false gap, never a false "done".

Reconciliation lives in the runner (not in `mark_artifacts_auto_migrated`) to preserve that function's exact-match contract and its tests. Accumulate changed_files only on the commit-success path so a cluster whose commit fails and is rolled back does not leave its artifact marked migrated.

Sketch:
```python
# inside loop, AFTER commit_cluster + update_cluster_status(AUTO_MIGRATED) succeed:
all_changed.update(rewrite_result.changed_files)
# after loop:
def _is_controller_java(p: str) -> bool:
    q = p.replace("\\", "/")
    return q.endswith(".java") and ("/controller/" in q or "/controllers/" in q)
controller_basenames = {Path(p).name for p in all_changed if _is_controller_java(p)}
action_types = {ArtifactType.ACTION, ArtifactType.DISPATCH_ACTION}
matched = [a.source_file for a in list_artifacts(conn, status=ArtifactStatus.PENDING)
           if a.artifact_type in action_types and Path(a.source_file).name in controller_basenames]
mark_artifacts_auto_migrated(conn, matched)
```

## Verification

**Commands:**
- `cd strutsforge && uv run pytest tests/test_runner.py tests/test_manifest.py tests/test_engine_manifest_integration.py -q` -- expected: all pass, including the new reconciliation test.
- `cd strutsforge && uv run pytest -q` -- expected: full suite green.

**Manual checks:**
- Re-run `uv run strutsforge run --no-ai --fresh -o /tmp/out <app>`; confirm converted `*Controller` artifacts no longer appear as `UNCLASSIFIED` gaps in `/tmp/out/.strutsforge/gaps.json`, while DispatchAction/abstract actions still do.

## Suggested Review Order

**Reconciliation logic (the fix)**

- Entry point — why converted artifacts were mislabeled, and the package-relative discriminator that fixes it.
  [`runner.py:219`](../../strutsforge/src/strutsforge/pipeline/runner.py#L219)

- Path-matching core: invert controller→action, strip source root, compare — pins package+filename, no basename collisions.
  [`runner.py:238`](../../strutsforge/src/strutsforge/pipeline/runner.py#L238)

- Accumulate changed files ONLY on commit success — a rolled-back cluster never marks its artifacts.
  [`runner.py:197`](../../strutsforge/src/strutsforge/pipeline/runner.py#L197)

- Reused (unchanged) manifest helper imports — exact-match, pending-only contract preserved.
  [`runner.py:42`](../../strutsforge/src/strutsforge/pipeline/runner.py#L42)

**Tests**

- Converted action → AUTO_MIGRATED; jakarta-touched DispatchAction → stays a gap (real completeness sweep).
  [`test_runner.py:865`](../../strutsforge/tests/test_runner.py#L865)

- Same basename across packages: only the converted one is marked — locks the iteration-3 fix.
  [`test_runner.py:944`](../../strutsforge/tests/test_runner.py#L944)
