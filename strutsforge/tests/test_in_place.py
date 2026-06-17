"""Tests for --in-place migration mode.

In-place mode migrates the working directory itself (output_dir == app_root):
sources are MOVED into the Maven layout (not copied), the JSP relocation skips
the webapp tree to avoid re-processing its own output, and a git baseline is
committed first with .strutsforge/ gitignored so rollback can't touch the manifest.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from strutsforge.logging import get_logger
from strutsforge.pipeline.runner import PipelineRunner
from strutsforge.pipeline.stages.jsp_transform import run_jsp_transform
from strutsforge.state.manifest import init_db


# ---------------------------------------------------------------------------
# Constructor wiring
# ---------------------------------------------------------------------------

def test_in_place_output_dir_is_app_root(tmp_path: Path) -> None:
    app_root = tmp_path / "my-app"
    app_root.mkdir()
    runner = PipelineRunner(app_root=app_root, in_place=True)
    assert runner.output_dir == app_root


def test_in_place_ignores_explicit_output_dir(tmp_path: Path) -> None:
    app_root = tmp_path / "my-app"
    app_root.mkdir()
    other = tmp_path / "elsewhere"
    runner = PipelineRunner(app_root=app_root, output_dir=other, in_place=True)
    assert runner.output_dir == app_root


def test_separate_mode_still_defaults_to_sibling(tmp_path: Path) -> None:
    app_root = tmp_path / "my-app"
    app_root.mkdir()
    runner = PipelineRunner(app_root=app_root)
    assert runner.output_dir == tmp_path / "my-app-migrated"


# ---------------------------------------------------------------------------
# JSP relocation (in-place)
# ---------------------------------------------------------------------------

def test_in_place_moves_jsp_into_webapp_and_removes_original(tmp_path: Path) -> None:
    app_root = tmp_path / "app"
    legacy = app_root / "WEB-INF" / "jsp" / "login.jsp"
    legacy.parent.mkdir(parents=True)
    legacy.write_text(
        '<%@ taglib uri="http://struts.apache.org/tags-html" prefix="html" %>\n'
        '<html:text property="user" />',
        encoding="utf-8",
    )
    conn = init_db(":memory:")
    run_jsp_transform(app_root, app_root, conn, get_logger(), in_place=True)

    # Original location no longer holds the JSP (it was moved, not copied).
    assert not legacy.exists()
    relocated = list((app_root / "src" / "main" / "webapp").rglob("*.jsp"))
    assert len(relocated) == 1
    content = relocated[0].read_text(encoding="utf-8")
    assert "<form:input" in content  # transformed in place


def test_in_place_jsp_relocation_is_idempotent(tmp_path: Path) -> None:
    app_root = tmp_path / "app"
    legacy = app_root / "web" / "home.jsp"
    legacy.parent.mkdir(parents=True)
    legacy.write_text("<html><body>hi</body></html>", encoding="utf-8")
    conn = init_db(":memory:")

    run_jsp_transform(app_root, app_root, conn, get_logger(), in_place=True)
    after_first = sorted(p.relative_to(app_root).as_posix()
                         for p in (app_root / "src").rglob("*.jsp"))

    # Second run must not re-relocate the already-moved file into a nested path.
    run_jsp_transform(app_root, app_root, conn, get_logger(), in_place=True)
    after_second = sorted(p.relative_to(app_root).as_posix()
                          for p in (app_root / "src").rglob("*.jsp"))

    assert after_first == after_second
    # No nested WEB-INF/views/.../WEB-INF/views duplication.
    assert not list((app_root / "src" / "main" / "webapp" / "WEB-INF" / "views"
                     / "src").rglob("*.jsp"))


def test_in_place_skips_jsp_already_in_webapp_tree(tmp_path: Path) -> None:
    app_root = tmp_path / "app"
    existing = app_root / "src" / "main" / "webapp" / "WEB-INF" / "views" / "x.jsp"
    existing.parent.mkdir(parents=True)
    existing.write_text("<html><body>x</body></html>", encoding="utf-8")
    conn = init_db(":memory:")
    run_jsp_transform(app_root, app_root, conn, get_logger(), in_place=True)
    # It stays put — not re-nested under another views dir.
    assert existing.exists()
    assert len(list((app_root / "src" / "main" / "webapp").rglob("*.jsp"))) == 1


# ---------------------------------------------------------------------------
# Java relocation (in-place)
# ---------------------------------------------------------------------------

def test_in_place_moves_src_java_to_maven_layout(tmp_path: Path) -> None:
    app_root = tmp_path / "app"
    legacy = app_root / "src" / "java" / "com" / "ex" / "Foo.java"
    legacy.parent.mkdir(parents=True)
    legacy.write_text("package com.ex; class Foo {}", encoding="utf-8")

    runner = PipelineRunner(app_root=app_root, in_place=True, log=get_logger())
    runner._copy_java_sources()

    moved = app_root / "src" / "main" / "java" / "com" / "ex" / "Foo.java"
    assert moved.is_file()
    assert not legacy.exists()
    # Empty src/java tree pruned so it doesn't read as residue.
    assert not (app_root / "src" / "java").exists()


def test_separate_mode_copies_src_java_leaving_original(tmp_path: Path) -> None:
    app_root = tmp_path / "app"
    legacy = app_root / "src" / "java" / "Foo.java"
    legacy.parent.mkdir(parents=True)
    legacy.write_text("class Foo {}", encoding="utf-8")
    out = tmp_path / "app-migrated"

    runner = PipelineRunner(app_root=app_root, output_dir=out, log=get_logger())
    runner._copy_java_sources()

    assert legacy.exists()  # original untouched in separate mode
    assert (out / "src" / "main" / "java" / "Foo.java").is_file()


# ---------------------------------------------------------------------------
# Baseline + gitignore safety
# ---------------------------------------------------------------------------

def test_baseline_commit_gitignores_strutsforge_and_inits_repo(tmp_path: Path) -> None:
    app_root = tmp_path / "app"
    app_root.mkdir()
    (app_root / "pom.xml").write_text("<project/>", encoding="utf-8")

    runner = PipelineRunner(app_root=app_root, in_place=True, log=get_logger())
    runner._commit_inplace_baseline()

    assert (app_root / ".git").is_dir()
    gitignore = (app_root / ".gitignore").read_text(encoding="utf-8")
    assert ".strutsforge/" in gitignore
    assert "target/" in gitignore
    # The pre-migration baseline is a real, recoverable commit.
    log = subprocess.run(
        ["git", "log", "--oneline"], cwd=app_root, capture_output=True, text=True
    )
    assert "pre-migration baseline" in log.stdout


def test_gitignore_not_duplicated_on_rerun(tmp_path: Path) -> None:
    app_root = tmp_path / "app"
    app_root.mkdir()
    (app_root / ".gitignore").write_text(".strutsforge/\n", encoding="utf-8")

    runner = PipelineRunner(app_root=app_root, in_place=True, log=get_logger())
    runner._ensure_gitignore()

    lines = (app_root / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert lines.count(".strutsforge/") == 1
    assert "target/" in lines  # the missing one is still added
