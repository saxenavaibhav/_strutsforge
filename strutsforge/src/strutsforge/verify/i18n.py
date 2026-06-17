"""i18n coverage assertion for the verify gate (Story 1.19, AC2–4).

Fires only when the source manifest contains MESSAGE artifacts that have not
been auto-migrated or resolved.  A clean app (no MESSAGE artifacts, or all
already marked auto-migrated) causes an immediate pass with no file-system
checks, so there are no false failures on apps without Struts message bundles.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from strutsforge.logging import JsonLinesLogger
from strutsforge.state.manifest import list_artifacts
from strutsforge.state.models import Artifact, ArtifactStatus, ArtifactType
from strutsforge.verify.tiers import VerifyResult

_TERMINAL_STATUSES = frozenset(
    {ArtifactStatus.AUTO_MIGRATED, ArtifactStatus.RESOLVED, ArtifactStatus.IGNORED}
)


def _open_message_artifacts(conn: sqlite3.Connection) -> list[Artifact]:
    """Return MESSAGE artifacts that have not reached a terminal migration status."""
    all_message = list_artifacts(conn, artifact_type=ArtifactType.MESSAGE)
    return [a for a in all_message if a.status not in _TERMINAL_STATUSES]


def _has_message_source_registration(output_dir: Path) -> bool:
    """Return True if the output project registers a Spring MessageSource.

    Checks (in order):
    1. application.properties contains ``spring.messages.basename``
    2. Any *.java under src/main/java contains both ``MessageSource`` and ``@Bean``
    """
    app_props = output_dir / "src" / "main" / "resources" / "application.properties"
    if app_props.exists():
        try:
            if "spring.messages.basename" in app_props.read_text(encoding="utf-8"):
                return True
        except OSError:
            pass

    java_dir = output_dir / "src" / "main" / "java"
    if java_dir.exists():
        for java_file in java_dir.rglob("*.java"):
            try:
                text = java_file.read_text(encoding="utf-8", errors="replace")
                if "MessageSource" in text and "@Bean" in text:
                    return True
            except OSError:
                continue

    return False


def verify_i18n_coverage(
    output_dir: Path,
    conn: sqlite3.Connection,
    log: JsonLinesLogger,
) -> VerifyResult:
    """Assert that source MESSAGE bundles have a messages.properties counterpart (AC2–4).

    Returns a passing VerifyResult when:
    - No open MESSAGE artifacts exist (AC3 — no source bundle, nothing to check).
    - messages.properties is non-empty AND MessageSource is registered (AC4).

    Returns a failing VerifyResult (exit_code=1) when MESSAGE artifacts are open
    but the output lacks messages.properties or a MessageSource registration (AC2).
    """
    open_artifacts = _open_message_artifacts(conn)
    if not open_artifacts:
        log.info("verify_i18n_coverage_skip", reason="no_open_message_artifacts")
        return VerifyResult(tier="i18n", success=True, exit_code=0, stdout="", stderr="")

    msgs_path = output_dir / "src" / "main" / "resources" / "messages.properties"
    has_file = msgs_path.exists() and msgs_path.stat().st_size > 0
    has_bean = _has_message_source_registration(output_dir)

    if has_file and has_bean:
        log.info("verify_i18n_coverage_ok", key_count=len(open_artifacts))
        return VerifyResult(tier="i18n", success=True, exit_code=0, stdout="", stderr="")

    artifact_ids = [a.artifact_id for a in open_artifacts]
    log.error(
        "verify_i18n_coverage_failed",
        missing_file=not has_file,
        missing_bean=not has_bean,
        gap_ids=artifact_ids,
    )
    return VerifyResult(
        tier="i18n",
        success=False,
        exit_code=1,
        stdout="",
        stderr="",
        failed_artifacts=artifact_ids,
    )
