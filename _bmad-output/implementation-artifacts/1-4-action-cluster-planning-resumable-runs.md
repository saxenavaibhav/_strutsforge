---
baseline_commit: NO_VCS
---

# Story 1.4: Action-cluster planning & resumable runs

Status: done

## Story

As a migration engineer,
I want work organized into resumable Action-clusters,
so that large apps migrate in reviewable units and interrupted runs resume.

## Acceptance Criteria

1. **Given** a populated manifest (from `strutsforge scan`), **When** the plan stage runs, **Then** artifacts are grouped into Action-clusters (Action + its Form + forwards + JSPs) recorded in the manifest.
2. **And** re-running after an interruption resumes from manifest state without reprocessing artifacts already in a terminal state.
3. **And** clusters and their statuses can be listed.

### Out of scope (do NOT implement here)

- No actual migration (OpenRewrite, JSP transform) — the plan stage only groups and records clusters.
- No commit-per-cluster git operations (Story 1.9).
- No gap emitting or coverage reporting (Stories 3.1–3.3).
- The `run` command full pipeline integration comes in Story 1.9; this story delivers the `plan` stage as a callable function and wires `analyze` to list clusters.

## Tasks / Subtasks

- [x] **Task 1 — Add cluster schema to `state/models.py` and `state/manifest.py` (AC: 1, 2)**
  - [x] In `state/models.py`, add:
    - `ClusterStatus(str, Enum)`: `pending | in-progress | auto-migrated | failed | skipped`
    - `Cluster(BaseModel)` with fields: `cluster_id: str` (e.g. `"cluster-login"`), `action_class: str`, `form_class: str | None`, `forwards: list[str]` (list of forward names), `jsp_files: list[str]` (relative paths), `status: ClusterStatus = ClusterStatus.PENDING`, `schema_version: str = SCHEMA_VERSION`.
  - [x] In `state/manifest.py`, add `clusters` table:
    ```sql
    CREATE TABLE IF NOT EXISTS clusters (
        cluster_id    TEXT PRIMARY KEY,
        action_class  TEXT NOT NULL,
        form_class    TEXT,
        forwards      TEXT NOT NULL DEFAULT '[]',   -- JSON array
        jsp_files     TEXT NOT NULL DEFAULT '[]',   -- JSON array
        status        TEXT NOT NULL DEFAULT 'pending',
        schema_version TEXT NOT NULL DEFAULT '1.0.0',
        created_at    TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at    TEXT NOT NULL DEFAULT (datetime('now'))
    );
    ```
  - [x] Ensure `init_db()` creates this table (add to the same `init_db` call from Story 1.3).
  - [x] Add `upsert_cluster(conn, cluster: Cluster) -> None`.
  - [x] Add `get_cluster(conn, cluster_id: str) -> Cluster | None`.
  - [x] Add `list_clusters(conn, status: ClusterStatus | None = None) -> list[Cluster]`.
  - [x] Add `update_artifact_cluster(conn, artifact_id: str, cluster_id: str) -> None` — sets the `cluster_id` field on the artifact.

- [x] **Task 2 — Create `pipeline/stages/plan.py` (AC: 1, 2)**
  - [x] Create `src/strutsforge/pipeline/__init__.py` and `src/strutsforge/pipeline/stages/__init__.py`.
  - [x] Implement `run_plan(app_root: Path, conn: sqlite3.Connection, log: JsonLinesLogger) -> int`:
    - Load all `ACTION` and `DISPATCH_ACTION` artifacts from the manifest.
    - For each action artifact, build a cluster:
      - Derive `cluster_id` from the action class name (e.g. `LoginAction` → `cluster-login`; kebab-case the class name without "Action" suffix).
      - Read the struts-config.xml data (re-parse or load from manifest — see Dev Notes) to find the action's `name` attribute → look up the corresponding `FormBean` class.
      - Collect all `<forward>` entries for this action → store forward names.
      - For each forward with a path ending in `.jsp`, add to `jsp_files`; also look up the JSP artifact in the manifest by matching `source_file` to the forward path.
      - Check if cluster already exists and is not in a terminal state — skip if already clustered.
    - `upsert_cluster()` for each new cluster.
    - `update_artifact_cluster()` for each artifact assigned to a cluster.
    - Assign unmatched `FORM`, `FORWARD`, and `JSP_TAG` artifacts to a cluster if referenced; otherwise leave `cluster_id = None`.
    - Return `ExitCode.SUCCESS` (0).
  - [x] **Resumable rule:** Before creating a cluster, check `get_cluster()`. If it exists and `status != ClusterStatus.PENDING`, skip (already processed). This makes the plan stage idempotent.
  - [x] **Artifacts in terminal state:** any artifact with `status` in `{auto-migrated, resolved, ignored}` should be skipped when building new clusters.

- [x] **Task 3 — Wire `analyze` command in `cli.py` to list clusters (AC: 3)**
  - [x] Replace `_stub("analyze")` with:
    - Open the manifest at `{path}/.strutsforge/manifest.sqlite`.
    - Call `list_clusters(conn)`.
    - Print a formatted table to stdout: cluster_id, action_class, form_class (or "—"), jsp_file count, status.
    - Exit `0`.
  - [x] If no manifest exists at the expected location, print an error and exit `2` (TOOLCHAIN_ERROR: "Run `strutsforge scan` first to populate the manifest").
  - [x] Update the `analyze` command signature: `path: str = typer.Argument(...)` (required, not Optional).

- [x] **Task 4 — Tests (AC: 1, 2, 3)**
  - [x] `tests/test_plan.py`:
    - Use `tmp_path` and a pre-populated in-memory or file-based SQLite with known ACTION/FORM/JSP_TAG artifacts.
    - Test that `run_plan` creates the correct clusters.
    - Test idempotency: running plan twice produces the same clusters (no duplicates).
    - Test that artifacts in `auto-migrated` status are skipped.
    - Test that `update_artifact_cluster` is called for each artifact in the cluster.
  - [x] `tests/test_manifest.py` additions: test `upsert_cluster`, `list_clusters` with status filter, `update_artifact_cluster`.
  - [x] CLI test: `python -m strutsforge analyze ./nonexistent` exits `2`.

## Dev Notes

### Architecture anchor (D9 — Pipeline Orchestration)
The plan stage is the second stage in the D9 pipeline: `inventory → parse → plan → openrewrite-transform → ...`. It is manifest-driven and idempotent: running it twice must produce the same result. The cluster is the unit of work for all downstream stages (git commit, OpenRewrite invocation, gap reporting). The `cluster_id` is the transaction boundary.

### Cluster ID naming convention
`cluster-{action_class_kebab_without_action_suffix}`. Examples:
- `LoginAction` → `cluster-login`
- `UserRegistrationAction` → `cluster-user-registration`
- `HomeDispatchAction` → `cluster-home-dispatch`
Lowercase, kebab-case, derived deterministically from the class name. If two action classes produce the same cluster_id (collision), append `-2`, `-3`, etc.

### Struts-config data access
The plan stage needs struts-config mapping data to associate actions with forms and forwards. Two approaches:
1. **Re-parse struts-config.xml** from the app root (simpler, already have `parse_struts_config` from Story 1.3).
2. **Store parsed data in manifest** as a `struts_config` table (more ACID, but more work).

**Recommended for v1:** re-parse struts-config.xml at plan time. It's a read-only operation and the file hasn't changed. Store the result in memory for the duration of the plan run.

### Handling apps without struts-config
If no struts-config.xml is found (scan found no WEB_XML-type artifact with this name), create a single cluster per unclustered action artifact using the action class name as the cluster basis.

### Previous story learnings (from 1.3)
- `state/manifest.py` `init_db()` must be updated to create the `clusters` table; ensure it's called from all entry points.
- `ArtifactStatus` and `ArtifactType` enums are in `state/models.py` — import from there, never redefine.
- The manifest DB location is `{app_root}/.strutsforge/manifest.sqlite` — use this consistently.
- `with conn:` is the correct atomic write pattern for SQLite in Python.

### Files to touch
```
strutsforge/
├── src/strutsforge/
│   ├── cli.py                           ← MODIFY: wire analyze command
│   ├── state/
│   │   ├── models.py                    ← MODIFY: add Cluster, ClusterStatus
│   │   └── manifest.py                  ← MODIFY: add clusters table, cluster CRUD
│   └── pipeline/
│       ├── __init__.py                  ← NEW
│       └── stages/
│           ├── __init__.py              ← NEW
│           └── plan.py                  ← NEW
└── tests/
    ├── test_manifest.py                 ← MODIFY: add cluster tests
    ├── test_plan.py                     ← NEW
    └── (test_cli.py)                    ← MODIFY if adding analyze CLI test
```

### References
- [Source: epics.md#Story 1.4] — user story + ACs + FR-2
- [Source: architecture.md#D9 — Pipeline Orchestration] — stage sequence, idempotent/resumable
- [Source: architecture.md#D3 — State Store] — SQLite manifest, cluster as unit of work
- [Source: architecture.md#8. Git Commit Conventions] — cluster_id used in commit messages

## Dev Agent Record

### Agent Model Used
claude-sonnet-4-6

### Debug Log References

### Completion Notes List
- Task 1: Added `ClusterStatus` and `Cluster` pydantic models to `state/models.py`; added `clusters` table to `init_db()`, implemented `upsert_cluster`, `get_cluster`, `list_clusters`, `update_artifact_cluster` in `state/manifest.py`.
- Task 2: Created `pipeline/__init__.py`, `pipeline/stages/__init__.py`, `pipeline/stages/plan.py` — `run_plan()` groups ACTION/DISPATCH_ACTION artifacts into clusters with deterministic kebab-case IDs, collision-suffix handling, struts-config re-parse for form/forward resolution, idempotent upsert, terminal-status skipping.
- Task 3: Replaced `analyze` stub in `cli.py` with manifest-driven cluster table; required positional `path` arg; exits TOOLCHAIN_ERROR(2) when manifest absent. Extended `ActionMapping` with `forward_details: list[Forward]` in struts_config parser (backward-compatible).
- Task 4: Created `tests/test_plan.py` (16 tests); added 12 cluster tests to `tests/test_manifest.py`; added 4 analyze tests to `tests/test_cli.py`. 181 total tests pass, 0 regressions.

### File List
- `strutsforge/src/strutsforge/state/models.py` — MODIFIED (added ClusterStatus, Cluster)
- `strutsforge/src/strutsforge/state/manifest.py` — MODIFIED (clusters table, cluster CRUD)
- `strutsforge/src/strutsforge/cli.py` — MODIFIED (wired analyze command)
- `strutsforge/src/strutsforge/inventory/parsers/struts_config.py` — MODIFIED (added forward_details to ActionMapping)
- `strutsforge/src/strutsforge/pipeline/__init__.py` — NEW
- `strutsforge/src/strutsforge/pipeline/stages/__init__.py` — NEW
- `strutsforge/src/strutsforge/pipeline/stages/plan.py` — NEW
- `strutsforge/tests/test_plan.py` — NEW
- `strutsforge/tests/test_manifest.py` — MODIFIED (cluster CRUD tests)
- `strutsforge/tests/test_cli.py` — MODIFIED (analyze tests)

## Change Log
- 2026-06-13: Implemented story 1.4 — Action-cluster planning & resumable runs. Created pipeline/stages/plan.py, wired analyze CLI command, 181 tests pass (30 new).
