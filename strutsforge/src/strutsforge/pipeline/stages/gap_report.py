"""Pipeline stage: gap-report — scan markers + export gaps.json (Story 3.1).

Two sources of gaps:
1. JSP files in output_dir containing STRUTSFORGE-GAP:<id> comment markers
   (written by Story 2.2's tag transformer).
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

_GAP_MARKER_RE = re.compile(r"<%--\s*STRUTSFORGE-GAP:(\S+)\s*--%>", re.IGNORECASE)


def _type_prefix(artifact_type: ArtifactType) -> str:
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

    Returns count of gaps inserted.
    """
    webapp_root = output_dir / "src" / "main" / "webapp"
    if not webapp_root.exists():
        return 0

    inserted = 0
    all_jsps = sorted(webapp_root.rglob("*.jsp")) + sorted(webapp_root.rglob("*.tag"))
    for jsp_path in all_jsps:
        try:
            content = jsp_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = str(jsp_path.relative_to(output_dir))
        for lineno, line in enumerate(content.splitlines(), start=1):
            for match in _GAP_MARKER_RE.finditer(line):
                marker_id = match.group(1)
                gap_id = (
                    f"GAP-JSP-{marker_id}"
                    if not marker_id.startswith("GAP-")
                    else marker_id
                )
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
