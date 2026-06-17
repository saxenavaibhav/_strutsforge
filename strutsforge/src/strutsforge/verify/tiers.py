"""Tiered verification — T0 compile, T1 boot, T2 JSP render (Stories 1.9, 2.3).

T0: Maven compile check — ``mvn compile -B --no-transfer-progress``.
T1: Boot check — ``mvn spring-boot:run``, poll health endpoint, terminate.
T2: JSP render — boot app, HTTP GET a JSP-serving endpoint, assert no JSP error.

Exit code conventions (architecture.md §5):
  0 = SUCCESS
  1 = GAPS_OR_VERIFY_FAILED (migration failure / bad output)
  2 = TOOLCHAIN_ERROR (environment problem: port conflict, JVM missing, etc.)
"""

from __future__ import annotations

import re
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from strutsforge.config import (
    APP_BOOT_POLL_INTERVAL,
    APP_BOOT_PORT,
    APP_BOOT_TIMEOUT_SECONDS,
    MAVEN_BOOT_TIMEOUT_SECONDS,
    SMOKE_ENDPOINT_PATH,
)
from strutsforge.engine.maven import run_compile
from strutsforge.logging import JsonLinesLogger

_ERROR_RE = re.compile(r"^\[ERROR\]\s+(.+)", re.MULTILINE)

_JSP_ERROR_PATTERNS = [
    "javax.servlet.jsp.JspException",
    "jakarta.servlet.jsp.JspException",
    "org.apache.jasper.JasperException",
    "JSP translation error",
    "Error 500",
    "Internal Server Error",
    "tag file compilation failed",
]

# Patterns indicating a port conflict (exit code 2, not 1)
_PORT_CONFLICT_RE = re.compile(r"Port\s+\d+\s+already in use", re.IGNORECASE)


@dataclass
class VerifyResult:
    tier: str
    success: bool
    exit_code: int
    stdout: str
    stderr: str
    failed_artifacts: list[str] = field(default_factory=list)


def verify_compile(project_dir: Path, log: JsonLinesLogger) -> VerifyResult:
    """Run ``mvn compile`` and return a VerifyResult.

    On failure, parses Maven output for ``[ERROR]`` lines to extract failing
    class names and populates ``failed_artifacts``.
    """
    maven_result = run_compile(project_dir, log)

    failed_artifacts: list[str] = []
    if not maven_result.success:
        combined = maven_result.stdout + "\n" + maven_result.stderr
        for match in _ERROR_RE.finditer(combined):
            detail = match.group(1).strip()
            if detail:
                failed_artifacts.append(detail)

    result = VerifyResult(
        tier="T0",
        success=maven_result.success,
        exit_code=maven_result.exit_code,
        stdout=maven_result.stdout,
        stderr=maven_result.stderr,
        failed_artifacts=failed_artifacts,
    )

    log.info(
        "verify_T0_complete",
        success=result.success,
        exit_code=result.exit_code,
        failed_artifacts_count=len(failed_artifacts),
    )
    return result


def _start_app(project_dir: Path) -> subprocess.Popen:  # type: ignore[type-arg]
    return subprocess.Popen(
        [
            "mvn",
            "spring-boot:run",
            "-B",
            "--no-transfer-progress",
            f"-Dspring-boot.run.jvmArguments=-Dserver.port={APP_BOOT_PORT}",
        ],
        cwd=project_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _kill_app(proc: subprocess.Popen) -> tuple[str, str]:  # type: ignore[type-arg]
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
    stdout, stderr = proc.communicate()
    return stdout or "", stderr or ""


def _poll_health(deadline: float) -> bool:
    health_url = f"http://localhost:{APP_BOOT_PORT}{SMOKE_ENDPOINT_PATH}"
    while time.monotonic() < deadline:
        try:
            resp = urllib.request.urlopen(health_url, timeout=3)
            if resp.status == 200:
                return True
        except Exception:
            pass
        time.sleep(APP_BOOT_POLL_INTERVAL)
    return False


def verify_boot(project_dir: Path, log: JsonLinesLogger) -> VerifyResult:
    """Boot the migrated app via ``mvn spring-boot:run`` and poll the health endpoint (T1).

    Always terminates the subprocess before returning (try/finally).
    A port conflict returns exit_code=2 (TOOLCHAIN_ERROR), not 1.
    """
    log.info("verify_T1_start", tier="T1", project_dir=str(project_dir))
    t_start = time.monotonic()

    proc = _start_app(project_dir)
    try:
        deadline = time.monotonic() + APP_BOOT_TIMEOUT_SECONDS
        started = _poll_health(deadline)
    finally:
        stdout, stderr = _kill_app(proc)

    boot_time = time.monotonic() - t_start
    failed_artifacts: list[str] = []
    exit_code = 0 if started else 1

    if not started:
        combined = stdout + "\n" + stderr
        if _PORT_CONFLICT_RE.search(combined):
            exit_code = 2
        for pattern in (
            "APPLICATION FAILED TO START",
            "java.lang.NoClassDefFoundError",
            "jakarta.servlet",
        ):
            if pattern in combined:
                failed_artifacts.append(pattern)
        # Extract specific file mentions from stack trace
        for line in combined.splitlines():
            if ".java" in line and ("Error" in line or "Exception" in line):
                failed_artifacts.append(line.strip()[:200])

    result = VerifyResult(
        tier="T1",
        success=started,
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
        failed_artifacts=failed_artifacts,
    )
    log.info(
        "verify_T1_complete",
        tier="T1",
        success=started,
        boot_time_seconds=round(boot_time, 2),
        exit_code=exit_code,
    )
    return result


def _http_get(url: str, timeout: float = 10) -> tuple[int | None, str]:
    """Return (status_code, body) or (None, '') on connection error."""
    try:
        resp = urllib.request.urlopen(url, timeout=timeout)
        return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except (urllib.error.URLError, OSError):
        return None, ""


def _find_jsp_url(project_dir: Path) -> str | None:
    """Best-effort T2 URL discovery: scan JSP files and controller mappings."""
    views_dir = project_dir / "src" / "main" / "webapp" / "WEB-INF" / "views"
    if not views_dir.exists():
        return None
    jsps = sorted(views_dir.rglob("*.jsp"))
    if not jsps:
        return None
    first_jsp = jsps[0]
    view_name = first_jsp.stem  # filename without .jsp

    # Scan generated controllers for a @GetMapping or @RequestMapping returning this view
    java_dir = project_dir / "src" / "main" / "java"
    if java_dir.exists():
        mapping_re = re.compile(
            r'@(?:Get|Request)Mapping\s*\(\s*["\']([^"\']+)["\']',
        )
        return_re = re.compile(r'return\s+"(' + re.escape(view_name) + r')"')
        for java_file in java_dir.rglob("*Controller.java"):
            try:
                source = java_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if return_re.search(source):
                m = mapping_re.search(source)
                if m:
                    path = m.group(1)
                    if not path.startswith("/"):
                        path = "/" + path
                    return path

    return "/"  # fallback: try root


def verify_jsp_render(project_dir: Path, log: JsonLinesLogger) -> VerifyResult:
    """Boot the app and make an HTTP GET to a JSP-serving endpoint (T2).

    Returns success=True (skipped) if no JSP files are present.
    A failed render is attributed to the JSP file if a JspException is found.
    """
    views_dir = project_dir / "src" / "main" / "webapp" / "WEB-INF" / "views"
    if not views_dir.exists() or not list(views_dir.rglob("*.jsp")):
        log.info("verify_T2_complete", tier="T2", success=True, note="skipped: no JSPs found")
        return VerifyResult(
            tier="T2",
            success=True,
            exit_code=0,
            stdout="skipped: no JSPs found",
            stderr="",
            failed_artifacts=[],
        )

    url_path = _find_jsp_url(project_dir) or "/"
    url = f"http://localhost:{APP_BOOT_PORT}{url_path}"

    proc = _start_app(project_dir)
    try:
        deadline = time.monotonic() + APP_BOOT_TIMEOUT_SECONDS
        booted = _poll_health(deadline)
        if not booted:
            stdout, stderr = _kill_app(proc)
            log.info("verify_T2_complete", tier="T2", success=False, note="app failed to boot")
            return VerifyResult(
                tier="T2",
                success=False,
                exit_code=1,
                stdout=stdout,
                stderr=stderr,
                failed_artifacts=["app failed to boot for T2"],
            )
        status_code, body = _http_get(url)
    finally:
        stdout, stderr = _kill_app(proc)

    failed_artifacts: list[str] = []
    has_error = any(p in body for p in _JSP_ERROR_PATTERNS)
    success = status_code == 200 and not has_error

    if not success:
        if has_error:
            # Extract JSP filename from exception message if present
            for line in body.splitlines():
                if "JspException" in line or "JasperException" in line:
                    failed_artifacts.append(line.strip()[:200])
                    break
            if not failed_artifacts:
                failed_artifacts.append(f"JSP error in response from {url}")
        elif status_code == 404:
            # Soft failure: app booted, just URL mapping not found
            failed_artifacts.append(f"404 at {url} — URL mapping not found for JSP")

    log.info(
        "verify_T2_complete",
        tier="T2",
        success=success,
        url_tested=url,
        status_code=status_code,
    )
    return VerifyResult(
        tier="T2",
        success=success,
        exit_code=0 if success else 1,
        stdout=stdout,
        stderr=stderr,
        failed_artifacts=failed_artifacts,
    )
