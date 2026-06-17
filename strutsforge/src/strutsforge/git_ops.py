"""Transactional git operations for the StrutsForge migration pipeline (Story 1.9).

All functions operate within a specific project directory passed as ``project_dir``.
Never run git commands on the original source app — only on the generated output dir.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from strutsforge.logging import JsonLinesLogger


def _git(args: list[str], project_dir: Path) -> subprocess.CompletedProcess[str]:
    """Run a git subcommand in project_dir; raise RuntimeError on non-zero exit."""
    try:
        result = subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True,
            cwd=project_dir,
        )
    except OSError as exc:
        raise RuntimeError(f"git {args[0]}: OS error: {exc}") from exc
    if result.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(args)} failed (exit {result.returncode}): {result.stderr.strip()}"
        )
    return result


def init_if_needed(project_dir: Path, log: JsonLinesLogger) -> None:
    """Initialise a git repo in project_dir if none exists.

    Also stages .gitignore (if present) to prevent untracked noise on first commit.
    """
    if (project_dir / ".git").exists():
        log.debug("git_init_skip", project_dir=str(project_dir))
        return
    _git(["init"], project_dir)
    log.info("git_init", project_dir=str(project_dir))
    gitignore = project_dir / ".gitignore"
    if gitignore.exists():
        _git(["add", ".gitignore"], project_dir)


def stage_all(project_dir: Path) -> None:
    """Stage all changes in project_dir (``git add -A``)."""
    _git(["add", "-A"], project_dir)


def commit_cluster(
    project_dir: Path,
    cluster_id: str,
    artifact: str,
    target: str,
    migration_type: str,
    log: JsonLinesLogger,
) -> str:
    """Stage all changes and commit with the canonical migrate message.

    Commit message format (architecture §8):
        migrate(<cluster_id>): <artifact> → <target> [<migration_type>]

    Returns the resulting commit SHA.  If the working tree is already clean
    after staging, skips the commit and returns the current HEAD SHA instead
    of creating an empty commit.
    """
    stage_all(project_dir)
    if not has_uncommitted_changes(project_dir):
        sha = _git(["rev-parse", "HEAD"], project_dir).stdout.strip()
        log.info("git_commit_skip", cluster_id=cluster_id, reason="clean_tree", sha=sha)
        return sha

    message = f"migrate({cluster_id}): {artifact} → {target} [{migration_type}]"
    _git(["commit", "-m", message], project_dir)
    sha = _git(["rev-parse", "HEAD"], project_dir).stdout.strip()
    log.info("git_commit", cluster_id=cluster_id, sha=sha, message=message)
    return sha


def rollback(project_dir: Path, log: JsonLinesLogger) -> None:
    """Discard all uncommitted changes in project_dir.

    Runs ``git checkout -- .`` to restore tracked files and
    ``git clean -fd`` to remove untracked files.
    Always passes cwd=project_dir so it only affects that directory.
    """
    try:
        _git(["checkout", "--", "."], project_dir)
    except RuntimeError as exc:
        log.warning("git_rollback_checkout_failed", error=str(exc))
    try:
        _git(["clean", "-fd"], project_dir)
    except RuntimeError as exc:
        log.warning("git_rollback_clean_failed", error=str(exc))
    log.info("git_rollback", project_dir=str(project_dir))


def has_uncommitted_changes(project_dir: Path) -> bool:
    """Return True if the working tree has any staged or unstaged changes."""
    result = _git(["status", "--porcelain"], project_dir)
    return bool(result.stdout.strip())
