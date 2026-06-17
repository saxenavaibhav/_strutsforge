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
    promoted_count: int
    reconciliation_ok: bool
    unmatched_files: list[str]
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
        update_artifact_status(conn, artifact.artifact_id, ArtifactStatus.GAP_OPEN)
        promoted += 1

    log.info("completeness_promote_pending", promoted=promoted)

    # Phase 2 — reconciliation: scanned_files ≡ unique source_files in artifacts
    scanned = set(list_scanned_files(conn))
    all_artifacts = list_artifacts(conn)
    classified_files = {a.source_file for a in all_artifacts}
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
            unmatched_files=unmatched[:20],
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
