---
baseline_commit: NO_VCS
---

# Story 1.2: Environment preflight (`doctor`)

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a migration engineer,
I want `strutsforge doctor` to verify my toolchain,
so that runs fail fast with a clear message instead of deep in a subprocess.

## Acceptance Criteria

1. **Given** a machine that may lack required tools, **When** I run `strutsforge doctor`, **Then** it checks JDK 21, Maven, git, and the Python runtime and reports each as **present/absent with detected versions** (printed to stdout).
2. **And** it exits `0` when **all** required tools are present.
3. **And** it exits `2` (`TOOLCHAIN_ERROR`) when **any** required tool is missing, naming every missing tool in the output.

### Out of scope (do NOT implement here)

- No tiered verification (T0 compile / T1 boot / T2 JSP render) — those belong to Story 1.9 / verify command.
- No version-pinning config (`config.py`) — that lands in Story 1.5 alongside the Maven engine adapter. For this story, doctor only checks **presence** and **detected version** of each tool; it does NOT validate against a pinned version map.
- No auto-fix or install guidance beyond naming the missing tool.
- No changes to the recipe module (`strutsforge-recipes/`).

## Tasks / Subtasks

- [x] **Task 1 — Create `src/strutsforge/doctor.py` with the four tool checks (AC: 1, 2, 3)**
  - [x] Define a `ToolResult` dataclass (or pydantic model) with fields: `name: str`, `present: bool`, `version: str | None`, `detail: str | None` — `detail` carries extra context (e.g., "not found on PATH") when `present=False`.
  - [x] Implement `check_java() -> ToolResult`:
    - Use `shutil.which("java")` first; if `None`, return absent immediately.
    - **Critical gotcha:** `java -version` writes to **stderr**, not stdout. Capture both with `subprocess.run(["java", "-version"], capture_output=True, text=True, timeout=10)` and read from `result.stderr`.
    - Parse the first line for the version string: e.g. `openjdk version "21.0.8" 2024-10-15` → extract `21.0.8`.
    - Version must have major component `>= 21`; if an older Java is found, mark as present but note `version_ok=False` with the actual version in the output. (Exit 2 only for completely missing tools in v1 per ACs; version mismatch is reported as a warning but noted — see Dev Notes for the recommended approach.)
    - Handle `subprocess.TimeoutExpired` and `OSError` gracefully — return absent with detail.
  - [x] Implement `check_maven() -> ToolResult`:
    - Use `shutil.which("mvn")` first.
    - If present: `subprocess.run(["mvn", "--version"], capture_output=True, text=True, timeout=10)` — `mvn --version` writes to **stdout**. Parse `Apache Maven 3.x.y` from first line.
    - If absent: return `ToolResult(name="maven", present=False, version=None, detail="not found on PATH")`.
  - [x] Implement `check_git() -> ToolResult`:
    - `shutil.which("git")` then `git --version` (stdout). Parse `git version 2.xx.x`.
    - Same timeout/error handling pattern.
  - [x] Implement `check_python() -> ToolResult`:
    - Python is always present (we are running inside it). Use `sys.version_info` for the version tuple; format as `f"{major}.{minor}.{micro}"`.
    - Always returns `present=True`. Emit the full Python path via `sys.executable` as optional detail.
  - [x] Implement `run_doctor(log: JsonLinesLogger) -> int`:
    - Run all four checks.
    - Print a formatted table to **stdout** — one line per tool: `[OK]    jdk     21.0.8` or `[MISSING] maven  — not found on PATH`. Align columns for readability.
    - Log the same results as a structured JSON event to **stderr** via the injected logger (e.g. `log.info("doctor_result", tools=[...])`) for machine-readable audit.
    - Return `ExitCode.SUCCESS` (0) if all tools are present, `ExitCode.TOOLCHAIN_ERROR` (2) if any is missing.

- [x] **Task 2 — Wire `doctor` command in `cli.py` to the real implementation (AC: 1, 2, 3)**
  - [x] Replace the `_stub("doctor")` call in the `doctor()` Typer command with a call to `run_doctor(_log)`.
  - [x] Use `raise typer.Exit(code=result)` to propagate the integer exit code returned by `run_doctor`.
  - [x] Do NOT change any other command stubs — this story touches only the `doctor` command.
  - [x] Keep the `_stub` helper in place; the other five commands still use it.

- [x] **Task 3 — Tests (AC: 1, 2, 3)**
  - [x] Add `tests/test_doctor.py`. Use `unittest.mock.patch` + `shutil.which` / `subprocess.run` to simulate:
    - All tools present → exit 0; output contains all four tool names + versions.
    - Maven missing (`shutil.which("mvn")` returns `None`) → exit 2; output names `maven`; other tools still reported.
    - Java missing → exit 2; output names `java`.
    - Git missing → exit 2.
    - Multiple tools missing → exit 2; all missing tools named.
  - [x] Test that `java -version` stderr parsing extracts the version correctly (unit test for `check_java` with mocked subprocess).
  - [x] Test that `run_doctor` writes to stdout (not stderr) for the human-readable table, and writes a JSON-lines record to the logger stream (inject a `StringIO`).
  - [x] Integration test via subprocess: `python -m strutsforge doctor` exits with a valid code (0 or 2, not 1 or 3) on the real machine. (This is a smoke test — the real machine may or may not have Maven.)
  - [x] Update `test_cli.py` `test_each_stub_command_exits_zero` to **exclude `doctor`** — it now exits 0 or 2 depending on the real environment, not always 0. (Alternatively, mock the tools; whichever is cleaner.)

## Dev Notes

### Architecture anchor (D7 — Tiered Verification)
The `doctor` preflight is the `-1` tier in D7's tier ladder (architecture.md §D7):
`doctor (env preflight) → T0 compile → T1 boot → T2 JSP render → T3 characterization`.
It verifies the environment that every subsequent tier depends on. Its exit code `2` (`TOOLCHAIN_ERROR`) is the correct exit for this kind of failure per the architecture's fixed exit-code contract (§5 "Python Orchestrator Conventions").

### Java version: treat under-21 as a warning, not a hard missing (recommended behavior)
The AC says "exits `2` when any required tool is missing, naming the missing tool." A Java 17 install is technically **present** but wrong. The v1 recommended behavior: if `java` is on PATH but is `< 21`, emit `[WARN]  jdk     17.0.x  (JDK 21 required)` and **still exit `2`**, because the toolchain is unusable. This aligns with "fail fast with a clear message." Include a `version_ok: bool` field in `ToolResult` and treat `present=True, version_ok=False` as a failure for exit-code purposes.

If in doubt, keep it simple: any `java` that is present but not 21+ counts as a missing/broken tool and exits `2`.

### Exit-code contract — no ambiguity
- `doctor` finds all tools OK → exit `0` (`SUCCESS`)
- `doctor` finds any tool missing or wrong-version → exit `2` (`TOOLCHAIN_ERROR`)
- `doctor` should **never** exit `1` (gaps) or `3` (usage error)
- The exit-code remap in `cli.main()` is for Click usage errors only — `run_doctor` returning `2` is a deliberate `typer.Exit(2)`, which is preserved as-is by `main()` (see Story 1.1 debug log: "deliberate `typer.Exit(2)` is preserved")

### `java -version` goes to stderr — the single most common gotcha
Unlike almost every other CLI tool, `java -version` (and `java --version`) writes its output to **stderr**, not stdout. If you read `result.stdout`, you get an empty string. Always read `result.stderr`. Example:
```
openjdk version "21.0.8" 2024-10-15
OpenJDK Runtime Environment (build 21.0.8+9)
OpenJDK 64-Bit Server VM (build 21.0.8+9, mixed mode, sharing)
```
Version extraction regex: `r'"(\d+\.\d+.*?)"'` on the first line, or split on `"` and take the second token.

### Maven is NOT on PATH on this development machine
From Story 1.1 dev notes: "`mvn`/`gradle` are **not** on PATH." The `check_maven()` function must handle `shutil.which("mvn") is None` cleanly and return absent — this is the expected state on the dev machine. Tests that mock `shutil.which` for Maven absence are exercising the real expected path.

### `run_doctor` stdout format — keep it simple
Print to stdout via `typer.echo()` or `print()` (stdout is appropriate here because this IS the machine-readable/human-readable output of the `doctor` command, not a state log). Format example:
```
StrutsForge doctor — toolchain preflight
  [OK]      jdk     21.0.8
  [MISSING] maven   — not found on PATH
  [OK]      git     2.49.0
  [OK]      python  3.13.11

✗ 1 tool missing. Fix the above before running StrutsForge.
```
Or on success:
```
StrutsForge doctor — toolchain preflight
  [OK]  jdk     21.0.8
  [OK]  maven   3.9.9
  [OK]  git     2.49.0
  [OK]  python  3.13.11

✓ All tools present.
```

The structured log event to stderr (for machine consumption):
```json
{"ts":"...","level":"info","event":"doctor_result","tools":[{"name":"jdk","present":true,"version":"21.0.8"},{"name":"maven","present":false,"version":null,"detail":"not found on PATH"},...]}
```

### File structure — only two files to create/modify

**New file:**
- `strutsforge/src/strutsforge/doctor.py`

**Modified files:**
- `strutsforge/src/strutsforge/cli.py` — replace `_stub("doctor")` with real call
- `strutsforge/tests/test_cli.py` — exclude `doctor` from the "all stubs exit 0" test
- `strutsforge/tests/test_doctor.py` — new test file

Do NOT create `config.py` yet (Story 1.5). Do NOT modify `exit_codes.py`, `logging.py`, or any other existing file beyond what's listed above.

### Subprocess timeouts and error handling
Every subprocess call must specify `timeout=10` (seconds). Wrap in `try/except (subprocess.TimeoutExpired, OSError, FileNotFoundError)` and return a `ToolResult` with `present=False` and a helpful `detail` string. Never let a subprocess exception propagate to the CLI as an unhandled error.

### Testing the `doctor` command via CliRunner
`typer.testing.CliRunner` captures stdout by default. Use it to invoke the `doctor` command with mocked tool checks. To check the JSON log goes to stderr, inject a `StringIO` stream into the logger (the `get_logger(stream=...)` factory in `logging.py` accepts an injectable stream). Alternatively, mock `run_doctor` entirely for the CLI-level test and test `doctor.py` separately.

### What NOT to implement
- No `config.py` or version-pinning comparison (Story 1.5)
- No `--fix` or `--install` flag
- No check for Gradle (only needed in the recipe-module dev workflow, not the user-facing migration tool)
- No color ANSI codes (keep it plain text for CI compatibility, or use `typer.style` only if it doesn't break CI)
- No changes to the recipe module

### Source tree components to touch

```
strutsforge/
├── src/strutsforge/
│   ├── cli.py           ← MODIFY: replace doctor stub with real call
│   └── doctor.py        ← NEW: ToolResult + check_java/maven/git/python + run_doctor
└── tests/
    ├── test_cli.py      ← MODIFY: exclude doctor from "all stubs exit 0" assertion
    └── test_doctor.py   ← NEW: unit + integration tests for doctor
```

### Previous story learnings (Story 1.1)

- **Exit code 2 collision was the key learning in 1.1.** `cli.main()` already handles the remap: deliberate `typer.Exit(2)` from within a command is preserved (not remapped to 3). So `raise typer.Exit(int(ExitCode.TOOLCHAIN_ERROR))` in the `doctor` command will correctly exit `2`. Verified in Story 1.1 completion notes.
- The `JsonLinesLogger` supports an injectable stream via `get_logger(stream=io_obj)` — use this in tests instead of capturing stderr.
- `CliRunner` invokes `app` in-process and bypasses `main()`'s exit-code remap. For exit-code tests, use `subprocess.run([sys.executable, "-m", "strutsforge", "doctor"])` (see `_run_entrypoint` helper in `test_cli.py`).
- `strutsforge.cli._log` is a module-level logger; `doctor.py` should accept the logger as a parameter (`run_doctor(log: JsonLinesLogger) -> int`) rather than creating its own, for testability.

### Testing standards

- **pytest** with `unittest.mock.patch` for subprocess simulation.
- Minimum: 5 mock-based tests covering all pass/fail combinations + stderr JSON output + stdout human table.
- 1 integration smoke test via subprocess (real machine, checks only that exit code is 0 or 2).
- Do NOT use `shutil.which` or real subprocess calls in the mock-based unit tests (they'll fail in CI where tools may be absent).

### References

- [Source: epics.md#Story 1.2: Environment preflight (doctor)] — user story + ACs
- [Source: architecture.md#D7 — Tiered Verification] — doctor = tier -1 (env preflight)
- [Source: architecture.md#Complete Project Directory Structure] — `src/strutsforge/doctor.py` named explicitly
- [Source: architecture.md#5. Python Orchestrator Conventions] — exit codes, JSON-lines logging, stdout reserved for command output
- [Source: implementation-artifacts/1-1-project-cli-skeleton.md#Dev Agent Record] — exit-code 2 collision fix, `typer.Exit(2)` preserved, logger injectable stream
- [Source: implementation-artifacts/1-1-project-cli-skeleton.md#Completion Notes] — mvn not on PATH; `uv` and `java` and `git` confirmed present

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6 (Claude Sonnet 4.6)

### Debug Log References

- No issues encountered. The `java -version` stderr-not-stdout gotcha was the main risk; verified with a dedicated test (`test_check_java_reads_stderr_not_stdout`) and confirmed on the real machine.
- Maven confirmed absent on PATH (as noted in Story 1.1). Doctor detects and reports it correctly; exits 2 on the real dev machine.

### Completion Notes List

- **`doctor.py` created** with `ToolResult` dataclass (`name`, `present`, `version`, `version_ok`, `detail`, computed `.ok` property) and four check functions: `check_java()`, `check_maven()`, `check_git()`, `check_python()`.
- **`check_java`** reads from `subprocess.result.stderr` (not stdout — java -version writes to stderr); parses version with regex `r'"(\d+(?:\.\d+)*)"'`; sets `version_ok=False` for major < 21 (exits 2, not just a warning).
- **`run_doctor`** prints aligned human-readable table to stdout via `print()`; emits `doctor_result` JSON-lines event via injected `JsonLinesLogger`; returns `ExitCode.SUCCESS` (0) or `ExitCode.TOOLCHAIN_ERROR` (2).
- **`cli.py`** updated: `doctor()` command replaced `_stub("doctor")` with `run_doctor(_log)`; `raise typer.Exit(code=result)` propagates exit code correctly through `cli.main()`'s existing remap logic (deliberate `typer.Exit(2)` is preserved as-is per Story 1.1).
- **`test_cli.py`** updated: introduced `STUB_COMMANDS` constant (all subcommands except `doctor`) for the stub-exits-zero test; `SUBCOMMANDS` retained for the help-listing test.
- **`test_doctor.py`** created: 22 hermetic mock-based tests + 1 real-machine integration smoke test. All 32 tests pass.

### File List

- `strutsforge/src/strutsforge/doctor.py` (new)
- `strutsforge/src/strutsforge/cli.py` (modified: added `run_doctor` import, replaced doctor stub)
- `strutsforge/tests/test_doctor.py` (new)
- `strutsforge/tests/test_cli.py` (modified: added `STUB_COMMANDS`, updated `test_each_stub_command_exits_zero`)

## Senior Developer Review (AI)

**Reviewer:** Vaibhav (AI) on 2026-06-13
**Outcome:** Approved — 0 CRITICAL, 0 HIGH issues. 4 issues fixed automatically.

### Findings and Fixes

| Severity | Issue | Fix Applied |
|----------|-------|-------------|
| MEDIUM | Stale `cli.py` module docstring said doctor is "intentionally kept as a stub" — incorrect after Story 1.2 wiring | Docstring updated to accurately describe the doctor command and remaining stubs |
| MEDIUM | `test_doctor_cli_calls_run_doctor_all_ok` created an `all_ok` list that was never used (dead code); also left an unused `ToolResult` import | Removed dead variable and unused import from `test_cli.py` |
| LOW | `FileNotFoundError` caught redundantly alongside `OSError` in all three check functions — `FileNotFoundError` is a subclass of `OSError` | Removed from exception tuples in `check_java`, `check_maven`, `check_git` |
| LOW | Integration `subprocess.run` calls in `test_doctor.py` and `_run_entrypoint` in `test_cli.py` had no `timeout` — CI hang risk | Added `timeout=30` to all integration subprocess calls |

All 50 tests pass after fixes.

## Change Log

| Date       | Change                                                                                       |
|------------|----------------------------------------------------------------------------------------------|
| 2026-06-13 | Story 1.2 implemented: `doctor.py` with `ToolResult` + four tool checks + `run_doctor`; `cli.py` wired to real implementation; 22 unit + 1 integration test in `test_doctor.py`; `test_cli.py` updated to exclude `doctor` from stub test. Status → review. |
| 2026-06-13 | Review fixes: stale "kept as a stub" note removed from `cli.py` docstring; dead `all_ok` variable and unused `ToolResult` import removed from `test_cli.py`; redundant `FileNotFoundError` removed from all three exception tuples in `doctor.py`; `timeout=30` added to all integration subprocess calls. Status → done. |
