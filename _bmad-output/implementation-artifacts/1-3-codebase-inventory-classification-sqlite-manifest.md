---
baseline_commit: NO_VCS
---

# Story 1.3: Codebase inventory, classification & SQLite manifest

Status: done

## Story

As a migration engineer,
I want StrutsForge to scan my Struts 1 app and record every artifact,
so that nothing is missed and progress can be tracked.

## Acceptance Criteria

1. **Given** a Struts 1 app directory, **When** I run `strutsforge scan ./app`, **Then** `struts-config.xml`, `validation.xml`, `tiles-defs.xml`, `web.xml`, `*.properties`, `*Action.java`, `*Form.java`, `*.jsp`, and `.tag` files are discovered (including JSP includes) and classified into the `ArtifactType` enum, with anything unrecognized classified `UNCLASSIFIED`.
2. **And** every artifact is persisted to a SQLite migration manifest with status `pending` and detected feature variants (`DispatchAction`, `DynaActionForm`, `RequestProcessor`, `PlugIn`) flagged.
3. **And** a human-readable inventory summary (counts by type) is printed to stdout; manifest writes are atomic.

### Out of scope (do NOT implement here)

- No Action-cluster grouping (Story 1.4).
- No OpenRewrite invocation, JSP transform, or gap reporting (Stories 1.5–1.7).
- No pydantic model for `Gap` or `gaps.json` — only `Artifact` and manifest models needed here.
- No `analyze`, `run`, `verify`, or `report` command implementations — only `scan`.

## Tasks / Subtasks

- [x] **Task 1 — Create pydantic models in `state/models.py` (AC: 1, 2)**
  - [x] Define `SCHEMA_VERSION = "1.0.0"` constant.
  - [x] Define `ArtifactType(str, Enum)` with the closed 14-value set: `ACTION | DISPATCH_ACTION | FORM | DYNA_FORM | FORWARD | VALIDATION | TILES | MESSAGE | JSP_TAG | TLD | REQUEST_PROCESSOR | PLUGIN | WEB_XML | UNCLASSIFIED`. These are verbatim from architecture.md §4 — do NOT add/rename values.
  - [x] Define `ArtifactStatus(str, Enum)`: `pending | auto-migrated | gap-open | resolved | failed | ignored`. These are the closed state-machine values — no other strings permitted.
  - [x] Define `FeatureVariant(str, Enum)`: `DispatchAction | DynaActionForm | RequestProcessor | PlugIn`.
  - [x] Define `Artifact(BaseModel)` with fields: `artifact_id: str` (unique key: `"<type>:<relative_path>"`), `artifact_type: ArtifactType`, `source_file: str` (relative to app root), `status: ArtifactStatus = ArtifactStatus.PENDING`, `feature_variants: list[FeatureVariant] = []`, `cluster_id: str | None = None`, `schema_version: str = SCHEMA_VERSION`.
  - [x] Add `__init__.py` files for `state/` and `inventory/` packages.

- [x] **Task 2 — Create SQLite manifest in `state/manifest.py` (AC: 2, 3)**
  - [x] Implement `init_db(db_path: Path) -> sqlite3.Connection` — opens (or creates) the SQLite file, enables WAL mode (`PRAGMA journal_mode=WAL`), creates the `artifacts` table if absent (schema below), returns the connection.
  - [x] SQLite schema:
    ```sql
    CREATE TABLE IF NOT EXISTS artifacts (
        artifact_id   TEXT PRIMARY KEY,
        artifact_type TEXT NOT NULL,
        source_file   TEXT NOT NULL,
        status        TEXT NOT NULL DEFAULT 'pending',
        feature_variants TEXT NOT NULL DEFAULT '[]',  -- JSON array of FeatureVariant strings
        cluster_id    TEXT,
        schema_version TEXT NOT NULL DEFAULT '1.0.0',
        created_at    TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at    TEXT NOT NULL DEFAULT (datetime('now'))
    );
    ```
  - [x] Implement `upsert_artifact(conn: sqlite3.Connection, artifact: Artifact) -> None` — uses `INSERT OR REPLACE` inside a transaction (`with conn:`) for atomic writes; serializes `feature_variants` to JSON string.
  - [x] Implement `get_artifact(conn: sqlite3.Connection, artifact_id: str) -> Artifact | None`.
  - [x] Implement `list_artifacts(conn: sqlite3.Connection, artifact_type: ArtifactType | None = None, status: ArtifactStatus | None = None) -> list[Artifact]`.
  - [x] Implement `count_by_type(conn: sqlite3.Connection) -> dict[str, int]` — returns `{artifact_type: count}` for the summary print.

- [x] **Task 3 — Create file scanner in `inventory/scanner.py` (AC: 1)**
  - [x] Implement `scan_app(app_root: Path) -> list[tuple[Path, ArtifactType]]` — uses `pathlib.Path.rglob()` to discover files; applies classification rules (see Task 4) to each; returns list of (absolute_path, type) tuples.
  - [x] Discovery rules (order matters — more specific first):
    - `struts-config*.xml` in WEB-INF → `WEB_XML` is wrong; these are `UNCLASSIFIED` initially; the parser in Task 5 reclassifies action entries. Actually: struts-config.xml itself is not an artifact entry — its *contents* produce artifacts. See Task 5.
    - `web.xml` → `WEB_XML`
    - `validation.xml` or `validator*.xml` in WEB-INF → `VALIDATION`
    - `tiles-defs*.xml` or `tiles*.xml` in WEB-INF → `TILES`
    - `*.properties` (excluding `pom.properties`, `.gitignore`) → `MESSAGE`
    - `*Action.java` → initial `ACTION` (feature variant detection in Task 4 upgrades to `DISPATCH_ACTION`)
    - `*Form.java` → initial `FORM` (feature variant detection in Task 4 upgrades to `DYNA_FORM`)
    - `*.jsp` → `JSP_TAG`
    - `*.tag` → `JSP_TAG`
    - `*.tld` → `TLD`
    - Everything else under `src/` that is `*.java` and not already matched → `UNCLASSIFIED`
  - [x] Compute `artifact_id` as `f"{artifact_type}:{relative_path}"` (relative to `app_root`).
  - [x] Implement JSP include discovery: scan each `*.jsp` for `<%@ include file="..."%>` and `<jsp:include page="..."/>` patterns; add discovered includes to the scan results if not already present.

- [x] **Task 4 — Create classifier in `inventory/classifier.py` (AC: 1, 2)**
  - [x] Implement `detect_java_variants(java_file: Path) -> tuple[ArtifactType, list[FeatureVariant]]`:
    - Read file text; scan for `extends DispatchAction` → type becomes `DISPATCH_ACTION`, variant `DispatchAction`.
    - Scan for `extends DynaActionForm` → type becomes `DYNA_FORM`, variant `DynaActionForm`.
    - Scan for `extends ActionForm` → type stays `FORM`.
    - Scan for `extends Action` (but not DispatchAction) → type stays `ACTION`.
  - [x] Handle files that can't be read (IOError) → return (`UNCLASSIFIED`, []).

- [x] **Task 5 — Create XML parsers in `inventory/parsers/` (AC: 1, 2)**
  - [x] `parsers/struts_config.py`: `parse_struts_config(path: Path) -> StrutsConfigData` using `lxml.etree`:
    - Extract `<action-mappings>`: each `<action>` → `ActionMapping(path, type_class, name, forwards)`
    - Extract `<form-beans>`: each `<form-bean>` → `FormBean(name, type_class)`
    - Extract `<global-forwards>`: each `<forward>` → `Forward(name, path, redirect)`
    - Extract `<controller processorClass="...">` → if non-default class, mark as CUSTOM_REQUEST_PROCESSOR feature
    - Extract `<plug-in>` elements → mark as PLUGIN feature
    - Return `StrutsConfigData` dataclass with these collections
  - [x] `parsers/validation_xml.py`: light parse — just confirm it's a Struts validation.xml (check root element `<form-validation>`); return list of form names validated.
  - [x] `parsers/tiles_defs.py`: light parse — check root element `<tiles-definitions>`; return list of tile definition names.
  - [x] `parsers/web_xml.py`: light parse — check for `ActionServlet` in `<servlet-class>`; confirm it's a Struts app.
  - [x] All parsers: wrap lxml errors in a `ParseError` (custom exception subclassing `Exception`); never let XML parse errors crash the scan.

- [x] **Task 6 — Wire `scan` command in `cli.py` (AC: 1, 2, 3)**
  - [x] Replace `_stub("scan")` with real implementation:
    - Call `scan_app(Path(path))` → get raw file list
    - For each Java file, call `detect_java_variants()` to refine type and variants
    - Parse `struts-config*.xml` to detect RequestProcessor and PlugIn feature variants (add to action/config artifacts)
    - Open/create manifest at `{path}/.strutsforge/manifest.sqlite` (create `.strutsforge/` dir if needed)
    - `upsert_artifact()` for each discovered artifact
    - Print summary table to stdout (counts by type + total)
    - Log JSON event `scan_complete` with summary data to stderr
    - Exit `0` on success, `1` if any artifacts could not be classified (partial scan)
  - [x] The manifest DB location convention: `{app_root}/.strutsforge/manifest.sqlite`
  - [x] The scan is idempotent: re-running over a previously scanned app re-upserts (no duplicates, preserves status of already-processed artifacts).

- [x] **Task 7 — Tests (AC: 1, 2, 3)**
  - [x] `tests/test_models.py`: test `ArtifactType` has exactly 14 values; test `ArtifactStatus` state machine values; test `Artifact` serialization round-trip.
  - [x] `tests/test_manifest.py`: use `tmp_path` pytest fixture for SQLite file; test `init_db` creates table; test `upsert_artifact` round-trip; test idempotent upsert (same artifact_id, updated fields); test `count_by_type`; test atomic write (simulate failure mid-transaction).
  - [x] `tests/test_scanner.py`: use `tmp_path` to create a mini Struts app tree; test that each file type is discovered and typed correctly; test JSP include discovery; test UNCLASSIFIED fallback.
  - [x] `tests/test_classifier.py`: test `detect_java_variants` with mock file content for each variant type.
  - [x] `tests/test_parsers.py`: test `parse_struts_config` with sample XML strings; test feature variant detection; test malformed XML returns `ParseError` not a crash.

## Dev Notes

### Architecture anchors
- **D3 (SQLite manifest):** `state/manifest.py` is the single writer; it must use atomic writes (transactions). `gaps.json` and coverage report are read-only projections from this DB (Stories 3.1–3.3). SQLite WAL mode (`PRAGMA journal_mode=WAL`) is required for concurrent readers.
- **D4 (Versioned schemas):** All pydantic models in `state/models.py` carry `schema_version`. The `ArtifactType` and `ArtifactStatus` enums are a **closed set** — adding values is a breaking change; dev MUST use exactly the values specified in architecture §4, no synonyms or extras.
- **R2 (Undiscovered artifacts):** The UNCLASSIFIED catch-all + reconciliation check (Stories 3.2) depend on this scanner discovering EVERYTHING. Never silently skip a file.

### lxml XML parsing tips
Use `lxml.etree.parse()` not `xml.etree.ElementTree` — lxml handles malformed XML more gracefully and is already a project dependency. For namespace handling in struts-config.xml (rarely namespaced, but handle gracefully):
```python
from lxml import etree
tree = etree.parse(str(path))
root = tree.getroot()
# Strip namespace prefix if present
actions = root.findall(".//{*}action")  # works with or without namespace
```

### SQLite atomic write pattern
```python
with conn:  # auto-commits on success, rolls back on exception
    conn.execute(
        "INSERT OR REPLACE INTO artifacts VALUES (?,?,?,?,?,?,?,datetime('now'),datetime('now'))",
        (a.artifact_id, a.artifact_type.value, a.source_file, a.status.value,
         json.dumps([v.value for v in a.feature_variants]), a.cluster_id, a.schema_version)
    )
```

### Source tree components to touch
```
strutsforge/
├── src/strutsforge/
│   ├── cli.py                  ← MODIFY: wire scan command
│   ├── state/
│   │   ├── __init__.py         ← NEW
│   │   ├── models.py           ← NEW
│   │   └── manifest.py         ← NEW
│   └── inventory/
│       ├── __init__.py         ← NEW
│       ├── scanner.py          ← NEW
│       ├── classifier.py       ← NEW
│       └── parsers/
│           ├── __init__.py     ← NEW
│           ├── struts_config.py ← NEW
│           ├── validation_xml.py ← NEW
│           ├── tiles_defs.py   ← NEW
│           └── web_xml.py      ← NEW
└── tests/
    ├── test_models.py          ← NEW
    ├── test_manifest.py        ← NEW
    ├── test_scanner.py         ← NEW
    ├── test_classifier.py      ← NEW
    └── test_parsers.py         ← NEW
```

### Previous story learnings (from 1.1 and 1.2)
- CLI command pattern: replace `_stub("scan")` with real implementation; use `raise typer.Exit(code=result)`.
- JSON-lines logger: inject `_log` from module level; log structured events to stderr.
- Output to stdout via `print()` for human-readable summaries; nothing goes to stdout for logs.
- `path` argument in scan should be non-optional (required positional argument, not `Optional[str]`).
- Test with `tmp_path` pytest fixture for file system tests; never test against real file system.

### Testing standards
- pytest + `tmp_path` for all file system tests.
- Mock `subprocess.run` for any external process tests.
- **No real SQLite file in tests** — always use `tmp_path`.
- Test the `ArtifactType` enum exhaustively — future stories depend on it being exactly 14 values.

### References
- [Source: epics.md#Story 1.3] — user story + ACs + FR-1
- [Source: architecture.md#D3] — SQLite manifest (atomic, ACID, WAL)
- [Source: architecture.md#D4] — pydantic models, schemaVersion, ArtifactType enum
- [Source: architecture.md#4. gaps.json / Manifest Contract] — artifactType enum values, status state-machine
- [Source: architecture.md#Complete Project Directory Structure] — `inventory/`, `state/`, file paths
- [Source: architecture.md#5. Python Orchestrator Conventions] — exit codes, logging

## Dev Agent Record

### Agent Model Used
claude-sonnet-4-6

### Debug Log References
- `test_upsert_rollback_on_execute_error` initially used `patch.object(conn, "execute", ...)` but sqlite3.Connection.execute is a read-only C slot in CPython 3.13 and cannot be monkeypatched. Replaced with a direct `with conn:` rollback test using `raise RuntimeError` to force rollback.

### Completion Notes List
- Tasks 1, 2, 4, 5 were already fully implemented by a prior session; verified all subtasks match implementations.
- Task 3: Created `inventory/scanner.py` — `scan_app()` uses `rglob("*")`, applies ordered filename rules, skips `struts-config*.xml` (contents produce artifacts via parser), adds JSP include discovery via regex.
- Task 6: Wired real `scan` command in `cli.py` — required positional `path` arg, validates directory exists, calls scanner→classifier→struts-config parser pipeline, upserts to SQLite manifest at `{app_root}/.strutsforge/manifest.sqlite`, prints summary table to stdout, logs `scan_complete` JSON event to stderr, exits 1 if any UNCLASSIFIED artifacts.
- Task 7: Created 5 new test files (128 tests total, all pass). Updated `test_cli.py` to remove `scan` from `STUB_COMMANDS` and replace the stub-path tests with real scan tests using `tmp_path`.
- No new dependencies introduced beyond those already in pyproject.toml.

### Senior Developer Review (AI)
Reviewer: Claude Sonnet 4.6 on 2026-06-13

**Issues found and fixed (2 HIGH, 1 MEDIUM, 1 LOW):**

🔴 HIGH — Re-scan resets artifact status to `pending` (violates "preserves status of already-processed artifacts")
- Root cause: `upsert_artifact` uses `INSERT OR REPLACE` which replaces all fields; CLI always creates `Artifact` with default `status=PENDING`.
- Fix: `cli.py` now calls `get_artifact(conn, artifact_id)` before building each `Artifact` and passes `existing.status` when the artifact already exists. Applied to both file artifacts and plugin artifacts.
- Test added: `test_scan_preserves_artifact_status_on_rescan` in `test_cli.py`.

🔴 HIGH — Same status-reset bug applied to plugin artifacts from struts-config.xml
- Fixed alongside the file artifact fix above.

🟡 MEDIUM — `<jsp:include>` regex didn't handle attributes appearing before `page`
- Old: `<jsp:include\s+page="([^"]+)"\s*(?:/)?>` — requires `page` to be the first attribute.
- New: `<jsp:include\b[^>]*?\bpage="([^"]+)"` — handles any attribute ordering (e.g., `flush="true" page="..."`) without crossing tag boundaries.

🟢 LOW — Module docstring in `cli.py` still said "Every subcommand except doctor is a stub" after scan was wired.
- Updated to accurately describe the current state.

**Result: 151 tests pass, 0 regressions. No CRITICAL issues remain.**

### File List
- `strutsforge/src/strutsforge/inventory/scanner.py` — NEW; MODIFIED (improved JSP include regex)
- `strutsforge/src/strutsforge/cli.py` — MODIFIED (wired scan command, added imports, status preservation on re-scan)
- `strutsforge/tests/test_cli.py` — MODIFIED (removed scan from STUB_COMMANDS, updated path tests, added status preservation test)
- `strutsforge/tests/test_models.py` — NEW
- `strutsforge/tests/test_manifest.py` — NEW
- `strutsforge/tests/test_scanner.py` — NEW
- `strutsforge/tests/test_classifier.py` — NEW
- `strutsforge/tests/test_parsers.py` — NEW

## Change Log
- 2026-06-13: Implemented story 1.3 — codebase inventory, classification & SQLite manifest. Created scanner, wired scan CLI command, wrote 5 test files covering all new modules. 128 tests pass, 0 regressions.
- 2026-06-13: AI senior review — fixed re-scan status reset bug (HIGH), improved JSP include regex for attribute ordering (MEDIUM), updated stale docstring (LOW). 151 tests pass.
