---
title: 'Ingest StrutsGapTable CSV to mark FORM and non-action-package Action artifacts AUTO_MIGRATED'
type: 'bugfix'
created: '2026-06-15'
status: 'done'
baseline_commit: '0dffcf8'
context: ['{project-root}/_bmad-output/implementation-artifacts/investigations/datatable-ingestion-investigation.md']
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** `runner.py` emits `StrutsGapTable.csv` via `-Drewrite.exportDatatables=true` but never reads it back. FORM artifacts that `ActionFormToPojo` fully converted (plain `extends ActionForm`, no validate()) stay `PENDING` because there is no filesystem path-move signal for forms — they are not repackaged. The completeness sweep then mislabels them `UNCLASSIFIED`, indistinguishable from genuine gaps like `extends ValidatorForm`.

**Approach:** After the existing ACTION filesystem reconciliation (step 5b), add step 5c: read the latest `StrutsGapTable.csv`, build a package-relative exclusion set of by-design gaps, and mark any remaining `PENDING` `FORM`/`DYNA_FORM`/`ACTION` artifact whose package-relative path is NOT in that set as `AUTO_MIGRATED`. If the CSV is absent (run failed before datatable flush), skip silently — false gap is safe, false "done" is not.

## Boundaries & Constraints

**Always:** Use the existing `mark_artifacts_auto_migrated` exact-match contract (only transitions `PENDING`, never downgrades terminal statuses). Strip both `src/main/java/` and `src/java/` prefixes via the existing `_pkg_rel()` before comparing paths. Skip all datatable reconciliation when the CSV is absent (return `None` from the helper, not an empty set — empty set would mark everything AUTO_MIGRATED). Read the latest timestamped subdirectory under `target/rewrite/datatables/` (sort reverse-alphabetical, use first CSV found).

**Ask First:** Changing the semantics of `mark_artifacts_auto_migrated` itself. Adding any new manifest table columns.

**Never:** Mark `DISPATCH_ACTION` artifacts via datatable (they are explicitly by-design gaps and already handled by the filesystem check's absence-of-controller-file signal). Mark any non-`FORM`/`DYNA_FORM`/`ACTION` artifact (PLUGIN, REQUEST_PROCESSOR, UNCLASSIFIED, etc.). Apply datatable reconciliation to artifact types other than the three listed. Mark artifacts AUTO_MIGRATED when the CSV is absent.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| FORM not in gap CSV | PENDING FORM `FileUploadForm.java`; CSV exists; no row for it | artifact → `AUTO_MIGRATED`; absent from `gaps.json` | N/A |
| FORM in gap CSV | PENDING FORM `EmployeeForm.java`; CSV row: `src/main/java/.../form/EmployeeForm.java` | stays `PENDING` → completeness promotes to `UNCLASSIFIED` gap | N/A |
| DYNA_FORM in gap CSV | PENDING DYNA_FORM `SearchForm.java`; CSV row present | stays `PENDING` | N/A |
| CSV absent | `target/rewrite/datatables/` missing or no CSV file found | no datatable reconciliation runs; all PENDING stay PENDING | log nothing; silent skip |
| CSV present, zero data rows | CSV with only 2 header rows, no gap rows | all PENDING FORM/DYNA_FORM/ACTION → `AUTO_MIGRATED` (no gaps = all converted) | N/A |
| ACTION in non-action package | PENDING ACTION `src/java/com/example/util/SaveAction.java`; no CSV row for it; skipped by step 5b filesystem check | → `AUTO_MIGRATED` via datatable step | N/A |
| ACTION already handled by step 5b | PENDING ACTION in `action/` package; controller file exists on disk AND absent from CSV | step 5b already marked it; step 5c skips (no longer PENDING) | N/A |
| Path prefix mismatch | CSV path `src/main/java/…/Form.java`; manifest `src/java/…/Form.java` | both strip to same package-relative path; correctly matched | N/A |
| Multiple timestamped dirs | Two runs produced two datatable dirs | latest dir (reverse-alpha sort) is used | N/A |

</frozen-after-approval>

## Code Map

- `src/strutsforge/pipeline/runner.py:211–253` — existing step 5b (ACTION filesystem reconciliation); add `_ingest_gap_csv()` module-level helper + step 5c after line 253
- `src/strutsforge/pipeline/runner.py:231` — `_pkg_rel()` helper (reused as-is for CSV path stripping)
- `src/strutsforge/state/manifest.py:326` — `mark_artifacts_auto_migrated()` (reused unchanged)
- `src/strutsforge/engine/maven.py:84` — `-Drewrite.exportDatatables=true` already present; no change needed
- `tests/test_runner.py` — add datatable reconciliation regression tests

## Tasks & Acceptance

**Execution:**
- [x] `src/strutsforge/pipeline/runner.py` — Add module-level `_ingest_gap_csv(output_dir: Path) -> set[str] | None` that: (1) checks `output_dir/target/rewrite/datatables/` exists; (2) sorts subdirs reverse-alphabetically and picks the first containing `com.strutsforge.recipes.tables.StrutsGapTable.csv`; (3) opens it with `csv.reader`, skips 2 header rows, reads column 0 (`Source file`), strips prefix via `_pkg_rel()`, returns the resulting set; (4) returns `None` if no CSV found. Add `import csv` at the top of the file. Add step 5c after the existing step 5b block: if `_ingest_gap_csv()` returns non-`None`, iterate PENDING artifacts of type `FORM`, `DYNA_FORM`, or `ACTION` whose package-relative path is NOT in the gap set; call `mark_artifacts_auto_migrated(conn, matched)`; log `pipeline_datatable_reconciled marked=N`.
- [x] `tests/test_runner.py` — Add three regression tests: (a) FORM not in gap CSV → `AUTO_MIGRATED` and absent from gaps output; (b) FORM in gap CSV → stays PENDING/gap; (c) CSV absent (no datatable dir) → no marking, no error.

**Acceptance Criteria:**
- Given a `--no-ai --fresh` run where `ActionFormToPojo` converts a plain `extends ActionForm` class, when the pipeline finishes, then that FORM artifact is `AUTO_MIGRATED` and does NOT appear in `gaps.json` as UNCLASSIFIED.
- Given a FORM subclassing `ValidatorForm` (gap CSV row present), when the pipeline finishes, then it remains a gap.
- Given the `StrutsGapTable.csv` is absent (run failed mid-way), when step 5c runs, then no artifact status changes and no exception is raised.
- Given the full existing suite, when `uv run pytest` runs, then no new failures beyond the pre-existing 12.

## Spec Change Log

### 2026-06-15 — iteration 1 (patch, post-review hardening)
- **Triggering finding:** Review (blind hunter + edge case hunter + acceptance auditor) found two patches: (1) `iterdir()` included non-directory entries, making sort order non-deterministic if stale files exist alongside timestamp dirs; (2) `_ingest_gap_csv` took a `pkg_rel_fn` injection parameter because `_pkg_rel` was a nested function inside `run()` — signature deviated from spec and the injection was unnecessary.
- **Amended:** Promoted `_pkg_rel` to module level (pure function, no closure variables); removed `pkg_rel_fn` parameter from `_ingest_gap_csv` (calls `_pkg_rel` directly); added `p.is_dir()` filter in the `iterdir()` generator expression.
- **Known-bad state avoided:** Non-directory files in `datatables/` causing wrong sort order; spec signature mismatch.
- **KEEP:** None/empty-set distinction; `_DATATABLE_TYPES` excluding DISPATCH_ACTION; step 5c positioned after step 5b; all three regression tests.

## Design Notes

`_ingest_gap_csv()` must return `None` (not `set()`) when the CSV is absent. An empty set means "CSV present, zero gaps = everything was converted" and is valid. `None` means "no data — skip reconciliation." Conflating the two would mark all PENDING artifacts AUTO_MIGRATED whenever the datatable directory doesn't exist — a false "done" on partial/failed runs.

The CSV has **two** header rows before data (row 1 = column names, row 2 = column descriptions). Skip both with `next(reader, None)` twice before iterating rows.

`_pkg_rel()` already handles both `src/main/java/` (post-scaffold CSV paths) and `src/java/` (pre-scaffold manifest paths), so matching by stripped path is safe without any additional normalization.

## Verification

**Commands:**
- `cd strutsforge && uv run pytest tests/test_runner.py -q` -- expected: new tests pass, pre-existing failures unchanged
- `cd strutsforge && uv run pytest -q` -- expected: 645+ passed, same 12 pre-existing failures, 0 new failures

**Manual checks:**
- Run `uv run strutsforge run --no-ai --fresh -o /tmp/sf-dt-out /Users/Vaibhav/Downloads/complex-struts1-app`; confirm log contains `pipeline_datatable_reconciled marked=1`; confirm `grep FileUploadForm /tmp/sf-dt-out/.strutsforge/gaps.json` returns nothing; confirm `EmployeeForm` and `LoginForm` still appear in gaps.json.

## Suggested Review Order

**Core datatable helper**

- Module-level `_pkg_rel`: promoted from nested; strips `src/main/java/` or `src/java/` for cross-matching.
  [`runner.py:54`](../../strutsforge/src/strutsforge/pipeline/runner.py#L54)

- `_ingest_gap_csv`: finds latest timestamp dir (dirs-only sort), skips 2 CSV headers, returns None vs. empty-set.
  [`runner.py:70`](../../strutsforge/src/strutsforge/pipeline/runner.py#L70)

**Step 5c wiring**

- Step 5c entry: None-guard ensures CSV-absent runs skip entirely; DISPATCH_ACTION excluded from types.
  [`runner.py:300`](../../strutsforge/src/strutsforge/pipeline/runner.py#L300)

- Mark call: reuses `mark_artifacts_auto_migrated` exact-match/pending-only contract unchanged.
  [`runner.py:309`](../../strutsforge/src/strutsforge/pipeline/runner.py#L309)

**Tests**

- FORM not in gap CSV → AUTO_MIGRATED (FileUploadForm scenario); also asserts EmployeeForm stays a gap.
  [`test_runner.py:1052`](../../strutsforge/tests/test_runner.py#L1052)

- FORM in gap CSV → not AUTO_MIGRATED (ValidatorForm/validate() scenario).
  [`test_runner.py:1108`](../../strutsforge/tests/test_runner.py#L1108)

- CSV absent → no marking, no exception (safe-direction guard).
  [`test_runner.py:1150`](../../strutsforge/tests/test_runner.py#L1150)
