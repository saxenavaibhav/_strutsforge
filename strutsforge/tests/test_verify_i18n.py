"""Unit tests for Story 1.19 — verify_i18n_coverage gate (AC2, AC3, AC4, AC5).

AC coverage:
  Case A (AC2, AC5a) — MESSAGE artifact open, messages.properties absent → exit 1, logged
  Case B (AC4, AC5b) — MESSAGE artifact open, messages.properties present + MessageSource → exit 0
  Case C (AC3, AC5c) — no MESSAGE artifacts → exit 0 (no-op)
  Case D (AC2)       — MESSAGE artifact open, file present but MessageSource absent → exit 1
  Case E (AC2)       — MESSAGE artifact open, MessageSource present but file absent → exit 1
  Case F (AC4)       — MESSAGE artifact auto-migrated → skip (no open artifacts) → exit 0
"""

from __future__ import annotations

import io
import json

import pytest

from strutsforge.logging import get_logger
from strutsforge.state.manifest import init_db, upsert_artifact, upsert_gap
from strutsforge.state.models import Artifact, ArtifactStatus, ArtifactType, Gap, GapStatus
from strutsforge.verify.i18n import verify_i18n_coverage


def _logger():
    return get_logger(stream=io.StringIO())


def _logger_with_capture():
    stream = io.StringIO()
    return get_logger(stream=stream), stream


def _parse_events(stream: io.StringIO) -> list[dict]:
    stream.seek(0)
    return [json.loads(line) for line in stream if line.strip()]


def _make_db(tmp_path):
    return init_db(tmp_path / "manifest.sqlite")


def _add_message_artifact(conn, artifact_id="MESSAGE:src/ApplicationResources.properties",
                           source_file="src/ApplicationResources.properties",
                           status=ArtifactStatus.PENDING):
    upsert_artifact(conn, Artifact(
        artifact_id=artifact_id,
        artifact_type=ArtifactType.MESSAGE,
        source_file=source_file,
        status=status,
    ))


def _write_messages_properties(output_dir, content="greeting=Hello\nfarewell=Bye\n"):
    dest = output_dir / "src" / "main" / "resources" / "messages.properties"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content, encoding="utf-8")
    return dest


def _write_app_props_with_basename(output_dir):
    props = output_dir / "src" / "main" / "resources" / "application.properties"
    props.parent.mkdir(parents=True, exist_ok=True)
    props.write_text(
        "spring.mvc.view.prefix=/WEB-INF/views/\n"
        "spring.mvc.view.suffix=.jsp\n"
        "spring.messages.basename=messages\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# Case A: MESSAGE artifact open, messages.properties absent → exit 1
# ---------------------------------------------------------------------------

def test_case_a_missing_file_fails(tmp_path):
    conn = _make_db(tmp_path)
    _add_message_artifact(conn)
    log, stream = _logger_with_capture()

    result = verify_i18n_coverage(tmp_path / "output", conn, log)

    assert result.success is False
    assert result.exit_code == 1
    assert result.tier == "i18n"
    events = _parse_events(stream)
    assert any(e.get("event") == "verify_i18n_coverage_failed" for e in events)


def test_case_a_logged_event_names_gap_ids(tmp_path):
    conn = _make_db(tmp_path)
    _add_message_artifact(conn, artifact_id="MESSAGE:src/App.properties")
    log, stream = _logger_with_capture()

    verify_i18n_coverage(tmp_path / "output", conn, log)

    events = _parse_events(stream)
    fail_event = next(e for e in events if e.get("event") == "verify_i18n_coverage_failed")
    assert "MESSAGE:src/App.properties" in fail_event["gap_ids"]


def test_case_a_failed_artifacts_in_result(tmp_path):
    conn = _make_db(tmp_path)
    _add_message_artifact(conn, artifact_id="MESSAGE:src/AppRes.properties")
    result = verify_i18n_coverage(tmp_path / "output", conn, _logger())
    assert "MESSAGE:src/AppRes.properties" in result.failed_artifacts


# ---------------------------------------------------------------------------
# Case B: MESSAGE artifact open, messages.properties + MessageSource present → exit 0
# ---------------------------------------------------------------------------

def test_case_b_file_and_bean_passes(tmp_path):
    conn = _make_db(tmp_path)
    _add_message_artifact(conn)
    output_dir = tmp_path / "output"
    _write_messages_properties(output_dir)
    _write_app_props_with_basename(output_dir)

    result = verify_i18n_coverage(output_dir, conn, _logger())

    assert result.success is True
    assert result.exit_code == 0


def test_case_b_logs_ok_event(tmp_path):
    conn = _make_db(tmp_path)
    _add_message_artifact(conn)
    output_dir = tmp_path / "output"
    _write_messages_properties(output_dir)
    _write_app_props_with_basename(output_dir)
    log, stream = _logger_with_capture()

    verify_i18n_coverage(output_dir, conn, log)

    events = _parse_events(stream)
    assert any(e.get("event") == "verify_i18n_coverage_ok" for e in events)


def test_case_b_java_bean_registration_passes(tmp_path):
    """@Bean MessageSource in a Java config class is accepted as MessageSource registration."""
    conn = _make_db(tmp_path)
    _add_message_artifact(conn)
    output_dir = tmp_path / "output"
    _write_messages_properties(output_dir)
    # Write a Java config with @Bean MessageSource (no application.properties line)
    java_dir = output_dir / "src" / "main" / "java" / "com" / "example"
    java_dir.mkdir(parents=True)
    (java_dir / "AppConfig.java").write_text(
        "package com.example;\n"
        "import org.springframework.context.MessageSource;\n"
        "@Configuration public class AppConfig {\n"
        "    @Bean public MessageSource messageSource() { return null; }\n"
        "}\n",
        encoding="utf-8",
    )

    result = verify_i18n_coverage(output_dir, conn, _logger())

    assert result.success is True


# ---------------------------------------------------------------------------
# Case C: no MESSAGE artifacts → exit 0 (gate skipped entirely)
# ---------------------------------------------------------------------------

def test_case_c_no_message_artifacts_skips(tmp_path):
    conn = _make_db(tmp_path)
    # No MESSAGE artifact added
    result = verify_i18n_coverage(tmp_path / "output", conn, _logger())
    assert result.success is True
    assert result.exit_code == 0


def test_case_c_skip_event_logged(tmp_path):
    conn = _make_db(tmp_path)
    log, stream = _logger_with_capture()

    verify_i18n_coverage(tmp_path / "output", conn, log)

    events = _parse_events(stream)
    assert any(e.get("event") == "verify_i18n_coverage_skip" for e in events)


def test_case_c_no_false_failure_without_output_dir(tmp_path):
    """Gate must not raise even when output_dir does not exist (AC3)."""
    conn = _make_db(tmp_path)
    # No artifacts, output_dir non-existent
    result = verify_i18n_coverage(tmp_path / "nonexistent", conn, _logger())
    assert result.success is True


# ---------------------------------------------------------------------------
# Case D: file present but MessageSource absent → exit 1
# ---------------------------------------------------------------------------

def test_case_d_missing_bean_fails(tmp_path):
    conn = _make_db(tmp_path)
    _add_message_artifact(conn)
    output_dir = tmp_path / "output"
    _write_messages_properties(output_dir)
    # No application.properties with spring.messages.basename, no @Bean
    log, stream = _logger_with_capture()

    result = verify_i18n_coverage(output_dir, conn, log)

    assert result.success is False
    events = _parse_events(stream)
    fail_event = next(e for e in events if e.get("event") == "verify_i18n_coverage_failed")
    assert fail_event["missing_bean"] is True
    assert fail_event["missing_file"] is False


# ---------------------------------------------------------------------------
# Case E: MessageSource present but file absent → exit 1
# ---------------------------------------------------------------------------

def test_case_e_missing_file_fails(tmp_path):
    conn = _make_db(tmp_path)
    _add_message_artifact(conn)
    output_dir = tmp_path / "output"
    _write_app_props_with_basename(output_dir)
    # No messages.properties
    log, stream = _logger_with_capture()

    result = verify_i18n_coverage(output_dir, conn, log)

    assert result.success is False
    events = _parse_events(stream)
    fail_event = next(e for e in events if e.get("event") == "verify_i18n_coverage_failed")
    assert fail_event["missing_file"] is True
    assert fail_event["missing_bean"] is False


def test_case_e_empty_file_fails(tmp_path):
    """messages.properties that exists but is empty (size=0) is not accepted (AC2)."""
    conn = _make_db(tmp_path)
    _add_message_artifact(conn)
    output_dir = tmp_path / "output"
    _write_messages_properties(output_dir, content="")
    _write_app_props_with_basename(output_dir)

    result = verify_i18n_coverage(output_dir, conn, _logger())

    assert result.success is False


# ---------------------------------------------------------------------------
# Case F: MESSAGE artifact already auto-migrated → gate skips (AC4 variant)
# ---------------------------------------------------------------------------

def test_case_f_auto_migrated_artifact_skips_gate(tmp_path):
    conn = _make_db(tmp_path)
    _add_message_artifact(conn, status=ArtifactStatus.AUTO_MIGRATED)
    # No output files needed — gate must skip entirely
    result = verify_i18n_coverage(tmp_path / "output", conn, _logger())
    assert result.success is True
    assert result.exit_code == 0


def test_case_f_resolved_artifact_skips_gate(tmp_path):
    conn = _make_db(tmp_path)
    _add_message_artifact(conn, status=ArtifactStatus.RESOLVED)
    result = verify_i18n_coverage(tmp_path / "output", conn, _logger())
    assert result.success is True


def test_case_f_ignored_artifact_skips_gate(tmp_path):
    conn = _make_db(tmp_path)
    _add_message_artifact(conn, status=ArtifactStatus.IGNORED)
    result = verify_i18n_coverage(tmp_path / "output", conn, _logger())
    assert result.success is True


# ---------------------------------------------------------------------------
# Multiple MESSAGE artifacts — all must be terminal to skip gate
# ---------------------------------------------------------------------------

def test_mixed_statuses_open_one_fires_gate(tmp_path):
    """One PENDING + one AUTO_MIGRATED → gate fires (the open one is enough)."""
    conn = _make_db(tmp_path)
    _add_message_artifact(conn, artifact_id="MESSAGE:src/App.properties",
                           source_file="src/App.properties", status=ArtifactStatus.AUTO_MIGRATED)
    _add_message_artifact(conn, artifact_id="MESSAGE:src/Extra.properties",
                           source_file="src/Extra.properties", status=ArtifactStatus.PENDING)

    result = verify_i18n_coverage(tmp_path / "output", conn, _logger())

    assert result.success is False
