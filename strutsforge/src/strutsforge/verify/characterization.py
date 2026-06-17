"""T3 characterization harness — fixture replay via generated MockMvc test class."""
from __future__ import annotations

import json
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from strutsforge import config
from strutsforge.logging import JsonLinesLogger
from strutsforge.verify.tiers import VerifyResult


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def verify_characterization(project_dir: Path, log: JsonLinesLogger) -> VerifyResult:
    """T3: load fixtures, generate CharacterizationTest.java, run mvn test, parse results.

    Returns VerifyResult(tier="T3", ...).  Exit codes:
      0 — all fixtures passed (or no fixtures found)
      1 — one or more fixtures failed (parity failure)
      2 — toolchain error (mvn not found, app package not detectable, test compile error)
    """
    log.info("verify_T3_start", tier="T3", project_dir=str(project_dir))

    # ── Step 1: Load fixtures ─────────────────────────────────────────────
    fixtures = _load_fixtures(project_dir, log)
    if not fixtures:
        log.info("verify_T3_complete", tier="T3", success=True, reason="no_fixtures")
        return VerifyResult(
            tier="T3",
            success=True,
            exit_code=0,
            stdout="T3 skipped: no fixtures found",
            stderr="",
            failed_artifacts=[],
        )

    # ── Step 2: Locate the @SpringBootApplication package ────────────────
    app_package = _find_app_package(project_dir)
    if app_package is None:
        log.error("verify_T3_error", tier="T3", reason="cannot_detect_app_package")
        return VerifyResult(
            tier="T3",
            success=False,
            exit_code=2,
            stdout="",
            stderr=(
                "T3: cannot detect @SpringBootApplication package in "
                f"{project_dir / 'src' / 'main' / 'java'}. "
                "Ensure the project was scaffolded by StrutsForge."
            ),
            failed_artifacts=[],
        )

    # ── Step 3: Generate CharacterizationTest.java ────────────────────────
    try:
        test_file = _generate_test_class(project_dir, app_package, fixtures, log)
    except Exception as exc:
        log.error("verify_T3_error", tier="T3", reason="test_generation_failed", error=str(exc))
        return VerifyResult(
            tier="T3",
            success=False,
            exit_code=2,
            stdout="",
            stderr=f"T3: failed to generate CharacterizationTest.java: {exc}",
            failed_artifacts=[],
        )

    # ── Step 4: Run mvn test ──────────────────────────────────────────────
    mvn_result = _run_maven_test(project_dir, log)

    if mvn_result["success"]:
        log.info("verify_T3_complete", tier="T3", success=True,
                 fixture_count=len(fixtures))
        return VerifyResult(
            tier="T3",
            success=True,
            exit_code=0,
            stdout=mvn_result["stdout"],
            stderr=mvn_result["stderr"],
            failed_artifacts=[],
        )

    # ── Step 5: Distinguish compile failure from parity failure ──────────
    if _is_compile_failure(mvn_result["stdout"] + mvn_result["stderr"]):
        log.error("verify_T3_error", tier="T3",
                  reason="characterization_test_compile_failed")
        return VerifyResult(
            tier="T3",
            success=False,
            exit_code=2,  # toolchain / generated-code error, not a migration parity failure
            stdout=mvn_result["stdout"],
            stderr=(
                "T3: CharacterizationTest.java failed to compile. "
                "Check that spring-boot-starter-test is in pom.xml. "
                "Details:\n" + mvn_result["stderr"][-1000:]
            ),
            failed_artifacts=[],
        )

    # ── Step 6: Parse Surefire XML for parity failure attribution ─────────
    try:
        failed = _parse_surefire_failures(project_dir, fixtures)
    except ValueError as exc:
        log.error("verify_T3_error", tier="T3", reason="fixture_id_collision", error=str(exc))
        return VerifyResult(
            tier="T3",
            success=False,
            exit_code=2,
            stdout=mvn_result["stdout"],
            stderr=str(exc),
            failed_artifacts=[f"[T3 CONFIG ERROR] {exc}"],
        )
    failed_artifacts = [
        f"[T3 FAIL] fixture={f['id']} {f['detail']}" for f in failed
    ]
    if not failed_artifacts:
        # mvn exited non-zero but no Surefire XML found (e.g. mvn setup error)
        failed_artifacts = ["[T3 FAIL] mvn test exited non-zero; no Surefire XML produced (see stderr)"]

    log.error("verify_T3_complete", tier="T3", success=False,
              failed_count=len(failed), fixture_count=len(fixtures))
    return VerifyResult(
        tier="T3",
        success=False,
        exit_code=1,
        stdout=mvn_result["stdout"],
        stderr=mvn_result["stderr"],
        failed_artifacts=failed_artifacts,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _load_fixtures(project_dir: Path, log: JsonLinesLogger) -> list[dict[str, Any]]:
    """Return all fixture dicts from .strutsforge/fixtures/*.json, sorted by filename."""
    fixture_dir = project_dir / config.T3_FIXTURE_DIR_NAME
    if not fixture_dir.exists():
        return []

    all_fixtures: list[dict[str, Any]] = []
    for json_file in sorted(fixture_dir.glob("*.json")):
        try:
            raw = json_file.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("verify_T3_fixture_load_error",
                        file=json_file.name, error=str(exc))
            continue

        schema_version = data.get("schemaVersion", "")
        if schema_version != "1.0":
            log.warning("verify_T3_fixture_schema_warn",
                        file=json_file.name, schemaVersion=schema_version,
                        expected="1.0")

        fixtures_in_file = data.get("fixtures", [])
        if not isinstance(fixtures_in_file, list):
            log.warning("verify_T3_fixture_load_error",
                        file=json_file.name, error="fixtures field is not a list")
            continue

        all_fixtures.extend(fixtures_in_file)
        log.info("verify_T3_fixtures_loaded",
                 file=json_file.name, count=len(fixtures_in_file))

    return all_fixtures


def _find_app_package(project_dir: Path) -> str | None:
    """Scan src/main/java for @SpringBootApplication and return its Java package name."""
    java_src = project_dir / "src" / "main" / "java"
    if not java_src.exists():
        return None
    for java_file in sorted(java_src.rglob("*.java")):
        try:
            content = java_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "@SpringBootApplication" not in content:
            continue
        for line in content.splitlines():
            stripped = line.strip()
            if stripped.startswith("package ") and stripped.endswith(";"):
                return stripped[len("package "):-1].strip()
    return None


def _generate_test_class(
    project_dir: Path,
    app_package: str,
    fixtures: list[dict[str, Any]],
    log: JsonLinesLogger,
) -> Path:
    """Render CharacterizationTest.java.j2 and write to the output project test tree."""
    templates_dir = Path(__file__).parent.parent / "scaffolding" / "templates"
    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape([]),  # no HTML escaping — we emit Java source
        keep_trailing_newline=True,
    )
    template = env.get_template(f"{config.T3_TEST_CLASS_NAME}.java.j2")
    rendered = template.render(app_package=app_package, fixtures=fixtures)

    # Write into the package directory under src/test/java/
    package_path = Path(*app_package.split("."))
    test_dir = project_dir / "src" / "test" / "java" / package_path
    test_dir.mkdir(parents=True, exist_ok=True)
    test_file = test_dir / f"{config.T3_TEST_CLASS_NAME}.java"
    test_file.write_text(rendered, encoding="utf-8")

    log.info("verify_T3_test_generated",
             path=str(test_file),
             fixture_count=len(fixtures),
             app_package=app_package)
    return test_file


def _run_maven_test(project_dir: Path, log: JsonLinesLogger) -> dict[str, Any]:
    """Run mvn test -Dtest=CharacterizationTest and return {success, stdout, stderr}."""
    cmd = [
        "mvn", "test",
        f"-Dtest={config.T3_TEST_CLASS_NAME}",
        "-DfailIfNoTests=false",
        "-B",
        "--no-transfer-progress",
    ]
    log.info("verify_T3_mvn_start", cmd=" ".join(cmd))

    try:
        proc = subprocess.run(
            cmd,
            cwd=project_dir,
            capture_output=True,
            text=True,
            timeout=config.MAVEN_TEST_TIMEOUT_SECONDS,
        )
        log.info("verify_T3_mvn_complete", returncode=proc.returncode)
        return {
            "success": proc.returncode == 0,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }
    except subprocess.TimeoutExpired:
        log.error("verify_T3_mvn_timeout",
                  timeout_seconds=config.MAVEN_TEST_TIMEOUT_SECONDS)
        return {
            "success": False,
            "stdout": "",
            "stderr": (
                f"T3: mvn test timed out after {config.MAVEN_TEST_TIMEOUT_SECONDS}s. "
                "Increase MAVEN_TEST_TIMEOUT_SECONDS in config.py if the app is slow to start."
            ),
        }
    except FileNotFoundError:
        log.error("verify_T3_mvn_not_found")
        return {
            "success": False,
            "stdout": "",
            "stderr": "T3: 'mvn' not found in PATH — run `strutsforge doctor` to diagnose.",
        }


def _is_compile_failure(combined_output: str) -> bool:
    """Return True if the Maven output indicates a test compilation failure (not a test failure).

    Uses compiler-plugin-specific markers that are never emitted by Surefire test
    failures, so this is safe in multi-module builds where earlier modules may have
    produced 'Tests run:' output before a later module fails to compile.
    """
    compile_specific_markers = [
        "COMPILATION ERROR",
        "cannot find symbol",
        "error: package",
        "error: class",
    ]
    return any(m in combined_output for m in compile_specific_markers)


def _parse_surefire_failures(
    project_dir: Path,
    fixtures: list[dict[str, Any]],
) -> list[dict[str, str]]:
    """Parse target/surefire-reports/*.xml and return list of {id, detail} for failures."""
    surefire_dir = project_dir / "target" / "surefire-reports"
    if not surefire_dir.exists():
        # Surefire XML not written — tests never ran (compile error or other Maven issue).
        return []

    # Build reverse map: safe Java method suffix → original fixture id.
    # Detect collisions: two IDs that differ only in '-', '.', '/' would both map to
    # the same suffix and cause misattribution of failures.
    fixture_by_safe_suffix: dict[str, str] = {}
    for f in fixtures:
        suffix = _safe_method_suffix(f["id"])
        if suffix in fixture_by_safe_suffix:
            existing = fixture_by_safe_suffix[suffix]
            raise ValueError(
                f"Fixture ID collision: '{f['id']}' and '{existing}' both map to "
                f"Java method suffix '{suffix}'. Rename one fixture to avoid ambiguity."
            )
        fixture_by_safe_suffix[suffix] = f["id"]

    failed: list[dict[str, str]] = []
    for xml_file in sorted(surefire_dir.glob("*.xml")):
        try:
            root = ET.parse(xml_file).getroot()
        except ET.ParseError:
            continue
        for testcase in root.findall("testcase"):
            failure_elem = testcase.find("failure")
            error_elem = testcase.find("error")
            bad_elem = failure_elem if failure_elem is not None else error_elem
            if bad_elem is None:
                continue  # this testcase passed

            raw_name = testcase.get("name", "")
            fixture_id = _extract_fixture_id(raw_name, fixture_by_safe_suffix)
            # The failure message was crafted to start with "STRUTSFORGE_T3_FAIL ..."
            detail_text = (bad_elem.text or "").strip()
            msg_attr = bad_elem.get("message", "")
            if detail_text.startswith("STRUTSFORGE_T3_FAIL"):
                detail = detail_text[detail_text.find("expected="):].strip()[:300]
            elif msg_attr.startswith("STRUTSFORGE_T3_FAIL"):
                detail = msg_attr[msg_attr.find("expected="):].strip()[:300]
            else:
                detail = (msg_attr or detail_text)[:300]

            failed.append({
                "id": fixture_id or raw_name,
                "detail": detail or "assertion failed (no message)",
            })

    return failed


def _safe_method_suffix(fixture_id: str) -> str:
    """Convert a fixture id to the safe Java method name suffix used in the template."""
    return fixture_id.replace("-", "_").replace(".", "_").replace("/", "_")


def _extract_fixture_id(method_name: str, fixture_by_safe_suffix: dict[str, str]) -> str | None:
    """Extract the original fixture id from a Surefire test method name."""
    # Surefire reports names as "testFixture_F001" or "testFixture_F001()" — strip parens
    name = method_name.rstrip("()")
    prefix = "testFixture_"
    if name.startswith(prefix):
        suffix = name[len(prefix):]
        return fixture_by_safe_suffix.get(suffix)
    return None
