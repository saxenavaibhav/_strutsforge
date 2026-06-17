"""Tests for strutsforge/config.py — Story 1.5, AC: 3."""

from __future__ import annotations

import re

import strutsforge.config as cfg


def test_all_constants_defined() -> None:
    assert isinstance(cfg.REWRITE_MAVEN_PLUGIN_VERSION, str) and cfg.REWRITE_MAVEN_PLUGIN_VERSION
    assert isinstance(cfg.STRUTSFORGE_RECIPES_GROUP_ID, str) and cfg.STRUTSFORGE_RECIPES_GROUP_ID
    assert isinstance(cfg.STRUTSFORGE_RECIPES_ARTIFACT_ID, str) and cfg.STRUTSFORGE_RECIPES_ARTIFACT_ID
    assert isinstance(cfg.STRUTSFORGE_RECIPES_VERSION, str) and cfg.STRUTSFORGE_RECIPES_VERSION
    assert isinstance(cfg.MASTER_RECIPE, str) and cfg.MASTER_RECIPE
    assert isinstance(cfg.SPRING_BOOT_VERSION, str) and cfg.SPRING_BOOT_VERSION
    assert isinstance(cfg.JAVA_VERSION, str) and cfg.JAVA_VERSION
    assert isinstance(cfg.MAVEN_COMPILE_TIMEOUT_SECONDS, int)
    assert isinstance(cfg.REWRITE_RUN_TIMEOUT_SECONDS, int)


def test_master_recipe_format() -> None:
    # Must be fully-qualified: com.strutsforge.<ClassName>
    pattern = r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*\.[A-Z][A-Za-z0-9]*$"
    assert re.match(pattern, cfg.MASTER_RECIPE), (
        f"MASTER_RECIPE '{cfg.MASTER_RECIPE}' is not fully-qualified"
    )


def test_plugin_version_is_pinned() -> None:
    # Must be an exact semver (no ranges, no '+', no 'latest')
    version = cfg.REWRITE_MAVEN_PLUGIN_VERSION
    assert "+" not in version
    assert "latest" not in version.lower()
    parts = version.split(".")
    assert len(parts) >= 2, "version must have at least major.minor"
    for part in parts:
        assert part.isdigit() or part.replace("-", "").replace("SNAPSHOT", "").isalnum()


def test_timeouts_are_positive() -> None:
    assert cfg.MAVEN_COMPILE_TIMEOUT_SECONDS > 0
    assert cfg.REWRITE_RUN_TIMEOUT_SECONDS > 0


def test_no_hardcoded_version_in_non_config_files() -> None:
    """Pinned version strings must not appear in source files outside config.py (AC: 3).

    This grep test enforces the determinism contract: config.py is the ONLY place
    version strings are written as literals. All other files must import from config.
    """
    import pathlib

    src_root = pathlib.Path(__file__).parent.parent / "src" / "strutsforge"
    # Test specific pinned strings that are uniquely identifiable version numbers.
    # Excluded: SPRING_BOOT_VERSION ("4.0.0") and JAVA_VERSION ("21") — too generic.
    pinned_versions = [
        cfg.REWRITE_MAVEN_PLUGIN_VERSION,   # e.g. "5.44.0"
        cfg.STRUTSFORGE_RECIPES_VERSION,     # e.g. "0.1.0-SNAPSHOT"
    ]
    violations: list[str] = []
    for py_file in sorted(src_root.rglob("*.py")):
        if py_file.name == "config.py":
            continue
        content = py_file.read_text(encoding="utf-8")
        for version in pinned_versions:
            if version in content:
                violations.append(f"{py_file.relative_to(src_root)}: hardcoded '{version}'")
    assert not violations, (
        "Version strings hardcoded outside config.py — import from strutsforge.config instead:\n"
        + "\n".join(violations)
    )
