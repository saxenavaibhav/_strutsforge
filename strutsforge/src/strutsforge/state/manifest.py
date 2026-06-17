"""SQLite manifest writer for the StrutsForge migration manifest.

Single writer; all writes use `with conn:` for atomic transactions (architecture.md §D3).
WAL mode is enabled on every open so concurrent readers are supported.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .models import (
    Artifact,
    ArtifactStatus,
    ArtifactType,
    Cluster,
    ClusterStatus,
    EngineRun,
    FeatureVariant,
    Gap,
    GapStatus,
)

_CREATE_ARTIFACTS_TABLE = """
CREATE TABLE IF NOT EXISTS artifacts (
    artifact_id      TEXT PRIMARY KEY,
    artifact_type    TEXT NOT NULL,
    source_file      TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'pending',
    feature_variants TEXT NOT NULL DEFAULT '[]',
    cluster_id       TEXT,
    schema_version   TEXT NOT NULL DEFAULT '1.0.0',
    created_at       TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at       TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

_CREATE_CLUSTERS_TABLE = """
CREATE TABLE IF NOT EXISTS clusters (
    cluster_id    TEXT PRIMARY KEY,
    action_class  TEXT NOT NULL,
    form_class    TEXT,
    forwards      TEXT NOT NULL DEFAULT '[]',
    jsp_files     TEXT NOT NULL DEFAULT '[]',
    status        TEXT NOT NULL DEFAULT 'pending',
    schema_version TEXT NOT NULL DEFAULT '1.0.0',
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

_CREATE_ENGINE_RUNS_TABLE = """
CREATE TABLE IF NOT EXISTS engine_runs (
    run_id           TEXT PRIMARY KEY,
    stage            TEXT NOT NULL,
    cluster_id       TEXT,
    started_at       TEXT NOT NULL,
    completed_at     TEXT,
    success          INTEGER NOT NULL DEFAULT 0,
    exit_code        INTEGER,
    changed_files    TEXT NOT NULL DEFAULT '[]',
    error_detail     TEXT,
    failed_artifacts TEXT NOT NULL DEFAULT '[]'
);
"""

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

_CREATE_SCANNED_FILES_TABLE = """
CREATE TABLE IF NOT EXISTS scanned_files (
    file_path    TEXT PRIMARY KEY,
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

_VALID_GAP_STATUSES = frozenset(s.value for s in GapStatus)


def init_db(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(_CREATE_ARTIFACTS_TABLE)
    conn.execute(_CREATE_CLUSTERS_TABLE)
    conn.execute(_CREATE_ENGINE_RUNS_TABLE)
    conn.execute(_CREATE_GAPS_TABLE)
    conn.execute(_CREATE_SCANNED_FILES_TABLE)
    # Forward-migration: add failed_artifacts column when opening a pre-5.2 database
    _existing = {row[1] for row in conn.execute("PRAGMA table_info(engine_runs)").fetchall()}
    if "failed_artifacts" not in _existing:
        conn.execute(
            "ALTER TABLE engine_runs ADD COLUMN failed_artifacts TEXT NOT NULL DEFAULT '[]'"
        )
    # Forward-migration: add new gaps columns when opening a pre-5.x database
    _existing_gaps = {row[1] for row in conn.execute("PRAGMA table_info(gaps)").fetchall()}
    if "line_start" not in _existing_gaps:
        conn.execute("ALTER TABLE gaps ADD COLUMN line_start INTEGER")
    if "line_end" not in _existing_gaps:
        conn.execute("ALTER TABLE gaps ADD COLUMN line_end INTEGER")
    if "schema_version" not in _existing_gaps:
        conn.execute(
            "ALTER TABLE gaps ADD COLUMN schema_version TEXT NOT NULL DEFAULT '1.0.0'"
        )
    if "updated_at" not in _existing_gaps:
        conn.execute(
            "ALTER TABLE gaps ADD COLUMN updated_at TEXT NOT NULL DEFAULT (datetime('now'))"
        )
    conn.commit()
    return conn


def reset_manifest(conn: sqlite3.Connection) -> None:
    """Delete all rows from every manifest table, preserving schema.

    Used by `run --fresh` to force a clean re-scan/re-plan after the tool or
    source app changed. Does not touch source files or the output project.
    """
    for table in ("engine_runs", "gaps", "clusters", "artifacts", "scanned_files"):
        conn.execute(f"DELETE FROM {table}")
    conn.commit()


def upsert_artifact(conn: sqlite3.Connection, artifact: Artifact) -> None:
    with conn:
        conn.execute(
            "INSERT INTO artifacts "
            "(artifact_id, artifact_type, source_file, status, feature_variants, cluster_id, "
            "schema_version, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,datetime('now'),datetime('now')) "
            "ON CONFLICT(artifact_id) DO UPDATE SET "
            "artifact_type=excluded.artifact_type, source_file=excluded.source_file, "
            "status=excluded.status, feature_variants=excluded.feature_variants, "
            "cluster_id=excluded.cluster_id, schema_version=excluded.schema_version, "
            "updated_at=datetime('now')",
            (
                artifact.artifact_id,
                artifact.artifact_type.value,
                artifact.source_file,
                artifact.status.value,
                json.dumps([v.value for v in artifact.feature_variants]),
                artifact.cluster_id,
                artifact.schema_version,
            ),
        )


def get_artifact(conn: sqlite3.Connection, artifact_id: str) -> Artifact | None:
    row = conn.execute(
        "SELECT artifact_id, artifact_type, source_file, status, "
        "feature_variants, cluster_id, schema_version "
        "FROM artifacts WHERE artifact_id = ?",
        (artifact_id,),
    ).fetchone()
    return _row_to_artifact(row) if row is not None else None


def list_artifacts(
    conn: sqlite3.Connection,
    artifact_type: ArtifactType | None = None,
    status: ArtifactStatus | None = None,
) -> list[Artifact]:
    query = (
        "SELECT artifact_id, artifact_type, source_file, status, "
        "feature_variants, cluster_id, schema_version FROM artifacts"
    )
    params: list[str] = []
    conditions: list[str] = []
    if artifact_type is not None:
        conditions.append("artifact_type = ?")
        params.append(artifact_type.value)
    if status is not None:
        conditions.append("status = ?")
        params.append(status.value)
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY artifact_id"
    rows = conn.execute(query, params).fetchall()
    return [_row_to_artifact(row) for row in rows]


def count_by_type(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute(
        "SELECT artifact_type, COUNT(*) FROM artifacts GROUP BY artifact_type"
    ).fetchall()
    return {row[0]: row[1] for row in rows}


def _row_to_artifact(row: tuple) -> Artifact:
    artifact_id, artifact_type, source_file, status, fv_json, cluster_id, schema_version = row
    variants = [FeatureVariant(v) for v in json.loads(fv_json)]
    return Artifact(
        artifact_id=artifact_id,
        artifact_type=ArtifactType(artifact_type),
        source_file=source_file,
        status=ArtifactStatus(status),
        feature_variants=variants,
        cluster_id=cluster_id,
        schema_version=schema_version,
    )


def upsert_cluster(conn: sqlite3.Connection, cluster: Cluster) -> None:
    with conn:
        conn.execute(
            "INSERT INTO clusters "
            "(cluster_id, action_class, form_class, forwards, jsp_files, status, schema_version, "
            "created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,datetime('now'),datetime('now')) "
            "ON CONFLICT(cluster_id) DO UPDATE SET "
            "action_class=excluded.action_class, form_class=excluded.form_class, "
            "forwards=excluded.forwards, jsp_files=excluded.jsp_files, "
            "status=excluded.status, schema_version=excluded.schema_version, "
            "updated_at=datetime('now')",
            (
                cluster.cluster_id,
                cluster.action_class,
                cluster.form_class,
                json.dumps(cluster.forwards),
                json.dumps(cluster.jsp_files),
                cluster.status.value,
                cluster.schema_version,
            ),
        )


def get_cluster(conn: sqlite3.Connection, cluster_id: str) -> Cluster | None:
    row = conn.execute(
        "SELECT cluster_id, action_class, form_class, forwards, jsp_files, status, schema_version "
        "FROM clusters WHERE cluster_id = ?",
        (cluster_id,),
    ).fetchone()
    return _row_to_cluster(row) if row is not None else None


def list_clusters(
    conn: sqlite3.Connection,
    status: ClusterStatus | None = None,
) -> list[Cluster]:
    query = (
        "SELECT cluster_id, action_class, form_class, forwards, jsp_files, status, schema_version "
        "FROM clusters"
    )
    params: list[str] = []
    if status is not None:
        query += " WHERE status = ?"
        params.append(status.value)
    query += " ORDER BY cluster_id"
    rows = conn.execute(query, params).fetchall()
    return [_row_to_cluster(row) for row in rows]


def update_artifact_cluster(conn: sqlite3.Connection, artifact_id: str, cluster_id: str) -> None:
    with conn:
        conn.execute(
            "UPDATE artifacts SET cluster_id = ?, updated_at = datetime('now') WHERE artifact_id = ?",
            (cluster_id, artifact_id),
        )


def _row_to_cluster(row: tuple) -> Cluster:
    cluster_id, action_class, form_class, fwd_json, jsp_json, status, schema_version = row
    return Cluster(
        cluster_id=cluster_id,
        action_class=action_class,
        form_class=form_class,
        forwards=json.loads(fwd_json),
        jsp_files=json.loads(jsp_json),
        status=ClusterStatus(status),
        schema_version=schema_version,
    )


def record_engine_run(conn: sqlite3.Connection, run: EngineRun) -> None:
    with conn:
        conn.execute(
            "INSERT INTO engine_runs "
            "(run_id, stage, cluster_id, started_at, completed_at, success, exit_code, "
            "changed_files, error_detail, failed_artifacts) "
            "VALUES (?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(run_id) DO UPDATE SET "
            "stage=excluded.stage, cluster_id=excluded.cluster_id, "
            "completed_at=excluded.completed_at, success=excluded.success, "
            "exit_code=excluded.exit_code, changed_files=excluded.changed_files, "
            "error_detail=excluded.error_detail, "
            "failed_artifacts=excluded.failed_artifacts",
            (
                run.run_id,
                run.stage,
                run.cluster_id,
                run.started_at,
                run.completed_at,
                1 if run.success else 0,
                run.exit_code,
                json.dumps(run.changed_files),
                run.error_detail,
                json.dumps(run.failed_artifacts),
            ),
        )


def update_cluster_status(conn: sqlite3.Connection, cluster_id: str, status: ClusterStatus) -> None:
    with conn:
        conn.execute(
            "UPDATE clusters SET status = ?, updated_at = datetime('now') WHERE cluster_id = ?",
            (status.value, cluster_id),
        )


def mark_artifacts_auto_migrated(
    conn: sqlite3.Connection, changed_files: list[str]
) -> None:
    """Set status='auto-migrated' for artifacts whose source_file appears in changed_files."""
    if not changed_files:
        return
    with conn:
        for file_path in changed_files:
            conn.execute(
                "UPDATE artifacts SET status = ?, updated_at = datetime('now') "
                "WHERE source_file = ? AND status = 'pending'",
                (ArtifactStatus.AUTO_MIGRATED.value, file_path),
            )


def record_gap(conn: sqlite3.Connection, record: object) -> None:
    """Insert or replace a GapRecord (Story 2.2 API) in the manifest.

    Assigns a manifest-global ID based on artifact_type count. Updates
    record.gap_id in-place with the assigned global ID.
    """
    from strutsforge.jsp.transformer import GapRecord  # local import to avoid circular

    if not isinstance(record, GapRecord):
        raise TypeError(f"Expected GapRecord, got {type(record)}")

    if record.status not in _VALID_GAP_STATUSES:
        raise ValueError(
            f"Invalid gap status {record.status!r}. "
            f"Must be one of: {sorted(_VALID_GAP_STATUSES)}"
        )

    # Parse "start-end" string into integers for the new column layout
    line_start = line_end = None
    if record.line_range:
        parts = str(record.line_range).split("-")
        try:
            line_start = int(parts[0])
            line_end = int(parts[-1]) if len(parts) > 1 else line_start
        except (ValueError, IndexError):
            pass

    with conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM gaps WHERE artifact_type = ?",
            (record.artifact_type,),
        ).fetchone()[0]
        global_id = f"GAP-{record.artifact_type.replace('_', '-')}-{count + 1:04d}"
        record.gap_id = global_id

        conn.execute(
            "INSERT OR REPLACE INTO gaps "
            "(gap_id, artifact_type, source_file, line_start, line_end, struts_snippet, "
            "suggested_spring_target, instructions, status, attempts, schema_version, "
            "created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,datetime('now'),datetime('now'))",
            (
                record.gap_id,
                record.artifact_type,
                record.source_file,
                line_start,
                line_end,
                record.struts_snippet,
                record.suggested_spring_target,
                record.instructions,
                record.status,
                record.attempts,
                "1.0.0",
            ),
        )


def upsert_gap(conn: sqlite3.Connection, gap: Gap) -> None:
    """Insert or update a Gap (pydantic model) in the manifest."""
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


def _row_to_gap(row: tuple) -> Gap:
    (gap_id, artifact_type, source_file, line_start, line_end,
     struts_snippet, suggested_spring_target, instructions,
     status, attempts, schema_version) = row
    if line_start is not None and line_end is not None:
        line_range: list[int] | None = [line_start, line_end]
    elif line_start is not None:
        line_range = [line_start]
    else:
        line_range = None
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


def list_gaps(
    conn: sqlite3.Connection,
    status: GapStatus | None = None,
    artifact_type: str | ArtifactType | None = None,
) -> list[Gap]:
    """Return Gap pydantic objects from the manifest, optionally filtered."""
    query = (
        "SELECT gap_id, artifact_type, source_file, line_start, line_end, "
        "struts_snippet, suggested_spring_target, instructions, status, attempts, "
        "schema_version FROM gaps"
    )
    params: list = []
    conditions: list[str] = []
    if status is not None:
        conditions.append("status = ?")
        params.append(status.value)
    if artifact_type is not None:
        at_val = artifact_type.value if isinstance(artifact_type, ArtifactType) else artifact_type
        conditions.append("artifact_type = ?")
        params.append(at_val)
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY gap_id"
    rows = conn.execute(query, params).fetchall()
    return [_row_to_gap(row) for row in rows]


def count_gaps_by_type(conn: sqlite3.Connection) -> dict[str, int]:
    """Return count of gaps grouped by artifact_type."""
    rows = conn.execute(
        "SELECT artifact_type, COUNT(*) FROM gaps GROUP BY artifact_type"
    ).fetchall()
    return {row[0]: row[1] for row in rows}


def next_gap_sequence(conn: sqlite3.Connection, artifact_type_prefix: str) -> int:
    """Return next sequence number for gaps matching the given type prefix."""
    row = conn.execute(
        "SELECT COUNT(*) FROM gaps WHERE gap_id LIKE ?",
        (f"GAP-{artifact_type_prefix}-%",),
    ).fetchone()
    return (row[0] if row else 0) + 1


# ---------------------------------------------------------------------------
# scanned_files table — Story 3.2
# ---------------------------------------------------------------------------

def record_scanned_file(conn: sqlite3.Connection, file_path: str) -> None:
    """Record a scanned file path (idempotent)."""
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO scanned_files (file_path) VALUES (?)",
            (file_path,),
        )


def list_scanned_files(conn: sqlite3.Connection) -> list[str]:
    """Return all scanned file paths ordered alphabetically."""
    rows = conn.execute(
        "SELECT file_path FROM scanned_files ORDER BY file_path"
    ).fetchall()
    return [row[0] for row in rows]


def count_scanned_files(conn: sqlite3.Connection) -> int:
    """Return total count of scanned files."""
    row = conn.execute("SELECT COUNT(*) FROM scanned_files").fetchone()
    return row[0] if row else 0


def update_gap_status(
    conn: sqlite3.Connection,
    gap_id: str,
    status: str,
    notes: str = "",
) -> None:
    """Transition a gap to a new status. Raises ValueError on invalid status."""
    if status not in _VALID_GAP_STATUSES:
        raise ValueError(f"Invalid gap status {status!r}. Valid: {sorted(_VALID_GAP_STATUSES)}")
    with conn:
        conn.execute(
            "UPDATE gaps SET status = ?, instructions = CASE WHEN ? != '' "
            "THEN instructions || '\n[' || datetime('now') || '] ' || ? ELSE instructions END, "
            "updated_at = datetime('now') WHERE gap_id = ?",
            (status, notes, notes, gap_id),
        )


def increment_gap_attempts(conn: sqlite3.Connection, gap_id: str) -> int:
    """Increment the attempts counter for a gap. Returns the new attempt count."""
    with conn:
        conn.execute(
            "UPDATE gaps SET attempts = attempts + 1, updated_at = datetime('now') "
            "WHERE gap_id = ?",
            (gap_id,),
        )
    row = conn.execute("SELECT attempts FROM gaps WHERE gap_id = ?", (gap_id,)).fetchone()
    return row[0] if row else 0


def get_gap(conn: sqlite3.Connection, gap_id: str) -> object | None:
    """Return a GapRecord for the given gap_id, or None if not found."""
    from strutsforge.jsp.transformer import GapRecord
    row = conn.execute(
        "SELECT gap_id, artifact_type, source_file, line_start, line_end, struts_snippet, "
        "suggested_spring_target, instructions, status, attempts "
        "FROM gaps WHERE gap_id = ?",
        (gap_id,),
    ).fetchone()
    if row is None:
        return None
    gap_id_val, artifact_type, source_file, line_start, line_end, struts_snippet, \
        suggested_spring_target, instructions, status, attempts = row
    line_range = f"{line_start}-{line_end}" if line_start is not None else ""
    return GapRecord(
        gap_id=gap_id_val,
        artifact_type=artifact_type,
        source_file=source_file,
        line_range=line_range,
        struts_snippet=struts_snippet or "",
        suggested_spring_target=suggested_spring_target or "",
        instructions=instructions or "",
        status=status,
        attempts=attempts,
    )


def update_artifact_status(
    conn: sqlite3.Connection,
    artifact_id: str,
    status: ArtifactStatus,
) -> None:
    """Update the status of a single artifact by ID."""
    with conn:
        conn.execute(
            "UPDATE artifacts SET status = ?, updated_at = datetime('now') "
            "WHERE artifact_id = ?",
            (status.value, artifact_id),
        )


# ---------------------------------------------------------------------------
# engine_runs query helpers — Story 3.3
# ---------------------------------------------------------------------------

def _row_to_engine_run(row: tuple) -> EngineRun:
    (run_id, stage, cluster_id, started_at, completed_at,
     success, exit_code, changed_files_json, error_detail, failed_artifacts_json) = row
    return EngineRun(
        run_id=run_id,
        stage=stage,
        cluster_id=cluster_id,
        started_at=started_at,
        completed_at=completed_at,
        success=bool(success),
        exit_code=exit_code,
        changed_files=json.loads(changed_files_json) if changed_files_json else [],
        error_detail=error_detail,
        failed_artifacts=json.loads(failed_artifacts_json) if failed_artifacts_json else [],
    )


def list_failed_engine_runs(conn: sqlite3.Connection) -> list[EngineRun]:
    """Return all engine_runs where success = 0."""
    rows = conn.execute(
        "SELECT run_id, stage, cluster_id, started_at, completed_at, "
        "success, exit_code, changed_files, error_detail, failed_artifacts "
        "FROM engine_runs WHERE success = 0 ORDER BY started_at"
    ).fetchall()
    return [_row_to_engine_run(row) for row in rows]


def count_artifacts_by_status(conn: sqlite3.Connection) -> dict[str, int]:
    """Return count of artifacts grouped by status."""
    rows = conn.execute(
        "SELECT status, COUNT(*) FROM artifacts GROUP BY status"
    ).fetchall()
    return {row[0]: row[1] for row in rows}


def summarize_engine_phases(conn: sqlite3.Connection) -> list[dict]:
    """Aggregate engine_runs per stage for the report's Phase Summary table.

    Returns one dict per distinct stage (ordered by first appearance) with run
    counts, ok/fail tallies, and the number of distinct files the stage changed.
    """
    rows = conn.execute(
        "SELECT stage, success, changed_files FROM engine_runs "
        "ORDER BY started_at, run_id"
    ).fetchall()
    order: list[str] = []
    agg: dict[str, dict] = {}
    for stage, success, changed_files_json in rows:
        if stage not in agg:
            order.append(stage)
            agg[stage] = {"stage": stage, "runs": 0, "ok": 0, "fail": 0, "_files": set()}
        entry = agg[stage]
        entry["runs"] += 1
        if success:
            entry["ok"] += 1
        else:
            entry["fail"] += 1
        try:
            for f in json.loads(changed_files_json) if changed_files_json else []:
                entry["_files"].add(f)
        except (json.JSONDecodeError, TypeError):
            pass
    result = []
    for stage in order:
        entry = agg[stage]
        result.append(
            {
                "stage": entry["stage"],
                "runs": entry["runs"],
                "ok": entry["ok"],
                "fail": entry["fail"],
                "files_changed": len(entry["_files"]),
            }
        )
    return result


def count_migrated_by_type(conn: sqlite3.Connection) -> dict[str, dict[str, int]]:
    """Per artifact_type, count how many artifacts reached a migrated status.

    'migrated' = auto-migrated (deterministic OpenRewrite/scaffold) or resolved
    (AI gap-closing). Used to render the report's 'Files Modified' summary, e.g.
    "40 ACTION artifacts converted (38 auto, 2 AI)".
    """
    rows = conn.execute(
        "SELECT artifact_type, status, COUNT(*) FROM artifacts "
        "WHERE status IN ('auto-migrated', 'resolved') "
        "GROUP BY artifact_type, status"
    ).fetchall()
    out: dict[str, dict[str, int]] = {}
    for art_type, status, count in rows:
        bucket = out.setdefault(art_type, {"auto": 0, "ai": 0, "total": 0})
        if status == "auto-migrated":
            bucket["auto"] += count
        else:
            bucket["ai"] += count
        bucket["total"] += count
    return out
