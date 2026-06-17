"""Environment preflight — StrutsForge `doctor` command.

Checks that JDK 21, Maven, git, and Python are available before any
migration run, satisfying architecture D7 tier-0 (env preflight).

Exit codes returned by run_doctor:
    0  all tools present and version-ok  (ExitCode.SUCCESS)
    2  any tool missing or wrong version  (ExitCode.TOOLCHAIN_ERROR)
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from dataclasses import dataclass

from .exit_codes import ExitCode
from .logging import JsonLinesLogger


@dataclass
class ToolResult:
    """Result of a single tool check."""

    name: str
    present: bool
    version: str | None = None
    version_ok: bool = True
    detail: str | None = None

    @property
    def ok(self) -> bool:
        """True only when the tool is present and the version is acceptable."""
        return self.present and self.version_ok


def check_java() -> ToolResult:
    """Check that JDK 21+ is on PATH."""
    if shutil.which("java") is None:
        return ToolResult(name="jdk", present=False, detail="not found on PATH")
    try:
        proc = subprocess.run(
            ["java", "-version"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        # java -version writes to stderr, not stdout — reading stdout gives empty string
        text = proc.stderr
        match = re.search(r'"(\d+(?:\.\d+)*)"', text)
        if not match:
            return ToolResult(name="jdk", present=True, version_ok=False, detail="could not parse version")
        version_str = match.group(1)
        major = int(version_str.split(".")[0])
        version_ok = major >= 21
        detail = "JDK 21 required" if not version_ok else None
        return ToolResult(name="jdk", present=True, version=version_str, version_ok=version_ok, detail=detail)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return ToolResult(name="jdk", present=False, detail=str(exc))


def check_maven() -> ToolResult:
    """Check that Maven (mvn) is on PATH."""
    if shutil.which("mvn") is None:
        return ToolResult(name="maven", present=False, detail="not found on PATH")
    try:
        proc = subprocess.run(
            ["mvn", "--version"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        match = re.search(r"Apache Maven (\S+)", proc.stdout)
        version = match.group(1) if match else None
        return ToolResult(name="maven", present=True, version=version)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return ToolResult(name="maven", present=False, detail=str(exc))


def check_git() -> ToolResult:
    """Check that git is on PATH."""
    if shutil.which("git") is None:
        return ToolResult(name="git", present=False, detail="not found on PATH")
    try:
        proc = subprocess.run(
            ["git", "--version"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        match = re.search(r"git version (\S+)", proc.stdout)
        version = match.group(1) if match else None
        return ToolResult(name="git", present=True, version=version)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return ToolResult(name="git", present=False, detail=str(exc))


def check_python() -> ToolResult:
    """Report the running Python version (always present by definition)."""
    v = sys.version_info
    return ToolResult(
        name="python",
        present=True,
        version=f"{v.major}.{v.minor}.{v.micro}",
        detail=sys.executable,
    )


def run_doctor(log: JsonLinesLogger) -> int:
    """Run all tool checks, print a human-readable report to stdout, log JSON to stderr.

    Returns ExitCode.SUCCESS (0) when all tools pass, ExitCode.TOOLCHAIN_ERROR (2)
    when any tool is missing or has an unacceptable version.
    """
    checks: list[ToolResult] = [check_java(), check_maven(), check_git(), check_python()]

    print("StrutsForge doctor — toolchain preflight")
    for tool in checks:
        if not tool.present:
            ver_part = f"— {tool.detail}" if tool.detail else "—"
            print(f"  [MISSING] {tool.name:<8} {ver_part}")
        elif not tool.version_ok:
            ver = tool.version or "?"
            extra = f"  ({tool.detail})" if tool.detail else ""
            print(f"  [WARN]    {tool.name:<8} {ver}{extra}")
        else:
            ver = tool.version or "?"
            print(f"  [OK]      {tool.name:<8} {ver}")
    print()

    failures = [t for t in checks if not t.ok]
    if failures:
        names = ", ".join(t.name for t in failures)
        count = len(failures)
        print(f"✗ {count} tool{'s' if count > 1 else ''} missing or wrong version: {names}")
        print("  Fix the above before running StrutsForge.")
        exit_code = int(ExitCode.TOOLCHAIN_ERROR)
    else:
        print("✓ All tools present.")
        exit_code = int(ExitCode.SUCCESS)

    log.info(
        "doctor_result",
        tools=[
            {
                "name": t.name,
                "present": t.present,
                "version": t.version,
                "version_ok": t.version_ok,
                "detail": t.detail,
            }
            for t in checks
        ],
    )

    return exit_code
