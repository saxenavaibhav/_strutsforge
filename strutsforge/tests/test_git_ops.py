"""Tests for strutsforge.git_ops (Story 1.9)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from strutsforge.git_ops import (
    commit_cluster,
    has_uncommitted_changes,
    init_if_needed,
    rollback,
    stage_all,
)
from strutsforge.logging import get_logger

_log = get_logger()


def _init_repo(path: Path) -> None:
    """Initialise a real git repo in path with a required identity config."""
    subprocess.run(["git", "init"], cwd=path, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=path, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=path, capture_output=True, check=True)


def test_init_if_needed_creates_git_dir(tmp_path: Path) -> None:
    init_if_needed(tmp_path, _log)
    assert (tmp_path / ".git").is_dir()


def test_init_if_needed_is_idempotent(tmp_path: Path) -> None:
    init_if_needed(tmp_path, _log)
    init_if_needed(tmp_path, _log)  # second call must not raise
    assert (tmp_path / ".git").is_dir()


def test_init_if_needed_stages_gitignore(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("*.class\n")
    init_if_needed(tmp_path, _log)
    result = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    # .gitignore should appear staged (A = added to index)
    assert ".gitignore" in result.stdout


def test_has_uncommitted_changes_false_on_clean_repo(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    # Fresh repo with no files — working tree is clean
    assert not has_uncommitted_changes(tmp_path)


def test_has_uncommitted_changes_true_after_file_creation(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    (tmp_path / "Foo.java").write_text("class Foo {}")
    assert has_uncommitted_changes(tmp_path)


def test_has_uncommitted_changes_true_after_modification(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    f = tmp_path / "Foo.java"
    f.write_text("class Foo {}")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, capture_output=True, check=True)
    f.write_text("class Foo { int x; }")
    assert has_uncommitted_changes(tmp_path)


def test_commit_cluster_produces_correct_message(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    (tmp_path / "LoginController.java").write_text("class LoginController {}")
    sha = commit_cluster(tmp_path, "cluster-login", "LoginAction", "SpringController", "auto", _log)
    assert len(sha) == 40  # full SHA
    result = subprocess.run(
        ["git", "log", "--format=%s", "-1"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == "migrate(cluster-login): LoginAction → SpringController [auto]"


def test_commit_cluster_on_clean_tree_returns_head_sha_no_new_commit(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    (tmp_path / "Foo.java").write_text("class Foo {}")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, capture_output=True, check=True)

    head_before = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True
    ).stdout.strip()
    sha = commit_cluster(tmp_path, "cluster-login", "LoginAction", "SpringController", "auto", _log)
    head_after = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True
    ).stdout.strip()

    assert sha == head_before
    assert head_after == head_before  # no new commit created


def test_rollback_discards_uncommitted_changes(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    f = tmp_path / "Foo.java"
    f.write_text("class Foo {}")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, capture_output=True, check=True)

    f.write_text("class Foo { BROKEN }")
    assert has_uncommitted_changes(tmp_path)

    rollback(tmp_path, _log)
    assert not has_uncommitted_changes(tmp_path)
    assert f.read_text() == "class Foo {}"


def test_rollback_removes_untracked_files(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    (tmp_path / "Placeholder.java").write_text("class Placeholder {}")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, capture_output=True, check=True)

    (tmp_path / "Untracked.java").write_text("class Untracked {}")
    assert (tmp_path / "Untracked.java").exists()

    rollback(tmp_path, _log)
    assert not (tmp_path / "Untracked.java").exists()


def test_stage_all_stages_new_file(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    (tmp_path / "NewFile.java").write_text("class NewFile {}")
    stage_all(tmp_path)
    result = subprocess.run(
        ["git", "diff", "--cached", "--name-only"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert "NewFile.java" in result.stdout
