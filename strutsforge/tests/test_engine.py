"""Tests for strutsforge/engine/maven.py and engine/recipes.py — Story 1.5, AC: 1, 2."""

from __future__ import annotations

import io
import json
import subprocess
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import strutsforge.config as cfg
from strutsforge.engine.maven import MavenResult, _detect_changed_files, run_compile, run_rewrite
from strutsforge.engine.recipes import (
    assert_recipe_coordinates,
    build_recipe_jar,
    get_recipe_jar_path,
)
from strutsforge.logging import JsonLinesLogger


def _log_stream() -> tuple[JsonLinesLogger, io.StringIO]:
    """Return a logger and the underlying stream for inspection."""
    stream = io.StringIO()
    return JsonLinesLogger(stream=stream), stream


def _log() -> JsonLinesLogger:
    return JsonLinesLogger(stream=io.StringIO())


# ---------------------------------------------------------------------------
# run_rewrite — success path
# ---------------------------------------------------------------------------

def test_run_rewrite_success(tmp_path: Path) -> None:
    mock_result = MagicMock()
    mock_result.returncode = 0
    mock_result.stdout = "BUILD SUCCESS"
    mock_result.stderr = ""

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result) as mock_run, \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=["Foo.java"]):
        result = run_rewrite(tmp_path, Path("fake.jar"), _log())

    assert result.success is True
    assert result.exit_code == 0
    assert result.changed_files == ["Foo.java"]


# ---------------------------------------------------------------------------
# run_rewrite — failure path (exit code 1)
# ---------------------------------------------------------------------------

def test_run_rewrite_failure(tmp_path: Path) -> None:
    mock_result = MagicMock()
    mock_result.returncode = 1
    mock_result.stdout = ""
    mock_result.stderr = "BUILD FAILED"

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        result = run_rewrite(tmp_path, Path("fake.jar"), _log())

    assert result.success is False
    assert result.exit_code == 1


# ---------------------------------------------------------------------------
# run_rewrite — timeout
# ---------------------------------------------------------------------------

def test_run_rewrite_timeout(tmp_path: Path) -> None:
    with patch(
        "strutsforge.engine.maven.subprocess.run",
        side_effect=subprocess.TimeoutExpired(cmd="mvn", timeout=600),
    ):
        result = run_rewrite(tmp_path, Path("fake.jar"), _log())

    assert result.success is False
    assert result.exit_code == -1
    assert result.error_detail is not None


# ---------------------------------------------------------------------------
# run_rewrite — OSError (mvn not found)
# ---------------------------------------------------------------------------

def test_run_rewrite_os_error(tmp_path: Path) -> None:
    with patch(
        "strutsforge.engine.maven.subprocess.run",
        side_effect=OSError("mvn not found"),
    ):
        result = run_rewrite(tmp_path, Path("fake.jar"), _log())

    assert result.success is False
    assert result.exit_code == -1
    assert "mvn not found" in (result.error_detail or "")


# ---------------------------------------------------------------------------
# run_rewrite uses cwd=project_dir (not CWD)
# ---------------------------------------------------------------------------

def test_run_rewrite_uses_project_dir_as_cwd(tmp_path: Path) -> None:
    mock_result = MagicMock(returncode=0, stdout="", stderr="")

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result) as mock_run, \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        run_rewrite(tmp_path, Path("fake.jar"), _log())

    assert mock_run.call_args.kwargs["cwd"] == tmp_path


# ---------------------------------------------------------------------------
# run_rewrite command contains pinned recipe coordinates from config
# ---------------------------------------------------------------------------

def test_run_rewrite_command_uses_config_coordinates(tmp_path: Path) -> None:
    mock_result = MagicMock(returncode=0, stdout="", stderr="")

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result) as mock_run, \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        run_rewrite(tmp_path, Path("fake.jar"), _log())

    cmd = mock_run.call_args.args[0]
    coord_flag = next((c for c in cmd if "recipeArtifactCoordinates" in c), None)
    assert coord_flag is not None
    assert cfg.STRUTSFORGE_RECIPES_GROUP_ID in coord_flag
    assert cfg.STRUTSFORGE_RECIPES_ARTIFACT_ID in coord_flag
    assert cfg.STRUTSFORGE_RECIPES_VERSION in coord_flag


# ---------------------------------------------------------------------------
# run_rewrite — recipe validation error detection in stderr (Story 1.13 AC2)
# ---------------------------------------------------------------------------

def test_run_rewrite_returns_failure_when_stderr_contains_recipe_validation_error(tmp_path: Path) -> None:
    """Exit code 0 but stderr contains 'recipe validation error' → success=False."""
    mock_result = MagicMock(
        returncode=0,
        stdout="BUILD SUCCESS",
        stderr="[ERROR] Recipe validation error: com.example.Missing does not exist",
    )

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        result = run_rewrite(tmp_path, Path("fake.jar"), _log())

    assert result.success is False
    assert result.exit_code == 1
    assert result.error_detail is not None


def test_run_rewrite_returns_failure_when_stderr_contains_does_not_exist(tmp_path: Path) -> None:
    """Exit code 0 but stderr contains 'does not exist' → success=False."""
    mock_result = MagicMock(
        returncode=0,
        stdout="BUILD SUCCESS",
        stderr="[WARNING] org.openrewrite.java.migrate.jakarta.JavaxMigrationToJakarta does not exist",
    )

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        result = run_rewrite(tmp_path, Path("fake.jar"), _log())

    assert result.success is False


def test_run_rewrite_returns_failure_when_stderr_contains_uninitialized_recipes(tmp_path: Path) -> None:
    """Exit code 0 but stderr contains 'uninitialized recipes' → success=False."""
    mock_result = MagicMock(
        returncode=0,
        stdout="BUILD SUCCESS",
        stderr="DeclarativeRecipe must not contain uninitialized recipes",
    )

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        result = run_rewrite(tmp_path, Path("fake.jar"), _log())

    assert result.success is False


def test_run_rewrite_validation_error_detection_is_case_insensitive(tmp_path: Path) -> None:
    """Validation phrase matching is case-insensitive."""
    mock_result = MagicMock(
        returncode=0,
        stdout="BUILD SUCCESS",
        stderr="[ERROR] RECIPE VALIDATION ERROR: something is wrong",
    )

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        result = run_rewrite(tmp_path, Path("fake.jar"), _log())

    assert result.success is False


def test_run_rewrite_validation_error_preserves_nonzero_exit_code(tmp_path: Path) -> None:
    """When Maven also returned non-zero, the original exit code is preserved."""
    mock_result = MagicMock(
        returncode=42,
        stdout="",
        stderr="recipe validation error: bad config",
    )

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        result = run_rewrite(tmp_path, Path("fake.jar"), _log())

    assert result.success is False
    assert result.exit_code == 42


def test_run_rewrite_validation_error_logs_engine_recipe_validation_failed(tmp_path: Path) -> None:
    """Validation error detection emits engine_recipe_validation_failed log event."""
    import json as _json
    mock_result = MagicMock(
        returncode=0,
        stdout="",
        stderr="does not exist in the recipe registry",
    )
    log, stream = _log_stream()

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        run_rewrite(tmp_path, Path("fake.jar"), log)

    lines = [_json.loads(l) for l in stream.getvalue().splitlines()]
    events = [l["event"] for l in lines]
    assert "engine_recipe_validation_failed" in events


# ---------------------------------------------------------------------------
# run_rewrite does NOT scrape stdout — only exit code drives success
# ---------------------------------------------------------------------------

def test_run_rewrite_success_uses_only_exit_code(tmp_path: Path) -> None:
    # stdout says "BUILD FAILURE" but exit code is 0 → must be success (stderr is clean)
    mock_result = MagicMock(returncode=0, stdout="BUILD FAILURE in output", stderr="")

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        result = run_rewrite(tmp_path, Path("fake.jar"), _log())

    assert result.success is True


def test_run_rewrite_failure_uses_only_exit_code(tmp_path: Path) -> None:
    # stdout says "BUILD SUCCESS" but exit code is 1 → must be failure
    mock_result = MagicMock(returncode=1, stdout="BUILD SUCCESS in stdout", stderr="")

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        result = run_rewrite(tmp_path, Path("fake.jar"), _log())

    assert result.success is False


# ---------------------------------------------------------------------------
# get_recipe_jar_path
# ---------------------------------------------------------------------------

def test_get_recipe_jar_path_returns_most_recent(tmp_path: Path) -> None:
    libs_dir = tmp_path / "build" / "libs"
    libs_dir.mkdir(parents=True)

    old_jar = libs_dir / "strutsforge-recipes-0.1.0-SNAPSHOT.jar"
    new_jar = libs_dir / "strutsforge-recipes-0.2.0-SNAPSHOT.jar"
    old_jar.write_text("old")
    import time; time.sleep(0.01)
    new_jar.write_text("new")

    result = get_recipe_jar_path(tmp_path)
    assert result == new_jar


def test_get_recipe_jar_path_returns_none_when_missing(tmp_path: Path) -> None:
    result = get_recipe_jar_path(tmp_path)
    assert result is None


# ---------------------------------------------------------------------------
# assert_recipe_coordinates
# ---------------------------------------------------------------------------

def test_assert_recipe_coordinates_format() -> None:
    coords = assert_recipe_coordinates()
    parts = coords.split(":")
    assert len(parts) == 3
    assert parts[0] == cfg.STRUTSFORGE_RECIPES_GROUP_ID
    assert parts[1] == cfg.STRUTSFORGE_RECIPES_ARTIFACT_ID
    assert parts[2] == cfg.STRUTSFORGE_RECIPES_VERSION


# ---------------------------------------------------------------------------
# run_compile — success/failure
# ---------------------------------------------------------------------------

def test_run_compile_success(tmp_path: Path) -> None:
    mock_result = MagicMock(returncode=0, stdout="BUILD SUCCESS", stderr="")

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        result = run_compile(tmp_path, _log())

    assert result.success is True
    assert result.exit_code == 0


def test_run_compile_failure(tmp_path: Path) -> None:
    mock_result = MagicMock(returncode=1, stdout="", stderr="compilation error")

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        result = run_compile(tmp_path, _log())

    assert result.success is False


# ---------------------------------------------------------------------------
# run_compile — timeout and OSError (AC: 2)
# ---------------------------------------------------------------------------

def test_run_compile_timeout(tmp_path: Path) -> None:
    with patch(
        "strutsforge.engine.maven.subprocess.run",
        side_effect=subprocess.TimeoutExpired(cmd="mvn", timeout=300),
    ):
        result = run_compile(tmp_path, _log())

    assert result.success is False
    assert result.exit_code == -1
    assert result.error_detail is not None


def test_run_compile_os_error(tmp_path: Path) -> None:
    with patch(
        "strutsforge.engine.maven.subprocess.run",
        side_effect=OSError("mvn binary not found"),
    ):
        result = run_compile(tmp_path, _log())

    assert result.success is False
    assert result.exit_code == -1
    assert "mvn binary not found" in (result.error_detail or "")


def test_run_compile_uses_project_dir_as_cwd(tmp_path: Path) -> None:
    mock_result = MagicMock(returncode=0, stdout="", stderr="")

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result) as mock_run, \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        run_compile(tmp_path, _log())

    assert mock_run.call_args.kwargs["cwd"] == tmp_path


# ---------------------------------------------------------------------------
# run_rewrite — command flag completeness (AC: 1)
# ---------------------------------------------------------------------------

def test_run_rewrite_command_has_export_datatables_flag(tmp_path: Path) -> None:
    mock_result = MagicMock(returncode=0, stdout="", stderr="")

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result) as mock_run, \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        run_rewrite(tmp_path, Path("fake.jar"), _log())

    cmd = mock_run.call_args.args[0]
    assert "-Drewrite.exportDatatables=true" in cmd


def test_run_rewrite_command_has_batch_mode_flag(tmp_path: Path) -> None:
    mock_result = MagicMock(returncode=0, stdout="", stderr="")

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result) as mock_run, \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        run_rewrite(tmp_path, Path("fake.jar"), _log())

    cmd = mock_run.call_args.args[0]
    assert "-B" in cmd


def test_run_rewrite_command_has_no_transfer_progress_flag(tmp_path: Path) -> None:
    mock_result = MagicMock(returncode=0, stdout="", stderr="")

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result) as mock_run, \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        run_rewrite(tmp_path, Path("fake.jar"), _log())

    cmd = mock_run.call_args.args[0]
    assert "--no-transfer-progress" in cmd


def test_run_rewrite_command_includes_pinned_plugin_version(tmp_path: Path) -> None:
    mock_result = MagicMock(returncode=0, stdout="", stderr="")

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result) as mock_run, \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        run_rewrite(tmp_path, Path("fake.jar"), _log())

    cmd_str = " ".join(mock_run.call_args.args[0])
    assert cfg.REWRITE_MAVEN_PLUGIN_VERSION in cmd_str


def test_run_rewrite_command_includes_active_recipes_flag(tmp_path: Path) -> None:
    mock_result = MagicMock(returncode=0, stdout="", stderr="")

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result) as mock_run, \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        run_rewrite(tmp_path, Path("fake.jar"), _log())

    cmd = mock_run.call_args.args[0]
    active_flag = next((c for c in cmd if "activeRecipes" in c), None)
    assert active_flag is not None
    assert cfg.MASTER_RECIPE in active_flag


# ---------------------------------------------------------------------------
# run_rewrite — stdout/stderr captured in MavenResult (AC: 2)
# ---------------------------------------------------------------------------

def test_run_rewrite_captures_stdout_and_stderr(tmp_path: Path) -> None:
    mock_result = MagicMock(
        returncode=0,
        stdout="some build output line",
        stderr="[WARNING] deprecated API",
    )

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        result = run_rewrite(tmp_path, Path("fake.jar"), _log())

    assert result.stdout == "some build output line"
    assert result.stderr == "[WARNING] deprecated API"


# ---------------------------------------------------------------------------
# run_rewrite — logging events emitted (AC: 2)
# ---------------------------------------------------------------------------

def test_run_rewrite_logs_engine_run_start_event(tmp_path: Path) -> None:
    mock_result = MagicMock(returncode=0, stdout="", stderr="")
    log, stream = _log_stream()

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        run_rewrite(tmp_path, Path("fake.jar"), log)

    lines = [json.loads(l) for l in stream.getvalue().splitlines()]
    events = [l["event"] for l in lines]
    assert "engine_run_start" in events


def test_run_rewrite_logs_engine_run_complete_event_on_success(tmp_path: Path) -> None:
    mock_result = MagicMock(returncode=0, stdout="", stderr="")
    log, stream = _log_stream()

    with patch("strutsforge.engine.maven.subprocess.run", return_value=mock_result), \
         patch("strutsforge.engine.maven._detect_changed_files", return_value=[]):
        run_rewrite(tmp_path, Path("fake.jar"), log)

    lines = [json.loads(l) for l in stream.getvalue().splitlines()]
    complete = next((l for l in lines if l["event"] == "engine_run_complete"), None)
    assert complete is not None
    assert complete["success"] is True


def test_run_rewrite_logs_engine_run_complete_event_on_timeout(tmp_path: Path) -> None:
    log, stream = _log_stream()

    with patch(
        "strutsforge.engine.maven.subprocess.run",
        side_effect=subprocess.TimeoutExpired(cmd="mvn", timeout=600),
    ):
        run_rewrite(tmp_path, Path("fake.jar"), log)

    lines = [json.loads(l) for l in stream.getvalue().splitlines()]
    events = [l["event"] for l in lines]
    assert "engine_run_complete" in events


# ---------------------------------------------------------------------------
# _detect_changed_files — direct unit tests (mtime fallback + git path)
# ---------------------------------------------------------------------------

def test_detect_changed_files_returns_newly_created_file(tmp_path: Path) -> None:
    """Mtime fallback: a file created after run_start_time is returned."""
    run_start = time.time() - 1.0  # 1 second in the past
    new_file = tmp_path / "src" / "Migrated.java"
    new_file.parent.mkdir(parents=True)
    new_file.write_text("// migrated")

    # Force git to fail so we fall back to mtime
    with patch(
        "strutsforge.engine.maven.subprocess.run",
        return_value=MagicMock(returncode=128, stdout="", stderr="not a git repo"),
    ):
        changed = _detect_changed_files(tmp_path, run_start)

    assert any("Migrated.java" in f for f in changed)


def test_detect_changed_files_excludes_old_files(tmp_path: Path) -> None:
    """Files that predate run_start_time must NOT appear in the result."""
    old_file = tmp_path / "old.java"
    old_file.write_text("// old")

    run_start = time.time() + 100.0  # far in the future — no file is newer

    with patch(
        "strutsforge.engine.maven.subprocess.run",
        return_value=MagicMock(returncode=128, stdout="", stderr=""),
    ):
        changed = _detect_changed_files(tmp_path, run_start)

    assert changed == []


def test_detect_changed_files_uses_git_diff_when_available(tmp_path: Path) -> None:
    """When git diff succeeds (returncode 0), its output is returned directly.

    The implementation combines unstaged and staged diffs (deduped + sorted), so we
    assert set equality rather than exact order.
    """
    run_start = time.time()

    with patch(
        "strutsforge.engine.maven.subprocess.run",
        return_value=MagicMock(returncode=0, stdout="src/Foo.java\nsrc/Bar.java\n", stderr=""),
    ):
        changed = _detect_changed_files(tmp_path, run_start)

    assert set(changed) == {"src/Foo.java", "src/Bar.java"}


# ---------------------------------------------------------------------------
# get_recipe_jar_path — single JAR case
# ---------------------------------------------------------------------------

def test_get_recipe_jar_path_with_single_jar(tmp_path: Path) -> None:
    libs_dir = tmp_path / "build" / "libs"
    libs_dir.mkdir(parents=True)
    jar = libs_dir / "strutsforge-recipes-0.1.0-SNAPSHOT.jar"
    jar.write_text("fake jar")

    result = get_recipe_jar_path(tmp_path)
    assert result == jar


# ---------------------------------------------------------------------------
# build_recipe_jar — success and failure paths (AC: 3)
# ---------------------------------------------------------------------------

def test_build_recipe_jar_success(tmp_path: Path) -> None:
    """build_recipe_jar returns the JAR path when gradlew exits 0."""
    libs_dir = tmp_path / "build" / "libs"
    libs_dir.mkdir(parents=True)
    jar_path = libs_dir / "strutsforge-recipes-0.1.0-SNAPSHOT.jar"
    jar_path.write_bytes(b"fake jar content")

    mock_result = MagicMock(returncode=0, stdout="BUILD SUCCESSFUL", stderr="")
    with patch("strutsforge.engine.recipes.subprocess.run", return_value=mock_result):
        result = build_recipe_jar(tmp_path, _log())

    assert result == jar_path


def test_build_recipe_jar_nonzero_exit_returns_none(tmp_path: Path) -> None:
    mock_result = MagicMock(returncode=1, stdout="", stderr="BUILD FAILED")
    with patch("strutsforge.engine.recipes.subprocess.run", return_value=mock_result):
        result = build_recipe_jar(tmp_path, _log())

    assert result is None


def test_build_recipe_jar_os_error_returns_none(tmp_path: Path) -> None:
    with patch(
        "strutsforge.engine.recipes.subprocess.run",
        side_effect=OSError("./gradlew: No such file or directory"),
    ):
        result = build_recipe_jar(tmp_path, _log())

    assert result is None


def test_build_recipe_jar_timeout_returns_none(tmp_path: Path) -> None:
    with patch(
        "strutsforge.engine.recipes.subprocess.run",
        side_effect=subprocess.TimeoutExpired(cmd="./gradlew", timeout=300),
    ):
        result = build_recipe_jar(tmp_path, _log())

    assert result is None


def test_build_recipe_jar_logs_build_start_event(tmp_path: Path) -> None:
    mock_result = MagicMock(returncode=1, stdout="", stderr="BUILD FAILED")
    log, stream = _log_stream()

    with patch("strutsforge.engine.recipes.subprocess.run", return_value=mock_result):
        build_recipe_jar(tmp_path, log)

    lines = [json.loads(l) for l in stream.getvalue().splitlines()]
    events = [l["event"] for l in lines]
    assert "recipe_jar_build_start" in events


def test_build_recipe_jar_uses_gradlew(tmp_path: Path) -> None:
    """Ensures the Gradle wrapper (not bare `gradle`) is invoked."""
    mock_result = MagicMock(returncode=1, stdout="", stderr="")
    with patch("strutsforge.engine.recipes.subprocess.run", return_value=mock_result) as mock_run:
        build_recipe_jar(tmp_path, _log())

    cmd = mock_run.call_args.args[0]
    assert cmd[0] == "./gradlew"
    assert "build" in cmd
