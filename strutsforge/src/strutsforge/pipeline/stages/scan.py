"""Scan stage: discover and classify Struts 1 artifacts into the manifest (Story 1.9)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from strutsforge.exit_codes import ExitCode
from strutsforge.inventory.classifier import detect_java_variants
from strutsforge.inventory.parsers.struts_config import ParseError, parse_struts_config
from strutsforge.inventory.scanner import scan_app
from strutsforge.logging import JsonLinesLogger
from strutsforge.state.manifest import count_by_type, get_artifact, record_scanned_file, upsert_artifact
from strutsforge.state.models import Artifact, ArtifactStatus, ArtifactType, FeatureVariant


def run_scan(app_root: Path, conn: sqlite3.Connection, log: JsonLinesLogger) -> int:
    """Scan app_root and populate the manifest. Idempotent — preserves existing statuses."""
    raw_files = scan_app(app_root)

    artifacts: list[Artifact] = []
    for abs_path, artifact_type in raw_files:
        rel = str(abs_path.relative_to(app_root))
        variants: list[FeatureVariant] = []
        if abs_path.suffix == ".java":
            artifact_type, variants = detect_java_variants(abs_path)
        artifact_id = f"{artifact_type.value}:{rel}"
        existing = get_artifact(conn, artifact_id)
        artifacts.append(
            Artifact(
                artifact_id=artifact_id,
                artifact_type=artifact_type,
                source_file=rel,
                feature_variants=variants,
                status=existing.status if existing is not None else ArtifactStatus.PENDING,
                cluster_id=existing.cluster_id if existing is not None else None,
            )
        )
        record_scanned_file(conn, rel)

    for sc_path in sorted(app_root.rglob("struts-config*.xml")):
        try:
            config_data = parse_struts_config(sc_path)
        except ParseError as exc:
            log.warning("struts_config_parse_error", path=str(sc_path), error=str(exc))
            continue

        if config_data.has_custom_request_processor:
            for artifact in artifacts:
                if artifact.artifact_type in (ArtifactType.ACTION, ArtifactType.DISPATCH_ACTION):
                    if FeatureVariant.REQUEST_PROCESSOR not in artifact.feature_variants:
                        artifact.feature_variants.append(FeatureVariant.REQUEST_PROCESSOR)

        rel_sc = str(sc_path.relative_to(app_root))
        for plugin_class in config_data.plugins:
            plugin_id = f"{ArtifactType.PLUGIN.value}:{plugin_class}"
            if not any(a.artifact_id == plugin_id for a in artifacts):
                existing_plugin = get_artifact(conn, plugin_id)
                artifacts.append(
                    Artifact(
                        artifact_id=plugin_id,
                        artifact_type=ArtifactType.PLUGIN,
                        source_file=rel_sc,
                        feature_variants=[FeatureVariant.PLUG_IN],
                        status=existing_plugin.status if existing_plugin is not None else ArtifactStatus.PENDING,
                    )
                )

    for artifact in artifacts:
        upsert_artifact(conn, artifact)

    counts = count_by_type(conn)
    total = sum(counts.values())
    log.info("scan_complete", artifact_count=total, summary=counts)
    return int(ExitCode.SUCCESS)
