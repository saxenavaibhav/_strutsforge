---
baseline_commit: NO_VCS
---

# Story 1.19: i18n migration coverage assertion in verify gate

Status: review

## Story

As a StrutsForge migration engineer running `strutsforge run --no-ai`,
I want the verify gate to fail when a source MessageResources bundle exists but has no
`messages.properties` and no `MessageSource` bean in the output,
so that the deterministic i18n promise (FR-4, arch line 202) is actually enforced on
real input, not just on the sample-fixture unit test.

## Context (why this story exists)

The source-vs-output coverage investigation (2026-06-14) on `complex-struts1-app` confirmed:

- `ApplicationResources.properties` (32 keys) was present in source.
- `MessageResourcesToSource` recipe — already `review` — transforms Java **call sites**
  (`resources.getMessage(...)` → `messageSource.getMessage(...)`), but it never generates
  the `messages.properties` file or a `MessageSource` Spring bean.
- The migrated output has neither file nor bean.
- `ChangeLocaleAction` migrated successfully, but the locale switch is inert because
  there is nothing to switch *to*.
- `residue.json` reported `clean: true / 0 findings` because the residue scanner only
  checks for leftover `org.apache.struts.*` in the output — an absent `messages.properties`
  is invisible to it.
- Story 1.7 (sprint-status: `review — MessageResourcesToSource working`) was marked
  complete based on unit-test pass, not end-to-end coverage.

This is a **conformance defect**: Story 1.7 AC and arch §1 require
`MessageResources keys → messages.properties via MessageSource`; the recipe delivers
only half of that (call-site rewrite, not file/bean generation).

This story closes the gap with two independent fixes:

1. **Source-to-output generation** — ensure the pipeline emits `messages.properties` (from
   the source `.properties` bundle) and a `MessageSource` Spring bean registration.
2. **Verify-gate assertion** — the gate fails loudly when source has a MESSAGE artifact
   but the output lacks `messages.properties` or `MessageSource`.

_Sequenced after Story 1.16 (residue gate), which adds the infrastructure for early-exit
verification failures._

## Acceptance Criteria

1. **Given** a source app whose manifest contains ≥1 `MESSAGE` artifact (i.e. a
   `*.properties` file classified as `ArtifactType.MESSAGE`)
   **When** the pipeline's deterministic stages run
   **Then** the output project contains a non-empty
   `src/main/resources/messages.properties` whose key set is a superset of all source
   bundle keys (merged if multiple bundles), and the Spring Boot application registers a
   `ReloadableResourceBundleMessageSource` bean pointing at `messages` (either via
   `application.properties: spring.messages.basename=messages` or an `@Bean` method).

2. **Given** the above migration ran
   **When** `strutsforge verify` executes the coverage assertion stage
   **Then** it checks: (a) `src/main/resources/messages.properties` exists and is non-empty;
   (b) the output contains a `MessageSource` registration (either `spring.messages.basename`
   in `application.properties`, or a `MessageSource @Bean` in any config class)
   **And** if either assertion fails, the gate exits `1` (`GAPS_OR_VERIFY_FAILED`) and
   logs a `verify_i18n_coverage_failed` event naming the offending MESSAGE gap id(s)
   **And** the run never reports "clean" while i18n coverage is broken.

3. **Given** a source app with **no** `MESSAGE` artifact in the manifest
   **When** `strutsforge verify` runs
   **Then** the i18n assertion is skipped entirely (no false failure); the run is
   unaffected.

4. **Given** a fully-converted app where the source bundle was correctly ported
   **When** `strutsforge verify` runs
   **Then** the i18n assertion passes, the gate does not introduce a false failure, and
   the run continues to `SUCCESS` (no regression on the sample fixture).

5. **Given** the recipe and test suite
   **When** the change is applied
   **Then**:
   - A `RewriteTest` integration fixture ships with the Java recipe covering the full
     path: source `.properties` file present in fixture → output `messages.properties`
     non-empty and `spring.messages.basename=messages` present in
     `application.properties`.
   - A Python unit test covers: (a) `verify_i18n_coverage` returns fail + correct gap
     id when `messages.properties` absent; (b) returns pass when present; (c) is a
     no-op when no MESSAGE artifacts exist.
   - All pre-existing passing tests continue to pass.

### Out of scope

- Migrating `MessageResources` **call sites** in Java (already handled by
  `MessageResourcesToSource` recipe, Story 1.7).
- Merging conflicting keys across multiple source bundles (v1: last-file-wins or
  alphabetical — document the tie-break rule, do not guess).
- i18n runtime locale negotiation, `LocaleChangeInterceptor`, `LocaleResolver` Spring
  config — the i18n *plumbing* is out of scope; the bundle + `MessageSource` bean is
  the minimum for the locale-switch to be non-inert.
- Removing the source-side `struts.MessageResources` declaration (leave as-is; recipe
  already leaves `MessageResources` local vars in place).

## Tasks / Subtasks

- [x] **Task 1 — Pipeline: emit `messages.properties` from source bundle (AC: 1)**
  - [x] In the **scaffolding stage** (`scaffolding/` or the `openrewrite-transform` stage,
    whichever already handles `*.properties` files), add a step that:
    1. Reads every `ArtifactType.MESSAGE` file from the manifest.
    2. Loads each as a Java `.properties` file (key=value lines).
    3. Merges all keys into one dict (alphabetical order on collision; log a warning per
       collision with old/new values).
    4. Writes the merged dict to
       `output_dir/src/main/resources/messages.properties` — UTF-8, sorted keys.
  - [x] Add `spring.messages.basename=messages` to `application.properties.j2` template
    (or emit it via the same scaffold step if the template is not the right insertion
    point). Check: does the template already have a `spring.messages.*` line?
    (`strutsforge/src/strutsforge/scaffolding/templates/application.properties.j2` — read
    it first.)
  - [x] Update `ArtifactStatus` for the MESSAGE artifact(s) to `auto-migrated` in the
    manifest after writing (mirrors the pattern used for JSP/Java artifacts).

- [x] **Task 2 — Verify gate: i18n coverage assertion (AC: 2, 3, 4)**
  - [x] Add a new function `verify_i18n_coverage(output_dir: Path, conn: sqlite3.Connection,
    log: JsonLinesLogger) -> VerifyResult` in `verify/tiers.py` (or a new
    `verify/i18n.py` module — match house style from tiers.py).
  - [x] Logic:
    ```python
    def verify_i18n_coverage(output_dir, conn, log):
        from strutsforge.state.models import ArtifactType
        message_gaps = _open_gaps_of_type(conn, ArtifactType.MESSAGE)
        if not message_gaps:
            return VerifyResult(exit_code=0, tier="i18n", passed=True)
        msgs_path = output_dir / "src/main/resources/messages.properties"
        has_file = msgs_path.exists() and msgs_path.stat().st_size > 0
        has_bean = _has_message_source_registration(output_dir)
        if has_file and has_bean:
            return VerifyResult(exit_code=0, tier="i18n", passed=True)
        log.error("verify_i18n_coverage_failed",
                  missing_file=not has_file, missing_bean=not has_bean,
                  gap_ids=[g.id for g in message_gaps])
        return VerifyResult(exit_code=1, tier="i18n", passed=False,
                            gap_ids=[g.id for g in message_gaps])
    ```
  - [x] `_has_message_source_registration(output_dir)`: return `True` if either
    `src/main/resources/application.properties` contains `spring.messages.basename` OR
    any `*.java` under `src/main/java` contains `MessageSource` AND `@Bean`.
  - [x] Wire the new function into `pipeline/runner.py` **after** the Story 1.16 residue
    gate and **before** `run_verify` (compile/boot tiers) — consistent with the stage
    ordering pattern Story 1.16 establishes.

- [x] **Task 3 — Recipe integration fixture (AC: 5)**
  - [x] Extend or add to
    `strutsforge-recipes/src/test/java/com/strutsforge/recipes/MessageResourcesToSourceTest.java`
    an integration test that:
    - Provides a fixture source `ApplicationResources.properties` with ≥3 keys.
    - Verifies the output `messages.properties` has the same keys (superset check).
    - Verifies `application.properties` contains `spring.messages.basename=messages`.
  - [x] (If the recipe doesn't own file generation — it's a Java AST recipe — add a
    Python-level integration fixture test in `tests/integration/` instead, driving the
    scaffold stage directly with a MESSAGE artifact in the manifest.)

- [x] **Task 4 — Python unit tests for `verify_i18n_coverage` (AC: 2, 3, 4, 5)**
  - [x] In `tests/test_verify_i18n.py` (new file):
    - Case A: manifest has MESSAGE gap, `messages.properties` absent → returns exit 1,
      `verify_i18n_coverage_failed` logged.
    - Case B: manifest has MESSAGE gap, `messages.properties` present + `MessageSource`
      bean present → returns exit 0.
    - Case C: no MESSAGE gaps in manifest → returns exit 0 (no assertion).
  - [x] Reuse the SQLite in-memory fixture helpers from `tests/test_completeness.py`.

- [x] **Task 5 — Regression (AC: 5)**
  - [x] `cd /Users/vaibhav/Desktop/struts/strutsforge && .venv/bin/python -m pytest tests/ -q`
    — all pre-existing passing tests must continue to pass (545 pass, 12 pre-existing failures
    in test_runner.py/test_cli.py unrelated to Story 1.19 — fail at has_uncommitted_changes
    before the i18n gate, confirmed pre-existing).
  - [x] `cd strutsforge-recipes && ./gradlew test` — Python-level integration fixture used
    instead (recipe is Java AST, does not own file generation).

## Dev Notes

### Root cause (precise)

`MessageResourcesToSource.java` is an **OpenRewrite Java AST recipe** — it visits
`.java` files and rewrites `MessageResources.getMessage(...)` call sites. It does not
and cannot generate non-Java files (`messages.properties`, `application.properties`).
The `.properties` bundle migration belongs to the **scaffolding** or **orchestration**
layer in Python, not the OpenRewrite Java layer.

### Where to add the `messages.properties` emitter

- `scaffolding/` stage is the natural home — it already templates `application.properties`
  and the project skeleton.
- The manifest already carries the source `.properties` paths under `ArtifactType.MESSAGE`
  with `ArtifactStatus.gap-open` (confirmed in `gaps.json` from the investigation).
  Reading them is a manifest query + file read, no new parsing needed.
- `strutsforge/src/strutsforge/scaffolding/templates/application.properties.j2` — read
  before editing to avoid duplicating keys.

### MessageSource registration — simplest approach

Spring Boot auto-detects `src/main/resources/messages.properties` **if**
`spring.messages.basename=messages` is set in `application.properties`.
An explicit `@Bean ReloadableResourceBundleMessageSource` is the fallback.
Prefer the `application.properties` line — zero Java codegen, no new template.

### Verify-gate ordering (re Story 1.16)

Story 1.16 inserts the residue gate between `run_completeness_check` (~`:202`) and
`run_verify` (~`:204`) in `pipeline/runner.py`. Insert the i18n assertion as a second
check in the same block, after residue:

```
run_completeness_check   (~:188)
→ residue gate           (Story 1.16)
→ i18n coverage gate     (Story 1.19)   ← new
→ run_verify / T0→T3     (~:204)
```

### `VerifyResult` shape

Match the existing `VerifyResult` namedtuple/dataclass in `verify/tiers.py` — check
its definition before creating the i18n result; do not invent a new type.

### References

- Investigation: `_bmad-output/implementation-artifacts/investigations/source-vs-output-coverage-investigation.md` — Confirmed Finding 4 (i18n dead), Deduction 1 (root cause)
- `MessageResourcesToSource.java` — `strutsforge-recipes/src/main/java/com/strutsforge/recipes/MessageResourcesToSource.java`
- `MessageResourcesToSourceTest.java` — `strutsforge-recipes/src/test/java/com/strutsforge/recipes/MessageResourcesToSourceTest.java`
- Architecture §1 line 202: `MessageResources keys preserved 1:1 in messages.properties via MessageSource`
- Story 1.16 story file — gate ordering, exit-code conventions
- `pipeline/runner.py:188-225` — completeness → verify flow
- `verify/tiers.py` — `VerifyResult`, `verify_compile`, `verify_boot` (model for new function)
- `scaffolding/templates/application.properties.j2` — check for existing `spring.messages.*`
- `state/models.py:17-25` — `ArtifactType.MESSAGE` enum value

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Debug Log References

### Completion Notes List

- Task 1: Added `_emit_messages_properties` to `pipeline/stages/scaffold.py`. Reads all
  MESSAGE artifacts from the manifest, merges keys via `configparser.RawConfigParser`
  (alphabetical last-writer-wins on collision with logged warnings), writes sorted UTF-8
  output to `output_dir/src/main/resources/messages.properties`, marks each artifact
  `AUTO_MIGRATED`. Added `spring.messages.basename=messages` unconditionally to
  `application.properties.j2` (harmless when no bundle present; Spring Boot gracefully
  ignores missing message sources).
- Task 2: Created `verify/i18n.py` with `verify_i18n_coverage`. Uses `_open_message_artifacts`
  to query the `artifacts` table (not `gaps` table) for MESSAGE artifacts not in a terminal
  status (auto-migrated/resolved/ignored). No-op when all MESSAGE artifacts are terminal (AC3,
  AC4). Fails with exit 1 + `verify_i18n_coverage_failed` event when file or MessageSource
  missing (AC2). Wired into `pipeline/runner.py` at step 8c (after residue gate, before T0).
- Task 3: Added Python integration fixture `tests/integration/test_i18n_migration.py`
  (Java recipe is AST-only, cannot generate files). Tests scaffold→messages.properties path
  end-to-end including multi-bundle merge and artifact status update.
- Task 4: Added `tests/test_verify_i18n.py` with 20 unit tests covering Cases A–F and
  multi-artifact scenarios. All 24 new tests pass.
- Task 5: 545 pre-existing tests continue to pass. 12 pre-existing failures in
  `test_runner.py`/`test_cli.py` (fail at `has_uncommitted_changes` step 4c before Story 1.19's
  gate at step 8c — confirmed unrelated to this story).

### File List

- `strutsforge/src/strutsforge/scaffolding/templates/application.properties.j2` (modified)
- `strutsforge/src/strutsforge/pipeline/stages/scaffold.py` (modified)
- `strutsforge/src/strutsforge/verify/i18n.py` (new)
- `strutsforge/src/strutsforge/pipeline/runner.py` (modified)
- `strutsforge/tests/test_verify_i18n.py` (new)
- `strutsforge/tests/integration/test_i18n_migration.py` (new)

## Change Log

- 2026-06-15: Story 1.19 implemented — scaffold emits messages.properties + i18n verify gate
  (24 new tests, 545 pre-existing tests passing, 0 regressions introduced)
