---
baseline_commit: NO_VCS
---

# Story 1.9: Transactional mutation + compile-verify + end-to-end `run --no-ai`

Status: review

## Story

As a migration engineer,
I want the whole deterministic pipeline to run end-to-end and be gated by a real build,
so that I get a compiling SB4 WAR with reviewable history and no AI.

## Acceptance Criteria

1. **Given** a Struts 1 app, **When** I run `strutsforge run ./app --no-ai`, **Then** the pipeline executes `inventory → plan → openrewrite-transform → scaffold` on a git working copy, committing per Action-cluster with message `migrate(<cluster>): <artifact> → <target> [auto]`.
2. **And** `strutsforge verify` runs `mvn compile` as the gate; on failure the offending artifacts/gaps are identified and the run exits `1`.
3. **And** no AI call is made and the run completes with a manifest reflecting `auto-migrated` and `pending` artifacts.

### Out of scope (do NOT implement here)

- JSP transform stage (Epic 2), gap report stage (Epic 3), agent-repair stage (Epic 4).
- T1 boot and T2 JSP-render verification tiers (Story 2.3).
- T3 characterization (Epic 5).
- The `report` command full implementation (Epic 3, Story 3.3).
- `run` without `--no-ai` (the AI repair loop is Epic 4).

## Tasks / Subtasks

- [x] **Task 1 — Create `git_ops.py` (AC: 1)**
  - [x] Create `src/strutsforge/git_ops.py` with:
    - `init_if_needed(project_dir: Path, log: JsonLinesLogger) -> None`:
      - Runs `git init` in `project_dir` if no `.git` directory exists.
      - Runs `git add .gitignore` if a `.gitignore` exists (prevent untracked noise).
      - On error, raises `RuntimeError` with a clear message.
    - `stage_all(project_dir: Path) -> None`: runs `git add -A`.
    - `commit_cluster(project_dir: Path, cluster_id: str, artifact: str, target: str, migration_type: str, log: JsonLinesLogger) -> str`:
      - Stage all changes (`git add -A`).
      - Commit with message: `f"migrate({cluster_id}): {artifact} → {target} [{migration_type}]"`.
      - Migration type for this story: always `"auto"`.
      - Returns the commit SHA (`git rev-parse HEAD`).
      - If nothing to commit (working tree clean), return the current HEAD SHA without creating an empty commit.
    - `rollback(project_dir: Path, log: JsonLinesLogger) -> None`:
      - Runs `git checkout -- .` to discard uncommitted changes.
      - Runs `git clean -fd` to remove untracked files (be careful: only within the project dir).
    - `has_uncommitted_changes(project_dir: Path) -> bool`:
      - Runs `git status --porcelain`; returns `True` if output is non-empty.
  - [x] All functions: `capture_output=True, text=True, cwd=project_dir`; raise `RuntimeError` on non-zero exit (not `subprocess.CalledProcessError` — wrap it).

- [x] **Task 2 — Create `pipeline/runner.py` (AC: 1, 3)**
  - [x] Create `src/strutsforge/pipeline/runner.py`:
    - `PipelineRunner` class with `__init__(self, app_root: Path, output_dir: Path | None = None, no_ai: bool = True, log: JsonLinesLogger = None)`.
    - `output_dir` defaults to `{app_root}/../{app_root.name}-migrated` if not provided.
    - `run(self) -> int` — executes stages in order; returns an `ExitCode` int.
    - Stage sequence for v1 (all run with `--no-ai`):
      1. **Doctor preflight:** call `run_doctor(self.log)` — if exit 2, abort.
      2. **Inventory:** call `run_scan(app_root, conn, log)` — populates manifest.
      3. **Plan:** call `run_plan(app_root, conn, log)` — groups clusters.
      4. **Scaffold:** call `run_scaffold(app_root, output_dir, conn, log)` — generates SB4 WAR project.
      5. **OpenRewrite transform:** for each cluster in `ClusterStatus.PENDING`:
         - Locate the recipe JAR via `get_recipe_jar_path()`.
         - Call `run_rewrite(output_dir, recipe_jar, log)`.
         - Call `commit_cluster(output_dir, cluster_id, action_class, "SpringController", "auto", log)`.
         - Update cluster status to `auto-migrated` in manifest.
         - On `MavenResult.success == False`: rollback, set cluster status to `failed`, continue to next cluster (or abort — see Dev Notes).
      6. **Verify (T0 compile):** call `verify_compile(output_dir, log)`.
      7. *(ai-repair skipped when `no_ai=True`)*
    - **Resumable:** before each stage, check manifest state. If inventory already populated, skip scan; if clusters already exist, skip plan; etc. Use a `stage_complete` flag in manifest or check artifact counts.
    - **Exit code:** `0` if compile passes; `1` if compile fails or any cluster failed; `2` for toolchain errors.

- [x] **Task 3 — Create `verify/tiers.py` — T0 compile (AC: 2)**
  - [x] Create `src/strutsforge/verify/__init__.py`.
  - [x] Create `src/strutsforge/verify/tiers.py`:
    - `VerifyResult` dataclass: `tier: str`, `success: bool`, `exit_code: int`, `stdout: str`, `stderr: str`, `failed_artifacts: list[str] = []`.
    - `verify_compile(project_dir: Path, log: JsonLinesLogger) -> VerifyResult`:
      - Runs `["mvn", "compile", "-B", "--no-transfer-progress"]` with `cwd=project_dir`, `timeout=config.MAVEN_COMPILE_TIMEOUT_SECONDS`.
      - On success (exit 0): return `VerifyResult(tier="T0", success=True, ...)`.
      - On failure: parse Maven output for `[ERROR]` lines to extract failing class names; populate `failed_artifacts`.
      - Log `verify_T0_complete` JSON event.
      - This is the same `run_compile` function from `engine/maven.py` (Story 1.5) but wrapped in a `VerifyResult`. Reuse `run_compile` from `engine/maven.py` and wrap the result here.

- [x] **Task 4 — Wire `run` and `verify` commands in `cli.py` (AC: 1, 2, 3)**
  - [x] Replace `_stub("run")` with:
    ```python
    @app.command()
    def run(
        path: str = typer.Argument(..., help="Struts 1 app to migrate."),
        no_ai: bool = typer.Option(False, "--no-ai", help="Skip AI gap-closing; deterministic only."),
        output_dir: Optional[str] = typer.Option(None, "--output-dir", "-o", help="Output project directory."),
    ) -> None:
        """Run the full migration pipeline."""
        from .pipeline.runner import PipelineRunner
        runner = PipelineRunner(
            app_root=Path(path),
            output_dir=Path(output_dir) if output_dir else None,
            no_ai=no_ai,
            log=_log,
        )
        raise typer.Exit(code=runner.run())
    ```
  - [x] Replace `_stub("verify")` with:
    ```python
    @app.command()
    def verify(
        path: str = typer.Argument(..., help="Migrated project directory to verify."),
    ) -> None:
        """Run the tiered build/verification gate (T0 compile in v1)."""
        from .verify.tiers import verify_compile
        result = verify_compile(Path(path), _log)
        if not result.success:
            for f in result.failed_artifacts:
                typer.echo(f"  [FAIL] {f}", err=False)
        raise typer.Exit(code=int(ExitCode.SUCCESS if result.success else ExitCode.GAPS_OR_VERIFY_FAILED))
    ```
  - [x] Update signatures for `run` and `verify` to use required `path: str` (not `Optional[str]`).
  - [x] Keep `_stub` for `scan`, `analyze`, `report` until their stories are complete. Wait — `scan` and `analyze` were already wired in Stories 1.3 and 1.4. Only `report` stays stubbed after this story.

- [x] **Task 5 — Tests (AC: 1, 2, 3)**
  - [x] `tests/test_git_ops.py`:
    - Use `tmp_path` to create a real git repo (run `git init` in tests — this is valid since it's a tmp dir).
    - Test `init_if_needed` creates `.git/`.
    - Test `commit_cluster` produces a commit with the correct message format.
    - Test `has_uncommitted_changes` returns `True` after file modification.
    - Test `rollback` discards uncommitted changes.
    - Test `commit_cluster` on a clean tree returns HEAD SHA without creating empty commit.
  - [x] `tests/test_verify.py`:
    - Mock `subprocess.run` returning exit 0 → `VerifyResult.success == True`.
    - Mock `subprocess.run` returning exit 1 with `[ERROR]` lines → `VerifyResult.success == False`, `failed_artifacts` populated.
  - [x] `tests/test_runner.py`:
    - Mock all stage functions; test that `PipelineRunner.run()` calls them in order.
    - Test that doctor returning `2` aborts the pipeline (no further stages called).
    - Test that `--no-ai` skips the `ai-repair` stage.
    - Test resume: if manifest already shows inventory populated, `run_scan` is NOT called again.
  - [x] `tests/test_cli.py` additions: test `strutsforge run ./app --no-ai` requires the `path` argument; test `strutsforge verify ./path` requires `path`; ensure `report` is still stubbed.
  - [x] Integration test (end-to-end smoke, optional but recommended): use `tests/fixtures/sample-struts1-app/` (create a minimal fixture in this story) and run `strutsforge run --no-ai` via subprocess, assert exit code is 0 or 1 (not 2 or 3).

## Dev Notes

### Architecture anchors
- **D6 (Transactional mutation):** git working copy + commit-per-cluster + rollback on failure. The output project dir is initialized as a git repo (or used as-is if already one). Every cluster migration is a single atomic commit.
- **D9 (Pipeline orchestration):** manifest-driven, idempotent, resumable. Each stage checks manifest before running. The pipeline runner is the central coordinator.
- **D7 T0 (Compile verify):** `mvn compile` is the gate. On failure, the run exits `1` (GAPS_OR_VERIFY_FAILED), not `2` (that would be toolchain missing). Attribution of failures to artifacts comes from parsing Maven's `[ERROR]` output lines.

### Commit message format (architecture §8) — exact string required
```
migrate(<cluster_id>): <artifact> → <target> [auto]
```
Examples:
- `migrate(cluster-login): LoginAction → LoginController [auto]`
- `migrate(cluster-user-reg): UserRegAction → UserRegController [auto]`
The `→` character is U+2192 (right arrow) — use it literally.

### Pipeline resume logic
For each stage, the manifest acts as the checkpoint:
- **Skip inventory** if `count_by_type(conn)` > 0 (manifest already has artifacts).
- **Skip plan** if `list_clusters(conn)` is non-empty.
- **Skip scaffold** if `output_dir/pom.xml` already exists.
- **Skip OpenRewrite** for clusters already in `auto-migrated` or `failed` status.
This is the "idempotent + resumable" guarantee from D9.

### Error handling in cluster loop
For the OpenRewrite transform loop over clusters:
- **On recipe failure (Maven exit non-zero):** call `rollback(output_dir, log)`, set cluster to `ClusterStatus.FAILED`, log the error, and **continue to the next cluster** (don't abort). The overall run still records the failure via exit code `1`.
- **On git commit failure:** log the error, try rollback, set cluster to `ClusterStatus.FAILED`, continue.
- **After all clusters:** if any are `FAILED`, return `ExitCode.GAPS_OR_VERIFY_FAILED` (1) even if compile succeeds.

### Recipe JAR availability
If `get_recipe_jar_path()` returns `None` (JAR not found), the pipeline should:
1. Attempt to build it via `build_recipe_jar()` (runs `./gradlew build` in `strutsforge-recipes/`).
2. If that fails, exit `2` (toolchain error: recipe JAR required).
In CI, the JAR should be pre-built. In dev, `strutsforge run` auto-builds it.

### git clean -fd safety
`git clean -fd` removes **all untracked files** in the directory. Use it only within `output_dir` (the generated project), never in `app_root` (the original source). Always pass `cwd=project_dir` to subprocess.

### `run --no-ai` exit code summary
- `0` = scan + plan + scaffold + transform + compile all succeeded; no failed clusters.
- `1` = compile gate failed, OR some clusters failed transform, OR gaps remain (artifacts still `pending` after all stages).
- `2` = toolchain error (Maven missing, JDK missing, git missing, recipe JAR not buildable).
- `3` = usage error (bad arguments) — handled by `cli.main()`.

### Source tree components to touch
```
strutsforge/
├── src/strutsforge/
│   ├── cli.py                             ← MODIFY: wire run + verify commands
│   ├── git_ops.py                         ← NEW
│   ├── pipeline/
│   │   ├── runner.py                      ← NEW
│   │   └── stages/
│   │       └── verify.py                  ← NEW (thin wrapper calling verify/tiers.py)
│   └── verify/
│       ├── __init__.py                    ← NEW
│       └── tiers.py                       ← NEW
└── tests/
    ├── fixtures/sample-struts1-app/       ← NEW (minimal fixture for e2e smoke test)
    ├── test_git_ops.py                    ← NEW
    ├── test_verify.py                     ← NEW
    ├── test_runner.py                     ← NEW
    └── test_cli.py                        ← MODIFY: run/verify arg tests
```

### Sample fixture app (minimal)
Create `tests/fixtures/sample-struts1-app/` with the bare minimum for a scan to work:
```
sample-struts1-app/
├── WEB-INF/
│   ├── web.xml              (with ActionServlet)
│   └── struts-config.xml   (one <action> with one form + one forward)
└── src/main/java/com/example/action/
    ├── LoginAction.java     (extends Action)
    └── LoginForm.java       (extends ActionForm)
```
The fixture is used for the integration smoke test and for CI golden-diff in Story 5.3.

### References
- [Source: epics.md#Story 1.9] — user story + ACs + FR-9 compile, FR-12, FR-13, D6
- [Source: architecture.md#D6 — Transactional Mutation] — git working copy, commit-per-cluster, rollback
- [Source: architecture.md#D9 — Pipeline Orchestration] — stage sequence, idempotent/resumable
- [Source: architecture.md#D7 — Tiered Verification] — T0 compile gate
- [Source: architecture.md#8. Git Commit Conventions] — commit message format (exact string)
- [Source: architecture.md#5. Python Orchestrator Conventions] — exit codes

## Dev Agent Record

### Agent Model Used
claude-sonnet-4-6

### Debug Log References
- Dev session: `sa-struts-260614-082514-eall-s1-9-dev`

### Completion Notes List
- `git_ops.py`: init_if_needed, stage_all, commit_cluster (exact `migrate(<cluster>): <artifact> → <target> [auto]` format, skips empty commits via status check), rollback (checkout + clean -fd), has_uncommitted_changes. All wrap subprocess in private `_git()` helper raising RuntimeError on non-zero exit.
- `pipeline/runner.py`: PipelineRunner with D9 manifest-driven resume logic (skips scan/plan/scaffold if already done), D6 transactional commit-per-cluster with rollback on failure, recipe JAR auto-build fallback, doctor abort, and correct exit codes (0/1/2).
- `verify/tiers.py`: VerifyResult dataclass + verify_compile wrapping engine/maven.run_compile, parsing [ERROR] lines from both stdout/stderr to populate failed_artifacts.
- `cli.py`: Replaced run/verify stubs with real implementations; run requires path + accepts --no-ai/--output-dir; verify requires path.
- 30 new tests covering git ops (real git repos in tmp_path), verify (mocked maven), runner (mocked stages), CLI argument validation. Fixture app at tests/fixtures/sample-struts1-app/.
- Total: 338 tests, 0 failures.

### File List
- `src/strutsforge/git_ops.py` (NEW)
- `src/strutsforge/pipeline/runner.py` (NEW)
- `src/strutsforge/verify/__init__.py` (NEW)
- `src/strutsforge/verify/tiers.py` (NEW)
- `src/strutsforge/cli.py` (MODIFIED — wire run + verify)
- `tests/test_git_ops.py` (NEW)
- `tests/test_verify.py` (NEW)
- `tests/test_runner.py` (NEW)
- `tests/fixtures/sample-struts1-app/WEB-INF/web.xml` (NEW)
- `tests/fixtures/sample-struts1-app/WEB-INF/struts-config.xml` (NEW)
- `tests/fixtures/sample-struts1-app/src/main/java/com/example/action/LoginAction.java` (NEW)
- `tests/fixtures/sample-struts1-app/src/main/java/com/example/action/LoginForm.java` (NEW)
