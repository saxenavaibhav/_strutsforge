"""Plan stage: groups scanned artifacts into resumable Action-clusters (Story 1.4).

The plan stage is idempotent: running it twice on the same manifest produces the
same clusters.  A cluster that already exists in a non-pending state is left
untouched, which makes interrupted runs resumable.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from strutsforge.exit_codes import ExitCode
from strutsforge.inventory.parsers.struts_config import ParseError, parse_struts_config
from strutsforge.logging import JsonLinesLogger
from strutsforge.state.manifest import (
    get_cluster,
    list_artifacts,
    update_artifact_cluster,
    upsert_cluster,
)
from strutsforge.state.models import ArtifactStatus, ArtifactType, Cluster, ClusterStatus

_TERMINAL_ARTIFACT_STATUSES = {
    ArtifactStatus.AUTO_MIGRATED,
    ArtifactStatus.RESOLVED,
    ArtifactStatus.IGNORED,
}


def _to_cluster_id(class_name: str, used: set[str]) -> str:
    simple = class_name.split(".")[-1]
    if simple.endswith("Action"):
        simple = simple[:-6]
    kebab = re.sub(r"(?<=[a-z])(?=[A-Z])", "-", simple).lower()
    base = f"cluster-{kebab}"
    if base not in used:
        return base
    counter = 2
    while f"{base}-{counter}" in used:
        counter += 1
    return f"{base}-{counter}"


def run_plan(app_root: Path, conn: sqlite3.Connection, log: JsonLinesLogger) -> int:
    """Build Action-clusters from the manifest and record them.

    Re-entrant: clusters in a non-pending state are skipped.
    """
    # Load struts-config data for action→form and action→forward mapping.
    config_data = None
    for sc_path in sorted(app_root.rglob("struts-config*.xml")):
        try:
            config_data = parse_struts_config(sc_path)
            log.info("plan_loaded_struts_config", path=str(sc_path))
            break
        except ParseError as exc:
            log.warning("plan_struts_config_parse_error", path=str(sc_path), error=str(exc))

    # Build lookup: simple_class_name → ActionMapping
    action_map: dict[str, object] = {}
    form_map: dict[str, str] = {}  # form-bean name → type_class
    if config_data is not None:
        for mapping in config_data.action_mappings:
            simple = mapping.type_class.split(".")[-1]
            action_map[simple] = mapping
        for fb in config_data.form_beans:
            form_map[fb.name] = fb.type_class

    # Load all action artifacts (skip terminal ones).
    action_types = (ArtifactType.ACTION, ArtifactType.DISPATCH_ACTION)
    action_artifacts = [
        a
        for t in action_types
        for a in list_artifacts(conn, artifact_type=t)
        if a.status not in _TERMINAL_ARTIFACT_STATUSES
    ]

    # Load supporting artifacts once to avoid N+1 queries inside the action loop.
    form_artifacts = list_artifacts(conn, artifact_type=ArtifactType.FORM)
    jsp_artifacts = list_artifacts(conn, artifact_type=ArtifactType.JSP_TAG)

    used_ids: set[str] = set()
    clusters_created = 0
    artifacts_assigned = 0

    for artifact in action_artifacts:
        # Derive action class name from source_file path.
        simple_class = Path(artifact.source_file).stem

        # Resolve the fully-qualified class name.
        if simple_class in action_map:
            mapping = action_map[simple_class]
            action_class = mapping.type_class  # type: ignore[union-attr]
        else:
            action_class = simple_class

        cluster_id = _to_cluster_id(action_class, used_ids)
        used_ids.add(cluster_id)

        # Resumable: skip if cluster exists in a non-pending state.
        existing = get_cluster(conn, cluster_id)
        if existing is not None and existing.status != ClusterStatus.PENDING:
            log.debug("plan_cluster_skip", cluster_id=cluster_id, status=existing.status.value)
            continue

        # Resolve form class.
        form_class: str | None = None
        forward_names: list[str] = []
        jsp_files: list[str] = []

        if simple_class in action_map:
            mapping = action_map[simple_class]  # type: ignore[assignment]
            form_bean_name = mapping.name  # type: ignore[union-attr]
            if form_bean_name:
                form_class = form_map.get(form_bean_name)
            forward_names = list(mapping.forwards)  # type: ignore[union-attr]
            for fwd_detail in mapping.forward_details:  # type: ignore[union-attr]
                if fwd_detail.path.endswith(".jsp"):
                    jsp_path = fwd_detail.path.lstrip("/")
                    jsp_files.append(jsp_path)

        cluster = Cluster(
            cluster_id=cluster_id,
            action_class=action_class,
            form_class=form_class,
            forwards=forward_names,
            jsp_files=jsp_files,
        )
        upsert_cluster(conn, cluster)
        clusters_created += 1

        # Assign the action artifact to this cluster.
        update_artifact_cluster(conn, artifact.artifact_id, cluster_id)
        artifacts_assigned += 1

        # Assign referenced FORM artifact.
        if form_class:
            form_simple = form_class.split(".")[-1]
            for fa in form_artifacts:
                if Path(fa.source_file).stem == form_simple and fa.cluster_id is None:
                    update_artifact_cluster(conn, fa.artifact_id, cluster_id)
                    artifacts_assigned += 1

        # Assign referenced JSP artifacts.
        for jsp_art in jsp_artifacts:
            for jsp_path in jsp_files:
                if jsp_art.source_file.endswith(jsp_path) and jsp_art.cluster_id is None:
                    update_artifact_cluster(conn, jsp_art.artifact_id, cluster_id)
                    artifacts_assigned += 1

    log.info(
        "plan_complete",
        clusters_created=clusters_created,
        artifacts_assigned=artifacts_assigned,
    )
    return int(ExitCode.SUCCESS)
