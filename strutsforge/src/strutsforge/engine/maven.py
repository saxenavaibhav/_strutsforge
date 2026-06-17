"""Maven subprocess adapter — the single polyglot boundary between Python and the JVM.

Only this module may invoke `mvn` subprocesses. Never parse free-text stdout for
success/failure state; use only the integer exit code (architecture.md §D1).
"""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from strutsforge import config
from strutsforge.logging import JsonLinesLogger


@dataclass
class MavenResult:
    success: bool
    exit_code: int
    stdout: str
    stderr: str
    changed_files: list[str] = field(default_factory=list)
    error_detail: str | None = None


def _detect_changed_files(project_dir: Path, run_start_time: float) -> list[str]:
    """Return files changed since run_start_time using git diff when available, else mtime scan.

    When git is available, combines both unstaged (``git diff --name-only``) and staged
    (``git diff --cached --name-only``) changes so that any files touched by the rewrite
    run are captured regardless of their index state.
    """
    try:
        unstaged = subprocess.run(
            ["git", "diff", "--name-only"],
            cwd=project_dir,
            capture_output=True,
            text=True,
            timeout=30,
        )
        staged = subprocess.run(
            ["git", "diff", "--cached", "--name-only"],
            cwd=project_dir,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if unstaged.returncode == 0 and staged.returncode == 0:
            combined = set(unstaged.stdout.splitlines()) | set(staged.stdout.splitlines())
            return [f for f in sorted(combined) if f]
        if unstaged.returncode == 0:
            return [f for f in unstaged.stdout.splitlines() if f]
    except (OSError, subprocess.TimeoutExpired):
        pass

    changed: list[str] = []
    for path in project_dir.rglob("*"):
        if path.is_file() and path.stat().st_mtime > run_start_time:
            try:
                changed.append(str(path.relative_to(project_dir)))
            except ValueError:
                changed.append(str(path))
    return changed


def run_rewrite(project_dir: Path, recipe_jar: Path, log: JsonLinesLogger) -> MavenResult:
    """Run the OpenRewrite maven plugin against project_dir using the strutsforge recipe JAR.

    The Maven command always uses ``-Drewrite.recipeArtifactCoordinates`` with the pinned
    Maven coordinates from config (not a raw JAR file path). Maven resolves the JAR from
    the local ``~/.m2`` repository. The caller must ensure the recipe JAR is installed to
    the local Maven repo (e.g. via ``./gradlew publishToMavenLocal``) before invoking this.
    The ``recipe_jar`` argument is accepted for logging and future CLI reporting; it does
    not alter the Maven command (architecture.md §D1).
    """
    cmd = [
        "mvn",
        f"org.openrewrite.maven:rewrite-maven-plugin:{config.REWRITE_MAVEN_PLUGIN_VERSION}:run",
        f"-Drewrite.recipeArtifactCoordinates="
        f"{config.STRUTSFORGE_RECIPES_GROUP_ID}:{config.STRUTSFORGE_RECIPES_ARTIFACT_ID}:{config.STRUTSFORGE_RECIPES_VERSION}",
        f"-Drewrite.activeRecipes={config.MASTER_RECIPE}",
        "-Drewrite.exportDatatables=true",
        "-B",
        "--no-transfer-progress",
    ]

    log.info("engine_run_start", project_dir=str(project_dir), recipe_jar=str(recipe_jar))
    run_start_time = time.time()

    try:
        result = subprocess.run(
            cmd,
            cwd=project_dir,
            capture_output=True,
            text=True,
            timeout=config.REWRITE_RUN_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        log.error("engine_run_complete", success=False, exit_code=-1, error="timeout")
        return MavenResult(
            success=False,
            exit_code=-1,
            stdout="",
            stderr="",
            error_detail=str(exc),
        )
    except OSError as exc:
        log.error("engine_run_complete", success=False, exit_code=-1, error="os_error")
        return MavenResult(
            success=False,
            exit_code=-1,
            stdout="",
            stderr="",
            error_detail=str(exc),
        )

    # AC2: Detect recipe validation errors in stderr even when Maven exits 0.
    # OpenRewrite exits 0 on validation failure in some plugin versions; stderr scanning
    # is the only reliable signal.
    _VALIDATION_ERROR_PHRASES = [
        "recipe validation error",
        "does not exist",
        "uninitialized recipes",
    ]
    stderr_lower = result.stderr.lower()
    if any(phrase in stderr_lower for phrase in _VALIDATION_ERROR_PHRASES):
        log.error(
            "engine_recipe_validation_failed",
            project_dir=str(project_dir),
            detail=result.stderr[:1000],
        )
        return MavenResult(
            success=False,
            exit_code=result.returncode if result.returncode != 0 else 1,
            stdout=result.stdout,
            stderr=result.stderr,
            error_detail="Recipe validation failed — see engine_recipe_validation_failed log event",
        )

    success = result.returncode == 0
    changed_files = _detect_changed_files(project_dir, run_start_time)
    log.info("engine_run_complete", success=success, exit_code=result.returncode, changed_files=len(changed_files))

    return MavenResult(
        success=success,
        exit_code=result.returncode,
        stdout=result.stdout,
        stderr=result.stderr,
        changed_files=changed_files,
    )


def run_compile(project_dir: Path, log: JsonLinesLogger) -> MavenResult:
    """Run `mvn compile` against project_dir. Used by the verify stage (Story 1.9)."""
    cmd = ["mvn", "compile", "-B", "--no-transfer-progress"]

    log.info("engine_run_start", stage="compile", project_dir=str(project_dir))
    run_start_time = time.time()

    try:
        result = subprocess.run(
            cmd,
            cwd=project_dir,
            capture_output=True,
            text=True,
            timeout=config.MAVEN_COMPILE_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        log.error("engine_run_complete", stage="compile", success=False, exit_code=-1, error="timeout")
        return MavenResult(
            success=False,
            exit_code=-1,
            stdout="",
            stderr="",
            error_detail=str(exc),
        )
    except OSError as exc:
        log.error("engine_run_complete", stage="compile", success=False, exit_code=-1, error="os_error")
        return MavenResult(
            success=False,
            exit_code=-1,
            stdout="",
            stderr="",
            error_detail=str(exc),
        )

    success = result.returncode == 0
    changed_files = _detect_changed_files(project_dir, run_start_time)
    log.info("engine_run_complete", stage="compile", success=success, exit_code=result.returncode)

    return MavenResult(
        success=success,
        exit_code=result.returncode,
        stdout=result.stdout,
        stderr=result.stderr,
        changed_files=changed_files,
    )
