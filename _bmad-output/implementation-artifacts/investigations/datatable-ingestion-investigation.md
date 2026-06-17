# Investigation: StrutsGapTable datatable ingestion — FORM and non-action-package Action reconciliation

## Hand-off Brief

1. **What happened.** `runner.py` already exports the OpenRewrite `StrutsGapTable` CSV (`-Drewrite.exportDatatables=true` is wired at `engine/maven.py:84`), but never reads it back. As a result, FORM artifacts that `ActionFormToPojo` successfully converted — like `FileUploadForm.java` (plain `extends ActionForm`, no `validate()`) — stay `PENDING` and get mislabeled `UNCLASSIFIED` by the completeness sweep, alongside genuine gaps like `EmployeeForm.java` (`extends ValidatorForm`).
2. **Where the case stands.** Root cause is Confirmed; fix direction is clear. The CSV is at `{output_dir}/target/rewrite/datatables/{timestamp}/com.strutsforge.recipes.tables.StrutsGapTable.csv`; it lists only the artifacts the recipe could NOT fully convert; anything not in the CSV that is still `PENDING` was converted and should be `AUTO_MIGRATED`.
3. **What's needed next.** Add a datatable-ingestion step in `runner.py` after the existing ACTION filesystem reconciliation block (step 5b): read the latest gap CSV, build a package-relative exclusion set, and mark PENDING `FORM`/`DYNA_FORM` (and non-action-package `ACTION`) artifacts that are NOT in the set as `AUTO_MIGRATED`.

## Case Info

| Field            | Value |
| ---------------- | ----- |
| Ticket           | N/A |
| Date opened      | 2026-06-15 |
| Status           | Concluded |
| System           | macOS 24.6.0, strutsforge uv project |
| Evidence sources | Source code, real run output at `/tmp/sf-verify-out2`, manifest.db, gaps.json, StrutsGapTable.csv |

## Problem Statement

Two deferred items from the previous fix (spec-fix-runner-mark-artifacts-auto-migrated) require the recipe's `StrutsGapTable` datatable to distinguish converted from gap artifacts:
1. **FORM artifact reconciliation** — `ActionFormToPojo` removes `extends ActionForm` but does NOT repackage the form class, so there is no filesystem path-move signal. The gap CSV is the only authoritative source of which forms are gaps vs. converted.
2. **Non-action-package ACTION reconciliation** — The existing filesystem check skips any ACTION artifact whose `source_file` path does not contain `/action/` or `/actions/`. For those, the gap CSV is the only signal.

## Evidence Inventory

| Source | Status | Notes |
| ------ | ------ | ----- |
| `strutsforge-recipes/.../tables/StrutsGapTable.java` | Available | Schema: `sourceFile, artifactId, issue, strutsSnippet, suggestedTarget` |
| `engine/maven.py:84` | Available | `-Drewrite.exportDatatables=true` already in Maven command |
| `pipeline/runner.py:211–253` | Available | Existing step 5b does only filesystem ACTION check; no CSV ingestion |
| `/tmp/sf-verify-out2/target/rewrite/datatables/2026-06-15_09-24-31-975/com.strutsforge.recipes.tables.StrutsGapTable.csv` | Available | Real run output; 9 gap rows |
| `manifest.py:326` | Available | `mark_artifacts_auto_migrated` exists; no `mark_artifacts_gap_open` exists |
| `gaps.json` from verification run | Available | FileUploadForm UNCLASSIFIED; EmployeeForm UNCLASSIFIED — both should differ |

## Confirmed Findings

### Finding 1: CSV location and format

**Evidence:** `/tmp/sf-verify-out2/target/rewrite/datatables/2026-06-15_09-24-31-975/com.strutsforge.recipes.tables.StrutsGapTable.csv`

**Detail:**
- Path: `{output_dir}/target/rewrite/datatables/{timestamp}/com.strutsforge.recipes.tables.StrutsGapTable.csv`
- The timestamp directory changes each run; there is exactly one per `run_rewrite()` invocation.
- The CSV has **two** header rows before data: row 1 = column names, row 2 = column descriptions. Both must be skipped.
- Column 0 (`Source file`) contains post-scaffold paths relative to `output_dir`, e.g. `src/main/java/com/example/struts1/form/EmployeeForm.java`.

### Finding 2: Gap table semantics — FORM

**Evidence:** `ActionFormToPojo.java:87,107,156` (gap insertions); CSV content; gaps.json

**Detail:** `ActionFormToPojo` inserts gap rows for:
- `DynaActionForm` subclasses — NOT converted (returns early)
- `ValidatorForm`/`ValidatorActionForm` subclasses — extends clause IS removed, but a gap row is emitted for the validate() issue
- Any form with `validate()` returning `ActionErrors` — method is kept + gap comment added

A FORM artifact **in** the gap CSV = manual work remains (partial or no conversion).
A FORM artifact **not** in the gap CSV = fully converted POJO (plain `extends ActionForm` without problematic `validate()`).

**Concrete example from real run:**
- `FileUploadForm.java` → NOT in gap CSV → fully converted → currently UNCLASSIFIED (bug)
- `EmployeeForm.java` → IN gap CSV → ValidatorForm gap → correctly a gap
- `LoginForm.java` → IN gap CSV → validate() gap → correctly a gap

### Finding 3: Path mapping between CSV and manifest

**Evidence:** `runner.py:231–239` (`_pkg_rel` function); manifest source_file values from gaps.json; CSV `Source file` column

**Detail:**
- CSV source file: `src/main/java/com/example/struts1/form/EmployeeForm.java` (post-scaffold, relative to `output_dir`)
- Manifest `source_file`: `src/java/com/example/struts1/form/EmployeeForm.java` (pre-scaffold, relative to source project)
- Stripping Java source root (`src/main/java/` or `src/java/`) from both yields identical package-relative path: `com/example/struts1/form/EmployeeForm.java`
- The existing `_pkg_rel()` function at `runner.py:231` handles both prefixes.

### Finding 4: No `mark_artifacts_gap_open` function exists

**Evidence:** `manifest.py:528` (only `update_gap_status` for gap records, not artifact status)

**Detail:** `mark_artifacts_auto_migrated` exists at `manifest.py:326`. There is no parallel `mark_artifacts_gap_open(conn, files)` function for the `artifact_status` table. Gap CSV entries in the artifact table will remain PENDING and the completeness sweep will continue to promote them to UNCLASSIFIED. This is acceptable (false gap, not false "done") and unchanged behaviour for those items.

### Finding 5: ExportDatatables is already enabled

**Evidence:** `engine/maven.py:84`

**Detail:** The Maven command already includes `-Drewrite.exportDatatables=true`. The CSV is always produced when `run_rewrite()` succeeds. No Maven config change is needed.

## Deduced Conclusions

### Deduction 1: Safe-direction semantics for absent CSV

**Based on:** Finding 1, Finding 2

**Reasoning:** If the CSV is absent (run_rewrite failed; datatable never flushed), `_ingest_gap_csv()` must return `None` (not an empty set). An empty set would cause "not in empty set = converted" to apply to ALL remaining PENDING artifacts, marking unprocessed files AUTO_MIGRATED — a false "done". Returning `None` signals "skip datatable reconciliation."

**Conclusion:** `_ingest_gap_csv()` must distinguish "CSV absent" (`None`) from "CSV present, zero rows" (empty set). Only proceed with datatable-based marking when the return value is not `None`.

### Deduction 2: Multi-cluster datatable strategy

**Based on:** Finding 1; runner.py:147–200 (cluster loop with one `run_rewrite` per cluster)

**Reasoning:** With multiple clusters, each `run_rewrite()` call produces its own timestamped directory. Each call runs OpenRewrite on the whole project, so the gap table for each run contains ALL by-design gaps (they are re-detected every time). Taking the LATEST timestamped directory gives the most recent and complete gap picture.

**Conclusion:** Sort datatable timestamped directories in reverse alphabetical order; use the first one containing `com.strutsforge.recipes.tables.StrutsGapTable.csv`.

### Deduction 3: Scope of datatable-based reconciliation

**Based on:** Finding 2, Finding 4, runner.py step 5b

**Reasoning:** The existing filesystem check already handles ACTION artifacts in `action`/`actions` packages. Datatable ingestion adds coverage for:
1. `FORM` and `DYNA_FORM` artifacts (no path-move signal at all)
2. `ACTION` artifacts in non-`action` packages (skipped by `controller_rel == rel` guard at `runner.py:247`)

It does NOT need to duplicate the filesystem check for action-package actions (they are already handled).

## Hypothesized Paths

### Hypothesis 1: ValidatorForm forms converted enough to be AUTO_MIGRATED

**Status:** Refuted

**Theory:** ValidatorForm subclasses have their `extends` clause removed by `ActionFormToPojo`, so they are "partially converted" and could be AUTO_MIGRATED.

**Resolution:** Refuted by design intent. The gap row records that manual Spring Validation work is still needed. The `issue` field says "Struts Validator rules need manual Spring Validation equivalent." These should remain gaps, not AUTO_MIGRATED. The gap CSV correctly lists them, so the exclusion logic (not in CSV = AUTO_MIGRATED) correctly leaves them PENDING.

## Source Code Trace

| Element | Detail |
| ------- | ------- |
| CSV producer | `StrutsGapTable.java:25`; populated by `ActionFormToPojo.java:87,107,156`, `StrutsActionToController.java:90,108,136,327,354,374`, `StrutsConfigToRouting.java:99` |
| Export trigger | `maven.py:84` `-Drewrite.exportDatatables=true` |
| CSV output path | `{output_dir}/target/rewrite/datatables/{timestamp}/com.strutsforge.recipes.tables.StrutsGapTable.csv` |
| Missing wiring | `runner.py:253` — after step 5b, no call reads the CSV; FORM artifacts stay PENDING |
| Path mapper | `runner.py:231` `_pkg_rel()` — already strips both `src/java/` and `src/main/java/` |
| Mark helper | `manifest.py:326` `mark_artifacts_auto_migrated()` — exact source_file match, pending-only |

## Conclusion

**Confidence:** High

Root cause is Confirmed: the gap CSV is written on every successful `run_rewrite()` call but never read by the runner. FORM and non-action-package ACTION artifacts stay PENDING because there is no signal other than the gap CSV to distinguish them. The fix is a new datatable-ingestion step in runner.py that reads the gap CSV's package-relative paths, then marks PENDING `FORM`/`DYNA_FORM` (and skipped `ACTION`) artifacts that are NOT in that set as `AUTO_MIGRATED`.

## Recommended Next Steps

### Fix direction

Add to `runner.py`, after the existing step 5b (action filesystem reconciliation, `runner.py:253`):

```python
# 5c. Datatable-based reconciliation for FORM and non-action-package ACTION artifacts.
# Reads the StrutsGapTable CSV produced by exportDatatables=true. Artifacts NOT in the
# gap CSV were successfully converted and should be AUTO_MIGRATED. CSV absent → skip
# (safe direction: false gap, never false "done").
gap_paths = _ingest_gap_csv(self.output_dir)
if gap_paths is not None:
    datatable_types = {ArtifactType.FORM, ArtifactType.DYNA_FORM, ArtifactType.ACTION}
    datatable_matched: list[str] = []
    for artifact in list_artifacts(conn, status=ArtifactStatus.PENDING):
        if artifact.artifact_type not in datatable_types:
            continue
        rel = _pkg_rel(artifact.source_file)
        if rel not in gap_paths:
            datatable_matched.append(artifact.source_file)
    if datatable_matched:
        mark_artifacts_auto_migrated(conn, datatable_matched)
        self.log.info("pipeline_datatable_reconciled", marked=len(datatable_matched))
```

New helper (module-level in `runner.py`):

```python
import csv as _csv

def _ingest_gap_csv(output_dir: Path) -> set[str] | None:
    """Return package-relative gap paths from the latest StrutsGapTable CSV, or None if absent."""
    datatable_base = output_dir / "target" / "rewrite" / "datatables"
    if not datatable_base.is_dir():
        return None
    csv_name = "com.strutsforge.recipes.tables.StrutsGapTable.csv"
    for ts_dir in sorted(datatable_base.iterdir(), reverse=True):
        csv_path = ts_dir / csv_name
        if csv_path.is_file():
            gap_paths: set[str] = set()
            with csv_path.open(encoding="utf-8", newline="") as fh:
                reader = _csv.reader(fh)
                next(reader, None)  # column names row
                next(reader, None)  # descriptions row
                for row in reader:
                    if row and row[0]:
                        gap_paths.add(_pkg_rel(row[0]))
            return gap_paths
    return None
```

Files to change:
- `src/strutsforge/pipeline/runner.py` — add `_ingest_gap_csv()`, add step 5c after step 5b
- `tests/test_runner.py` — add regression tests: (a) FORM not in gap CSV → AUTO_MIGRATED; (b) FORM in gap CSV → stays PENDING; (c) CSV absent → no marking

### Diagnostic

Verification after fix: run `uv run strutsforge run --no-ai --fresh -o /tmp/sf-dt-out /Users/Vaibhav/Downloads/complex-struts1-app`. Check:
- `pipeline_datatable_reconciled marked=1` (FileUploadForm.java)
- `gaps.json` no longer contains `FileUploadForm.java` as UNCLASSIFIED
- `EmployeeForm.java`, `LoginForm.java` still in gaps.json (in gap CSV → left PENDING → promoted to UNCLASSIFIED by completeness)

## Reproduction Plan

```
uv run strutsforge run --no-ai --fresh -o /tmp/repro-dt /Users/Vaibhav/Downloads/complex-struts1-app
# Before fix:
grep FileUploadForm /tmp/repro-dt/.strutsforge/gaps.json  # → appears as UNCLASSIFIED
# After fix:
grep FileUploadForm /tmp/repro-dt/.strutsforge/gaps.json  # → absent (AUTO_MIGRATED, not in gaps)
grep EmployeeForm /tmp/repro-dt/.strutsforge/gaps.json    # → still present (ValidatorForm gap)
```
