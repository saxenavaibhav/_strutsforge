---
baseline_commit: NO_VCS
---

# Story 3.1: Versioned gaps.json exporter

Status: review

## Story

As a migration engineer,
I want a typed gap report,
so that everything not auto-migrated is captured with enough context to resolve.

## Acceptance Criteria

1. **Given** a manifest containing gaps from the Java and JSP passes, **When** the gap-report stage runs, **Then** `gaps.json` is written from pydantic models with a root `schemaVersion`, each entry having `{id (GAP-<TYPE>-<NNNN>), artifactType, sourceFile, lineRange, strutsSnippet, suggestedSpringTarget, instructions, status, attempts}`.
2. **And** a JSON Schema is exported for external validation and every write is schema-validated; status values are restricted to the closed state-machine set.

### Out of scope (do NOT implement here)

- The UNCLASSIFIED catch-all promotion of pending artifacts — Story 3.2.
- The reconciliation check (files-scanned ≡ artifacts-classified) — Story 3.2.
- The human-facing coverage report (`strutsforge report`) — Story 3.3.
- The AI repair loop and gap-closing playbooks — Epic 4.
- Story 2.2's tag transforms — that story is a prerequisite; this story reads what 2.2 marks, but does NOT reimplement JSP gap detection from scratch.
- Gaps from Java OpenRewrite recipes that emit their own gap markers — the Java pass sets `artifact.status = gap-open` in the manifest; this story reads that status and promotes to a Gap record.

## Tasks / Subtasks

- [x] **Task 1 — Add `Gap`, `GapStatus`, and `GapsDocument` to `state/models.py` (AC: 1, 2)**
  - [x] **Prerequisite check:** `state/models.py` already has `ArtifactType`, `ArtifactStatus`, `SCHEMA_VERSION`. Do NOT touch those.
  - [x] Add to `src/strutsforge/state/models.py`:
    ```python
    class GapStatus(str, Enum):
        PENDING = "pending"
        GAP_OPEN = "gap-open"
        RESOLVED = "resolved"
        FAILED = "failed"
        IGNORED = "ignored"
    ```
  - [x] Add the `Gap` model:
    ```python
    class Gap(BaseModel):
        id: str                              # GAP-<TYPE>-<NNNN>, e.g. GAP-JSP-0007
        artifact_type: ArtifactType
        source_file: str
        line_range: list[int] | None = None  # [start, end] 1-based; None if not known
        struts_snippet: str = ""
        suggested_spring_target: str = ""
        instructions: str = ""
        status: GapStatus = GapStatus.GAP_OPEN
        attempts: int = 0
        schema_version: str = SCHEMA_VERSION
    ```
  - [x] Add the `GapsDocument` root model (used for gaps.json file root):
    ```python
    class GapsDocument(BaseModel):
        schema_version: str = SCHEMA_VERSION  # serialized as "schemaVersion" via alias
        gaps: list[Gap] = Field(default_factory=list)

        model_config = ConfigDict(populate_by_name=True)
    ```
    Note: Use pydantic `model_config = ConfigDict(alias_generator=...)` or field aliases to emit camelCase keys in `gaps.json`. Use `model_dump(by_alias=True)` when serializing. The architecture (D4) specifies **lowerCamelCase** in the JSON output: `schemaVersion`, `artifactType`, `sourceFile`, `lineRange`, `strutsSnippet`, `suggestedSpringTarget`, `instructions`, `status`, `attempts`. Implement this via pydantic `alias_generator` or explicit `Field(alias=...)` on each field.

    Recommended approach — add to `Gap`:
    ```python
    from pydantic import BaseModel, ConfigDict, Field
    from pydantic.alias_generators import to_camel

    class Gap(BaseModel):
        model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

        id: str
        artifact_type: ArtifactType
        source_file: str
        line_range: list[int] | None = None
        struts_snippet: str = ""
        suggested_spring_target: str = ""
        instructions: str = ""
        status: GapStatus = GapStatus.GAP_OPEN
        attempts: int = 0
        schema_version: str = SCHEMA_VERSION
    ```
    And `GapsDocument`:
    ```python
    class GapsDocument(BaseModel):
        model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)
        schema_version: str = SCHEMA_VERSION
        gaps: list[Gap] = Field(default_factory=list)
    ```
  - [x] Ensure `from pydantic.alias_generators import to_camel` works. If pydantic v2 is installed (it is — it's a dep), this is available.

- [x] **Task 2 — Add `gaps` table + CRUD to `state/manifest.py` (AC: 1, 2)**
  - [x] **Prerequisite check:** `manifest.py` already has `_CREATE_ARTIFACTS_TABLE`, `_CREATE_CLUSTERS_TABLE`, `_CREATE_ENGINE_RUNS_TABLE`. The `init_db()` function must also create the gaps table.
  - [x] Add the table DDL constant:
    ```python
    _CREATE_GAPS_TABLE = """
    CREATE TABLE IF NOT EXISTS gaps (
        gap_id                 TEXT PRIMARY KEY,
        artifact_type          TEXT NOT NULL,
        source_file            TEXT NOT NULL,
        line_start             INTEGER,
        line_end               INTEGER,
        struts_snippet         TEXT NOT NULL DEFAULT '',
        suggested_spring_target TEXT NOT NULL DEFAULT '',
        instructions           TEXT NOT NULL DEFAULT '',
        status                 TEXT NOT NULL DEFAULT 'gap-open',
        attempts               INTEGER NOT NULL DEFAULT 0,
        schema_version         TEXT NOT NULL DEFAULT '1.0.0',
        created_at             TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at             TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """
    ```
  - [x] Update `init_db()` to execute `_CREATE_GAPS_TABLE` before `conn.commit()`.
  - [x] Add the import for `Gap`, `GapStatus` from `.models`.
  - [x] Add `upsert_gap(conn, gap: Gap) -> None`:
    ```python
    def upsert_gap(conn: sqlite3.Connection, gap: Gap) -> None:
        line_start = gap.line_range[0] if gap.line_range else None
        line_end = gap.line_range[1] if gap.line_range and len(gap.line_range) > 1 else None
        with conn:
            conn.execute(
                "INSERT INTO gaps "
                "(gap_id, artifact_type, source_file, line_start, line_end, "
                "struts_snippet, suggested_spring_target, instructions, status, attempts, "
                "schema_version, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,datetime('now'),datetime('now')) "
                "ON CONFLICT(gap_id) DO UPDATE SET "
                "artifact_type=excluded.artifact_type, source_file=excluded.source_file, "
                "line_start=excluded.line_start, line_end=excluded.line_end, "
                "struts_snippet=excluded.struts_snippet, "
                "suggested_spring_target=excluded.suggested_spring_target, "
                "instructions=excluded.instructions, status=excluded.status, "
                "attempts=excluded.attempts, schema_version=excluded.schema_version, "
                "updated_at=datetime('now')",
                (
                    gap.id,
                    gap.artifact_type.value,
                    gap.source_file,
                    line_start,
                    line_end,
                    gap.struts_snippet,
                    gap.suggested_spring_target,
                    gap.instructions,
                    gap.status.value,
                    gap.attempts,
                    gap.schema_version,
                ),
            )
    ```
  - [x] Add `list_gaps(conn, status=None) -> list[Gap]` to read all gaps from the table, filtering optionally by status.
  - [x] Add `count_gaps_by_type(conn) -> dict[str, int]` — `SELECT artifact_type, COUNT(*) FROM gaps GROUP BY artifact_type`.
  - [x] Add `next_gap_sequence(conn, artifact_type_prefix: str) -> int` — returns `COUNT(*) + 1` for gaps matching prefix, used to generate zero-padded IDs. Example: `next_gap_sequence(conn, "JSP")` returns 1 for the first JSP gap.

    ```python
    def next_gap_sequence(conn: sqlite3.Connection, artifact_type_prefix: str) -> int:
        row = conn.execute(
            "SELECT COUNT(*) FROM gaps WHERE gap_id LIKE ?",
            (f"GAP-{artifact_type_prefix}-%",),
        ).fetchone()
        return (row[0] if row else 0) + 1
    ```

- [x] **Task 3 — Create `gaps/` package with `exporter.py` (AC: 1, 2)**
  - [x] Create `src/strutsforge/gaps/__init__.py` (empty).
  - [x] Create `src/strutsforge/gaps/exporter.py`:

    ```python
    """Export gaps.json from the SQLite manifest (Architecture D4, FR-7)."""
    from __future__ import annotations

    import json
    import sqlite3
    from pathlib import Path

    from strutsforge.state.manifest import list_gaps
    from strutsforge.state.models import GapsDocument


    def export_gaps_json(conn: sqlite3.Connection, output_path: Path) -> GapsDocument:
        """Read all gaps from manifest and write gaps.json.

        Every write is schema-validated via pydantic (constructing GapsDocument
        validates all Gap entries against the closed status/type enums).
        Returns the GapsDocument written.
        """
        gaps = list_gaps(conn)
        doc = GapsDocument(gaps=gaps)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        # model_dump(by_alias=True) produces camelCase keys per architecture D4
        output_path.write_text(
            json.dumps(doc.model_dump(by_alias=True), indent=2),
            encoding="utf-8",
        )
        return doc
    ```

  - [x] Create `src/strutsforge/gaps/schema_export.py` — exports the pydantic JSON Schema to `state/schema/gaps.schema.json`:

    ```python
    """Export JSON Schema for gaps.json to state/schema/ (Architecture D4)."""
    from __future__ import annotations

    import json
    from pathlib import Path

    from strutsforge.state.models import GapsDocument

    _SCHEMA_DIR = Path(__file__).parent.parent / "state" / "schema"


    def export_json_schema(dest_dir: Path | None = None) -> Path:
        """Write GapsDocument JSON Schema to dest_dir/gaps.schema.json.

        Called once during package build or on demand. Returns path written.
        """
        schema_dir = dest_dir if dest_dir is not None else _SCHEMA_DIR
        schema_dir.mkdir(parents=True, exist_ok=True)
        schema_path = schema_dir / "gaps.schema.json"
        schema = GapsDocument.model_json_schema()
        schema_path.write_text(json.dumps(schema, indent=2), encoding="utf-8")
        return schema_path
    ```

  - [x] Create `src/strutsforge/state/schema/` directory (add a `.gitkeep` or just ensure the directory exists at runtime).

- [x] **Task 4 — Create `pipeline/stages/gap_report.py` (AC: 1, 2)**
  - [x] Create `src/strutsforge/pipeline/stages/gap_report.py`:

    ```python
    """Pipeline stage: gap-report — scan markers + export gaps.json (Story 3.1).

    Two sources of gaps:
    1. JSP files in output_dir containing STRUTSFORGE-GAP:<id> comment markers
       (written by Story 2.2's tag transformer). Extract id, source file, line.
    2. Artifacts in the manifest with status 'gap-open' (set by OpenRewrite
       recipes that prefer-gap-over-guess on ambiguous Java transforms).

    Persists all discovered gaps to the 'gaps' table, then calls the exporter
    to write gaps.json.
    """
    from __future__ import annotations

    import re
    import sqlite3
    from pathlib import Path

    from strutsforge.gaps.exporter import export_gaps_json
    from strutsforge.logging import JsonLinesLogger
    from strutsforge.state.manifest import (
        list_artifacts,
        next_gap_sequence,
        upsert_gap,
    )
    from strutsforge.state.models import ArtifactStatus, ArtifactType, Gap, GapStatus

    # Matches <%-- STRUTSFORGE-GAP:<id> --%> in JSP files
    _GAP_MARKER_RE = re.compile(r'<%--\s*STRUTSFORGE-GAP:(\S+)\s*--%>', re.IGNORECASE)


    def _type_prefix(artifact_type: ArtifactType) -> str:
        """Map ArtifactType to the 3–6 char prefix used in GAP-<PREFIX>-<NNNN> IDs."""
        _MAP = {
            ArtifactType.JSP_TAG: "JSP",
            ArtifactType.ACTION: "ACTION",
            ArtifactType.DISPATCH_ACTION: "ACTION",
            ArtifactType.FORM: "FORM",
            ArtifactType.DYNA_FORM: "FORM",
            ArtifactType.FORWARD: "FWD",
            ArtifactType.VALIDATION: "VALID",
            ArtifactType.TILES: "TILES",
            ArtifactType.TLD: "TLD",
            ArtifactType.MESSAGE: "MSG",
            ArtifactType.REQUEST_PROCESSOR: "REQPROC",
            ArtifactType.PLUGIN: "PLUGIN",
            ArtifactType.WEB_XML: "WEBXML",
            ArtifactType.UNCLASSIFIED: "UNCLASS",
        }
        return _MAP.get(artifact_type, "UNKNOWN")


    def _make_gap_id(conn: sqlite3.Connection, artifact_type: ArtifactType) -> str:
        prefix = _type_prefix(artifact_type)
        seq = next_gap_sequence(conn, prefix)
        return f"GAP-{prefix}-{seq:04d}"


    def _scan_jsp_markers(
        output_dir: Path,
        conn: sqlite3.Connection,
        log: JsonLinesLogger,
    ) -> int:
        """Scan JSP/tag files in output_dir for STRUTSFORGE-GAP markers.

        Each marker that doesn't already exist in the gaps table is inserted as a
        new Gap record. Returns count of new gaps inserted.
        """
        webapp_root = output_dir / "src" / "main" / "webapp"
        if not webapp_root.exists():
            return 0

        inserted = 0
        for jsp_path in sorted(webapp_root.rglob("*.jsp")) + sorted(webapp_root.rglob("*.tag")):
            try:
                content = jsp_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            rel = str(jsp_path.relative_to(output_dir))
            for lineno, line in enumerate(content.splitlines(), start=1):
                for match in _GAP_MARKER_RE.finditer(line):
                    marker_id = match.group(1)
                    gap_id = f"GAP-JSP-{marker_id}" if not marker_id.startswith("GAP-") else marker_id
                    gap = Gap(
                        id=gap_id,
                        artifact_type=ArtifactType.JSP_TAG,
                        source_file=rel,
                        line_range=[lineno, lineno],
                        struts_snippet=line.strip()[:200],
                        suggested_spring_target="",
                        instructions="Manually replace this Struts construct with a Spring/JSTL equivalent.",
                        status=GapStatus.GAP_OPEN,
                    )
                    upsert_gap(conn, gap)
                    inserted += 1

        log.info("gap_report_jsp_scan", inserted=inserted)
        return inserted


    def _promote_gap_open_artifacts(
        conn: sqlite3.Connection,
        log: JsonLinesLogger,
    ) -> int:
        """Promote artifacts with status 'gap-open' to Gap records.

        OpenRewrite recipes that cannot deterministically transform a Java artifact
        set its manifest status to 'gap-open'. This stage converts those to Gap
        records so they appear in gaps.json.
        Returns count inserted.
        """
        gap_open_artifacts = list_artifacts(conn, status=ArtifactStatus.GAP_OPEN)
        inserted = 0
        for artifact in gap_open_artifacts:
            gap_id = _make_gap_id(conn, artifact.artifact_type)
            gap = Gap(
                id=gap_id,
                artifact_type=artifact.artifact_type,
                source_file=artifact.source_file,
                struts_snippet="",
                suggested_spring_target="",
                instructions=(
                    f"Resolve {artifact.artifact_type.value} artifact manually or with AI. "
                    f"Run `strutsforge verify` after editing."
                ),
                status=GapStatus.GAP_OPEN,
            )
            upsert_gap(conn, gap)
            inserted += 1

        log.info("gap_report_java_gaps_promoted", inserted=inserted)
        return inserted


    def run_gap_report(
        output_dir: Path,
        conn: sqlite3.Connection,
        log: JsonLinesLogger,
    ) -> Path:
        """Run the gap-report stage: collect + persist gaps, write gaps.json.

        Returns the path to the written gaps.json file.
        """
        strutsforge_dir = output_dir / ".strutsforge"
        strutsforge_dir.mkdir(parents=True, exist_ok=True)
        gaps_json_path = strutsforge_dir / "gaps.json"

        jsp_count = _scan_jsp_markers(output_dir, conn, log)
        java_count = _promote_gap_open_artifacts(conn, log)

        doc = export_gaps_json(conn, gaps_json_path)
        log.info(
            "gap_report_complete",
            total_gaps=len(doc.gaps),
            jsp_gaps=jsp_count,
            java_gaps=java_count,
            output=str(gaps_json_path),
        )
        return gaps_json_path
    ```

- [x] **Task 5 — Wire `gap_report` stage into `pipeline/runner.py` (AC: 1)**
  - [x] **Prerequisite:** Story 2.2 should be complete (JSP tag transforms + gap-marking). If 2.2 is still in progress, the `run_gap_report` stage can run without JSP markers; it will still process `gap-open` Java artifacts.
  - [x] In `src/strutsforge/pipeline/runner.py`, add after the JSP transform stage (which is NOT currently wired — check if Story 2.2 wired `run_jsp_transform` into runner; if not, do NOT add it here, just add gap_report after the OpenRewrite stage):

    Import at top:
    ```python
    from strutsforge.pipeline.stages.gap_report import run_gap_report
    ```

    After the OpenRewrite transform loop and before verify T0, add:
    ```python
    # Gap-report stage: collect gaps from JSP markers + gap-open artifacts → gaps.json
    run_gap_report(self.output_dir, conn, self.log)
    ```

  - [x] The gap_report stage runs even when `--no-ai` (it is deterministic; FR-12 requires honest reporting regardless of AI).
  - [x] Do NOT remove or reorder any existing stage. The JSP transform stage (from Story 2.1/2.2) MUST run before gap_report so that JSP markers exist. The gap_report stage reads those markers.

- [x] **Task 6 — Export JSON Schema at package build time (AC: 2)**
  - [x] Create `src/strutsforge/state/schema/` with a `.gitkeep` placeholder so the directory is tracked in the repo.
  - [x] In `gaps/schema_export.py`, the `export_json_schema()` function is designed to run on demand (e.g., from a test or a one-time CLI invocation). It does NOT need a dedicated CLI subcommand in v1.
  - [x] Add a pytest fixture or test in `tests/test_gaps.py` that calls `export_json_schema()` and asserts the schema file exists and is valid JSON with a `"$schema"` or `"title"` key (pydantic v2's `model_json_schema()` always includes `"title"`).

- [x] **Task 7 — Tests in `tests/test_gaps.py` (AC: 1, 2)**
  - [x] Use `tmp_path` (pytest fixture) for all file system operations. Never write to `src/`.
  - [x] **Test 1 — Gap model camelCase serialization:**
    ```python
    def test_gap_camel_case_serialization():
        gap = Gap(
            id="GAP-JSP-0001",
            artifact_type=ArtifactType.JSP_TAG,
            source_file="WEB-INF/views/login.jsp",
            line_range=[42, 42],
            struts_snippet="<html:form action='/login'>",
            status=GapStatus.GAP_OPEN,
        )
        data = gap.model_dump(by_alias=True)
        assert "artifactType" in data
        assert "sourceFile" in data
        assert "lineRange" in data
        assert "schemaVersion" in data
        assert "strutsSnippet" in data
        assert "suggestedSpringTarget" in data
    ```
  - [x] **Test 2 — GapsDocument round-trip through JSON:**
    ```python
    def test_gaps_document_json_round_trip(tmp_path):
        doc = GapsDocument(gaps=[...])
        path = tmp_path / "gaps.json"
        path.write_text(json.dumps(doc.model_dump(by_alias=True)), encoding="utf-8")
        loaded = GapsDocument.model_validate(json.loads(path.read_text()))
        assert loaded.schema_version == doc.schema_version
        assert len(loaded.gaps) == len(doc.gaps)
    ```
  - [x] **Test 3 — GapStatus closed set:**
    ```python
    def test_gap_status_closed_set():
        expected = {"pending", "gap-open", "resolved", "failed", "ignored"}
        assert {s.value for s in GapStatus} == expected
    ```
  - [x] **Test 4 — Invalid status rejected by pydantic:**
    ```python
    import pytest
    from pydantic import ValidationError
    def test_gap_invalid_status_rejected():
        with pytest.raises(ValidationError):
            Gap(id="G-1", artifact_type=ArtifactType.JSP_TAG,
                source_file="a.jsp", status="not-a-real-status")
    ```
  - [x] **Test 5 — `upsert_gap` and `list_gaps` round-trip in SQLite (use `tmp_path / "manifest.sqlite"`):**
    ```python
    def test_upsert_and_list_gaps(tmp_path):
        conn = init_db(tmp_path / "manifest.sqlite")
        gap = Gap(id="GAP-JSP-0001", artifact_type=ArtifactType.JSP_TAG, source_file="a.jsp")
        upsert_gap(conn, gap)
        gaps = list_gaps(conn)
        assert len(gaps) == 1
        assert gaps[0].id == "GAP-JSP-0001"
    ```
  - [x] **Test 6 — `export_gaps_json` writes valid JSON with schemaVersion:**
    ```python
    def test_export_gaps_json_writes_valid_json(tmp_path):
        conn = init_db(tmp_path / "manifest.sqlite")
        gap = Gap(id="GAP-JSP-0001", artifact_type=ArtifactType.JSP_TAG, source_file="a.jsp")
        upsert_gap(conn, gap)
        out = tmp_path / "gaps.json"
        doc = export_gaps_json(conn, out)
        assert out.exists()
        data = json.loads(out.read_text())
        assert "schemaVersion" in data
        assert isinstance(data["gaps"], list)
        assert data["gaps"][0]["id"] == "GAP-JSP-0001"
    ```
  - [x] **Test 7 — `run_gap_report` scans JSP markers in output_dir:**
    Create a fake output_dir with a JSP file containing `<%-- STRUTSFORGE-GAP:0042 --%>`. Assert that `list_gaps(conn)` returns a gap with id containing "JSP".
  - [x] **Test 8 — JSON Schema export produces valid schema with `title`:**
    ```python
    def test_json_schema_export(tmp_path):
        from strutsforge.gaps.schema_export import export_json_schema
        path = export_json_schema(tmp_path)
        data = json.loads(path.read_text())
        assert "title" in data or "$schema" in data
    ```
  - [x] **Test 9 — `count_gaps_by_type` returns correct counts:**
    Insert 2 JSP gaps and 1 ACTION gap. Assert `count_gaps_by_type(conn)` returns `{"JSP_TAG": 2, "ACTION": 1}`.
  - [x] Update `tests/test_models.py` to add `GapStatus`, `Gap`, `GapsDocument` import assertions (ensure the closed set tests pass). The existing `test_artifact_type_has_exactly_14_values` must NOT change — `ArtifactType` is unchanged.

## Dev Notes

### Architecture anchors

**D4 (Versioned Schemas):** The `Gap` model carries `schema_version: str = SCHEMA_VERSION`. The `GapsDocument` root also carries `schema_version`. The field naming convention is **lowerCamelCase in JSON** — use `by_alias=True` in `model_dump()` and `pydantic.alias_generators.to_camel`. This is enforced in the test suite.

**Gap ID format:** `GAP-<TYPE>-<NNNN>` zero-padded 4 digits, e.g. `GAP-JSP-0007`, `GAP-ACTION-0012`. The `<TYPE>` is derived from `artifact_type` via `_type_prefix()`. The sequence counter is per-type (not global). IDs are assigned when a gap is first inserted.

**Status state-machine (closed):**
```
pending  →  gap-open           (when artifact promoted to a gap)
gap-open  →  resolved | failed (after AI/manual edit + verify)
failed   →  gap-open           (retry)
terminal: ignored
```
The `pending` status on a `Gap` row is a transient state during multi-phase runs. Most gaps inserted by this stage start as `gap-open`.

### Gap sources — two channels

1. **JSP channel:** Story 2.2's `JspTransformer` (tag-level transforms) writes `<%-- STRUTSFORGE-GAP:<id> --%>` comment markers into JSP files but does NOT write to the manifest. This stage scans the output JSP files and ingests those markers into the `gaps` table. The `<id>` in the marker is a short sequence token (e.g., `0042`), not a full gap ID; the stage creates the canonical `GAP-JSP-<NNNN>` ID.

2. **Java channel:** OpenRewrite recipes that cannot deterministically transform a Java artifact (DispatchAction multi-method, Validator, etc.) set `artifact.status = ArtifactStatus.GAP_OPEN` in the manifest's `artifacts` table. The `_promote_gap_open_artifacts` function reads those and creates Gap records. It does NOT duplicate gaps already in the `gaps` table — use the upsert (ON CONFLICT DO UPDATE) to avoid duplicates.

### state/schema directory

Create `src/strutsforge/state/schema/` with an empty `.gitkeep`. The `gaps.schema.json` is written there at test time and optionally at build time. It is NOT bundled in the installed package (it's in `src/` but the schema is a dev/CI artifact). This is fine for v1.

### `list_gaps` implementation

```python
def list_gaps(
    conn: sqlite3.Connection,
    status: GapStatus | None = None,
) -> list[Gap]:
    query = (
        "SELECT gap_id, artifact_type, source_file, line_start, line_end, "
        "struts_snippet, suggested_spring_target, instructions, status, attempts, "
        "schema_version FROM gaps"
    )
    params: list = []
    if status is not None:
        query += " WHERE status = ?"
        params.append(status.value)
    query += " ORDER BY gap_id"
    rows = conn.execute(query, params).fetchall()
    return [_row_to_gap(row) for row in rows]

def _row_to_gap(row: tuple) -> Gap:
    (gap_id, artifact_type, source_file, line_start, line_end,
     struts_snippet, suggested_spring_target, instructions,
     status, attempts, schema_version) = row
    line_range = [line_start, line_end] if line_start is not None else None
    return Gap(
        id=gap_id,
        artifact_type=ArtifactType(artifact_type),
        source_file=source_file,
        line_range=line_range,
        struts_snippet=struts_snippet or "",
        suggested_spring_target=suggested_spring_target or "",
        instructions=instructions or "",
        status=GapStatus(status),
        attempts=attempts,
        schema_version=schema_version,
    )
```

### Pydantic v2 / alias_generators note

`pydantic.alias_generators.to_camel` converts `snake_case` → `camelCase`:
- `artifact_type` → `artifactType`
- `source_file` → `sourceFile`
- `line_range` → `lineRange`
- `struts_snippet` → `strutsSnippet`
- `suggested_spring_target` → `suggestedSpringTarget`
- `schema_version` → `schemaVersion`

Use `model_dump(by_alias=True)` when serializing to JSON. Use `model_validate(data)` with `by_alias=True` (or `populate_by_name=True` on the model) when deserializing.

### Do NOT break existing manifest tests

`tests/test_manifest.py` tests `upsert_artifact`, `list_artifacts`, `upsert_cluster`, `record_engine_run`. Adding the gaps table to `init_db()` is purely additive (uses `CREATE TABLE IF NOT EXISTS`) and will not break any existing test. Verify by running `pytest tests/test_manifest.py` after changes.

### Source tree for this story

```
strutsforge/src/strutsforge/
├── gaps/                      ← NEW package
│   ├── __init__.py            ← NEW (empty)
│   ├── exporter.py            ← NEW
│   └── schema_export.py       ← NEW
├── state/
│   ├── models.py              ← MODIFY: add GapStatus, Gap, GapsDocument
│   ├── manifest.py            ← MODIFY: add gaps table + upsert_gap, list_gaps,
│   │                                     count_gaps_by_type, next_gap_sequence
│   └── schema/                ← NEW directory
│       └── .gitkeep           ← NEW
├── pipeline/
│   ├── runner.py              ← MODIFY: add run_gap_report() call
│   └── stages/
│       └── gap_report.py      ← NEW
tests/
└── test_gaps.py               ← NEW (9 tests)
```

Do NOT modify `jsp/`, `engine/`, `inventory/`, `verify/`, `cli.py`, `doctor.py`, or any files outside the list above.

### References
- [Source: epics.md#Story 3.1] — user story, 2 ACs, FR-7, D4
- [Source: architecture.md#D4 — Schemas as Versioned Contracts] — gap entry fields, lowerCamelCase, schemaVersion, semver
- [Source: architecture.md#4. gaps.json / Manifest Contract] — gap id format GAP-<TYPE>-<NNNN>, artifactType enum, status state-machine closed set
- [Source: architecture.md#3. Recipe Authoring Conventions] — prefer-gap-over-guess; gap-open artifacts from OpenRewrite
- [Source: architecture.md#Complete Project Directory Structure] — gaps/exporter.py, state/schema/
- [Source: epics.md Story 2.2] — STRUTSFORGE-GAP marker format in JSP comments
- [Source: architecture.md#5. Python Orchestrator Conventions] — pydantic models for all structured data

## Dev Agent Record

### Agent Model Used
claude-sonnet-4-6

### Debug Log References
None — implementation completed cleanly on first pass.

### Completion Notes List
- Added `GapStatus`, `Gap`, `GapsDocument` to `state/models.py` with camelCase alias_generator (to_camel) for JSON serialization.
- Updated `_CREATE_GAPS_TABLE` to use `line_start`/`line_end` INTEGER columns + `schema_version` + `updated_at`. Updated `record_gap` to parse old string `line_range` into the new columns for backward compat with Story 2.2 GapRecord API.
- Added `upsert_gap`, updated `list_gaps` (now returns `list[Gap]`, supports both `status` and `artifact_type` filters for backward compat), added `count_gaps_by_type`, `next_gap_sequence`.
- Created `gaps/` package: `__init__.py`, `exporter.py` (`export_gaps_json`), `schema_export.py` (`export_json_schema`).
- Created `state/schema/.gitkeep`.
- Created `pipeline/stages/gap_report.py` with `run_gap_report` — scans JSP markers + promotes gap-open artifacts.
- Wired `run_gap_report` into `pipeline/runner.py` after JSP transform stage.
- 10 tests in `tests/test_gaps.py` — all pass.
- Full suite: 452 tests pass, 0 regressions.

### File List
- src/strutsforge/state/models.py (modified)
- src/strutsforge/state/manifest.py (modified)
- src/strutsforge/gaps/__init__.py (new)
- src/strutsforge/gaps/exporter.py (new)
- src/strutsforge/gaps/schema_export.py (new)
- src/strutsforge/state/schema/.gitkeep (new)
- src/strutsforge/pipeline/stages/gap_report.py (new)
- src/strutsforge/pipeline/runner.py (modified)
- tests/test_gaps.py (new)

## Change Log
- 2026-06-14: Implemented Story 3.1 — versioned gaps.json exporter. Added GapStatus/Gap/GapsDocument models, updated gaps table schema, added gaps/ package with exporter and schema export, wired gap_report stage into pipeline.
