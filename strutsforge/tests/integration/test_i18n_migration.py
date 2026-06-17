"""Integration fixture for Story 1.19, AC5: scaffold stage emits messages.properties.

Drives the scaffold stage directly with a MESSAGE artifact in the manifest,
then verifies the output satisfies the i18n coverage requirements:
  - messages.properties is non-empty and is a superset of source keys
  - application.properties contains spring.messages.basename=messages
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from strutsforge.logging import get_logger
from strutsforge.pipeline.stages.scaffold import run_scaffold
from strutsforge.state.manifest import init_db, list_artifacts, upsert_artifact
from strutsforge.state.models import Artifact, ArtifactStatus, ArtifactType


def _logger():
    return get_logger(stream=io.StringIO())


@pytest.fixture()
def source_app(tmp_path: Path):
    """Source app with three properties bundles (simulates multiple MessageResources)."""
    src_resources = tmp_path / "src" / "resources"
    src_resources.mkdir(parents=True)

    # Primary bundle with 3 keys
    (src_resources / "ApplicationResources.properties").write_text(
        "greeting=Hello World\n"
        "farewell=Goodbye\n"
        "error.required=Field is required\n",
        encoding="utf-8",
    )
    # Secondary bundle with a unique key and one overlapping key
    (src_resources / "ApplicationResources_extra.properties").write_text(
        "app.title=My Application\n"
        "greeting=Hi there\n",  # collision — alphabetical later → wins (or we log warning)
        encoding="utf-8",
    )
    return tmp_path


def _make_db(app_root: Path, props_relative_paths: list[str]):
    (app_root / ".strutsforge").mkdir(parents=True, exist_ok=True)
    conn = init_db(app_root / ".strutsforge" / "manifest.sqlite")
    for rel in props_relative_paths:
        artifact_id = f"MESSAGE:{rel}"
        upsert_artifact(conn, Artifact(
            artifact_id=artifact_id,
            artifact_type=ArtifactType.MESSAGE,
            source_file=rel,
            status=ArtifactStatus.PENDING,
        ))
    return conn


# ---------------------------------------------------------------------------
# Core scaffold → messages.properties generation (AC5a)
# ---------------------------------------------------------------------------

def test_messages_properties_created(source_app: Path, tmp_path: Path):
    output_dir = tmp_path / "output"
    conn = _make_db(source_app, [
        "src/resources/ApplicationResources.properties",
    ])

    run_scaffold(source_app, output_dir, conn, _logger())

    msgs = output_dir / "src" / "main" / "resources" / "messages.properties"
    assert msgs.exists(), "messages.properties must be emitted by scaffold"
    assert msgs.stat().st_size > 0


def test_messages_properties_contains_source_keys(source_app: Path, tmp_path: Path):
    output_dir = tmp_path / "output"
    conn = _make_db(source_app, [
        "src/resources/ApplicationResources.properties",
    ])

    run_scaffold(source_app, output_dir, conn, _logger())

    content = (output_dir / "src" / "main" / "resources" / "messages.properties").read_text(
        encoding="utf-8"
    )
    assert "greeting=Hello World" in content
    assert "farewell=Goodbye" in content
    assert "error.required=Field is required" in content


def test_messages_properties_superset_of_multiple_bundles(source_app: Path, tmp_path: Path):
    """Merged output covers keys from all source bundles (AC1 superset requirement)."""
    output_dir = tmp_path / "output"
    conn = _make_db(source_app, [
        "src/resources/ApplicationResources.properties",
        "src/resources/ApplicationResources_extra.properties",
    ])

    run_scaffold(source_app, output_dir, conn, _logger())

    content = (output_dir / "src" / "main" / "resources" / "messages.properties").read_text(
        encoding="utf-8"
    )
    # All unique keys from both bundles must be present
    assert "farewell=" in content
    assert "error.required=" in content
    assert "app.title=My Application" in content


def test_messages_properties_keys_sorted(source_app: Path, tmp_path: Path):
    """Output keys are in sorted order (AC1 spec: sorted keys)."""
    output_dir = tmp_path / "output"
    conn = _make_db(source_app, [
        "src/resources/ApplicationResources.properties",
    ])

    run_scaffold(source_app, output_dir, conn, _logger())

    lines = [
        ln for ln in
        (output_dir / "src" / "main" / "resources" / "messages.properties")
        .read_text(encoding="utf-8").splitlines()
        if "=" in ln
    ]
    keys = [ln.split("=", 1)[0] for ln in lines]
    assert keys == sorted(keys)


# ---------------------------------------------------------------------------
# spring.messages.basename=messages in application.properties (AC5a)
# ---------------------------------------------------------------------------

def test_application_properties_has_messages_basename(source_app: Path, tmp_path: Path):
    output_dir = tmp_path / "output"
    conn = _make_db(source_app, [
        "src/resources/ApplicationResources.properties",
    ])

    run_scaffold(source_app, output_dir, conn, _logger())

    app_props = (output_dir / "src" / "main" / "resources" / "application.properties").read_text(
        encoding="utf-8"
    )
    assert "spring.messages.basename=messages" in app_props


def test_application_properties_has_messages_basename_no_message_artifacts(
    tmp_path: Path,
):
    """spring.messages.basename is always emitted (unconditional template line)."""
    app_root = tmp_path / "app"
    app_root.mkdir()
    output_dir = tmp_path / "output"
    conn = init_db(tmp_path / "m.sqlite")

    run_scaffold(app_root, output_dir, conn, _logger())

    app_props = (output_dir / "src" / "main" / "resources" / "application.properties").read_text(
        encoding="utf-8"
    )
    assert "spring.messages.basename=messages" in app_props


# ---------------------------------------------------------------------------
# Artifact status update after emit (AC1)
# ---------------------------------------------------------------------------

def test_message_artifact_marked_auto_migrated(source_app: Path, tmp_path: Path):
    output_dir = tmp_path / "output"
    conn = _make_db(source_app, [
        "src/resources/ApplicationResources.properties",
    ])

    run_scaffold(source_app, output_dir, conn, _logger())

    artifacts = list_artifacts(conn, artifact_type=ArtifactType.MESSAGE)
    assert all(a.status == ArtifactStatus.AUTO_MIGRATED for a in artifacts)


# ---------------------------------------------------------------------------
# No messages.properties emitted when no MESSAGE artifacts exist (AC3 analogue)
# ---------------------------------------------------------------------------

def test_no_message_artifact_no_messages_properties(tmp_path: Path):
    app_root = tmp_path / "app"
    app_root.mkdir()
    output_dir = tmp_path / "output"
    conn = init_db(tmp_path / "m.sqlite")

    run_scaffold(app_root, output_dir, conn, _logger())

    msgs = output_dir / "src" / "main" / "resources" / "messages.properties"
    assert not msgs.exists(), "messages.properties must not be created when no MESSAGE artifacts"
