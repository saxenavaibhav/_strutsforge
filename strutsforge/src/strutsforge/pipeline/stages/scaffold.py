"""Scaffold stage: generate the Spring Boot 4 WAR project skeleton (Stories 1.8, 1.19)."""

from __future__ import annotations

import configparser
import re
import sqlite3
from pathlib import Path

from strutsforge.exit_codes import ExitCode
from strutsforge.logging import JsonLinesLogger
from strutsforge.scaffolding.generator import generate_war_project, _parse_source_deps
from strutsforge.state.manifest import list_artifacts, update_artifact_status
from strutsforge.state.models import ArtifactStatus, ArtifactType

_PACKAGE_RE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.MULTILINE)
_DEFAULT_PACKAGE = "com.migrated"


def _derive_app_package(app_root: Path, conn: sqlite3.Connection) -> str:
    """Best-effort: extract base package from ACTION source files in the manifest."""
    action_artifacts = list_artifacts(conn, artifact_type=ArtifactType.ACTION)
    action_artifacts += list_artifacts(conn, artifact_type=ArtifactType.DISPATCH_ACTION)

    package_counts: dict[str, int] = {}
    for artifact in action_artifacts:
        src = Path(artifact.source_file)
        if not src.is_absolute():
            src = app_root / src
        try:
            text = src.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        m = _PACKAGE_RE.search(text)
        if m:
            pkg = m.group(1)
            # Strip trailing .action / .actions segment to get the base package.
            base = re.sub(r"\.actions?$", "", pkg, flags=re.IGNORECASE)
            package_counts[base] = package_counts.get(base, 0) + 1

    if not package_counts:
        return _DEFAULT_PACKAGE
    return max(package_counts, key=lambda k: package_counts[k])


def _emit_messages_properties(
    app_root: Path,
    output_dir: Path,
    conn: sqlite3.Connection,
    log: JsonLinesLogger,
) -> None:
    """Merge source .properties bundles into output messages.properties (Story 1.19, AC1).

    Reads every ArtifactType.MESSAGE artifact, merges keys (alphabetical order on
    collision; logs a warning per collision), writes the merged result to
    output_dir/src/main/resources/messages.properties (UTF-8, sorted keys), and
    marks each source artifact auto-migrated.
    """
    message_artifacts = list_artifacts(conn, artifact_type=ArtifactType.MESSAGE)
    if not message_artifacts:
        return

    merged: dict[str, str] = {}
    collision_log: list[str] = []

    for artifact in message_artifacts:
        src = Path(artifact.source_file)
        if not src.is_absolute():
            src = app_root / src
        try:
            raw = src.read_text(encoding="utf-8", errors="replace")
        except OSError:
            log.warning(
                "scaffold_messages_read_error",
                source_file=artifact.source_file,
                reason="file_not_readable",
            )
            continue

        # Use configparser in RawConfigParser mode without section headers
        parser = configparser.RawConfigParser()
        parser.optionxform = str  # preserve key case
        try:
            parser.read_string("[__root__]\n" + raw)
            for key, value in parser.items("__root__"):
                if key in merged:
                    collision_log.append(
                        f"key '{key}' in {artifact.source_file}: old={merged[key]!r} "
                        f"new={value!r} (new wins)"
                    )
                merged[key] = value
        except Exception as exc:
            log.warning(
                "scaffold_messages_parse_error",
                source_file=artifact.source_file,
                error=str(exc),
            )
            continue

    if collision_log:
        log.warning("scaffold_messages_key_collisions", collisions=collision_log)

    if not merged:
        log.info("scaffold_messages_empty", reason="no_parseable_keys_in_bundles")
        return

    dest = output_dir / "src" / "main" / "resources" / "messages.properties"
    dest.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{k}={v}\n" for k, v in sorted(merged.items())]
    dest.write_text("".join(lines), encoding="utf-8")

    for artifact in message_artifacts:
        update_artifact_status(conn, artifact.artifact_id, ArtifactStatus.AUTO_MIGRATED)

    log.info(
        "scaffold_messages_emitted",
        key_count=len(merged),
        dest=str(dest),
        source_count=len(message_artifacts),
    )


def run_scaffold(
    app_root: Path,
    output_dir: Path,
    conn: sqlite3.Connection,
    log: JsonLinesLogger,
) -> int:
    """Generate the WAR project scaffold into *output_dir*.

    Idempotent — safe to run again if the pipeline is interrupted and restarted.
    """
    app_package = _derive_app_package(app_root, conn)
    app_name = app_root.name
    source_deps = _parse_source_deps(app_root)

    log.info("scaffold_start", app_root=str(app_root), app_package=app_package,
             source_dep_count=len(source_deps))
    generate_war_project(output_dir, app_package, app_name, log, source_deps=source_deps)
    _emit_messages_properties(app_root, output_dir, conn, log)
    return int(ExitCode.SUCCESS)
