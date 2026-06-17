---
baseline_commit: NO_VCS
---

# Story 3.2: Completeness invariant — catch-all & reconciliation

Status: review

## Story

As a migration engineer,
I want a guarantee that no artifact is silently dropped,
so that "all cases covered" is verifiable.

## Acceptance Criteria

1. **Given** a completed run, **When** the completeness check executes, **Then** every artifact is in a terminal state that is either `auto-migrated` or a tracked gap; any otherwise-unhandled artifact is classified `UNCLASSIFIED` and emitted as a gap.
2. **And** a reconciliation check asserts files-scanned ≡ artifacts-classified + explicitly-ignored, failing the run if they diverge.

### Out of scope (do NOT implement here)

- The gaps.json exporter and gaps table — Story 3.1 (prerequisite). This story reads the gaps table, it does not define it.
- The human-facing coverage report (`strutsforge report`) — Story 3.3.
- Dynamic/string-built forwards, reflection, runtime-only wiring, custom TLDs — per the architecture, these are NOT statically guaranteed. They appear in the manual audit checklist (Story 3.3), not in this reconciliation.
- Any AI repair — Epic 4.
- Reconciling against a previously-run scan in a separate session — this check runs at end of the current pipeline run against the current manifest state.

## Tasks / Subtasks

- [x] **Task 1 — Add `scanned_files` table to `state/manifest.py` (AC: 2)**
  - [x] **Prerequisite:** Story 3.1 must be complete (`init_db()` already creates the gaps table).
  - [x] The reconciliation check (AC 2) needs to know **which files were scanned**. The `artifacts` table tracks individual classified artifacts, but multiple artifacts can share a `source_file` (e.g., a struts-config.xml produces a config artifact AND plugin artifacts). The reconciliation is at the **file level**, not artifact level.
  - [x] Add a `scanned_files` table to `manifest.py`:
    ```python
    _CREATE_SCANNED_FILES_TABLE = """
    CREATE TABLE IF NOT EXISTS scanned_files (
        file_path    TEXT PRIMARY KEY,
        created_at   TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """
    ```
  - [x] Update `init_db()` to execute `_CREATE_SCANNED_FILES_TABLE` before `conn.commit()`.
  - [x] Add:
    ```python
    def record_scanned_file(conn: sqlite3.Connection, file_path: str) -> None:
        with conn:
            conn.execute(
                "INSERT OR IGNORE INTO scanned_files (file_path) VALUES (?)",
                (file_path,),
            )

    def list_scanned_files(conn: sqlite3.Connection) -> list[str]:
        rows = conn.execute("SELECT file_path FROM scanned_files ORDER BY file_path").fetchall()
        return [row[0] for row in rows]

    def count_scanned_files(conn: sqlite3.Connection) -> int:
        row = conn.execute("SELECT COUNT(*) FROM scanned_files").fetchone()
        return row[0] if row else 0
    ```
  - [x] **Update `pipeline/stages/scan.py`** to call `record_scanned_file(conn, rel_path)` for every file it discovers (every file returned by `scan_app()`). This ensures the `scanned_files` table is populated from the same source as the `artifacts` table.

    In `src/strutsforge/pipeline/stages/scan.py`, import `record_scanned_file` from `strutsforge.state.manifest` and call it for each file:
    ```python
    from strutsforge.state.manifest import record_scanned_file, upsert_artifact
    # ... inside run_scan() after classifying each file:
    record_scanned_file(conn, rel_path)
    ```

    Note: The scan stage may scan files that turn into multiple artifact records (e.g., struts-config.xml → 1 config artifact + N plugin artifacts). Record the file path once; the reconciliation compares file count to unique `source_file` values in `artifacts` (plus any explicitly-ignored files).

- [x] **Task 2 — Promote remaining `pending` artifacts to UNCLASSIFIED gaps (AC: 1)**
  - [x] **Context:** After all migration passes (OpenRewrite Java pass + JSP transform + gap_report), some artifacts may still be in `pending` status. This happens when:
    - An artifact was scanned and classified but was not touched by any recipe (e.g., it's an UNCLASSIFIED artifact from the scanner).
    - The recipe ran but did not change the artifact's status (edge case).
  - [x] In `src/strutsforge/gaps/completeness.py` (NEW file), implement:
    ```python
    """Completeness invariant: catch-all + reconciliation (Story 3.2).

    Every artifact must end in a terminal state (auto-migrated, gap-open,
    resolved, failed, or ignored). Any artifact still 'pending' after all passes
    is promoted to UNCLASSIFIED and emitted as a gap.
    """
    from __future__ import annotations

    import sqlite3
    from dataclasses import dataclass

    from strutsforge.logging import JsonLinesLogger
    from strutsforge.state.manifest import (
        count_scanned_files,
        list_artifacts,
        list_scanned_files,
        next_gap_sequence,
        update_artifact_status,
        upsert_gap,
    )
    from strutsforge.state.models import ArtifactStatus, ArtifactType, Gap, GapStatus


    @dataclass
    class CompletenessResult:
        promoted_count: int        # artifacts promoted from pending → UNCLASSIFIED gap
        reconciliation_ok: bool    # True if files-scanned ≡ artifacts-classified + ignored
        unmatched_files: list[str] # files in scanned_files not in artifacts.source_file
        total_scanned: int
        total_classified: int


    def run_completeness_check(
        conn: sqlite3.Connection,
        log: JsonLinesLogger,
    ) -> CompletenessResult:
        """Promote pending artifacts to UNCLASSIFIED gaps + run reconciliation.

        Returns CompletenessResult. The caller (pipeline/runner.py) decides whether
        to fail the run based on reconciliation_ok.
        """
        # Phase 1 — promote pending artifacts to UNCLASSIFIED gaps
        pending = list_artifacts(conn, status=ArtifactStatus.PENDING)
        promoted = 0
        for artifact in pending:
            prefix = "UNCLASS"
            seq = next_gap_sequence(conn, prefix)
            gap_id = f"GAP-{prefix}-{seq:04d}"
            gap = Gap(
                id=gap_id,
                artifact_type=ArtifactType.UNCLASSIFIED,
                source_file=artifact.source_file,
                struts_snippet="",
                suggested_spring_target="",
                instructions=(
                    f"Artifact {artifact.artifact_id!r} ({artifact.artifact_type.value}) "
                    f"was not processed by any migration pass. Inspect manually."
                ),
                status=GapStatus.GAP_OPEN,
            )
            upsert_gap(conn, gap)
            # Update artifact status so it no longer appears as pending
            update_artifact_status(conn, artifact.artifact_id, ArtifactStatus.GAP_OPEN)
            promoted += 1

        log.info("completeness_promote_pending", promoted=promoted)

        # Phase 2 — reconciliation: scanned_files ≡ unique source_files in artifacts
        scanned = set(list_scanned_files(conn))
        all_artifacts = list_artifacts(conn)
        classified_files = {a.source_file for a in all_artifacts}
        # Any file ignored explicitly is excluded; in v1 we have no explicit ignore list,
        # so all scanned files must be classified.
        unmatched = sorted(scanned - classified_files)

        total_scanned = len(scanned)
        total_classified = len(classified_files)
        reconciliation_ok = len(unmatched) == 0

        if not reconciliation_ok:
            log.error(
                "completeness_reconciliation_failed",
                total_scanned=total_scanned,
                total_classified=total_classified,
                unmatched_count=len(unmatched),
                unmatched_files=unmatched[:20],  # log first 20 only
            )
        else:
            log.info(
                "completeness_reconciliation_ok",
                total_scanned=total_scanned,
                total_classified=total_classified,
            )

        return CompletenessResult(
            promoted_count=promoted,
            reconciliation_ok=reconciliation_ok,
            unmatched_files=unmatched,
            total_scanned=total_scanned,
            total_classified=total_classified,
        )
    ```

- [x] **Task 3 — Add `update_artifact_status` to `state/manifest.py`**
  - [x] `completeness.py` calls `update_artifact_status(conn, artifact_id, new_status)`. Add this helper to `manifest.py`:
    ```python
    def update_artifact_status(
        conn: sqlite3.Connection,
        artifact_id: str,
        status: ArtifactStatus,
    ) -> None:
        with conn:
            conn.execute(
                "UPDATE artifacts SET status = ?, updated_at = datetime('now') "
                "WHERE artifact_id = ?",
                (status.value, artifact_id),
            )
    ```
  - [x] Note: `mark_artifacts_auto_migrated()` already exists in `manifest.py` (updates by `source_file`, for `pending` only). This new function updates by `artifact_id` and can set any status — it is distinct. Do NOT rename or modify `mark_artifacts_auto_migrated()`.

- [x] **Task 4 — Wire completeness check into `pipeline/runner.py` (AC: 1, 2)**
  - [x] **Prerequisite:** Story 3.1 is complete (gaps table, `run_gap_report` is wired).
  - [x] In `src/strutsforge/pipeline/runner.py`:

    Import:
    ```python
    from strutsforge.gaps.completeness import run_completeness_check
    ```

    After `run_gap_report()` and before verify T0, add:
    ```python
    # Completeness check: promote pending → UNCLASSIFIED gaps; reconcile files vs artifacts
    completeness = run_completeness_check(conn, self.log)
    if not completeness.reconciliation_ok:
        self.log.error(
            "pipeline_completeness_failed",
            unmatched_files=completeness.unmatched_files,
        )
        # Re-export gaps.json now that new UNCLASSIFIED gaps may have been added
        from strutsforge.gaps.exporter import export_gaps_json
        gaps_json_path = self.output_dir / ".strutsforge" / "gaps.json"
        export_gaps_json(conn, gaps_json_path)
        return int(ExitCode.GAPS_OR_VERIFY_FAILED)
    ```

    If `reconciliation_ok` is False, return `GAPS_OR_VERIFY_FAILED` (exit code 1) immediately — the pipeline cannot be considered complete.

    Also add a re-export of gaps.json when the completeness check promotes pending artifacts (so gaps.json reflects the newly added UNCLASSIFIED gaps):
    ```python
    if completeness.promoted_count > 0:
        from strutsforge.gaps.exporter import export_gaps_json
        gaps_json_path = self.output_dir / ".strutsforge" / "gaps.json"
        export_gaps_json(conn, gaps_json_path)
        self.log.info(
            "gaps_json_updated_after_completeness",
            promoted=completeness.promoted_count,
        )
    ```

  - [x] Order in runner (after this story, the pipeline stages are):
    1. Doctor preflight
    2. Inventory (scan) — now also calls `record_scanned_file`
    3. Plan
    4. Scaffold
    5. OpenRewrite transform (per cluster, commit-per-cluster)
    6. JSP transform (Story 2.2's `run_jsp_transform`)
    7. Gap-report (Story 3.1's `run_gap_report`)
    8. **Completeness check (this story)**
    9. Verify T0 (and T1/T2 from Story 2.3 when that story is implemented)

- [x] **Task 5 — Tests in `tests/test_completeness.py` (AC: 1, 2)**
  - [x] Use `tmp_path` for all SQLite operations. Import `init_db` from `strutsforge.state.manifest`.
  - [x] **Test 1 — Pending artifact promoted to UNCLASSIFIED gap:**
    ```python
    def test_pending_artifact_promoted_to_gap(tmp_path):
        conn = init_db(tmp_path / "m.sqlite")
        # Insert a pending artifact
        upsert_artifact(conn, Artifact(
            artifact_id="UNCLASSIFIED:some/weird.xml",
            artifact_type=ArtifactType.UNCLASSIFIED,
            source_file="some/weird.xml",
            status=ArtifactStatus.PENDING,
        ))
        result = run_completeness_check(conn, get_logger())
        assert result.promoted_count == 1
        gaps = list_gaps(conn)
        assert len(gaps) == 1
        assert gaps[0].artifact_type == ArtifactType.UNCLASSIFIED
        # Artifact status should be updated to gap-open
        art = get_artifact(conn, "UNCLASSIFIED:some/weird.xml")
        assert art.status == ArtifactStatus.GAP_OPEN
    ```
  - [x] **Test 2 — Auto-migrated artifact not promoted:**
    ```python
    def test_auto_migrated_not_promoted(tmp_path):
        conn = init_db(tmp_path / "m.sqlite")
        upsert_artifact(conn, Artifact(
            artifact_id="ACTION:src/Foo.java",
            artifact_type=ArtifactType.ACTION,
            source_file="src/Foo.java",
            status=ArtifactStatus.AUTO_MIGRATED,
        ))
        result = run_completeness_check(conn, get_logger())
        assert result.promoted_count == 0
        assert list_gaps(conn) == []
    ```
  - [x] **Test 3 — Reconciliation passes when scanned ≡ classified:**
    ```python
    def test_reconciliation_ok_when_all_files_classified(tmp_path):
        conn = init_db(tmp_path / "m.sqlite")
        record_scanned_file(conn, "src/A.java")
        upsert_artifact(conn, Artifact(
            artifact_id="ACTION:src/A.java",
            artifact_type=ArtifactType.ACTION,
            source_file="src/A.java",
            status=ArtifactStatus.AUTO_MIGRATED,
        ))
        result = run_completeness_check(conn, get_logger())
        assert result.reconciliation_ok is True
        assert result.unmatched_files == []
    ```
  - [x] **Test 4 — Reconciliation fails when file in scanned_files but not in artifacts:**
    ```python
    def test_reconciliation_fails_for_unmatched_file(tmp_path):
        conn = init_db(tmp_path / "m.sqlite")
        record_scanned_file(conn, "src/Mystery.java")
        # No artifact for Mystery.java
        result = run_completeness_check(conn, get_logger())
        assert result.reconciliation_ok is False
        assert "src/Mystery.java" in result.unmatched_files
    ```
  - [x] **Test 5 — Multiple pending artifacts all promoted:**
    ```python
    def test_multiple_pending_all_promoted(tmp_path):
        conn = init_db(tmp_path / "m.sqlite")
        for i in range(3):
            upsert_artifact(conn, Artifact(
                artifact_id=f"UNCLASSIFIED:f{i}.xml",
                artifact_type=ArtifactType.UNCLASSIFIED,
                source_file=f"f{i}.xml",
                status=ArtifactStatus.PENDING,
            ))
        result = run_completeness_check(conn, get_logger())
        assert result.promoted_count == 3
        assert len(list_gaps(conn)) == 3
    ```
  - [x] **Test 6 — `record_scanned_file` is idempotent (INSERT OR IGNORE):**
    ```python
    def test_record_scanned_file_idempotent(tmp_path):
        conn = init_db(tmp_path / "m.sqlite")
        record_scanned_file(conn, "src/A.java")
        record_scanned_file(conn, "src/A.java")  # second call
        assert count_scanned_files(conn) == 1
    ```
  - [x] **Test 7 — `CompletenessResult` dataclass fields present:**
    Ensure `result.total_scanned`, `result.total_classified`, `result.promoted_count`, `result.reconciliation_ok`, `result.unmatched_files` all exist.

- [x] **Task 6 — Update `tests/test_manifest.py` for new functions (AC: 2)**
  - [x] Add tests for `record_scanned_file`, `list_scanned_files`, `count_scanned_files` using `tmp_path / "manifest.sqlite"`.
  - [x] Add test for `update_artifact_status` — insert an artifact with status PENDING, update to AUTO_MIGRATED, assert.
  - [x] Ensure the existing `init_db` tests still pass (adding `_CREATE_SCANNED_FILES_TABLE` is additive and uses `IF NOT EXISTS`).

## Dev Notes

### Architecture anchor — Completeness Invariant

From `architecture.md` (Context Analysis):
> "All cases covered" = every *statically discovered* artifact ends in a terminal tracked state (auto-migrated OR a gaps.json entry). Bounded by static discoverability — dynamic/string-built forwards, reflection, runtime-only wiring, and custom TLDs are NOT statically guaranteed. Mitigation: an explicit "unclassified" catch-all bucket (itself a gap) + a discovery-completeness reconciliation check (files-scanned ≡ artifacts-classified + explicitly-ignored).

This story implements both mitigations. The boundary is clear: **only statically discovered files**. The reconciliation uses the `scanned_files` table (populated by the `scan` stage) as the ground truth for "what was seen."

### Terminal states for artifacts

An artifact is in a terminal state when `status` is one of:
- `auto-migrated` — deterministically converted by OpenRewrite or the JSP pass
- `gap-open` — has an entry in the gaps table, awaiting AI/manual resolution
- `resolved` — gap closed after a green verify
- `failed` — gap resolution failed (will be retried → `gap-open`)
- `ignored` — explicitly excluded (no v1 mechanism; reserved)

The state `pending` is NOT terminal. Any `pending` artifact after all passes → caught here → promoted to `UNCLASSIFIED` gap → status updated to `gap-open`.

### reconciliation_ok failing = exit code 1

If reconciliation fails (a scanned file has no artifact in the manifest), the pipeline exits with code 1 (`GAPS_OR_VERIFY_FAILED`). This is a discovery failure, not a toolchain error (code 2). The user must investigate manually: either the scanner missed classifying the file, or a file was added after the scan.

### scanned_files table — why a separate table

The `artifacts` table has multiple rows per source file (e.g., struts-config.xml produces a WEB_XML artifact + plugin artifacts; a Java file produces one ACTION artifact). The reconciliation is at the file level, not artifact level. Using a separate `scanned_files` table with `TEXT PRIMARY KEY` gives a clean, deduplicated file manifest. `INSERT OR IGNORE` keeps it idempotent if `scan` is re-run.

### No explicit ignore list in v1

The architecture mentions "artifacts-classified + explicitly-ignored" as the reconciliation RHS. In v1, there is no explicit ignore list mechanism. So `reconciliation_ok = (scanned_files ≡ artifacts.source_file)`. If this is too strict (e.g., `pom.xml` or README files are scanned), the scanner should exclude them at source rather than adding an ignore mechanism here.

Check the scanner: `inventory/scanner.py` should only scan file types in the `ArtifactType` enum (Java, XML config files, JSP, properties). If the scanner already excludes non-relevant files, no ignore mechanism is needed.

### update_artifact_status must not touch clusters

`update_artifact_status` operates on the `artifacts` table only. Do NOT change cluster statuses in this stage — cluster status is managed by the OpenRewrite transform stage.

### Source tree for this story

```
strutsforge/src/strutsforge/
├── gaps/
│   └── completeness.py           ← NEW
├── state/
│   └── manifest.py               ← MODIFY: add _CREATE_SCANNED_FILES_TABLE,
│                                              record_scanned_file, list_scanned_files,
│                                              count_scanned_files, update_artifact_status
├── pipeline/
│   ├── runner.py                 ← MODIFY: wire run_completeness_check() after run_gap_report()
│   └── stages/
│       └── scan.py               ← MODIFY: call record_scanned_file() for each discovered file
tests/
└── test_completeness.py          ← NEW (7 tests)
```

Do NOT modify `cli.py`, `verify/`, `engine/`, `jsp/`, `scaffolding/`, `doctor.py`, `logging.py`, or any story file.

### References
- [Source: epics.md#Story 3.2] — user story, 2 ACs, FR-7
- [Source: architecture.md#Completeness Invariant] — "files-scanned ≡ artifacts-classified + explicitly-ignored"
- [Source: architecture.md#Context Analysis] — UNCLASSIFIED catch-all + discovery-completeness reconciliation
- [Source: architecture.md#4. gaps.json / Manifest Contract] — UNCLASSIFIED in artifactType enum
- [Source: architecture.md#5. Python Orchestrator Conventions] — exit code 1 for GAPS_OR_VERIFY_FAILED
- [Source: architecture.md#D3 State Store] — SQLite manifest; all writes atomic; state tables
- [Source: architecture.md#D9 Pipeline Orchestration] — idempotent stages, stage ordering

## Dev Agent Record

### Agent Model Used
claude-sonnet-4-6

### Debug Log References
None — clean implementation.

### Completion Notes List
- Added `_CREATE_SCANNED_FILES_TABLE` and wired into `init_db()`.
- Added `record_scanned_file`, `list_scanned_files`, `count_scanned_files`, `update_artifact_status` to `state/manifest.py`.
- Updated `pipeline/stages/scan.py` to call `record_scanned_file` for every discovered file.
- Created `gaps/completeness.py` with `run_completeness_check` and `CompletenessResult`.
- Wired `run_completeness_check` into `pipeline/runner.py` after `run_gap_report`; re-exports gaps.json when promoted_count > 0 or reconciliation fails; returns GAPS_OR_VERIFY_FAILED on reconciliation failure.
- 7 tests in `tests/test_completeness.py` + 6 tests added to `tests/test_manifest.py` — all pass.

### File List
- src/strutsforge/state/manifest.py (modified)
- src/strutsforge/pipeline/stages/scan.py (modified)
- src/strutsforge/gaps/completeness.py (new)
- src/strutsforge/pipeline/runner.py (modified)
- tests/test_completeness.py (new)
- tests/test_manifest.py (modified)

## Change Log
- 2026-06-14: Implemented Story 3.2 — completeness invariant, catch-all promotion, and reconciliation check.
