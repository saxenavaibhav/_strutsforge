---
baseline_commit: NO_VCS
---

# Story 1.18: De-freeze stale manifests — add `--fresh` re-scan and warn loud when a populated manifest silently skips inventory/plan/migrate

Status: review

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a StrutsForge user re-running a migration after fixing the tool or changing the source app,
I want a `--fresh` option that resets the manifest so the run re-scans and re-plans from scratch, plus a loud warning whenever a run reuses a populated manifest whose clusters are already `auto-migrated`,
so that a stale manifest can no longer silently freeze the pipeline into a no-op that produces zero changes while reporting success.

## Context (why this story exists)

Investigation `complex-struts1-compile-failures-investigation.md` (2026-06-14) confirmed the "zero changed files" symptom was a **frozen-manifest no-op**, not a rollback: `complex-struts1-app/.strutsforge/manifest.sqlite` already held all 8 clusters as `auto-migrated`, so the runner skipped inventory (`runner.py:77`) and processed only `PENDING` clusters in the migrate loop (`runner.py:117`) — the OpenRewrite transform never ran, and the stale `UNCLASSIFIED` classifications (written by an older classifier) were carried forward. A plain re-run cannot recover: there is **no** `--fresh`/`--rescan` flag and **no** manifest reset helper anywhere in the codebase. The skip is logged only at `info` level (`pipeline_stage_skip`), so the freeze is invisible.

## Acceptance Criteria

1. **Given** `strutsforge run <app> --fresh` (with or without `--no-ai`), **When** the pipeline starts, **Then** it resets the manifest (clears artifacts, clusters, engine_runs, gaps, scanned_files) before the inventory stage, so the scan and plan stages run again with the current classifier and the migrate loop sees `PENDING` clusters.

2. **Given** a populated manifest **without** `--fresh`, **When** the run starts and `count_by_type(conn)` is non-empty, **Then** behavior is unchanged (inventory/plan still skipped — backward compatible), **except** that when any cluster is in `auto-migrated` status the run emits a **warning-level** log `pipeline_stale_manifest_reuse` (and a stderr/console line) stating the run is reusing cached manifest state and that `--fresh` is required to re-scan after source or tool changes.

3. **Given** `--fresh`, **When** the reset runs, **Then** it operates only on the manifest DB at `<app>/.strutsforge/manifest.sqlite` (never touches source files or the output project), is idempotent, and leaves a valid empty schema (tables present, `init_db` migrations intact).

4. **Given** the CLI surface, **When** `strutsforge run --help` is shown, **Then** `--fresh` is documented; the flag defaults to `False`; and `--fresh` composes with `--no-ai` and `-o/--output-dir`.

5. **Given** tests, **Then**: (a) a unit test asserts `reset_manifest(conn)` empties all five tables and the schema is still usable (`count_by_type` returns `{}`, an insert+read round-trips); (b) a runner test asserts a `--fresh` run re-invokes the scan stage on an already-populated manifest (e.g. scan stage is called / artifact count is rebuilt) whereas a non-fresh run skips it; (c) a test asserts the `pipeline_stale_manifest_reuse` warning fires when reusing a manifest with an `auto-migrated` cluster and does not fire on a clean/first run. All pre-existing passing tests still pass.

### Out of scope

- Automatic staleness detection via tool/schema version diffing (could auto-reset). Note as a follow-up; this story uses explicit `--fresh` + a loud warning, which is sufficient and safer.
- Per-artifact selective invalidation (e.g. only re-scan changed files). Full reset is the v1 contract.
- Changing the migrate loop's `PENDING`-only filter or the `auto-migrated` skip semantics (those are correct for genuine resume; the fix is making stale reuse visible + resettable).

## Tasks / Subtasks

- [x] **Task 1 — Add `reset_manifest` helper (AC: 1, 3, 5a)**
  - [x] In `strutsforge/src/strutsforge/state/manifest.py`, add:
    ```python
    def reset_manifest(conn: sqlite3.Connection) -> None:
        """Delete all rows from every manifest table, preserving schema.

        Used by `run --fresh` to force a clean re-scan/re-plan after the tool or
        source app changed. Does not touch source files or the output project.
        """
        for table in ("engine_runs", "gaps", "clusters", "artifacts", "scanned_files"):
            conn.execute(f"DELETE FROM {table}")
        conn.commit()
    ```
    (Order children-before-parents in case future FKs are added; current schema has no FKs but this is forward-safe.)
  - [x] Confirm the five table names against the `CREATE TABLE` statements in `init_db` (`manifest.py:97`); adjust the tuple if a table name differs.

- [x] **Task 2 — Thread `fresh` through Runner + reset before scan (AC: 1, 2)**
  - [x] `pipeline/runner.py`: add `fresh: bool = False` to `Runner.__init__` (`:40`) and store `self.fresh = fresh`.
  - [x] In `run()`, immediately after the manifest connection is opened and before the inventory block at `:76-80`, add:
    ```python
    if self.fresh:
        reset_manifest(conn)
        self.log.info("pipeline_manifest_reset", reason="fresh_requested")
    ```
  - [x] Replace the silent inventory-skip with stale-reuse visibility. Current `:77-80`:
    ```python
    if count_by_type(conn):
        self.log.info("pipeline_stage_skip", stage="inventory", reason="manifest_populated")
    else:
        run_scan(self.app_root, conn, self.log)
    ```
    becomes (still skips when populated — backward compatible — but warns on auto-migrated reuse):
    ```python
    if count_by_type(conn):
        self.log.info("pipeline_stage_skip", stage="inventory", reason="manifest_populated")
        if any(c.status == ClusterStatus.AUTO_MIGRATED for c in list_clusters(conn)):
            self.log.warning(
                "pipeline_stale_manifest_reuse",
                detail="Reusing cached manifest with auto-migrated clusters; "
                       "scan/plan/migrate are skipped. Re-run with --fresh to re-scan "
                       "after source or tool changes.",
            )
    else:
        run_scan(self.app_root, conn, self.log)
    ```
  - [x] Add `reset_manifest` to the existing `from strutsforge.state.manifest import ...` line (`runner.py:35`); `list_clusters` and `ClusterStatus` are already imported (`:35,:36`).
  - [x] `JsonLinesLogger.warning(event, **fields)` exists (`logging.py:60`) — use it directly for `pipeline_stale_manifest_reuse`.

- [x] **Task 3 — Add `--fresh` CLI flag (AC: 4)**
  - [x] `cli.py` `run` command (`:186`): add
    ```python
    fresh: bool = typer.Option(False, "--fresh", help="Reset the manifest and re-scan/re-plan from scratch (discard cached state)."),
    ```
    and pass `fresh=fresh` into the `Runner(...)` constructor call (`:213`).

- [x] **Task 4 — Tests (AC: 5)**
  - [x] `tests/test_manifest.py` (existing manifest test module): `reset_manifest` empties all tables; post-reset `count_by_type` is `{}`; an upsert+read round-trips (schema intact).
  - [x] `tests/test_runner.py`: `--fresh` run on a pre-populated manifest re-invokes `run_scan` (patch/assert) while a non-fresh run skips it; `pipeline_stale_manifest_reuse` warning emitted when an `auto-migrated` cluster is present and absent otherwise.

- [x] **Task 5 — Regression suite (AC: 5)**
  - [x] `cd /Users/vaibhav/Desktop/struts/strutsforge && .venv/bin/python -m pytest tests/ -q`. Pre-existing passing tests still pass.

## Dev Notes

### Current freeze mechanics (state of files being modified)

- `pipeline/runner.py:77` — inventory skipped when `count_by_type(conn)` is truthy.
- `pipeline/runner.py:84` — plan skipped when `list_clusters(conn)` is non-empty.
- `pipeline/runner.py:117` — migrate loop is `list_clusters(conn, status=ClusterStatus.PENDING)`; `auto-migrated` clusters are excluded (correct for resume, but combined with stale state ⇒ no-op).
- `state/manifest.py` — only `init_db` exists (`:97`); **no reset/clear helper**. `count_by_type` at `:187`.
- `cli.py` `run` (`:186-214`) — options are `--no-ai`, `-o/--output-dir`, `--all-phases` only; **no `--fresh`**. `Runner` constructed at `:213`.
- `Runner.__init__` (`:40-55`) — params `app_root, output_dir, no_ai, recipes_root, verify_tiers`; **no `fresh`**.

### What must be preserved (regression guardrails)

- Default (`--fresh` absent) behavior is **unchanged**: populated manifests still skip inventory/plan, and the resume semantics (`auto-migrated` clusters skipped in migrate) stay intact. The only added default behavior is the warning when reusing an `auto-migrated` manifest.
- `reset_manifest` must touch **only** the manifest DB — never the source app or the output project. The output project's own `.strutsforge/` (gaps.json, residue.json) is separate and out of scope.
- Schema must remain valid after reset (DELETE rows, do not DROP tables) so the subsequent scan/plan write into the existing schema without re-running `init_db` migrations.

### Interaction with sibling stories

- This story is what makes **Story 1.17**'s improved classifier (and any future scan fix) actually take effect on an already-scanned project — without `--fresh`, the stale manifest keeps the old classifications.
- Complements **Story 1.16**: 1.16 fails loud on residue at verify time; 1.18 prevents the upstream cause (a frozen manifest producing no migration at all) and gives the user the `--fresh` lever to recover.

### Reproduction the fix should resolve

`complex-struts1-app`: with the stale manifest present, `strutsforge run complex-struts1-app --no-ai -o <out>` is a no-op (no migrate commits, all clusters `auto-migrated`). After this story, `strutsforge run complex-struts1-app --no-ai --fresh -o <out>` re-scans (current classifier), re-plans, and actually migrates; a non-fresh re-run prints the `pipeline_stale_manifest_reuse` warning instead of silently doing nothing.

### References

- [Investigation: complex-struts1-compile-failures-investigation.md] — Findings 2, 3; Hypothesis 3 (frozen-manifest no-op, Confirmed); Deduction 1; Fix direction "De-freeze stale manifests (High)".
- [epics.md] — FR-2 (resumable, incremental; re-running resumes from manifest state — preserve this), FR-12 (`--no-ai` honest coverage), NFR-6 (observability/audit).
- Code anchors: `pipeline/runner.py:40,77,84,117`; `state/manifest.py:97,187`; `cli.py:186,213`; `state/models.py:60-65` (`ClusterStatus`).

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Debug Log References

None — implementation was straightforward per story spec.

### Completion Notes List

- Added `reset_manifest(conn)` to `state/manifest.py` — deletes rows from all 5 tables in children-before-parents order (engine_runs, gaps, clusters, artifacts, scanned_files); schema preserved.
- Added `fresh: bool = False` to `PipelineRunner.__init__`; in `_run()`, resets manifest immediately before the inventory check when `self.fresh` is True.
- Replaced silent inventory-skip with stale-reuse visibility: when a populated manifest contains any `AUTO_MIGRATED` cluster, emits `pipeline_stale_manifest_reuse` at warning level. Default behavior (skip without warning for pending-only manifests) preserved.
- Added `--fresh` Typer option to `cli.py run` command; threaded `fresh=fresh` into `PipelineRunner` constructor.
- 4 manifest tests (reset empties all tables, count_by_type empty after reset, schema intact for round-trip, idempotent).
- 4 runner tests (fresh re-invokes scan, non-fresh still skips scan, stale warning fires on auto-migrated cluster, stale warning absent on clean run).
- 619 passed / 12 failed — same 12 pre-existing failures (git-in-tmp_path); zero regressions.

### File List

- `strutsforge/src/strutsforge/state/manifest.py` — added `reset_manifest`
- `strutsforge/src/strutsforge/pipeline/runner.py` — added `fresh` param, reset-before-scan, stale-reuse warning, `reset_manifest` import
- `strutsforge/src/strutsforge/cli.py` — added `--fresh` Typer option, `fresh=fresh` into `PipelineRunner`
- `strutsforge/tests/test_manifest.py` — 4 new `reset_manifest` tests
- `strutsforge/tests/test_runner.py` — 4 new `--fresh`/stale-warning tests

## Change Log

- 2026-06-15: Story 1-18 implemented — `reset_manifest`, `--fresh` CLI flag, `pipeline_stale_manifest_reuse` warning, 8 new tests; 619 pass, 12 pre-existing failures unchanged.
