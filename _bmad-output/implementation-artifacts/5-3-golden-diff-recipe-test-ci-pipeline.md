---
baseline_commit: NO_VCS
---

# Story 5.3: Golden-diff & recipe-test CI pipeline

Status: review

## Story

As a StrutsForge developer,
I want CI to guarantee determinism and recipe correctness,
so that the deterministic contract cannot silently rot.

## Acceptance Criteria

1. **Given** the repo and a sample fixture app, **When** CI runs on any push or pull-request to `main`, **Then** it executes `strutsforge run --no-ai` end-to-end on the fixture (using `tests/fixtures/sample-struts1-app/`) as the primary path, asserts byte-identical output across two independent runs (golden-diff), and runs all recipe `RewriteTest`s via `./gradlew build`.
2. **And** the pipeline fails (non-zero exit) if:
   - Any `RewriteTest` JUnit 5 test fails (recipe-tests job)
   - Any `pytest` orchestrator test fails (orchestrator-tests job)
   - `strutsforge run --no-ai` exits non-zero (indicating compile failure, cluster failure, or completeness violation)
   - The golden-diff detects any byte-level difference in source output between run1 and run2
3. **And** the `strutsforge run --no-ai` exit code serves as the completeness reconciliation gate: exit 0 means every artifact is auto-migrated and `mvn compile` passed; exit 1 means open gaps or compile failure; CI propagates these semantics.

### Out of scope (do NOT implement here)

- Changing the fixture app (`tests/fixtures/sample-struts1-app/`) itself — this story only wires CI around the existing fixture.
- T1 boot / T2 JSP-render verification in CI — those are Story 2.3.
- T3 characterization replay in CI — that is Epic 5.1.
- The `--ai` path in CI — that is Epic 4.
- Fixing bugs surfaced by CI runs — this story only creates the pipeline; bugs found are separate issues.
- Publishing the recipe JAR to Maven Central or any remote repo — only `publishToMavenLocal` is needed.

## Tasks / Subtasks

### Task 1 — Create `scripts/golden_diff.py` (AC: 1, 2)

Create the file `scripts/golden_diff.py` at the repository root (`strutsforge/scripts/golden_diff.py`).

This standalone Python 3.12+ script compares two output directories produced by consecutive `strutsforge run --no-ai` runs and exits non-zero if any files differ. It is invoked by the CI workflow and can also be run locally for debugging.

**Create `scripts/golden_diff.py` with exactly this content:**

```python
#!/usr/bin/env python3
"""Golden-diff helper: assert byte-identical output across two strutsforge run --no-ai runs.

Usage:
    python scripts/golden_diff.py <dir1> <dir2>

Exits:
    0  All compared files are byte-identical — determinism contract holds.
    1  One or more files differ, are missing from one directory, or an unexpected
       error occurred — determinism contract violated, CI must fail.
    2  Usage error (wrong number of arguments, non-existent directory).

Excluded paths (non-deterministic by design — see Dev Notes in Story 5.3):
    .git/           git object store; commit timestamps differ across runs
    target/         Maven compile output; .class files embed non-deterministic timestamps
    manifest.sqlite SQLite WAL and internal page counters; lives in app_root, not
                    output_dir, but excluded defensively
    __pycache__/    Python bytecode; mtime-sensitive
    *.log           Structured JSON-lines logs; contain timestamps
    *.pyc           Python bytecode compiled files
"""

from __future__ import annotations

import filecmp
import fnmatch
import sys
from pathlib import Path

# Directory names that make the entire subtree non-deterministic.
# Any path whose components include one of these names is skipped.
EXCLUDED_DIR_NAMES: frozenset[str] = frozenset({
    ".git",
    "target",
    "__pycache__",
})

# Exact file names that are non-deterministic regardless of location.
EXCLUDED_FILE_NAMES: frozenset[str] = frozenset({
    "manifest.sqlite",
    "manifest.sqlite-wal",
    "manifest.sqlite-shm",
})

# Glob patterns matched against the file's basename only.
EXCLUDED_FILE_PATTERNS: tuple[str, ...] = (
    "*.log",
    "*.pyc",
)


def _is_excluded(rel_path: str) -> bool:
    """Return True if rel_path (relative to the base dir) should be skipped."""
    parts = Path(rel_path).parts
    # Exclude if any directory component is a non-deterministic dir name.
    # parts[-1] is the filename; parts[:-1] are the directory components.
    for part in parts[:-1]:
        if part in EXCLUDED_DIR_NAMES:
            return True
    # Also exclude if the filename itself is a non-deterministic dir name
    # (e.g., the .git file at the root is not a concern, but target/ might appear).
    if len(parts) == 1 and parts[0] in EXCLUDED_DIR_NAMES:
        return True
    name = parts[-1]
    if name in EXCLUDED_FILE_NAMES:
        return True
    return any(fnmatch.fnmatch(name, pat) for pat in EXCLUDED_FILE_PATTERNS)


def _collect_files(base: Path) -> dict[str, Path]:
    """Return {relative_path: absolute_path} for all non-excluded files under base.

    Uses rglob("*") so symlinks are not followed and only regular files are
    included. The relative_path keys use forward-slash separators for
    cross-platform reproducibility of diff output.
    """
    result: dict[str, Path] = {}
    for p in sorted(base.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(base).as_posix()
        if not _is_excluded(rel):
            result[rel] = p
    return result


def _compare(dir1: Path, dir2: Path) -> list[str]:
    """Compare dir1 and dir2; return a list of human-readable difference messages.

    An empty list means all files are byte-identical (golden-diff passes).
    """
    files1 = _collect_files(dir1)
    files2 = _collect_files(dir2)
    all_keys = sorted(set(files1) | set(files2))

    diffs: list[str] = []
    for rel in all_keys:
        in1 = rel in files1
        in2 = rel in files2
        if in1 and not in2:
            diffs.append(f"  ONLY IN run1:  {rel}")
        elif in2 and not in1:
            diffs.append(f"  ONLY IN run2:  {rel}")
        elif not filecmp.cmp(str(files1[rel]), str(files2[rel]), shallow=False):
            diffs.append(f"  CONTENT DIFF:  {rel}")

    return diffs


def main() -> int:
    if len(sys.argv) != 3:
        print(
            f"Usage: {sys.argv[0]} <run1-output-dir> <run2-output-dir>",
            file=sys.stderr,
        )
        print("", file=sys.stderr)
        print(
            "Both directories must be the --output-dir produced by "
            "`strutsforge run --no-ai`.",
            file=sys.stderr,
        )
        return 2

    dir1 = Path(sys.argv[1])
    dir2 = Path(sys.argv[2])

    for label, d in (("run1", dir1), ("run2", dir2)):
        if not d.exists():
            print(f"Error: {label} directory does not exist: {d}", file=sys.stderr)
            return 2
        if not d.is_dir():
            print(f"Error: {label} path is not a directory: {d}", file=sys.stderr)
            return 2

    print(f"Golden-diff comparing:")
    print(f"  run1: {dir1}")
    print(f"  run2: {dir2}")
    print()

    diffs = _compare(dir1, dir2)

    if diffs:
        print(f"FAIL — {len(diffs)} difference(s) found (determinism contract violated):")
        for d in diffs:
            print(d)
        print()
        print(
            "Hint: check for non-deterministic output sources such as UUID-seeded IDs, "
            "system clocks, hash-map iteration order, or race conditions in Jinja2 "
            "template rendering."
        )
        return 1

    files1 = _collect_files(dir1)
    print(
        f"PASS — {len(files1)} file(s) compared, all byte-identical. "
        "Determinism contract holds."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### Task 2 — Create `.github/workflows/ci.yml` (AC: 1, 2, 3)

Create the file `.github/workflows/ci.yml` at the repository root (`strutsforge/.github/workflows/ci.yml`). This file DOES NOT EXIST yet — you must create the directory and the file.

**Critical prerequisite you must understand before reading the YAML:**

`src/strutsforge/engine/maven.py::run_rewrite()` resolves the recipe JAR from the Maven local repository (`~/.m2/repository/`), NOT from the filesystem path returned by `build_recipe_jar()`. Quoting the docstring verbatim: *"The caller must ensure the recipe JAR is installed to the local Maven repo (e.g. via `./gradlew publishToMavenLocal`) before invoking this."* Therefore the `golden-diff` job MUST run `./gradlew publishToMavenLocal` in `strutsforge-recipes/` before invoking `strutsforge run --no-ai`. Failure to do so results in Maven failing to resolve `com.strutsforge:strutsforge-recipes:0.1.0-SNAPSHOT` and the OpenRewrite stage exiting non-zero.

**Create `.github/workflows/ci.yml` with exactly this content:**

```yaml
# CI — Golden-diff & Recipe Tests
#
# Primary CI path for the StrutsForge deterministic contract (architecture.md NFR-1).
#
# Jobs (run in dependency order):
#   recipe-tests      Build recipe JAR + run all JUnit 5 RewriteTests (Gradle)
#   orchestrator-tests Run all Python pytest tests
#   golden-diff       Publish recipe JAR to Maven local, run strutsforge run --no-ai
#                     TWICE on the sample fixture, assert byte-identical output
#
# The golden-diff job is the primary CI gate. It fails if:
#   - strutsforge run --no-ai exits non-zero (compile failure, cluster failure,
#     or completeness violation)
#   - scripts/golden_diff.py detects any byte-level difference between run1 and run2
#
# See Story 5.3 for full design decisions and exclusion rationale.

name: CI

on:
  push:
    branches: [main]
    tags-ignore: ["*"]
  pull_request:
    branches: [main]
  workflow_dispatch: {}

concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true

# ──────────────────────────────────────────────────────────────────────────────
# Job 1: Build recipe JAR and run all JUnit 5 RewriteTests
# ──────────────────────────────────────────────────────────────────────────────
jobs:
  recipe-tests:
    name: Recipe Tests (Gradle / JUnit 5)
    runs-on: ubuntu-latest
    env:
      GRADLE_OPTS: '-Dorg.gradle.jvmargs="-Xmx2048m -XX:+HeapDumpOnOutOfMemoryError"'

    steps:
      - name: Checkout repository
        uses: actions/checkout@v6
        with:
          # nebula-release (used by the OpenRewrite build plugins) traverses the
          # git history to determine the snapshot version number. A shallow clone
          # (fetch-depth: 1) causes it to emit an error. Full history is required.
          fetch-depth: 0

      - name: Set up Java 21 (temurin)
        uses: actions/setup-java@v5
        with:
          distribution: temurin
          java-version: "21"

      - name: Set up Gradle (with build-cache)
        uses: gradle/actions/setup-gradle@v5

      - name: Build recipes and run all RewriteTests
        working-directory: strutsforge-recipes
        run: ./gradlew build --console=plain --stacktrace
        # `build` lifecycle includes: compileJava → processResources → jar →
        # compileTestJava → processTestResources → testClasses → test → check.
        # All RewriteTest JUnit 5 tests execute here.

      - name: Publish recipe test results
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: recipe-test-results
          path: strutsforge-recipes/build/reports/tests/
          retention-days: 7

  # ──────────────────────────────────────────────────────────────────────────
  # Job 2: Python orchestrator unit and integration tests
  # ──────────────────────────────────────────────────────────────────────────
  orchestrator-tests:
    name: Orchestrator Tests (pytest)
    runs-on: ubuntu-latest

    steps:
      - name: Checkout repository
        uses: actions/checkout@v6

      - name: Install uv
        uses: astral-sh/setup-uv@v5
        with:
          enable-cache: true
          python-version: "3.12"

      - name: Install Python dependencies (including dev group for pytest)
        run: uv sync

      - name: Run pytest
        run: uv run pytest tests/ -v --tb=short

  # ──────────────────────────────────────────────────────────────────────────
  # Job 3: Golden-diff — the determinism gate
  #
  # Runs strutsforge run --no-ai TWICE on independent copies of the fixture
  # app and asserts byte-identical output. Also serves as the integration
  # smoke test for the full deterministic pipeline.
  # ──────────────────────────────────────────────────────────────────────────
  golden-diff:
    name: Golden-diff (determinism gate)
    runs-on: ubuntu-latest
    needs: [recipe-tests, orchestrator-tests]
    env:
      GRADLE_OPTS: '-Dorg.gradle.jvmargs="-Xmx2048m -XX:+HeapDumpOnOutOfMemoryError"'

    steps:
      - name: Checkout repository
        uses: actions/checkout@v6
        with:
          # publishToMavenLocal triggers nebula-release version resolution,
          # which needs full git history (same reason as recipe-tests job).
          fetch-depth: 0

      - name: Set up Java 21 (temurin) with Maven local repo cache
        uses: actions/setup-java@v5
        with:
          distribution: temurin
          java-version: "21"
          # Cache the Maven local repo (~/.m2/repository) so that Spring Boot 4
          # and OpenRewrite dependencies do not re-download on every run.
          # The cache key includes the recipes pom.xml (stable file with pinned versions).
          cache: maven
          cache-dependency-path: strutsforge-recipes/pom.xml

      - name: Set up Gradle (with build-cache)
        uses: gradle/actions/setup-gradle@v5

      - name: Install uv
        uses: astral-sh/setup-uv@v5
        with:
          enable-cache: true
          python-version: "3.12"

      - name: Install Python dependencies
        run: uv sync

      - name: Configure git user for pipeline commit-per-cluster
        # PipelineRunner calls git_ops.commit_cluster() which runs `git commit`.
        # Without a configured user.email and user.name, git commit fails with:
        #   "Please tell me who you are. Run git config --global user.email ..."
        # This is a CI-only concern; local developers typically have this set.
        run: |
          git config --global user.email "ci@strutsforge.dev"
          git config --global user.name "StrutsForge CI"

      - name: Verify toolchain (doctor preflight debug aid)
        # Prints JDK, Maven, and git versions before the pipeline runs them.
        # If the doctor preflight fails inside strutsforge run, this output
        # helps diagnose which tool is missing or at the wrong version.
        # doctor.py checks: JDK >= 21, Maven (any version), git (any version), Python.
        run: |
          java -version
          mvn --version
          git --version
          python --version

      - name: Publish recipe JAR to Maven local repo
        # CRITICAL: maven.py::run_rewrite() resolves the recipe JAR from ~/.m2/
        # using -Drewrite.recipeArtifactCoordinates=com.strutsforge:strutsforge-recipes:0.1.0-SNAPSHOT
        # Maven DOES NOT accept a raw file path. The JAR must be installed to
        # ~/.m2/repository/com/strutsforge/strutsforge-recipes/0.1.0-SNAPSHOT/
        # BEFORE strutsforge run is invoked. build_recipe_jar() only runs
        # `./gradlew build` which builds but does NOT install to Maven local repo.
        # publishToMavenLocal handles both building and installing.
        working-directory: strutsforge-recipes
        run: ./gradlew publishToMavenLocal --console=plain --stacktrace

      - name: Verify recipe JAR is in Maven local repo
        run: |
          find ~/.m2/repository/com/strutsforge/strutsforge-recipes/ \
            -name "*.jar" -not -name "*sources*" -not -name "*javadoc*" \
            | head -5
          # Fail loudly if the JAR is missing rather than letting the pipeline
          # emit a cryptic Maven dependency resolution error.
          JAR_COUNT=$(find ~/.m2/repository/com/strutsforge/strutsforge-recipes/ \
            -name "strutsforge-recipes-*.jar" \
            -not -name "*sources*" \
            -not -name "*javadoc*" | wc -l)
          if [ "$JAR_COUNT" -eq 0 ]; then
            echo "ERROR: recipe JAR not found in ~/.m2 after publishToMavenLocal"
            exit 1
          fi
          echo "OK: found $JAR_COUNT recipe JAR(s)"

      # ── Run 1 ──────────────────────────────────────────────────────────────
      - name: Copy fixture app for run 1
        # Use a COPY (not symlink) so that the pipeline can write
        # .strutsforge/manifest.sqlite into the fixture dir without
        # contaminating the checked-out source tree or affecting run 2.
        run: cp -r tests/fixtures/sample-struts1-app /tmp/fixture-run1

      - name: Run 1 — strutsforge run --no-ai
        # The pipeline writes manifest.sqlite to /tmp/fixture-run1/.strutsforge/
        # The migrated Spring Boot project is written to /tmp/run1-out/
        # Exit code 0 = success (all auto-migrated + mvn compile passed)
        # Exit code 1 = gaps or compile failure → CI fails here
        # Exit code 2 = toolchain error (JDK/Maven/git missing) → CI fails here
        run: |
          uv run strutsforge run /tmp/fixture-run1 \
            --no-ai \
            --output-dir /tmp/run1-out

      # ── Run 2 ──────────────────────────────────────────────────────────────
      - name: Copy fixture app for run 2
        run: cp -r tests/fixtures/sample-struts1-app /tmp/fixture-run2

      - name: Run 2 — strutsforge run --no-ai
        run: |
          uv run strutsforge run /tmp/fixture-run2 \
            --no-ai \
            --output-dir /tmp/run2-out

      # ── Golden-diff assertion ───────────────────────────────────────────────
      - name: Assert golden-diff (byte-identical source output)
        # Compares /tmp/run1-out vs /tmp/run2-out.
        # Excludes: .git/ (commit timestamps), target/ (class file timestamps),
        # manifest.sqlite, *.log, *.pyc, __pycache__/.
        # Exits 0 if all compared files are byte-identical; exits 1 otherwise.
        run: python scripts/golden_diff.py /tmp/run1-out /tmp/run2-out

      # ── Debugging artifacts (uploaded only on failure) ─────────────────────
      - name: Upload run1 output on failure
        if: failure()
        uses: actions/upload-artifact@v4
        with:
          name: golden-diff-run1-output
          path: /tmp/run1-out/
          # Exclude .git and target to keep the artifact small and inspectable.
          # These are the same dirs excluded by golden_diff.py.
          exclude-hidden: false
          retention-days: 3

      - name: Upload run2 output on failure
        if: failure()
        uses: actions/upload-artifact@v4
        with:
          name: golden-diff-run2-output
          path: /tmp/run2-out/
          exclude-hidden: false
          retention-days: 3

      - name: Upload run1 manifest on failure
        if: failure()
        uses: actions/upload-artifact@v4
        with:
          name: golden-diff-run1-manifest
          path: /tmp/fixture-run1/.strutsforge/
          retention-days: 3

      - name: Upload run2 manifest on failure
        if: failure()
        uses: actions/upload-artifact@v4
        with:
          name: golden-diff-run2-manifest
          path: /tmp/fixture-run2/.strutsforge/
          retention-days: 3
```

### Task 3 — Smoke-test the workflow locally before pushing (AC: 1, 2)

Before committing, manually verify each component works in isolation. These are not CI steps — they are local pre-flight checks.

- [ ] **3.1** Verify `scripts/golden_diff.py` is executable and the help message works:
  ```bash
  python scripts/golden_diff.py
  # Should print usage and exit 2
  ```

- [ ] **3.2** Verify `golden_diff.py` detects differences correctly:
  ```bash
  mkdir -p /tmp/gd-test/a /tmp/gd-test/b
  echo "hello" > /tmp/gd-test/a/file.txt
  echo "world" > /tmp/gd-test/b/file.txt
  python scripts/golden_diff.py /tmp/gd-test/a /tmp/gd-test/b
  # Should exit 1 and print "CONTENT DIFF: file.txt"
  ```

- [ ] **3.3** Verify `golden_diff.py` passes on identical dirs:
  ```bash
  mkdir -p /tmp/gd-test/c /tmp/gd-test/d
  echo "same" > /tmp/gd-test/c/file.txt
  echo "same" > /tmp/gd-test/d/file.txt
  python scripts/golden_diff.py /tmp/gd-test/c /tmp/gd-test/d
  # Should exit 0 and print "PASS"
  ```

- [ ] **3.4** Verify the recipe JAR publishes correctly:
  ```bash
  cd strutsforge-recipes && ./gradlew publishToMavenLocal
  find ~/.m2/repository/com/strutsforge/strutsforge-recipes/ -name "*.jar" | grep -v sources | grep -v javadoc
  # Should print a path ending in strutsforge-recipes-0.1.0-SNAPSHOT.jar
  ```

- [ ] **3.5** Verify end-to-end locally (optional but strongly recommended before first CI run):
  ```bash
  cp -r tests/fixtures/sample-struts1-app /tmp/local-run1
  cp -r tests/fixtures/sample-struts1-app /tmp/local-run2
  uv run strutsforge run /tmp/local-run1 --no-ai --output-dir /tmp/local-out1
  uv run strutsforge run /tmp/local-run2 --no-ai --output-dir /tmp/local-out2
  python scripts/golden_diff.py /tmp/local-out1 /tmp/local-out2
  ```

### Task 4 — Update sprint-status.yaml

- [ ] Set `5-3-golden-diff-recipe-test-ci-pipeline: ready-for-dev` → `done` in `_bmad-output/implementation-artifacts/sprint-status.yaml` after CI passes on the first green run.

## Dev Notes

### Architecture context

This story implements the CI backbone described in `architecture.md §Project Structure`:
```
strutsforge/
├── .github/
│   └── workflows/
│       └── ci.yml     ← NEW: runs --no-ai golden-diff + recipe tests (primary CI path)
└── scripts/
    └── golden_diff.py ← NEW: golden-diff helper
```

And satisfies NFR-1: *"Output must be byte-identical across two runs on the same input (golden-diff test in CI)."* (`architecture.md §Non-Functional Requirements`)

### Critical: publishToMavenLocal vs build

`src/strutsforge/engine/maven.py::run_rewrite()` uses `-Drewrite.recipeArtifactCoordinates=com.strutsforge:strutsforge-recipes:0.1.0-SNAPSHOT` and Maven resolves this from `~/.m2/repository/`. The `build_recipe_jar()` helper in `src/strutsforge/engine/recipes.py` currently only calls `./gradlew build`, which builds the JAR to `strutsforge-recipes/build/libs/` but does NOT install it to `~/.m2`. The `get_recipe_jar_path()` helper returns the JAR path for logging, not for Maven resolution.

**Consequence:** if `./gradlew publishToMavenLocal` has not been run on the current machine, `strutsforge run --no-ai` will fail at the OpenRewrite stage because Maven cannot resolve the recipe artifact. The CI workflow handles this by running `publishToMavenLocal` explicitly before both pipeline runs. Local developers must do the same.

This is a known gap documented in `maven.py`'s docstring. Fixing `build_recipe_jar()` to call `publishToMavenLocal` instead of (or in addition to) `build` is a separate improvement; do NOT make that change in this story.

### Golden-diff: what is compared and what is excluded

The `golden-diff` job compares `/tmp/run1-out/` vs `/tmp/run2-out/` — the generated Spring Boot WAR project directories. Specifically:

**Compared (must be byte-identical):**
- `pom.xml` — Jinja2 template with pinned versions; fully deterministic
- `src/main/java/**/*.java` — OpenRewrite-transformed Java sources; deterministic given same input + same recipe JAR
- `src/main/webapp/**/*.jsp` — JSP-transformer output; deterministic
- `src/main/resources/**` — config files generated by scaffold stage
- `.gitignore` — template-generated
- `gaps.json` — deterministic gap manifest (once Story 3.1 is complete)

**Excluded (inherently non-deterministic):**
- `.git/` — git object database; commit timestamps (author date, committer date, commit SHA) differ between run1 and run2 because `commit_cluster()` records wall-clock time. This is correct behaviour, not a bug.
- `target/` — Maven compile output (`mvn compile` is the verify gate, not part of diffed output). Java `.class` files contain a compilation timestamp in the class file header that differs across runs.
- `manifest.sqlite` — SQLite WAL and internal page counters; lives in `app_root/.strutsforge/`, not in `output_dir`, but excluded defensively.
- `*.log` — structured JSON-lines logs; every line contains an ISO timestamp.
- `*.pyc`, `__pycache__/` — Python bytecode.

### Git user configuration requirement

`src/strutsforge/git_ops.py::commit_cluster()` runs `git commit -m "..."`. On GitHub Actions runners, no global `user.email` or `user.name` is configured by default. Without them, git emits:
```
Author identity unknown

*** Please tell me who you are.
Run
  git config --global user.email "you@example.com"
  git config --global user.name "Your Name"
```
and exits non-zero. The CI workflow adds a `Configure git user` step before both pipeline runs. Local developers typically already have these set from their global git config.

### Exit code contract

From `src/strutsforge/exit_codes.py`:
```
0  SUCCESS           — all clusters auto-migrated, mvn compile passed
1  GAPS_OR_VERIFY_FAILED — open gaps or compile failure or cluster failure
2  TOOLCHAIN_ERROR   — JDK/Maven/git missing or wrong version
3  USAGE_ERROR       — bad CLI arguments
```

CI fails the `golden-diff` job on any non-zero exit from `strutsforge run --no-ai`. The doctor preflight (exit 2) is the most likely failure mode in a misconfigured CI runner; the `Verify toolchain` step and the `actions/setup-java@v5` with `distribution: temurin` and `java-version: "21"` guard against this.

### Java version: 21 (not 25)

`src/strutsforge/config.py` pins `JAVA_VERSION = "21"`. The doctor preflight checks for JDK >= 21. CI uses `java-version: "21"` in all jobs. Note that `strutsforge-recipes/.github/workflows/ci.yml` (the recipe module's OWN CI, which is a separate workflow for publishing) uses Java 25 — that is the recipe module's publishing concern and is unrelated to the StrutsForge CLI's runtime contract.

### Gradle `fetch-depth: 0` requirement

The `strutsforge-recipes/` Gradle project uses `gradle.properties: git.root=..` and the `nebula.release` plugin to determine the snapshot version from git tags/history. A shallow clone (`fetch-depth: 1`) causes nebula-release to fail with a version resolution error. Both the `recipe-tests` and `golden-diff` jobs use `fetch-depth: 0`.

### Maven cache behaviour

`actions/setup-java@v5` with `cache: maven` caches `~/.m2/repository/` between runs. The first CI run will download Spring Boot 4, OpenRewrite, and related dependencies (~200-400 MB). Subsequent runs restore from cache and are significantly faster. The cache key is based on `strutsforge-recipes/pom.xml` which contains the OpenRewrite BOM version pinning.

### Completeness reconciliation and Story 3.2

AC3 states that the pipeline exit code serves as the completeness gate. Story 3.2 (completeness invariant — catch-all & reconciliation) will add an explicit reconciliation check that fails `strutsforge run --no-ai` if any scanned file cannot be accounted for. When Story 3.2 is complete, this CI workflow automatically picks up the stricter gate (no changes to `ci.yml` required) because the exit code contract is the interface.

### Sample fixture app scope

The fixture at `tests/fixtures/sample-struts1-app/` currently contains:
- `WEB-INF/struts-config.xml`
- `WEB-INF/web.xml`
- `src/main/java/com/example/action/LoginAction.java`
- `src/main/java/com/example/action/LoginForm.java`

There are no JSP files, so the JSP transform stage is a no-op. The golden-diff validates the full pipeline: inventory → plan → scaffold → OpenRewrite (StrutsActionToController, StrutsConfigToRouting, ActionFormToPojo) → JSP transform (no-op) → mvn compile.

### Debugging a golden-diff failure

If the golden-diff step fails, the workflow uploads four debugging artifacts:
- `golden-diff-run1-output` — full `/tmp/run1-out/` tree
- `golden-diff-run2-output` — full `/tmp/run2-out/` tree
- `golden-diff-run1-manifest` — `/tmp/fixture-run1/.strutsforge/` (manifest.sqlite, logs)
- `golden-diff-run2-manifest` — `/tmp/fixture-run2/.strutsforge/` (manifest.sqlite, logs)

Download both output artifacts and diff them locally:
```bash
python scripts/golden_diff.py ./golden-diff-run1-output ./golden-diff-run2-output
```

Common root causes of golden-diff failures:
1. A template uses `datetime.now()` or `uuid4()` without a seed — fix the template.
2. A dict/set iteration produces different orderings — fix by sorting before output.
3. OpenRewrite emits a comment with a timestamp — update the recipe to strip it.
4. A new exclusion is needed — update `golden_diff.py`'s `EXCLUDED_DIR_NAMES` / `EXCLUDED_FILE_NAMES` / `EXCLUDED_FILE_PATTERNS`.

### References

- `architecture.md §Non-Functional Requirements` — NFR-1 determinism contract and golden-diff requirement
- `architecture.md §Project Structure` — `.github/workflows/ci.yml` location
- `architecture.md §CI` — "CI: `--no-ai` end-to-end on `tests/fixtures/sample-struts1-app/` + golden-diff + recipe `RewriteTest`s (primary CI path)"
- `src/strutsforge/engine/maven.py::run_rewrite()` — publishToMavenLocal requirement documented in docstring
- `src/strutsforge/engine/recipes.py::build_recipe_jar()` — builds but does not publish to `~/.m2`
- `src/strutsforge/pipeline/runner.py` — stage sequence and exit code logic
- `src/strutsforge/exit_codes.py` — exit code contract
- `src/strutsforge/git_ops.py::commit_cluster()` — creates git commits (requires user config)
- `src/strutsforge/doctor.py` — toolchain checks: JDK >= 21, Maven, git, Python
- `strutsforge-recipes/.github/workflows/ci.yml` — the recipe module's own CI (separate; uses Java 25 for publishing; do not confuse with the project CI)
- `strutsforge-recipes/gradle.properties` — `git.root=..` explains why `fetch-depth: 0` is needed

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Debug Log References

### Completion Notes List

- `scripts/golden_diff.py` smoke-tested locally: exit 2 for wrong arg count, exit 1 for content differences and missing-in-one-dir files, exit 0 for byte-identical dirs; `.git/` exclusions verified (differing `.git/HEAD` files in otherwise-identical dirs still exits 0).
- CI workflow uses three jobs: `recipe-tests` (Gradle/JUnit 5), `orchestrator-tests` (pytest), `golden-diff` (depends on both). The `golden-diff` job uses `publishToMavenLocal` (not just `build`) so the recipe JAR is available to Maven for the pipeline run.
- `fetch-depth: 0` required in `recipe-tests` and `golden-diff` because nebula-release traverses git history for SNAPSHOT version resolution; shallow clone causes an error.

### File List

- `strutsforge/scripts/golden_diff.py` — NEW: golden-diff comparison script
- `strutsforge/.github/workflows/ci.yml` — NEW: GitHub Actions CI workflow
- `strutsforge/_bmad-output/implementation-artifacts/sprint-status.yaml` — update status to done after CI passes
