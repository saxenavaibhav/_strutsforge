# Deferred Work

## FORM artifact reconciliation after OpenRewrite (CLOSED 2026-06-15)
CLOSED: FORM artifacts are now reconciled by the datatable CSV (step 5c, already in place).
The stale-CSV bug (see below) has been fixed: `_ingest_gap_csv` now only reads the NEWEST
timestamp directory, so the CSV is always from the current run. No further action needed.

## Datatable ingestion — stale CSV from partial cluster failure (FIXED 2026-06-15)
FIXED: `_ingest_gap_csv` now only examines the newest timestamp directory. If the newest dir
has no CSV (crash mid-run), None is returned instead of falling back to a stale CSV from a
prior run. Tests added in `test_runner.py::test_stale_csv_not_used_when_newer_empty_dir_exists`.

## Datatable ingestion — ACTION test coverage for step 5c (FIXED 2026-06-15)
FIXED: Added two tests in `test_runner.py`:
- `test_non_action_package_action_not_in_gap_csv_marked_auto_migrated`
- `test_non_action_package_action_in_gap_csv_stays_pending`

## Action under-marking — classifier & non-action-package limitations (PARTIALLY FIXED 2026-06-15)
1. FQN extends (`\bextends\s+[\w.]*Action\b`): already fixed in Story 1.14 — classifier.py uses
   `[\w.]*` which matches dotted FQN prefixes. No further action needed.
2. Non-action-package actions: now handled by datatable step 5c (tests added above). The stale-CSV
   fix ensures this path is reliable.

## Gap loop wiring — advance_gap_after_verify not called from CLI (FIXED 2026-06-15)
FIXED: `strutsforge verify` now calls `_advance_open_gaps()` at every exit point (T0 fail,
T1 fail, T2 fail, T3 fail, all-pass). Open gaps are advanced via `advance_gap_after_verify`
and `gaps.json` is re-exported. The runner writes `output_dir/.strutsforge/manifest-path.txt`
so verify can locate the source manifest. Tests added in `test_cli.py`.
