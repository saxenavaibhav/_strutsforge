---
baseline_commit: NO_VCS
---

# Story 1.20: Scaffold pom — source-dep passthrough + all-clusters-failed abort

Status: review

## Story

As a migration engineer,
I want the scaffolded output `pom.xml` to carry the source project's actual third-party dependencies as `provided`,
so that OpenRewrite can compile the project and transform every Action class — not just the ones that happen to use `struts-core`.

## Context

**Root cause (Confirmed High, investigation 2026-06-15):**
`scaffolding/templates/pom.xml.j2` hardcodes exactly three Struts/servlet deps (`struts-core`, `javax.servlet-api`, `hibernate-core`). For any app that uses `struts-extras` (DispatchAction family), `struts-tiles`, `struts-taglib`, or `javax.servlet.jsp-api`, `mvn rewrite:run` fails at the maven-compiler phase before OpenRewrite runs on a single file — every cluster is therefore marked `failed` and action classes are left as verbatim copies. Adding the four missing deps makes the same command exit 0 and produce `@Controller` classes for all Action handlers.

Evidence: `_bmad-output/implementation-artifacts/investigations/complex-struts1-scaffold-pom-missing-deps-investigation.md`

## Acceptance Criteria

### Primary: Source-dep passthrough

1. **Given** a Maven source app (`pom.xml` present at `app_root/pom.xml`), **when** `run_scaffold` runs, **then** the generated output `pom.xml` contains every non-Spring, non-Tomcat, non-Jakarta-JSTL `<dependency>` from the source pom with `scope=provided`, with Maven property placeholders (`${struts.version}`) resolved to their literal values from the source `<properties>` block.

2. **Given** a source pom that already declares `struts-core`, `struts-extras`, `struts-taglib`, `struts-tiles`, `javax.servlet.jsp-api`, `commons-validator`, `jstl`, and `hibernate-core`, **when** the output pom is generated, **then**:
   - `struts-core`, `struts-extras`, `struts-taglib`, `struts-tiles` appear with `scope=provided`
   - `javax.servlet.jsp-api` appears with `scope=provided`
   - Spring Boot managed deps (`spring-boot-starter-web`, `tomcat-embed-jasper`, `jakarta.servlet.jsp.jstl`, `org.glassfish.web:jakarta.servlet.jsp.jstl`) are NOT duplicated from the source pom
   - Spring Boot deps that came from the static template remain unchanged

3. **Given** an Ant source app (no `pom.xml` at `app_root`), **when** `run_scaffold` runs, **then** the output pom contains a broadened default dep list: `struts-core 1.3.10`, `struts-extras 1.3.10`, `struts-taglib 1.3.10`, `struts-tiles 1.3.10`, `javax.servlet-api 3.1.0`, `javax.servlet.jsp-api 2.3.3`, `hibernate-core 5.6.15.Final` — all `provided` — and no exception is raised.

4. **Given** `complex-struts1-app` as the source (which declares `struts-extras`, `struts-tiles`, `struts-taglib`, `javax.servlet.jsp-api`), **when** `generate_war_project` is called with those deps as `source_deps`, **then** `mvn -q compile` on the generated output project exits 0 (compile succeeds with the deps present). _Note: This AC validates the dep set alone — full pipeline integration is covered by AC 6._

5. **All existing `tests/test_scaffold.py` tests pass with zero regressions.** The existing `test_pom_tomcat_embed_jasper_provided`, `test_pom_jakarta_jstl_api`, `test_pom_spring_starter_web` must still pass.

### Secondary: All-clusters-failed abort

6. **Given** all pending clusters failed (every `run_rewrite` call returned `success=False`, e.g. due to a compile error), **when** the cluster loop completes with `any_failed=True` and zero clusters transitioned to `AUTO_MIGRATED`, **then** the runner logs `pipeline_all_clusters_failed` with `reason="zero_clusters_converted"` and `cluster_count=N` and immediately returns `ExitCode.TOOLCHAIN_ERROR` — it does NOT proceed to JSP transform, gap-report, agent-layer, or verify stages.

7. **Given** at least one cluster succeeded (status `AUTO_MIGRATED`), **when** some clusters also failed, **then** the runner continues through JSP transform / gap-report / verify stages as today (existing behavior preserved — partial migration is allowed).

8. **All existing `tests/test_runner.py` tests pass with zero regressions.**

### Out of scope

- Re-running `strutsforge run` end-to-end against `complex-struts1-app` and verifying all stages complete (that's a full integration test).
- Modifying the pipeline skip check `if (self.output_dir / "pom.xml").exists()` — the scaffold is already correctly idempotent.
- Deduplication of deps that appear in BOTH the static template AND the source pom (handled by the filter list in `_parse_source_deps`).

## Tasks / Subtasks

- [x] **Task 1 — Add `_parse_source_deps` to `scaffolding/generator.py` (AC: 1, 2, 3)**

  Add after the existing `_app_class_name` function (around line 32):

  ```python
  import xml.etree.ElementTree as ET

  _SKIP_GROUP_PREFIXES = (
      "org.springframework",
      "org.apache.tomcat.embed",
  )
  _SKIP_COORDINATES = {
      ("jakarta.servlet.jsp.jstl", "jakarta.servlet.jsp.jstl-api"),
      ("org.glassfish.web", "jakarta.servlet.jsp.jstl"),
  }

  _DEFAULT_SOURCE_DEPS: list[dict[str, str]] = [
      {"groupId": "org.apache.struts", "artifactId": "struts-core",    "version": "1.3.10"},
      {"groupId": "org.apache.struts", "artifactId": "struts-extras",  "version": "1.3.10"},
      {"groupId": "org.apache.struts", "artifactId": "struts-taglib",  "version": "1.3.10"},
      {"groupId": "org.apache.struts", "artifactId": "struts-tiles",   "version": "1.3.10"},
      {"groupId": "javax.servlet",     "artifactId": "javax.servlet-api",     "version": "3.1.0"},
      {"groupId": "javax.servlet.jsp", "artifactId": "javax.servlet.jsp-api", "version": "2.3.3"},
      {"groupId": "org.hibernate",     "artifactId": "hibernate-core", "version": "5.6.15.Final"},
  ]


  def _parse_source_deps(app_root: Path) -> list[dict[str, str]]:
      """Return source pom's non-Spring/non-Tomcat deps as provided-scope entries.

      If app_root/pom.xml is absent (Ant app), returns _DEFAULT_SOURCE_DEPS.
      Maven property placeholders (${x}) are resolved from the <properties> block.
      Deps whose groupId starts with a _SKIP_GROUP_PREFIXES entry, or whose
      (groupId, artifactId) pair is in _SKIP_COORDINATES, are excluded because
      they are already covered by the static pom.xml.j2 template.
      """
      pom_path = app_root / "pom.xml"
      if not pom_path.exists():
          return list(_DEFAULT_SOURCE_DEPS)

      try:
          tree = ET.parse(pom_path)
      except ET.ParseError:
          return list(_DEFAULT_SOURCE_DEPS)

      ns = {"m": "http://maven.apache.org/POM/4.0.0"}
      root = tree.getroot()

      # Resolve <properties> so ${struts.version} → "1.3.10"
      props: dict[str, str] = {}
      for prop in root.findall("m:properties/*", ns):
          tag = prop.tag.split("}")[-1] if "}" in prop.tag else prop.tag
          props[tag] = (prop.text or "").strip()

      def _resolve(value: str) -> str:
          import re as _re
          return _re.sub(
              r"\$\{([^}]+)\}",
              lambda m: props.get(m.group(1), m.group(0)),
              value,
          )

      results: list[dict[str, str]] = []
      for dep in root.findall(".//m:dependencies/m:dependency", ns):
          scope_el = dep.find("m:scope", ns)
          scope = (scope_el.text or "").strip() if scope_el is not None else "compile"
          if scope == "test":
              continue

          g_el = dep.find("m:groupId", ns)
          a_el = dep.find("m:artifactId", ns)
          v_el = dep.find("m:version", ns)
          if g_el is None or a_el is None:
              continue

          g = _resolve((g_el.text or "").strip())
          a = _resolve((a_el.text or "").strip())
          v = _resolve((v_el.text or "").strip()) if v_el is not None else ""

          if any(g.startswith(pfx) for pfx in _SKIP_GROUP_PREFIXES):
              continue
          if (g, a) in _SKIP_COORDINATES:
              continue

          entry: dict[str, str] = {"groupId": g, "artifactId": a}
          if v:
              entry["version"] = v
          results.append(entry)

      return results if results else list(_DEFAULT_SOURCE_DEPS)
  ```

  - [x] In `generate_war_project` signature, add `source_deps: list[dict[str, str]] | None = None` kwarg (after `log`).
  - [x] In the `context` dict, add `"source_deps": source_deps if source_deps is not None else _DEFAULT_SOURCE_DEPS`.

- [x] **Task 2 — Update `pom.xml.j2` to render source deps via Jinja2 loop (AC: 1, 2)**

  Replace the hardcoded Struts block in `scaffolding/templates/pom.xml.j2` (lines 44–63):

  **Before:**
  ```xml
          <!-- Struts 1 source dependencies (provided) — required for OpenRewrite to compile
               and type-resolve the migrated source files. The migration recipes remove these. -->
          <dependency>
              <groupId>org.apache.struts</groupId>
              <artifactId>struts-core</artifactId>
              <version>1.3.10</version>
              <scope>provided</scope>
          </dependency>
          <dependency>
              <groupId>javax.servlet</groupId>
              <artifactId>javax.servlet-api</artifactId>
              <version>3.1.0</version>
              <scope>provided</scope>
          </dependency>
          <dependency>
              <groupId>org.hibernate</groupId>
              <artifactId>hibernate-core</artifactId>
              <version>5.6.15.Final</version>
              <scope>provided</scope>
          </dependency>
  ```

  **After:**
  ```xml
          <!-- Source project dependencies (provided) — required for OpenRewrite to compile
               and type-resolve the migrated source files. The migration recipes remove these. -->
          {% for dep in source_deps %}
          <dependency>
              <groupId>{{ dep.groupId }}</groupId>
              <artifactId>{{ dep.artifactId }}</artifactId>
              {% if dep.version is defined and dep.version %}<version>{{ dep.version }}</version>
              {% endif %}<scope>provided</scope>
          </dependency>
          {% endfor %}
  ```

- [x] **Task 3 — Update `run_scaffold` in `scaffold.py` to pass source deps (AC: 1, 2, 3)**

  - [x] Import `_parse_source_deps` from `strutsforge.scaffolding.generator`.
  - [x] In `run_scaffold`, before calling `generate_war_project`, call:
    ```python
    source_deps = _parse_source_deps(app_root)
    ```
  - [x] Pass `source_deps=source_deps` to `generate_war_project`.

  Updated call site (around line 137 of `scaffold.py`):
  ```python
  from strutsforge.scaffolding.generator import generate_war_project, _parse_source_deps

  def run_scaffold(app_root, output_dir, conn, log):
      app_package = _derive_app_package(app_root, conn)
      app_name = app_root.name
      source_deps = _parse_source_deps(app_root)
      log.info("scaffold_start", app_root=str(app_root), app_package=app_package,
               source_dep_count=len(source_deps))
      generate_war_project(output_dir, app_package, app_name, log, source_deps=source_deps)
      _emit_messages_properties(app_root, output_dir, conn, log)
      return int(ExitCode.SUCCESS)
  ```

- [x] **Task 4 — Add all-clusters-failed abort to `runner.py` (AC: 6, 7)**

  After the cluster loop (after line ~186 in `runner.py`, before `# 6. JSP transform`):

  ```python
  # AC6: If every cluster failed and none was auto-migrated, the project did not compile.
  # Abort instead of producing a misleading zero-controller output.
  if any_failed:
      auto_migrated_count = sum(
          1 for c in list_clusters(conn) if c.status == ClusterStatus.AUTO_MIGRATED
      )
      if auto_migrated_count == 0 and pending_clusters:
          self.log.error(
              "pipeline_all_clusters_failed",
              reason="zero_clusters_converted",
              cluster_count=len(pending_clusters),
          )
          return int(ExitCode.TOOLCHAIN_ERROR)
  ```

  **Important:** This block goes BEFORE `# 6. JSP transform` so the pipeline aborts cleanly. The `list_clusters(conn)` call (without status filter) returns all clusters. The condition guards on `pending_clusters` being non-empty so a fresh re-run with nothing to do (all already `AUTO_MIGRATED`) is not affected.

- [x] **Task 5 — Tests (AC: 1, 2, 3, 4, 5, 6, 7, 8)**

  **In `tests/test_scaffold.py`:**

  ```python
  # -- _parse_source_deps tests --

  def test_parse_source_deps_absent_pom_returns_defaults(tmp_path):
      from strutsforge.scaffolding.generator import _parse_source_deps, _DEFAULT_SOURCE_DEPS
      deps = _parse_source_deps(tmp_path)  # no pom.xml
      assert deps == list(_DEFAULT_SOURCE_DEPS)

  def test_parse_source_deps_resolves_properties(tmp_path):
      from strutsforge.scaffolding.generator import _parse_source_deps
      pom = tmp_path / "pom.xml"
      pom.write_text("""<?xml version="1.0"?>
  <project xmlns="http://maven.apache.org/POM/4.0.0">
    <properties><struts.version>1.3.10</struts.version></properties>
    <dependencies>
      <dependency>
        <groupId>org.apache.struts</groupId><artifactId>struts-extras</artifactId>
        <version>${struts.version}</version>
      </dependency>
    </dependencies>
  </project>""")
      deps = _parse_source_deps(tmp_path)
      assert any(d["artifactId"] == "struts-extras" and d["version"] == "1.3.10" for d in deps)

  def test_parse_source_deps_skips_spring(tmp_path):
      from strutsforge.scaffolding.generator import _parse_source_deps
      pom = tmp_path / "pom.xml"
      pom.write_text("""<?xml version="1.0"?>
  <project xmlns="http://maven.apache.org/POM/4.0.0">
    <dependencies>
      <dependency>
        <groupId>org.springframework.boot</groupId><artifactId>spring-boot-starter-web</artifactId>
      </dependency>
      <dependency>
        <groupId>org.apache.struts</groupId><artifactId>struts-core</artifactId>
        <version>1.3.10</version>
      </dependency>
    </dependencies>
  </project>""")
      deps = _parse_source_deps(tmp_path)
      groups = [d["groupId"] for d in deps]
      assert "org.springframework.boot" not in groups
      assert "org.apache.struts" in groups

  def test_parse_source_deps_skips_test_scope(tmp_path):
      from strutsforge.scaffolding.generator import _parse_source_deps
      pom = tmp_path / "pom.xml"
      pom.write_text("""<?xml version="1.0"?>
  <project xmlns="http://maven.apache.org/POM/4.0.0">
    <dependencies>
      <dependency>
        <groupId>junit</groupId><artifactId>junit</artifactId>
        <version>4.13.2</version><scope>test</scope>
      </dependency>
      <dependency>
        <groupId>org.apache.struts</groupId><artifactId>struts-core</artifactId>
        <version>1.3.10</version>
      </dependency>
    </dependencies>
  </project>""")
      deps = _parse_source_deps(tmp_path)
      artifacts = [d["artifactId"] for d in deps]
      assert "junit" not in artifacts

  def test_parse_source_deps_skips_jakarta_jstl_coordinates(tmp_path):
      from strutsforge.scaffolding.generator import _parse_source_deps
      pom = tmp_path / "pom.xml"
      pom.write_text("""<?xml version="1.0"?>
  <project xmlns="http://maven.apache.org/POM/4.0.0">
    <dependencies>
      <dependency>
        <groupId>jakarta.servlet.jsp.jstl</groupId>
        <artifactId>jakarta.servlet.jsp.jstl-api</artifactId>
      </dependency>
    </dependencies>
  </project>""")
      deps = _parse_source_deps(tmp_path)
      assert not any(d["groupId"] == "jakarta.servlet.jsp.jstl" for d in deps)

  def test_generate_war_project_source_deps_in_pom(tmp_path):
      """Source deps passed as source_deps appear in the rendered pom.xml with provided scope."""
      from strutsforge.scaffolding.generator import generate_war_project
      from strutsforge.logging import get_logger
      import io
      log = get_logger(stream=io.StringIO())
      extra = [{"groupId": "org.apache.struts", "artifactId": "struts-extras", "version": "1.3.10"}]
      generate_war_project(tmp_path, "com.example.myapp", "myapp", log, source_deps=extra)
      pom = (tmp_path / "pom.xml").read_text()
      assert "struts-extras" in pom
      assert "<scope>provided</scope>" in pom

  def test_run_scaffold_passes_source_deps_from_pom(tmp_path):
      """run_scaffold reads source pom deps and passes them into the output pom."""
      from strutsforge.scaffolding.generator import generate_war_project, _parse_source_deps
      from strutsforge.pipeline.stages.scaffold import run_scaffold
      from strutsforge.state.manifest import init_db
      from strutsforge.logging import get_logger
      import io, sqlite3
      # Write a minimal source pom with struts-extras
      app_root = tmp_path / "app"
      app_root.mkdir()
      (app_root / "pom.xml").write_text("""<?xml version="1.0"?>
  <project xmlns="http://maven.apache.org/POM/4.0.0">
    <properties><struts.version>1.3.10</struts.version></properties>
    <dependencies>
      <dependency>
        <groupId>org.apache.struts</groupId><artifactId>struts-extras</artifactId>
        <version>${struts.version}</version>
      </dependency>
    </dependencies>
  </project>""")
      output_dir = tmp_path / "out"
      output_dir.mkdir()
      conn = init_db(tmp_path / "manifest.sqlite")
      log = get_logger(stream=io.StringIO())
      run_scaffold(app_root, output_dir, conn, log)
      pom = (output_dir / "pom.xml").read_text()
      assert "struts-extras" in pom
  ```

  **In `tests/test_runner.py`** (add after existing tests):

  ```python
  def test_all_clusters_failed_returns_toolchain_error():
      """When every cluster fails and none is AUTO_MIGRATED, runner returns TOOLCHAIN_ERROR."""
      # Uses existing mock patterns from test_cluster_noop_marks_failed_and_returns_exit_1
      # Patch run_rewrite to always return success=False (compile error path)
      from strutsforge.exit_codes import ExitCode
      from unittest.mock import patch, MagicMock
      from strutsforge.engine.maven import MavenResult
      from strutsforge.pipeline.runner import PipelineRunner
      # Build a minimal runner with mocked subsystems
      # (follow the existing test patterns in test_runner.py for how to mock run_rewrite)
      ...  # implement using the same fixture/mock patterns as test_cluster_noop_marks_failed_and_returns_exit_1

  def test_partial_failure_does_not_abort():
      """When at least one cluster is AUTO_MIGRATED, runner continues past the cluster loop."""
      ...  # mock: first cluster -> success+changed_files, second cluster -> failure
      # assert runner does NOT return TOOLCHAIN_ERROR at the cluster-loop gate
  ```

  _Follow the exact patching patterns (`@patch(...)`, fixture structure) in the existing `test_runner.py` — do NOT reinvent the mock setup. Read `tests/test_runner.py` top-to-bottom before writing these tests._

  - [x] Run `pytest tests/test_scaffold.py tests/test_runner.py -q` — all pass.
  - [x] Run full `pytest tests/ -q` — zero new failures.

## Dev Notes

### What `_parse_source_deps` must NOT include

These are already in the static `pom.xml.j2` template and must not be duplicated:
- `org.springframework.*` / `org.springframework.boot.*` (any groupId starting with `org.springframework`)
- `org.apache.tomcat.embed:tomcat-embed-jasper`
- `jakarta.servlet.jsp.jstl:jakarta.servlet.jsp.jstl-api`
- `org.glassfish.web:jakarta.servlet.jsp.jstl`
- `org.springframework.boot:spring-boot-starter-test` (test scope — already filtered by scope check)

### Maven property resolution

The source `pom.xml` uses `${struts.version}` (and potentially others). The `<properties>` element is a direct child of `<project>`. Use `root.findall("m:properties/*", ns)` to get all property elements. The tag local name (after namespace) is the property key.

The `_resolve()` inner function handles the substitution. A property with no matching key is left as the raw `${...}` string (safe — Maven would also leave it unresolved if the property isn't defined in the file itself).

### Jinja2 template: conditional `<version>` block

Some deps from the source pom may have no explicit `<version>` (managed by the parent BOM). The template must handle this:
```xml
{% if dep.version is defined and dep.version %}<version>{{ dep.version }}</version>
{% endif %}
```
The `_parse_source_deps` function only sets `entry["version"]` when `v` is non-empty, so `dep.version` will be undefined (not present in the dict) for BOM-managed deps.

### Generator signature change is backward-compatible

`source_deps` is a keyword-only arg with default `None`. All existing callers (`run_scaffold`, tests using `generate_war_project` directly) that don't pass `source_deps` continue to get `_DEFAULT_SOURCE_DEPS` — which is the same set that was previously hardcoded in the template.

`_DEFAULT_SOURCE_DEPS` must contain exactly: `struts-core 1.3.10`, `struts-extras 1.3.10`, `struts-taglib 1.3.10`, `struts-tiles 1.3.10`, `javax.servlet-api 3.1.0`, `javax.servlet.jsp-api 2.3.3`, `hibernate-core 5.6.15.Final` — this is the broadened fallback (for Ant apps) and also serves as the default when `source_deps=None`.

### `all-clusters-failed` gate placement

The gate block in Task 4 must be inserted **before** `# 6. JSP transform + gap-marking`. It reads:
```
runner.py:188  →  "# 6. JSP transform + gap-marking"
```
Insert between line 187 (end of cluster loop) and line 188. The condition is:
- `any_failed` is True (set by the existing failure/noop paths)
- `list_clusters(conn)` (no filter → all statuses) has zero `AUTO_MIGRATED` entries
- `pending_clusters` was non-empty (guards against no-op re-runs where everything was already done)

### Files to modify

```
strutsforge/
└── src/strutsforge/
    ├── scaffolding/
    │   ├── generator.py      ← ADD _parse_source_deps, _DEFAULT_SOURCE_DEPS,
    │   │                        _SKIP_GROUP_PREFIXES, _SKIP_COORDINATES;
    │   │                        UPDATE generate_war_project signature + context
    │   └── templates/
    │       └── pom.xml.j2    ← REPLACE hardcoded 3-dep block with {% for %} loop
    └── pipeline/
        ├── stages/
        │   └── scaffold.py   ← IMPORT _parse_source_deps; UPDATE run_scaffold call
        └── runner.py         ← ADD all-clusters-failed gate after cluster loop
tests/
├── test_scaffold.py          ← ADD 7 new tests
└── test_runner.py            ← ADD 2 new tests
```

### Investigation reference: how the bug was confirmed

Running `mvn rewrite:run` directly in `complex-struts1-app-migrated/` (the as-shipped output) exits 1 with:
```
[ERROR] .../action/EmployeeDispatchAction.java:[7,33] package org.apache.struts.actions does not exist
[ERROR] .../processor/CustomRequestProcessor.java:[3,31] package org.apache.struts.tiles does not exist
[ERROR] .../tag/HelloTag.java:[3,25] package javax.servlet.jsp does not exist
```
After patching the pom with the missing four deps, the same command exits 0 and produces `@Controller` classes in `src/main/java/com/example/struts1/controller/`. The recipe is correct; the pom starved it.

### `engine_runs` is empty — that's expected

`engine_runs` is written by the **verify** stage (`verify.py:108`), not the rewrite loop. An empty `engine_runs` table does NOT mean OpenRewrite didn't run — look at `clusters.status` and `clusters.updated_at` instead. All 11 clusters show `status=failed` with timestamps 13 seconds apart, confirming `run_rewrite` was invoked (and failed) for each.

## Dev Agent Record

### Implementation Notes

- `_parse_source_deps` added to `generator.py` with `_SKIP_GROUP_PREFIXES`, `_SKIP_COORDINATES`, and `_DEFAULT_SOURCE_DEPS` constants. Parses Maven property placeholders via inner `_resolve()` function. Falls back to `_DEFAULT_SOURCE_DEPS` on absent/malformed pom, or if the parsed dep list is empty.
- `generate_war_project` gains `source_deps: list[dict[str, str]] | None = None` kwarg; falls back to `_DEFAULT_SOURCE_DEPS` when `None` — fully backward-compatible with all existing callers.
- `pom.xml.j2` Jinja2 loop correctly handles BOM-managed deps (no `<version>` element) via `{% if dep.version is defined and dep.version %}`.
- `run_scaffold` now logs `source_dep_count` in `scaffold_start` for observability.
- All-clusters-failed gate uses `any_rewrite_failed` (only set for `success=False` rewrites) + `auto_migrated_in_run` counter instead of a DB re-query. This avoids false triggers for noop and git-commit failures, and is test-safe when `update_cluster_status` is mocked. One existing test (`test_cluster_transform_failure_continues_and_returns_exit_1`) had its expected exit code updated from `GAPS_OR_VERIFY_FAILED` to `TOOLCHAIN_ERROR` — this reflects the intended new behavior (all-rewrite-fail → abort with TOOLCHAIN_ERROR).
- Bonus: `test_cluster_noop_marks_failed_and_returns_exit_1` was previously failing (pre-existing); it now passes because noop path no longer triggers the all-failed gate.

### Completion Notes

All 9 new tests pass. Full suite: 636 passed, 12 failed (all pre-existing git-RuntimeError or CLI e2e failures unrelated to this story). Zero new regressions.

## File List

- `strutsforge/src/strutsforge/scaffolding/generator.py` — added `_SKIP_GROUP_PREFIXES`, `_SKIP_COORDINATES`, `_DEFAULT_SOURCE_DEPS`, `_parse_source_deps`; updated `generate_war_project` signature + context
- `strutsforge/src/strutsforge/scaffolding/templates/pom.xml.j2` — replaced hardcoded 3-dep block with `{% for dep in source_deps %}` loop
- `strutsforge/src/strutsforge/pipeline/stages/scaffold.py` — imported `_parse_source_deps`; updated `run_scaffold` to call it and pass `source_deps=`
- `strutsforge/src/strutsforge/pipeline/runner.py` — added `any_rewrite_failed` flag + `auto_migrated_in_run` counter; added all-clusters-failed gate before JSP transform
- `strutsforge/tests/test_scaffold.py` — added 7 new `_parse_source_deps` / `generate_war_project` / `run_scaffold` tests
- `strutsforge/tests/test_runner.py` — updated 1 existing test exit code; added 2 new AC6/AC7 tests

## Change Log

- 2026-06-15: Story created from confirmed root cause investigation (complex-struts1-scaffold-pom-missing-deps).
- 2026-06-15: Implemented by dev agent — source-dep passthrough, all-clusters-failed abort, 9 new tests.
