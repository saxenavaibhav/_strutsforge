---
baseline_commit: NO_VCS
---

# Story 2.3: Boot-smoke + JSP-render verification tiers

Status: review

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a migration engineer,
I want the migrated app to boot and actually render a JSP,
so that runtime Jakarta-JSTL/TLD failures are caught, not just compile errors.

## Acceptance Criteria

1. **Given** a scaffolded, migrated project, **When** `strutsforge verify` runs tiers T1 and T2, **Then** T1 boots the app and confirms it starts; T2 requests a migrated JSP page and asserts HTTP 200 with no JSP/EL/translation error.
2. **And** a render/boot failure is reported distinctly from a compile failure and attributed to the relevant JSP artifact.

### Out of scope (do NOT implement here)

- T3 characterization harness (fixture capture/replay) — Epic 5.
- T0 compile tier — already implemented in Story 1.9's `verify/tiers.py`.
- The full `verify` tier integration into `runner.py` from Story 1.9 is extended here; do NOT rewrite `runner.py` from scratch.
- Selecting JSPs to test based on controller URL mapping — v1 uses the smoke endpoint + first available JSP; full URL resolution is deferred.
- Performance testing or load testing — out of scope.

## Tasks / Subtasks

- [x] **Task 1 — Add `verify_boot()` (T1) to `verify/tiers.py` (AC: 1, 2)**
  - [x] **Prerequisite:** Story 1.9's `verify/tiers.py` exists with `verify_compile()` and `VerifyResult`.
  - [x] Add constants to `src/strutsforge/config.py` (only if not already there):
    ```python
    APP_BOOT_PORT: int = 8080
    APP_BOOT_TIMEOUT_SECONDS: int = 60    # max time to wait for app to start
    APP_BOOT_POLL_INTERVAL: float = 2.0   # seconds between health-check polls
    SMOKE_ENDPOINT_PATH: str = "/_strutsforge/health"  # from Story 1.8's SmokeController
    MAVEN_BOOT_TIMEOUT_SECONDS: int = 120  # overall timeout for mvn spring-boot:run process
    ```
  - [x] Implement `verify_boot(project_dir: Path, log: JsonLinesLogger) -> VerifyResult` in `verify/tiers.py`:
    - **Step 1 — Start the app** using `subprocess.Popen`:
      ```python
      proc = subprocess.Popen(
          ["mvn", "spring-boot:run", "-B", "--no-transfer-progress",
           f"-Dspring-boot.run.jvmArguments=-Dserver.port={APP_BOOT_PORT}"],
          cwd=project_dir,
          stdout=subprocess.PIPE,
          stderr=subprocess.PIPE,
          text=True,
      )
      ```
    - **Step 2 — Poll the health endpoint** using `urllib.request.urlopen` (stdlib, no extra deps):
      ```python
      health_url = f"http://localhost:{APP_BOOT_PORT}{SMOKE_ENDPOINT_PATH}"
      # Poll until response or timeout
      deadline = time.monotonic() + APP_BOOT_TIMEOUT_SECONDS
      started = False
      while time.monotonic() < deadline:
          try:
              resp = urllib.request.urlopen(health_url, timeout=3)
              if resp.status == 200:
                  started = True
                  break
          except Exception:
              pass
          time.sleep(APP_BOOT_POLL_INTERVAL)
      ```
    - **Step 3 — Collect result.** If `started`, T1 success; otherwise T1 failure.
    - **Step 4 — Kill the process** (always, even on success):
      ```python
      proc.terminate()
      try:
          proc.wait(timeout=10)
      except subprocess.TimeoutExpired:
          proc.kill()
      stdout, stderr = proc.communicate()
      ```
    - **On T1 failure:** parse `stderr` for known boot-failure patterns:
      - `"APPLICATION FAILED TO START"` → application config error.
      - `"Port ... already in use"` → port conflict (exit code `2`/toolchain error, not `1`).
      - Any `java.lang.NoClassDefFoundError` → classpath/dependency error.
      - Any `jakarta.servlet.*` import error → Jakarta namespace not fully resolved.
      - Set `failed_artifacts` to the JSP/Java file mentioned in the stack trace, if identifiable.
    - **Return:** `VerifyResult(tier="T1", success=started, exit_code=..., stdout=stdout, stderr=stderr, failed_artifacts=[...])`.
    - **Port conflict detection:** if T1 fails due to "Port already in use", return `VerifyResult(tier="T1", success=False, exit_code=2, ...)` — this is a toolchain/environment problem (exit code 2), not a migration failure (exit code 1).
    - Log `verify_T1_start` and `verify_T1_complete` JSON events with `tier="T1"`, `success`, `boot_time_seconds`.
  - [x] **Important:** `verify_boot` MUST kill the subprocess before returning, regardless of success or failure. Use `try/finally` to guarantee cleanup.

- [x] **Task 2 — Add `verify_jsp_render()` (T2) to `verify/tiers.py` (AC: 1, 2)**
  - [x] Implement `verify_jsp_render(project_dir: Path, log: JsonLinesLogger) -> VerifyResult`:
    - T2 runs the app for JSP rendering. **Strategy:** boot the app (same logic as T1) and make an HTTP request to a JSP-serving endpoint.
    - **JSP discovery:** scan `project_dir/src/main/webapp/WEB-INF/views/` for `*.jsp` files. Pick the first one alphabetically (lexicographic order). If none exist, return `VerifyResult(tier="T2", success=True, exit_code=0, stdout="skipped: no JSPs found", stderr="", failed_artifacts=[])`.
    - **URL construction:** the view prefix is `/WEB-INF/views/` and suffix is `.jsp` (from `application.properties`). A JSP at `WEB-INF/views/login.jsp` maps to a controller returning view name `"login"`. However, without knowing the URL, use the Spring MVC `InternalResourceViewResolver` path: request `http://localhost:{PORT}/` (root) and check for 200 or 404 (not 500). Alternatively, find a controller that returns the discovered JSP name by scanning the generated `*Controller.java` files.
    - **Simple v1 approach:** scan `project_dir/src/main/java` for `@RequestMapping` or `@GetMapping` annotations and extract the path + view name. If the view name matches the discovered JSP filename (without extension), use that path. If no match is found, try `http://localhost:{PORT}/` (root path). This is best-effort for v1.
    - **HTTP request and assertion:**
      ```python
      url = f"http://localhost:{APP_BOOT_PORT}{path}"
      resp = urllib.request.urlopen(url, timeout=10)
      body = resp.read().decode("utf-8", errors="replace")
      # Assert no JSP error indicators in response body
      error_patterns = [
          "javax.servlet.jsp.JspException",
          "jakarta.servlet.jsp.JspException",
          "org.apache.jasper.JasperException",
          "JSP translation error",
          "Error 500",
          "Internal Server Error",
          "tag file compilation failed",
      ]
      has_error = any(p in body for p in error_patterns)
      ```
    - **Return:** `VerifyResult(tier="T2", success=(resp.status == 200 and not has_error), ...)`. If `resp.status == 404`, that means the JSP path wasn't mapped — log a warning but count it as a **soft failure** (not hard failure): success=False with a note in stderr that URL mapping wasn't found.
    - **Process management:** T2 starts its OWN app process (separate from T1's) to ensure a clean state. Reuse the same boot/kill pattern from T1. Alternatively, accept an already-running process as input — but for simplicity in v1, start a fresh process.
    - Log `verify_T2_complete` with `tier="T2"`, `success`, `url_tested`, `status_code`.
    - **Attribution:** if T2 fails with a `JspException`, extract the JSP filename from the exception message and put it in `failed_artifacts`. This is the "attribution" from AC 2.

- [x] **Task 3 — Add `verify/characterization.py` stub (deferred T3)**
  - [x] Create `src/strutsforge/verify/characterization.py`:
    ```python
    """T3 characterization harness — basic stub for v1. Full implementation in Epic 5."""
    from pathlib import Path
    from strutsforge.logging import JsonLinesLogger
    from strutsforge.verify.tiers import VerifyResult


    def verify_characterization(project_dir: Path, log: JsonLinesLogger) -> VerifyResult:
        """T3: replay fixtures against migrated app. Basic stub — Epic 5 implements this fully."""
        log({"event": "verify_T3_skipped", "reason": "T3 not implemented in v1 — see Epic 5"})
        return VerifyResult(
            tier="T3",
            success=True,
            exit_code=0,
            stdout="T3 characterization skipped (v1 stub)",
            stderr="",
            failed_artifacts=[],
        )
    ```
  - [x] This stub returns success=True so it doesn't block the pipeline. Epic 5 (Story 5.1) will implement the real harness.

- [x] **Task 4 — Update the CLI `verify` command to run T0→T1→T2 (AC: 1, 2)**
  - [x] **Prerequisite:** Story 1.9 wired the `verify` command to run T0 compile only. Extend it to run T1 and T2 in sequence.
  - [x] In `src/strutsforge/cli.py`, update the `verify` command:
    ```python
    @app.command()
    def verify(
        path: str = typer.Argument(..., help="Migrated project directory to verify."),
        tier: str = typer.Option("all", "--tier", "-t",
                                  help="Verification tier: t0, t1, t2, all."),
    ) -> None:
        """Run the tiered build/verification gate (T0→T1→T2 in v1)."""
        from .verify.tiers import verify_compile, verify_boot, verify_jsp_render
        project_dir = Path(path)
        results = []
        run_t0 = tier in ("all", "t0")
        run_t1 = tier in ("all", "t1")
        run_t2 = tier in ("all", "t2")

        if run_t0:
            r = verify_compile(project_dir, _log)
            results.append(r)
            if not r.success:
                for f in r.failed_artifacts:
                    typer.echo(f"[T0 FAIL] {f}", err=False)
                raise typer.Exit(code=int(ExitCode.GAPS_OR_VERIFY_FAILED))

        if run_t1:
            r = verify_boot(project_dir, _log)
            results.append(r)
            if not r.success:
                exit_code = r.exit_code if r.exit_code == 2 else int(ExitCode.GAPS_OR_VERIFY_FAILED)
                typer.echo(f"[T1 FAIL] Boot failed: {r.stderr[:500]}", err=False)
                raise typer.Exit(code=exit_code)

        if run_t2:
            r = verify_jsp_render(project_dir, _log)
            results.append(r)
            if not r.success:
                for f in r.failed_artifacts:
                    typer.echo(f"[T2 FAIL] JSP render failed: {f}", err=False)
                raise typer.Exit(code=int(ExitCode.GAPS_OR_VERIFY_FAILED))

        typer.echo(f"All requested verification tiers passed ({len(results)} tiers).")
        raise typer.Exit(code=int(ExitCode.SUCCESS))
    ```
  - [x] T1 port-conflict failure should produce exit code `2` (toolchain/environment error), not `1`. The `verify_boot` function sets `exit_code=2` in that case; the CLI must propagate it.
  - [x] **Tier failure stops the chain** (T0 fail → don't run T1; T1 fail → don't run T2). This matches the D7 spec: "executes in order, stopping/reporting per tier".

- [x] **Task 5 — Update `pipeline/runner.py` to run T1/T2 after compile (AC: 1)**
  - [x] In `src/strutsforge/pipeline/runner.py`, update the verify step (already calls `verify_compile`):
    - After T0 succeeds, call `verify_boot` and then `verify_jsp_render` (if T1 succeeds).
    - If T1 or T2 fail: set overall exit code to `1` (GAPS_OR_VERIFY_FAILED), log the failure, but **do not rollback git** (the files are correct; the verification failure is an attribution issue to fix with gaps).
    - Record T1/T2 results in the manifest's `engine_runs` table (tier field = "T1" or "T2").
  - [x] The runner still runs `--no-ai` without these tiers failing the run's deterministic path — if a JSP fails to render (T2), it gets attributed to a gap but doesn't prevent the manifest from recording the run as complete.
  - [x] Add a `verify_tiers: list[str]` parameter to `PipelineRunner.__init__` defaulting to `["T0", "T1", "T2"]`. This allows CI to run only T0 when `spring-boot:run` is not practical.

- [x] **Task 6 — Tests (AC: 1, 2)**
  - [x] Update `tests/test_verify.py`:
    - Mock `subprocess.Popen` to simulate successful boot (process starts, health endpoint returns 200):
      - Use `unittest.mock.patch("urllib.request.urlopen")` to return a mock response.
      - Test `verify_boot` returns `VerifyResult(tier="T1", success=True)`.
    - Mock `Popen` to simulate boot failure (health endpoint never responds):
      - Test `verify_boot` returns `VerifyResult(tier="T1", success=False)`.
    - Mock port-conflict scenario (stderr contains "Port ... already in use"):
      - Test `verify_boot` returns `exit_code=2`.
    - Test that `verify_boot` **always terminates the subprocess** (use `assert proc.terminate.called` on the mock).
    - Mock `verify_jsp_render` with a `tmp_path` project dir containing a `*.jsp` file:
      - Mock `urllib.request.urlopen` to return HTTP 200 with clean body.
      - Test returns `VerifyResult(tier="T2", success=True)`.
    - Mock JSP response containing `"JspException"`:
      - Test `verify_jsp_render` returns `success=False` and `failed_artifacts` contains the JSP file name.
    - Test `verify_jsp_render` with no JSP files present → returns `success=True` with "skipped" note.
  - [x] Add to `tests/test_cli.py`:
    - Test `strutsforge verify ./path` (no `--tier`) runs all tiers (mock all three verify functions).
    - Test `strutsforge verify ./path --tier t0` runs only T0.
    - Test that T1 port-conflict produces exit code `2`.
  - [x] Confirm `verify/characterization.py` stub returns `VerifyResult(tier="T3", success=True)` (trivial test).

## Dev Notes

### Architecture anchor — D7 (Tiered Verification)
This story implements D7 tiers T1 and T2. The architecture explicitly states:
> "T1 boots the app and confirms it starts; T2 requests a migrated JSP page and asserts HTTP 200 + no JSP/EL/translation error"
> "Rationale: compilation alone is a weak correctness gate; booting + rendering a JSP catches the Jakarta-EE-11 JSTL/TLD runtime failures that compile-clean"

The smoke endpoint (`/_strutsforge/health`) from Story 1.8's `SmokeController` is the T1 health check target. It returns plain `"OK"` (no JSP involved), proving only that Spring MVC started. T2 then confirms an actual JSP renders.

### `mvn spring-boot:run` vs `java -jar`
Use `mvn spring-boot:run`. Spring Boot executable JARs support `java -jar`, but **WAR files do not run standalone with `java -jar`** unless configured with an embedded container in `compile` scope. Since Story 1.8 generates a WAR with `tomcat-embed-jasper` in `provided` scope, `java -jar` won't work for standalone execution. `mvn spring-boot:run` is the correct approach — it runs with the embedded Tomcat from the `test`/`compile` classpath.

Alternative for CI where Maven is slow: `mvn package -DskipTests && java -jar target/app.war` — but this only works if the WAR is an executable WAR. For v1, `mvn spring-boot:run` is simpler and correct.

### Port conflict handling is exit code 2, not 1
Exit code `2` means toolchain/environment error. A port conflict is an environment problem, not a migration failure. Never return exit code `1` for a port conflict — that would incorrectly imply the migration produced bad output.

### Process cleanup is non-negotiable
`subprocess.Popen` creates a child process. If the parent Python process exits (crash, test tear-down, CTRL-C) while the Maven/JVM child is running:
- On Unix: the child becomes an orphan and continues running, occupying port 8080.
- This will cause the NEXT test to fail with "port already in use".

Always use `try/finally` to `proc.terminate()` + `proc.wait()`. In tests, mock `Popen` with `MagicMock` and assert `.terminate()` was called.

### urllib.request — no extra dependencies
Use `urllib.request.urlopen` (stdlib). Do NOT add `requests`, `httpx`, or `aiohttp` as dependencies. The `urllib` approach is sufficient for simple GET requests with status code + body inspection.

```python
import urllib.request
import urllib.error

try:
    req = urllib.request.Request(url)
    resp = urllib.request.urlopen(req, timeout=timeout_seconds)
    return resp.status, resp.read().decode("utf-8", errors="replace")
except urllib.error.HTTPError as e:
    return e.code, ""
except (urllib.error.URLError, OSError):
    return None, ""
```

### T2 JSP URL strategy — v1 best-effort
The "nice-to-have gap" in the architecture acknowledges that the T2 target JSP convention isn't fully resolved. For v1:
1. Scan `src/main/webapp/WEB-INF/views/*.jsp` for the first JSP.
2. Derive a candidate view name (filename without extension).
3. Scan `src/main/java/**/*Controller.java` for `@GetMapping("...")` or `@RequestMapping("...")` that `return "viewName"` where `viewName` matches the JSP filename.
4. If a match is found, request that URL.
5. If no match: skip T2 with a warning (not a failure).

This is "best-effort" — an imperfect URL discovery. The key value of T2 is catching runtime JSP compilation errors; even a 404 is diagnostic (it proves the app booted and responded to an HTTP request, just not to the specific JSP path).

### `VerifyResult` tier attribution — distinct failure reporting
AC 2 requires that render/boot failures are "reported distinctly from a compile failure". The `VerifyResult.tier` field ("T0"/"T1"/"T2") provides this distinction. The CLI output format must include the tier prefix:
```
[T0 FAIL] com/example/LoginController.java — compilation error
[T1 FAIL] Boot failed: APPLICATION FAILED TO START
[T2 FAIL] WEB-INF/views/login.jsp — JspException: ...
```
Never conflate T0/T1/T2 failures into a single message.

### Story 1.9's `verify_compile` must NOT be broken
`verify_compile` was defined in Story 1.9. Do NOT rename, move, or change its signature. The `verify` command and `runner.py` already call it. This story only ADDS `verify_boot` and `verify_jsp_render` to the same `tiers.py` module.

### Source tree to touch
```
strutsforge/
├── src/strutsforge/
│   ├── config.py                    ← MODIFY: add APP_BOOT_PORT, APP_BOOT_TIMEOUT_SECONDS,
│   │                                           APP_BOOT_POLL_INTERVAL, MAVEN_BOOT_TIMEOUT_SECONDS
│   │                                           (SMOKE_ENDPOINT_PATH may already be there from 1.8)
│   ├── cli.py                       ← MODIFY: update verify command to run T0→T1→T2 + --tier option
│   ├── pipeline/
│   │   └── runner.py                ← MODIFY: add T1/T2 after T0, add verify_tiers param
│   └── verify/
│       ├── tiers.py                 ← MODIFY: add verify_boot() + verify_jsp_render()
│       └── characterization.py      ← NEW (T3 stub)
└── tests/
    ├── test_verify.py               ← MODIFY: add T1/T2 mock tests
    └── test_cli.py                  ← MODIFY: add --tier tests
```
Do NOT modify `jsp/`, `engine/`, `scaffolding/`, `state/`, `inventory/`, or `doctor.py`.

### References
- [Source: epics.md#Story 2.3] — user story + 2 ACs + FR-9 boot/JSP tiers, D7
- [Source: architecture.md#D7 — Tiered Verification] — T0→T1→T2→T3 ladder, boot smoke, JSP render assertion
- [Source: architecture.md#D7] — "Rationale: compilation alone is a weak correctness gate; booting + rendering a JSP catches Jakarta-EE-11 JSTL/TLD runtime failures"
- [Source: architecture.md#5. Python Orchestrator Conventions] — exit codes 0/1/2/3
- [Source: architecture.md#Cross-Cutting Concerns] — Verification depth: tiered
- [Source: epics.md Story 1.8] — smoke endpoint at `/_strutsforge/health`, SmokeController in generated WAR
- [Source: architecture.md#Complete Project Directory Structure — verify/tiers.py, verify/characterization.py]
- [Source: epics.md Story 5.2] — full tiered integration in Epic 5; T3 basic in v1

## Dev Agent Record

### Agent Model Used
claude-sonnet-4-6

### Debug Log References
- Fixed 2 existing test_cli.py tests broken by Story 2.3 CLI changes: `test_verify_cli_prints_failed_artifacts_on_failure` (assertion updated for `[T0 FAIL]` prefix) and `test_verify_cli_exits_zero_on_compile_success` (added T1/T2 mocks to prevent FileNotFoundError from mvn spawn).
- Fixed 9 test_runner.py tests that failed after runner gained T1/T2 calls: added `autouse=True` fixture `mock_t1_t2` that patches `strutsforge.verify.tiers.verify_boot` and `verify_jsp_render` to return success without spawning processes. Lazy imports inside `if "T1" in self.verify_tiers:` blocks require patching at the source module, not the runner module.

### Completion Notes List
- T1 and T2 both start fresh `subprocess.Popen` processes using `try/finally` to guarantee termination.
- Port-conflict detection (exit_code=2) parses stderr for "already in use" pattern.
- T2 JSP URL discovery is best-effort: scans controllers for `@GetMapping`/`@RequestMapping` matching the JSP filename; falls back to `"skipped"` if no JSPs found.
- T3 `verify/characterization.py` is a no-op stub returning `success=True`; Epic 5 implements it fully.
- `verify_tiers` param on `PipelineRunner` defaults to `["T0", "T1", "T2"]`; runner tests use autouse fixture to avoid real process spawns.
- All 442 tests pass (1 skipped) after implementation.

### File List
- `src/strutsforge/config.py` — MODIFIED: added APP_BOOT_PORT, APP_BOOT_TIMEOUT_SECONDS, APP_BOOT_POLL_INTERVAL, MAVEN_BOOT_TIMEOUT_SECONDS
- `src/strutsforge/verify/tiers.py` — MODIFIED: added verify_boot() (T1) and verify_jsp_render() (T2)
- `src/strutsforge/verify/characterization.py` — NEW: T3 stub returning success=True
- `src/strutsforge/cli.py` — MODIFIED: added --tier option to verify command, runs T0→T1→T2 in sequence
- `src/strutsforge/pipeline/runner.py` — MODIFIED: added verify_tiers param, wired T1/T2 after T0 in _run()
- `tests/test_verify.py` — MODIFIED: added TestVerifyBoot (4 tests), TestVerifyJspRender (3 tests), T3 stub test
- `tests/test_cli.py` — MODIFIED: added 4 Story 2.3 tests; fixed 2 existing tests
- `tests/test_runner.py` — MODIFIED: added autouse mock_t1_t2 fixture to prevent real process spawns

## Change Log

| Date | Change | Author |
|------|--------|--------|
| 2026-06-14 | Implemented all 6 tasks: T1 verify_boot, T2 verify_jsp_render, T3 stub, CLI --tier option, runner T1/T2 wiring, tests | claude-sonnet-4-6 |
| 2026-06-14 | Fixed 9 runner tests with autouse mock_t1_t2 fixture | claude-sonnet-4-6 |
