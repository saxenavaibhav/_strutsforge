"""Recipe coordinator — helpers for locating and building the strutsforge recipe JAR."""

from __future__ import annotations

import subprocess
from pathlib import Path

from strutsforge import config
from strutsforge.logging import JsonLinesLogger


_JAR_CLASSIFIER_SUFFIXES = ("-sources.jar", "-javadoc.jar", "-tests.jar")

def get_recipe_jar_path(recipes_root: Path) -> Path | None:
    """Return the most recently modified strutsforge-recipes main JAR, or None if not found.

    Excludes classifier jars (-sources, -javadoc, -tests) which contain no compiled classes.
    """
    pattern = "strutsforge-recipes-*.jar"
    candidates = [
        p for p in (recipes_root / "build" / "libs").glob(pattern)
        if not any(p.name.endswith(suffix) for suffix in _JAR_CLASSIFIER_SUFFIXES)
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def build_recipe_jar(recipes_root: Path, log: JsonLinesLogger) -> Path | None:
    """Build the recipe JAR using the Gradle wrapper. Returns the JAR path on success."""
    log.info("recipe_jar_build_start", recipes_root=str(recipes_root))
    try:
        result = subprocess.run(
            ["./gradlew", "build"],
            cwd=recipes_root,
            capture_output=True,
            text=True,
            timeout=config.MAVEN_COMPILE_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.error("recipe_jar_build_failed", error=str(exc))
        return None

    if result.returncode != 0:
        log.error("recipe_jar_build_failed", exit_code=result.returncode, stderr=result.stderr[:500])
        return None

    jar = get_recipe_jar_path(recipes_root)
    log.info("recipe_jar_build_complete", jar=str(jar) if jar else None)
    return jar


def assert_recipe_coordinates() -> str:
    """Return the fully-qualified recipe artifact coordinate string (config-driven, no I/O)."""
    return (
        f"{config.STRUTSFORGE_RECIPES_GROUP_ID}:"
        f"{config.STRUTSFORGE_RECIPES_ARTIFACT_ID}:"
        f"{config.STRUTSFORGE_RECIPES_VERSION}"
    )
