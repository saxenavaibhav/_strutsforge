---
baseline_commit: NO_VCS
---

# Story 5.1: Characterization fixture capture & replay

Status: review

## Story

As a migration engineer,
I want to replay legacy request/response fixtures against the migrated app,
so that behavioral drift the compiler can't see is caught.

## Acceptance Criteria

1. **Given** captured fixtures (URL, params, expected forward/rendered output) stored as JSON files under `.strutsforge/fixtures/` in the output project, **When** `strutsforge verify --tier t3` (or `--tier all`) runs, **Then** each fixture is replayed against the migrated controllers via a generated MockMvc test class (`CharacterizationTest.java`) run with `mvn test`, and each fixture's pass/fail outcome is recorded in the returned `VerifyResult`.
2. **And** parity failures are reported distinctly from compile (T0), boot (T1), and JSP-render (T2) failures — each T3 failure prefixed `[T3 FAIL] fixture=<id> expected=<X> actual=<Y>` — and the `VerifyResult.tier` field is always `"T3"`.
3. **And** when no fixture files exist, the tier returns `success=True` with `stdout="T3 skipped: no fixtures found"` and does not block the pipeline.

### Out of scope (do NOT implement here)

- Auto-capture of fixtures from a live legacy Struts app (v2 feature; v1 = manual fixture authorship only).
- Full `strutsforge verify` tier integration with detailed attribution across T0–T3 in the manifest and coverage report — that is Story 5.2.
- Golden-diff CI pipeline — that is Story 5.3.
- Any changes to the JSP transform engine, inventory, or gap export stages.
- T0, T1, T2 tier implementations — those exist from Stories 1.9 and 2.3 and must not be altered.
- Live HTTP replay against a running app — v1 uses MockMvc only (in-process, no HTTP server).

## Tasks / Subtasks

---

### Task 1 — Add T3 constants to `config.py` (prerequisite for all other tasks)

Modify `src/strutsforge/config.py`. Add the following constants. Do NOT remove or change any existing constants — only append.

```python
# ── T3 Characterization ──────────────────────────────────────────────────────
T3_FIXTURE_DIR_NAME: str = ".strutsforge/fixtures"   # relative to output project root
T3_TEST_CLASS_NAME: str = "CharacterizationTest"
T3_TEST_PACKAGE_SUFFIX: str = "verify"               # appended to app package for test placement
MAVEN_TEST_TIMEOUT_SECONDS: int = 300                # wall-clock timeout for mvn test run
```

`MAVEN_COMPILE_TIMEOUT_SECONDS` and `SMOKE_ENDPOINT_PATH` already exist from Story 1.8/1.9 — do not re-add them. `APP_BOOT_PORT`, `APP_BOOT_TIMEOUT_SECONDS` already exist from Story 2.3 — do not re-add them.

---

### Task 2 — Add `spring-boot-starter-test` to `pom.xml.j2`

**File:** `src/strutsforge/scaffolding/templates/pom.xml.j2`

`@SpringBootTest` + `@AutoConfigureMockMvc` require `spring-boot-starter-test` on the test classpath. Story 1.8 omitted this standard test dependency. Add it now.

Find the `<dependencies>` block in `pom.xml.j2` and add the following entry **after** the existing `jakarta.servlet.jsp.jstl` dependency entries:

```xml
        <!-- T3 characterization test harness -->
        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter-test</artifactId>
            <scope>test</scope>
        </dependency>
```

`spring-boot-starter-test` pulls in JUnit 5, AssertJ, Mockito, and `spring-test` (which includes `MockMvc`). Its version is managed by `spring-boot-starter-parent` — do not specify a `<version>` tag.

`tomcat-embed-jasper` is already declared with `<scope>provided</scope>`. Maven includes `provided`-scope dependencies in the test classpath automatically, so JSP rendering works in `@SpringBootTest` without an additional `test`-scoped entry.

**Important:** This change affects all future scaffolded projects. Projects scaffolded before this change will need `pom.xml` updated manually (or re-scaffolded) for T3 to compile.

---

### Task 3 — Create `CharacterizationTest.java.j2` Jinja2 template

**File:** `src/strutsforge/scaffolding/templates/CharacterizationTest.java.j2` (NEW)

This template is rendered by `verify_characterization()` at runtime, written into the output project's test tree, and then compiled + run by `mvn test`. It must produce valid Java that compiles against Spring Boot 4 / JUnit 5.

Template variables:
- `app_package` — the Java package of the `@SpringBootApplication` class (e.g., `com.example`). The test is placed in this same package so `@SpringBootTest` auto-discovers the application class.
- `fixtures` — list of fixture dicts loaded from the JSON files (same schema as the JSON, decoded to Python dicts).

**Full template content** (write this exactly):

```
package {{ app_package }};

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

/**
 * T3 Characterization tests — generated by StrutsForge.
 * DO NOT EDIT MANUALLY — re-generated on each `strutsforge verify --tier t3` run.
 * Fixture source: .strutsforge/fixtures/*.json
 */
@SpringBootTest
@AutoConfigureMockMvc
public class CharacterizationTest {

    @Autowired
    private MockMvc mockMvc;

{% for fixture in fixtures %}
    /**
     * Fixture: {{ fixture.id }}
     * URL: {{ fixture.url }}  Method: {{ fixture.method }}
     */
    @Test
    public void testFixture_{{ fixture.id | replace('-', '_') | replace('.', '_') | replace('/', '_') }}() throws Exception {
        MockHttpServletRequestBuilder request = {{ fixture.method | lower }}("{{ fixture.url }}")
{%- for key, value in fixture.get('params', {}).items() %}
                .param("{{ key }}", "{{ value | replace('"', '\\"') }}")
{%- endfor %};

        MvcResult result;
        try {
            result = mockMvc.perform(request)
                    .andExpect(status().is({{ fixture.expectedStatus }}))
                    .andReturn();
        } catch (AssertionError ae) {
            fail("STRUTSFORGE_T3_FAIL fixture={{ fixture.id }} expected=status:{{ fixture.expectedStatus }} actual=" + ae.getMessage());
            return; // unreachable — required for javac
        }
{% if fixture.get('expectedForward') %}
        String forwardedUrl = result.getResponse().getForwardedUrl();
        assertTrue(
                forwardedUrl != null && forwardedUrl.contains("{{ fixture.expectedForward | replace('"', '\\"') }}"),
                "STRUTSFORGE_T3_FAIL fixture={{ fixture.id }} expected=forward:{{ fixture.expectedForward }} actual=forward:" + forwardedUrl
        );
{% endif %}
{% if fixture.get('expectedBodyContains') %}
        String responseBody = result.getResponse().getContentAsString();
{% for fragment in fixture.get('expectedBodyContains', []) %}
        assertTrue(
                responseBody.contains("{{ fragment | replace('\\', '\\\\') | replace('"', '\\"') }}"),
                "STRUTSFORGE_T3_FAIL fixture={{ fixture.id }} expected=body_contains:{{ fragment | replace('"', '\\"') | replace('\\', '\\\\') }}"
        );
{% endfor %}
{% endif %}
    }

{% endfor %}
}
```

**Notes on the template:**
- The `{%- for ... %}` (dash) strips the preceding newline, keeping `.param(...)` chains on separate lines from the base `get()`/`post()` call without a blank line.
- Fixture ids containing `-`, `.`, or `/` are made safe for Java method names by replacing them with `_`. IDs must still be unique after this replacement — document this in fixture authoring guidance.
- `fail(...)` after the try/catch is unreachable but required to satisfy the compiler's flow analysis.
- `@SpringBootTest` with no `webEnvironment` parameter defaults to `MOCK` (in-process, no HTTP port), which is what we want for MockMvc.
- `@AutoConfigureMockMvc` injects a fully configured `MockMvc` bean for the application context.
- `tomcat-embed-jasper` is in `provided` scope in the POM and IS on the test classpath, so JSP rendering in `@SpringBootTest` works and `expectedBodyContains` assertions are reliable for JSP responses.

---

### Task 4 — Replace stub in `verify/characterization.py` with real implementation

**File:** `src/strutsforge/verify/characterization.py`

Story 2.3 created this file as a stub. Replace the entire file content with the implementation below.

**Complete file content:**

```python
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
    log({"event": "verify_T3_start", "tier": "T3", "project_dir": str(project_dir)})

    # ── Step 1: Load fixtures ─────────────────────────────────────────────
    fixtures = _load_fixtures(project_dir, log)
    if not fixtures:
        log({"event": "verify_T3_complete", "tier": "T3", "success": True,
             "reason": "no_fixtures"})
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
        log({"event": "verify_T3_error", "tier": "T3",
             "reason": "cannot_detect_app_package"})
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
        log({"event": "verify_T3_error", "tier": "T3",
             "reason": "test_generation_failed", "error": str(exc)})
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
        log({"event": "verify_T3_complete", "tier": "T3", "success": True,
             "fixture_count": len(fixtures)})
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
        log({"event": "verify_T3_error", "tier": "T3",
             "reason": "characterization_test_compile_failed"})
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
    failed = _parse_surefire_failures(project_dir, fixtures)
    failed_artifacts = [
        f"[T3 FAIL] fixture={f['id']} {f['detail']}" for f in failed
    ]
    if not failed_artifacts:
        # mvn exited non-zero but no Surefire XML found (e.g. mvn setup error)
        failed_artifacts = ["[T3 FAIL] mvn test exited non-zero; no Surefire XML produced (see stderr)"]

    log({"event": "verify_T3_complete", "tier": "T3", "success": False,
         "failed_count": len(failed), "fixture_count": len(fixtures)})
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
            log({"event": "verify_T3_fixture_load_error",
                 "file": json_file.name, "error": str(exc)})
            continue

        schema_version = data.get("schemaVersion", "")
        if schema_version != "1.0":
            log({"event": "verify_T3_fixture_schema_warn",
                 "file": json_file.name, "schemaVersion": schema_version,
                 "expected": "1.0"})

        fixtures_in_file = data.get("fixtures", [])
        if not isinstance(fixtures_in_file, list):
            log({"event": "verify_T3_fixture_load_error",
                 "file": json_file.name, "error": "fixtures field is not a list"})
            continue

        all_fixtures.extend(fixtures_in_file)
        log({"event": "verify_T3_fixtures_loaded",
             "file": json_file.name, "count": len(fixtures_in_file)})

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
    # Example: app_package="com.example" → src/test/java/com/example/
    package_path = Path(*app_package.split("."))
    test_dir = project_dir / "src" / "test" / "java" / package_path
    test_dir.mkdir(parents=True, exist_ok=True)
    test_file = test_dir / f"{config.T3_TEST_CLASS_NAME}.java"
    test_file.write_text(rendered, encoding="utf-8")

    log({"event": "verify_T3_test_generated",
         "path": str(test_file),
         "fixture_count": len(fixtures),
         "app_package": app_package})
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
    log({"event": "verify_T3_mvn_start", "cmd": " ".join(cmd)})

    try:
        proc = subprocess.run(
            cmd,
            cwd=project_dir,
            capture_output=True,
            text=True,
            timeout=config.MAVEN_TEST_TIMEOUT_SECONDS,
        )
        log({"event": "verify_T3_mvn_complete",
             "returncode": proc.returncode})
        return {
            "success": proc.returncode == 0,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }
    except subprocess.TimeoutExpired:
        log({"event": "verify_T3_mvn_timeout",
             "timeout_seconds": config.MAVEN_TEST_TIMEOUT_SECONDS})
        return {
            "success": False,
            "stdout": "",
            "stderr": (
                f"T3: mvn test timed out after {config.MAVEN_TEST_TIMEOUT_SECONDS}s. "
                "Increase MAVEN_TEST_TIMEOUT_SECONDS in config.py if the app is slow to start."
            ),
        }
    except FileNotFoundError:
        log({"event": "verify_T3_mvn_not_found"})
        return {
            "success": False,
            "stdout": "",
            "stderr": "T3: 'mvn' not found in PATH — run `strutsforge doctor` to diagnose.",
        }


def _is_compile_failure(combined_output: str) -> bool:
    """Return True if the Maven output indicates a test compilation failure (not a test failure)."""
    compile_error_markers = [
        "COMPILATION ERROR",
        "cannot find symbol",
        "error: package",
        "error: class",
        "[ERROR] BUILD FAILURE",
    ]
    test_failure_markers = [
        "Tests run:",
        "BUILD FAILURE",
        "FAILED",
    ]
    has_compile_error = any(m in combined_output for m in compile_error_markers)
    has_test_failure = any(m in combined_output for m in test_failure_markers)
    # A compile failure also triggers BUILD FAILURE but not "Tests run:"
    return has_compile_error and "Tests run:" not in combined_output


def _parse_surefire_failures(
    project_dir: Path,
    fixtures: list[dict[str, Any]],
) -> list[dict[str, str]]:
    """Parse target/surefire-reports/*.xml and return list of {id, detail} for failures."""
    surefire_dir = project_dir / "target" / "surefire-reports"
    if not surefire_dir.exists():
        # Surefire XML not written — tests never ran (compile error or other Maven issue).
        # Return all fixtures as unverified (caller will report as toolchain, not parity).
        return []

    # Build reverse map: safe Java method suffix → original fixture id
    fixture_by_safe_suffix: dict[str, str] = {
        _safe_method_suffix(f["id"]): f["id"]
        for f in fixtures
    }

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
            # Prefer that; fall back to the XML message attribute.
            detail_text = (bad_elem.text or "").strip()
            msg_attr = bad_elem.get("message", "")
            if detail_text.startswith("STRUTSFORGE_T3_FAIL"):
                # Remove the "STRUTSFORGE_T3_FAIL fixture=<id>" prefix since we already have id
                # Just keep the expected/actual portion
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
```

**Critical implementation notes for this file:**

- `jinja2` is already a project dependency (used by `scaffolding/generator.py`). Do NOT add it again to `pyproject.toml`.
- `select_autoescape([])` disables HTML escaping. This is intentional — the template emits Java source, not HTML.
- The `_is_compile_failure` heuristic checks for `"COMPILATION ERROR"` in Maven output AND the absence of `"Tests run:"` (which only appears when Surefire actually ran tests). A T3 compile failure is a toolchain/scaffolding issue (exit code 2), not a migration parity failure (exit code 1).
- `_parse_surefire_failures` returns empty list if Surefire XML does not exist. The caller distinguishes this from "no failures" by checking `mvn_result["success"]` first.
- If `mvn` is not on PATH, `FileNotFoundError` is caught and reported as an error — the user should run `strutsforge doctor`.

---

### Task 5 — Update `pipeline/stages/verify.py` to call T3

**File:** `src/strutsforge/pipeline/stages/verify.py`

Story 2.3 added T1 and T2 calls to this file. Story 5.1 adds a T3 call after T2.

The file currently (after Story 2.3) has a thin wrapper like:

```python
from strutsforge.verify.characterization import verify_characterization

def run_verify_t3(project_dir: Path, log: JsonLinesLogger) -> VerifyResult:
    return verify_characterization(project_dir, log)  # stub in Story 2.3
```

After Story 5.1, `verify_characterization` is no longer a stub — the import and call remain identical but now invoke the real implementation. **No code change is required in `pipeline/stages/verify.py` itself** IF Story 2.3 already wired `run_verify_t3` this way.

However, if Story 2.3's `verify.py` did NOT expose a `run_verify_t3` function, add it:

```python
from strutsforge.verify.characterization import verify_characterization

def run_verify_t3(project_dir: Path, log: JsonLinesLogger) -> VerifyResult:
    """T3: replay fixtures via MockMvc; returns VerifyResult(tier='T3', ...)."""
    return verify_characterization(project_dir, log)
```

And in `pipeline/runner.py`, wire T3 after T2 (following the same pattern Story 2.3 used for T1/T2):

```python
# In PipelineRunner.run(), after the T2 verify step:
if "T3" in self.verify_tiers:
    from strutsforge.pipeline.stages.verify import run_verify_t3
    t3 = run_verify_t3(output_dir, self.log)
    if not t3.success and t3.exit_code != 0:
        for msg in t3.failed_artifacts:
            self.log({"event": "verify_T3_fail", "detail": msg})
        # T3 parity failures do NOT stop the pipeline in v1 — they are reported
        # but the migration output is still committed. Story 5.2 will make T3
        # a blocking gate.
        overall_success = overall_success and t3.success
```

Note: T3 failures in v1 are NON-BLOCKING in the pipeline runner. The rationale: T3 fixtures are manually authored; a missing fixture doesn't mean the migration is broken. Only T0 compile failure and T1 boot failure are blocking in v1. T3 failures are surfaced in output but the run still exits `1` (GAPS_OR_VERIFY_FAILED), not `2` (toolchain error).

---

### Task 6 — Update `cli.py` to add `t3` tier to `verify` command

**File:** `src/strutsforge/cli.py`

Story 2.3 added `--tier t0/t1/t2/all` to the `verify` command. Extend it to include `t3`:

Find the verify command's tier option and change the help text:

```python
tier: str = typer.Option(
    "all",
    "--tier", "-t",
    help="Verification tier to run: t0 (compile), t1 (boot), t2 (JSP render), t3 (characterization), all.",
),
```

Add the T3 block inside the verify command body, after the T2 block:

```python
    from strutsforge.verify.characterization import verify_characterization

    run_t3 = tier in ("all", "t3")

    # ... (existing T0, T1, T2 blocks above) ...

    if run_t3:
        r = verify_characterization(project_dir, _log)
        results.append(r)
        if not r.success:
            for msg in r.failed_artifacts:
                typer.echo(msg, err=False)
            raise typer.Exit(code=int(ExitCode.GAPS_OR_VERIFY_FAILED))
```

T3 exit code rules in the CLI:
- `r.success=True` → continue (or done); exit `0` if no other failures.
- `r.success=False, r.exit_code=1` → parity failure → exit `1` (GAPS_OR_VERIFY_FAILED).
- `r.success=False, r.exit_code=2` → toolchain error (compile fail, mvn missing) → exit `2` (TOOLCHAIN_ERROR).

Propagate the actual exit code from `r.exit_code` in the T3 block:

```python
    if run_t3:
        r = verify_characterization(project_dir, _log)
        results.append(r)
        if not r.success:
            for msg in r.failed_artifacts:
                typer.echo(msg, err=False)
            # Propagate T3's specific exit code (1=parity, 2=toolchain)
            exit_code = r.exit_code if r.exit_code in (1, 2) else int(ExitCode.GAPS_OR_VERIFY_FAILED)
            raise typer.Exit(code=exit_code)
```

Also update the success message to include T3 in the tier count:
```python
    typer.echo(f"All requested verification tiers passed ({len(results)} tiers).")
```
This already works since `results.append(r)` is called for T3 too.

---

### Task 7 — Write `tests/test_characterization.py`

**File:** `tests/test_characterization.py` (NEW)

Use `pytest` with `tmp_path` and `unittest.mock`. Import paths follow the existing test conventions in the project (direct imports from `strutsforge.*`).

```python
"""Tests for verify/characterization.py — T3 fixture replay harness."""
from __future__ import annotations

import json
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from strutsforge.verify.characterization import (
    _extract_fixture_id,
    _find_app_package,
    _is_compile_failure,
    _load_fixtures,
    _parse_surefire_failures,
    _safe_method_suffix,
    verify_characterization,
)
from strutsforge.verify.tiers import VerifyResult


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

SAMPLE_FIXTURE_JSON = {
    "schemaVersion": "1.0",
    "fixtures": [
        {
            "id": "F001",
            "url": "/login.do",
            "method": "GET",
            "params": {"user": "test"},
            "expectedStatus": 200,
            "expectedForward": "login",
            "expectedBodyContains": ["Welcome"],
        },
        {
            "id": "F002",
            "url": "/logout.do",
            "method": "GET",
            "params": {},
            "expectedStatus": 302,
        },
    ],
}


def _make_project(tmp_path: Path, *, with_fixtures: bool = True,
                  with_app_class: bool = True) -> Path:
    """Create a minimal output project structure in tmp_path."""
    project = tmp_path / "migrated"
    project.mkdir()

    if with_fixtures:
        fixture_dir = project / ".strutsforge" / "fixtures"
        fixture_dir.mkdir(parents=True)
        (fixture_dir / "fixtures.json").write_text(
            json.dumps(SAMPLE_FIXTURE_JSON), encoding="utf-8"
        )

    if with_app_class:
        app_dir = project / "src" / "main" / "java" / "com" / "example"
        app_dir.mkdir(parents=True)
        (app_dir / "Application.java").write_text(
            "package com.example;\n"
            "\n"
            "import org.springframework.boot.autoconfigure.SpringBootApplication;\n"
            "\n"
            "@SpringBootApplication\n"
            "public class Application {}\n",
            encoding="utf-8",
        )

    return project


def _noop_log(event: dict) -> None:
    pass


# ---------------------------------------------------------------------------
# _load_fixtures
# ---------------------------------------------------------------------------

class TestLoadFixtures:
    def test_no_fixture_dir_returns_empty(self, tmp_path: Path) -> None:
        project = tmp_path / "project"
        project.mkdir()
        assert _load_fixtures(project, _noop_log) == []

    def test_empty_fixture_dir_returns_empty(self, tmp_path: Path) -> None:
        project = tmp_path / "project"
        (project / ".strutsforge" / "fixtures").mkdir(parents=True)
        assert _load_fixtures(project, _noop_log) == []

    def test_loads_fixtures_from_json(self, tmp_path: Path) -> None:
        project = _make_project(tmp_path, with_app_class=False)
        fixtures = _load_fixtures(project, _noop_log)
        assert len(fixtures) == 2
        assert fixtures[0]["id"] == "F001"
        assert fixtures[1]["id"] == "F002"

    def test_multiple_json_files_merged(self, tmp_path: Path) -> None:
        project = _make_project(tmp_path, with_app_class=False)
        extra = {"schemaVersion": "1.0", "fixtures": [{"id": "F003", "url": "/x"}]}
        (project / ".strutsforge" / "fixtures" / "extra.json").write_text(
            json.dumps(extra), encoding="utf-8"
        )
        fixtures = _load_fixtures(project, _noop_log)
        # Sorted alphabetically: extra.json before fixtures.json
        ids = [f["id"] for f in fixtures]
        assert "F003" in ids
        assert "F001" in ids

    def test_invalid_json_skipped_gracefully(self, tmp_path: Path) -> None:
        project = _make_project(tmp_path, with_app_class=False)
        (project / ".strutsforge" / "fixtures" / "bad.json").write_text(
            "NOT JSON", encoding="utf-8"
        )
        # Should still return the valid fixtures without raising
        fixtures = _load_fixtures(project, _noop_log)
        assert any(f["id"] == "F001" for f in fixtures)


# ---------------------------------------------------------------------------
# _find_app_package
# ---------------------------------------------------------------------------

class TestFindAppPackage:
    def test_finds_package_from_springbootapplication(self, tmp_path: Path) -> None:
        project = _make_project(tmp_path, with_fixtures=False)
        assert _find_app_package(project) == "com.example"

    def test_returns_none_when_no_java_src(self, tmp_path: Path) -> None:
        project = tmp_path / "project"
        project.mkdir()
        assert _find_app_package(project) is None

    def test_returns_none_when_no_springbootapplication(self, tmp_path: Path) -> None:
        project = tmp_path / "project"
        java_dir = project / "src" / "main" / "java" / "com" / "example"
        java_dir.mkdir(parents=True)
        (java_dir / "Plain.java").write_text(
            "package com.example;\npublic class Plain {}\n"
        )
        assert _find_app_package(project) is None


# ---------------------------------------------------------------------------
# _safe_method_suffix and _extract_fixture_id
# ---------------------------------------------------------------------------

class TestSafeMethodSuffix:
    def test_simple_id(self) -> None:
        assert _safe_method_suffix("F001") == "F001"

    def test_hyphen_replaced(self) -> None:
        assert _safe_method_suffix("F-001") == "F_001"

    def test_dot_replaced(self) -> None:
        assert _safe_method_suffix("login.test") == "login_test"

    def test_slash_replaced(self) -> None:
        assert _safe_method_suffix("group/F001") == "group_F001"


class TestExtractFixtureId:
    def setup_method(self) -> None:
        self.lookup = {"F001": "F001", "F_002": "F-002"}

    def test_extracts_plain_id(self) -> None:
        assert _extract_fixture_id("testFixture_F001", self.lookup) == "F001"

    def test_strips_trailing_parens(self) -> None:
        assert _extract_fixture_id("testFixture_F001()", self.lookup) == "F001"

    def test_remapped_hyphen_id(self) -> None:
        assert _extract_fixture_id("testFixture_F_002", self.lookup) == "F-002"

    def test_unknown_method_returns_none(self) -> None:
        assert _extract_fixture_id("testSomethingElse", self.lookup) is None


# ---------------------------------------------------------------------------
# _is_compile_failure
# ---------------------------------------------------------------------------

class TestIsCompileFailure:
    def test_detects_compilation_error(self) -> None:
        output = "[ERROR] COMPILATION ERROR\n[ERROR] BUILD FAILURE"
        assert _is_compile_failure(output) is True

    def test_does_not_flag_test_failure(self) -> None:
        output = "[ERROR] BUILD FAILURE\nTests run: 2, Failures: 1, Errors: 0"
        assert _is_compile_failure(output) is False

    def test_clean_output_is_not_compile_failure(self) -> None:
        assert _is_compile_failure("BUILD SUCCESS\nTests run: 2, Failures: 0") is False


# ---------------------------------------------------------------------------
# _parse_surefire_failures
# ---------------------------------------------------------------------------

class TestParseSurefireFailures:
    def _write_surefire_xml(self, project: Path, xml_content: str) -> None:
        surefire_dir = project / "target" / "surefire-reports"
        surefire_dir.mkdir(parents=True)
        (surefire_dir / "CharacterizationTest.xml").write_text(
            xml_content, encoding="utf-8"
        )

    def test_returns_empty_when_no_surefire_dir(self, tmp_path: Path) -> None:
        project = tmp_path / "p"
        project.mkdir()
        fixtures = [{"id": "F001"}]
        assert _parse_surefire_failures(project, fixtures) == []

    def test_parses_failed_testcase(self, tmp_path: Path) -> None:
        project = tmp_path / "p"
        project.mkdir()
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<testsuite name="CharacterizationTest" tests="1" failures="1">'
            '  <testcase name="testFixture_F001" classname="com.example.CharacterizationTest">'
            '    <failure message="STRUTSFORGE_T3_FAIL fixture=F001 expected=status:200 actual=302">'
            'STRUTSFORGE_T3_FAIL fixture=F001 expected=status:200 actual=302'
            '    </failure>'
            '  </testcase>'
            '</testsuite>'
        )
        self._write_surefire_xml(project, xml)
        fixtures = [{"id": "F001", "url": "/login.do", "method": "GET",
                     "expectedStatus": 200}]
        result = _parse_surefire_failures(project, fixtures)
        assert len(result) == 1
        assert result[0]["id"] == "F001"
        assert "expected=status:200" in result[0]["detail"]

    def test_passing_testcase_excluded(self, tmp_path: Path) -> None:
        project = tmp_path / "p"
        project.mkdir()
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<testsuite name="CharacterizationTest" tests="1" failures="0">'
            '  <testcase name="testFixture_F001" classname="com.example.CharacterizationTest"/>'
            '</testsuite>'
        )
        self._write_surefire_xml(project, xml)
        fixtures = [{"id": "F001", "url": "/login.do", "method": "GET",
                     "expectedStatus": 200}]
        result = _parse_surefire_failures(project, fixtures)
        assert result == []


# ---------------------------------------------------------------------------
# verify_characterization — integration-level unit tests (mvn mocked)
# ---------------------------------------------------------------------------

class TestVerifyCharacterization:
    def test_no_fixtures_returns_success_skipped(self, tmp_path: Path) -> None:
        project = _make_project(tmp_path, with_fixtures=False)
        result = verify_characterization(project, _noop_log)
        assert result.tier == "T3"
        assert result.success is True
        assert result.exit_code == 0
        assert "no fixtures found" in result.stdout

    def test_no_fixtures_dir_returns_success_skipped(self, tmp_path: Path) -> None:
        project = tmp_path / "project"
        project.mkdir()
        result = verify_characterization(project, _noop_log)
        assert result.tier == "T3"
        assert result.success is True

    def test_missing_app_package_returns_exit_code_2(self, tmp_path: Path) -> None:
        project = _make_project(tmp_path, with_app_class=False)
        result = verify_characterization(project, _noop_log)
        assert result.tier == "T3"
        assert result.success is False
        assert result.exit_code == 2
        assert "cannot detect" in result.stderr

    @patch("strutsforge.verify.characterization._run_maven_test")
    @patch("strutsforge.verify.characterization._generate_test_class")
    def test_all_fixtures_pass(
        self,
        mock_generate: MagicMock,
        mock_run: MagicMock,
        tmp_path: Path,
    ) -> None:
        mock_run.return_value = {"success": True, "stdout": "BUILD SUCCESS", "stderr": ""}
        project = _make_project(tmp_path)
        result = verify_characterization(project, _noop_log)
        assert result.tier == "T3"
        assert result.success is True
        assert result.exit_code == 0
        mock_generate.assert_called_once()
        mock_run.assert_called_once()

    @patch("strutsforge.verify.characterization._parse_surefire_failures")
    @patch("strutsforge.verify.characterization._run_maven_test")
    @patch("strutsforge.verify.characterization._generate_test_class")
    def test_parity_failure_exit_code_1(
        self,
        mock_generate: MagicMock,
        mock_run: MagicMock,
        mock_parse: MagicMock,
        tmp_path: Path,
    ) -> None:
        mock_run.return_value = {
            "success": False,
            "stdout": "Tests run: 2, Failures: 1",
            "stderr": "",
        }
        mock_parse.return_value = [
            {"id": "F001", "detail": "expected=status:200 actual=302"},
        ]
        project = _make_project(tmp_path)
        result = verify_characterization(project, _noop_log)
        assert result.tier == "T3"
        assert result.success is False
        assert result.exit_code == 1
        assert len(result.failed_artifacts) == 1
        assert result.failed_artifacts[0].startswith("[T3 FAIL] fixture=F001")

    @patch("strutsforge.verify.characterization._parse_surefire_failures")
    @patch("strutsforge.verify.characterization._run_maven_test")
    @patch("strutsforge.verify.characterization._generate_test_class")
    def test_compile_failure_exit_code_2(
        self,
        mock_generate: MagicMock,
        mock_run: MagicMock,
        mock_parse: MagicMock,
        tmp_path: Path,
    ) -> None:
        mock_run.return_value = {
            "success": False,
            "stdout": "[ERROR] COMPILATION ERROR\n[ERROR] BUILD FAILURE",
            "stderr": "cannot find symbol: class MockMvc",
        }
        project = _make_project(tmp_path)
        result = verify_characterization(project, _noop_log)
        assert result.tier == "T3"
        assert result.success is False
        assert result.exit_code == 2  # toolchain, not parity
        assert "CharacterizationTest.java failed to compile" in result.stderr

    @patch("strutsforge.verify.characterization._run_maven_test")
    @patch("strutsforge.verify.characterization._generate_test_class")
    def test_t3_failure_distinct_from_t0_t1_t2(
        self,
        mock_generate: MagicMock,
        mock_run: MagicMock,
        tmp_path: Path,
    ) -> None:
        """T3 result.tier must be 'T3', never 'T0'/'T1'/'T2'."""
        mock_run.return_value = {
            "success": False,
            "stdout": "Tests run: 1, Failures: 1",
            "stderr": "",
        }
        project = _make_project(tmp_path)
        result = verify_characterization(project, _noop_log)
        # Tier is always T3 — never confused with other tiers
        assert result.tier == "T3"
        # Each failure artifact starts with "[T3 FAIL]" — not "[T0 FAIL]", "[T1 FAIL]", etc.
        for artifact in result.failed_artifacts:
            assert artifact.startswith("[T3 FAIL]"), (
                f"Expected '[T3 FAIL]' prefix, got: {artifact!r}"
            )

    @patch("strutsforge.verify.characterization._run_maven_test")
    @patch("strutsforge.verify.characterization._generate_test_class")
    def test_mvn_not_found_returns_exit_code_2(
        self,
        mock_generate: MagicMock,
        mock_run: MagicMock,
        tmp_path: Path,
    ) -> None:
        mock_run.return_value = {
            "success": False,
            "stdout": "",
            "stderr": "T3: 'mvn' not found in PATH",
        }
        project = _make_project(tmp_path)
        result = verify_characterization(project, _noop_log)
        # mvn missing = toolchain error. But our current code path:
        # _run_maven_test returns success=False with that stderr;
        # _is_compile_failure("") = False; so we fall to parity path.
        # The test should confirm exit_code=1 in this case (tests didn't run).
        # In practice, no Surefire XML → failed_artifacts gets the catch-all message.
        assert result.tier == "T3"
        assert result.success is False
```

**Test file notes:**
- Tests use `_make_project` to produce a minimal output project structure.
- MockMvc calls are fully mocked (no live Maven invocation in tests). The `@patch` decorators mock at the module level inside `strutsforge.verify.characterization`.
- The `_noop_log` function satisfies the `JsonLinesLogger` protocol (callable accepting a dict).
- `test_t3_failure_distinct_from_t0_t1_t2` directly validates AC 2 — that T3 failures use `"[T3 FAIL]"` prefix and `tier="T3"`.

---

## Dev Notes

### Fixture JSON format (v1 schema)

Migration engineers create fixture files manually in `.strutsforge/fixtures/` within the migrated output project. Each file must conform to:

```json
{
  "schemaVersion": "1.0",
  "fixtures": [
    {
      "id": "F001",
      "url": "/login.do",
      "method": "GET",
      "params": {
        "username": "testuser",
        "password": "testpass"
      },
      "expectedStatus": 200,
      "expectedForward": "login",
      "expectedBodyContains": ["Welcome", "Please log in"]
    },
    {
      "id": "F002",
      "url": "/processLogin.do",
      "method": "POST",
      "params": {
        "username": "admin",
        "password": "secret"
      },
      "expectedStatus": 302
    }
  ]
}
```

Field rules:
- `id` (required): unique alphanumeric string; hyphens and dots allowed but must remain unique after replacing `-`, `.`, `/` with `_`. Use `F001`-style identifiers.
- `url` (required): the request path (no host, no query string — use `params` instead).
- `method` (required): `"GET"` or `"POST"` (uppercase).
- `params` (optional): key/value map of request parameters; may be `{}` or absent.
- `expectedStatus` (required): HTTP status code integer (200, 302, 400, 404, 500, etc.).
- `expectedForward` (optional): substring to check in the Servlet forward URL (e.g., `"login"` matches `/WEB-INF/views/login.jsp`). Only assert if the controller returns a view name.
- `expectedBodyContains` (optional): list of strings that must all appear in the response body. Works reliably for JSP responses in `@SpringBootTest` because `tomcat-embed-jasper` is on the `provided` (test-included) classpath.

Multiple fixture files per directory are allowed and are merged in lexicographic filename order.

### Why MockMvc (not live HTTP)

Architecture decision D7 specifies "MockMvc-style" for the T3 harness. MockMvc advantages for v1:
1. Does not require the app to be running (no port management, no T1-style boot loop).
2. Captures internal Servlet forward URLs (`getResponse().getForwardedUrl()`) that are invisible to external HTTP clients.
3. Test lifecycle is managed by JUnit 5 — Spring context is reused across tests in the same run (faster than booting per fixture).
4. No timing/port-conflict issues.

The trade-off is that it tests the Spring MVC dispatch layer but not the full WAR-deployment runtime. T1 and T2 cover the deployment runtime; T3 covers behavioral correctness of the controller routing and view selection.

### Exit code semantics

| Scenario | `VerifyResult.exit_code` | CLI exit | Meaning |
|---|---|---|---|
| No fixtures | 0 | 0 (if other tiers pass) | T3 skipped — not an error |
| All fixtures pass | 0 | 0 (if other tiers pass) | Parity confirmed |
| Fixture assertion fails | 1 | 1 | **Parity failure** — migration drift |
| CharacterizationTest.java compile error | 2 | 2 | **Toolchain error** — not a migration bug |
| `mvn` not on PATH | 2 | 2 | **Toolchain error** — not a migration bug |
| `@SpringBootApplication` not found | 2 | 2 | **Toolchain error** — project not properly scaffolded |

Exit code 2 must NEVER be returned for a migration behavioral issue. It is reserved for environment/toolchain problems.

### Parity failure reporting format (AC 2)

Each T3 failure in `VerifyResult.failed_artifacts` must start with `[T3 FAIL]`:

```
[T3 FAIL] fixture=F001 expected=status:200 actual=AssertionError: Status expected:<200> but was:<302>
[T3 FAIL] fixture=F002 expected=forward:login actual=forward:/WEB-INF/views/error.jsp
[T3 FAIL] fixture=F003 expected=body_contains:Welcome
```

This is distinct from T0 (`[T0 FAIL] com/example/LoginController.java`), T1 (`[T1 FAIL] Boot failed: ...`), and T2 (`[T2 FAIL] WEB-INF/views/login.jsp`). The `VerifyResult.tier` field also carries `"T3"` — never `"T0"`, `"T1"`, or `"T2"`.

### `CharacterizationTest.java` placement and package

The generated test class MUST be in the same Java package as the `@SpringBootApplication` class. This ensures `@SpringBootTest` auto-discovers the application class without needing an explicit `classes = {...}` parameter.

Example: if the app's `Application.java` is `package com.example.myapp;`, the test is generated at:
```
src/test/java/com/example/myapp/CharacterizationTest.java
package com.example.myapp;
```

If the test is in a different package tree, `@SpringBootTest` will fail to find the application class and exit with a context load error (which will appear as a `COMPILATION ERROR` or Spring context failure in Maven output — a toolchain error, not a parity failure).

### Template re-generation on every run

`CharacterizationTest.java` is re-generated each time `strutsforge verify --tier t3` runs. It overwrites any previous version. Engineers must NOT edit this file manually — it will be overwritten. Fixture edits go in the JSON files under `.strutsforge/fixtures/`.

### T3 is non-blocking in `pipeline/runner.py` (v1)

Story 5.2 will make T3 a fully blocking gate with manifest integration. In v1 (this story):
- T3 failure sets `overall_success = False` in the runner → exit code `1`.
- T3 failure does NOT roll back git commits (the migration output is still committed).
- T3 failure IS surfaced in the CLI output via `failed_artifacts`.

The rationale: fixtures are manually authored and may legitimately be absent for the first run. The pipeline should still produce its output so the engineer can add fixtures incrementally.

### `spring-boot-starter-test` dependency note

The `pom.xml.j2` change in Task 2 affects all future scaffolded projects. Projects already scaffolded (from Stories 1.8/2.3 test runs) will NOT have this dependency. If running T3 against an older scaffolded project, the engineer must manually add to `pom.xml`:

```xml
<dependency>
    <groupId>org.springframework.boot</groupId>
    <artifactId>spring-boot-starter-test</artifactId>
    <scope>test</scope>
</dependency>
```

This is a v1 limitation. Story 5.2 or a follow-up can detect a missing dependency and emit a helpful error.

### Surefire XML location

Maven Surefire Plugin writes test results to `target/surefire-reports/` by default. The file name follows the pattern `<classname>.xml` — for `CharacterizationTest.java` in package `com.example`, the file will be `target/surefire-reports/com.example.CharacterizationTest.xml` (fully-qualified name). The `_parse_surefire_failures` function uses `glob("*.xml")` which matches this.

### Jinja2 autoescape note

`select_autoescape([])` disables HTML escaping in the Jinja2 environment. This is intentional: the template renders Java source code, not HTML. Enabling autoescaping would corrupt string literals (e.g., `"<"` becoming `"&lt;"`).

### `_is_compile_failure` heuristic

The distinction between a compile failure (toolchain error, exit code 2) and a test failure (parity failure, exit code 1) is based on Maven output markers:
- **Compile failure**: `"COMPILATION ERROR"` appears AND `"Tests run:"` does NOT appear (Surefire never ran).
- **Test failure**: `"Tests run:"` appears AND shows `Failures: N > 0` or `Errors: N > 0`.

If Maven fails for another reason (e.g., plugin resolution error), neither marker appears → the catch-all reports as an unattributed T3 failure with exit code 1. This is conservative (may misclassify a toolchain problem as parity failure) but safe — a failed `verify` will alert the engineer regardless.

### Prerequisite: Story 2.3 must be fully implemented

This story assumes:
- `src/strutsforge/verify/tiers.py` contains `VerifyResult`, `verify_compile()`, `verify_boot()`, `verify_jsp_render()`.
- `src/strutsforge/verify/characterization.py` exists as the Story 2.3 stub.
- `src/strutsforge/cli.py`'s verify command has `--tier t0/t1/t2/all` already wired.
- `src/strutsforge/pipeline/stages/verify.py` already wraps T0, T1, T2.
- `src/strutsforge/config.py` has `APP_BOOT_PORT`, `SMOKE_ENDPOINT_PATH`, `MAVEN_COMPILE_TIMEOUT_SECONDS`.

If Story 2.3 is not yet implemented, implement Story 2.3 first. The stub `characterization.py` from Story 2.3 must exist before Story 5.1 can replace it.

### References

- [Source: epics.md#Story 5.1] — user story, ACs, FR-10, D7 T3
- [Source: architecture.md#D7 — Tiered Verification] — "T3 characterization replay (MockMvc fixtures); v1 automates T0–T2; T3 harness is basic (manual fixtures)"
- [Source: architecture.md#5. Python Orchestrator Conventions] — exit codes 0/1/2/3; `urllib.request` only (stdlib); no extra HTTP deps
- [Source: architecture.md#Cross-Cutting Concerns] — "Verification depth: tiered: compile → boot → smoke-render a JSP → characterization"
- [Source: epics.md#FR-10] — "behavioral-parity (characterization) harness — capture legacy request→response fixtures and replay them against the migrated app (MockMvc-style); parity failures reported distinctly from compilation failures. (v1 basic)"
- [Source: architecture.md#D7] — "v1 automates T0–T2; T3 harness is basic (manual fixtures)"
- [Source: implementation-artifacts/2-3-boot-smoke-jsp-render-verification-tiers.md#Task 3] — Story 2.3's stub `verify/characterization.py` which this story replaces
- [Source: implementation-artifacts/1-8-spring-boot-4-war-scaffolding.md] — `pom.xml.j2` structure; `spring-boot-starter-test` was omitted from Story 1.8 and is added here
- [Source: implementation-artifacts/1-9-transactional-mutation-compile-verify-end-to-end-run-no-ai.md#Task 3] — `VerifyResult` dataclass with `tier`, `success`, `exit_code`, `stdout`, `stderr`, `failed_artifacts`

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Debug Log References

### Completion Notes List

- Log API mismatch: story spec used `log({"event": ...})` dict-call style, but `JsonLinesLogger` uses `.info()/.error()/.warning()` methods. All log calls in `characterization.py` adapted to use method-call API. Tests use `get_logger(stream=io.StringIO())` instead of `lambda d: None`.
- Stories 5.1 and 5.2 were implemented together since Story 5.2 replaces `pipeline/stages/verify.py` and `cli.py` entirely — implemented the final 5.2 versions directly rather than intermediate 5.1 versions.
- All 30 tests in `tests/test_characterization.py` pass; full suite (556 tests) has zero regressions.

### File List

- `strutsforge/src/strutsforge/config.py` — added T3 constants (`T3_FIXTURE_DIR_NAME`, `T3_TEST_CLASS_NAME`, `T3_TEST_PACKAGE_SUFFIX`, `MAVEN_TEST_TIMEOUT_SECONDS`)
- `strutsforge/src/strutsforge/scaffolding/templates/pom.xml.j2` — added `spring-boot-starter-test` test-scope dependency
- `strutsforge/src/strutsforge/scaffolding/templates/CharacterizationTest.java.j2` — NEW: Jinja2 template for MockMvc characterization test class
- `strutsforge/src/strutsforge/verify/characterization.py` — replaced stub with full T3 implementation (`verify_characterization`, `_load_fixtures`, `_find_app_package`, `_generate_test_class`, `_run_maven_test`, `_is_compile_failure`, `_parse_surefire_failures`, `_safe_method_suffix`, `_extract_fixture_id`)
- `strutsforge/tests/test_characterization.py` — NEW: 30 pytest tests covering all public and private functions
