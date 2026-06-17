---
baseline_commit: NO_VCS
---

# Story 1.16: Deterministic Struts-residue verify gate — fail `--no-ai` loud on residual `org.apache.struts.*` instead of a masked-green-then-71-error crash

Status: review

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a StrutsForge user running `strutsforge run --no-ai`,
I want the deterministic pipeline to scan the output project for residual Struts constructs and fail the run with an explicit "N residual Struts construct(s) remain" report whenever any `org.apache.struts.*` import (or unconverted `extends *Action/*Form/*DispatchAction`) survives,
so that a green T0 compile — which the scaffold pom masks by shipping `struts-core`/`javax.servlet-api` at `provided` scope — can no longer hide unconverted code that later crashes with dozens of cryptic `package org.apache.struts.actions does not exist` errors once those deps are removed.

## Context (why this story exists)

Investigation `complex-struts1-compile-failures-investigation.md` (2026-06-14) confirmed: a `--no-ai` run left DispatchAction-family classes + a custom `RequestProcessor` as verbatim Struts residue. T0 compile passed at first (masked by the scaffold's `provided`-scope Struts deps — `pom.xml.j2:46-57`), giving a false green; when a later step removed those deps the same residue produced **71 `package org.apache.struts.actions does not exist`** errors. There is currently **no deterministic gate** that says "the migration is incomplete — N constructs still reference Struts." The residue scanner already exists (`review/residue.py`) but only runs in the AI `review` path, so `--no-ai` never produces `residue.json` and never gates on it.

## Acceptance Criteria

1. **Given** an output project whose `src/main/java/**` still contains residual Struts constructs (e.g. `import org.apache.struts.action.Action;` or `extends LookupDispatchAction`), **When** a `--no-ai` `strutsforge run` reaches the verification stage, **Then** the pipeline invokes the existing `scan_residue(output_dir)`, writes `output_dir/.strutsforge/residue.json` via the existing `write_residue_json(...)`, logs a `verify_residue_failed` event with `total_findings` and `by_category`, and the run returns `ExitCode.GAPS_OR_VERIFY_FAILED` (1).

2. **Given** that residue-present run, **When** the coverage report renders, **Then** the "Struts Residue Attestation" section shows `✗ N residual Struts construct(s) remain` with per-category counts (instead of the current `No residue.json found — run strutsforge review`), because the deterministic run now produces `residue.json`. The report is rendered to stdout on the failure path so the user sees the residue counts and the `Gap-open: N` line, not a raw compiler error dump.

3. **Given** a fully-converted output (no `org.apache.struts.*` imports and no unconverted `extends *Action/*Form/*DispatchAction` survivors), **When** verification runs, **Then** `residue.json` is written with `clean: true`, the residue gate passes, the pipeline continues to `run_verify` (T0→T3) unchanged, and a previously-SUCCESS run still returns `ExitCode.SUCCESS` (no new false failure).

4. **Given** residue is present **and** T0 would compile green (the masking case: scaffold pom keeps Struts at `provided` scope), **When** the run executes, **Then** the residue gate fires **before** `run_verify` and short-circuits the run — the masked-green compile is never presented as success, and the failure message names `.strutsforge/residue.json` for file/line detail.

5. **Given** the scaffold pom keeps `struts-core` + `javax.servlet-api` at `<scope>provided</scope>` (`scaffolding/templates/pom.xml.j2:46-57`), **Then** this story does **not** remove or alter those dependencies. The contract — "the `provided` Struts deps remain until residue is clean; removing them (pom hardening) is gated on `residue.json.clean == true`" — is documented in the gate's code comment and in this story. Pom hardening / dependency removal stays **out of scope** (it belongs to the `review`/AI hardening step), because removing Struts deps while by-design DispatchAction gaps remain would only re-introduce the cryptic compile crash this story prevents.

6. **Given** the test suite, **When** the change is applied, **Then** new tests cover: (a) residue present → gate writes `residue.json` with findings and the run returns exit 1; (b) clean tree → gate passes and `residue.json.clean == true`; (c) an integration/runner test over a fixture output containing one unconverted `*DispatchAction` asserting exit `GAPS_OR_VERIFY_FAILED` + `residue.json` written + report contains `✗`. All pre-existing passing tests still pass.

7. **Given** an output project with **zero** residual `org.apache.struts.*` but **open** gaps in `gaps.json` (any closeable artifactType — MESSAGE, VALIDATION, TILES, FORM, ACTION, JSP_TAG, …), **When** the gate runs, **Then** the "clean" verdict requires BOTH zero residue AND zero open gaps: `residue.json` MUST NOT be written with `clean: true` while `gaps.json` has open entries, and the run returns `GAPS_OR_VERIFY_FAILED` (1) with the open-gap count. _(Added by the source-vs-output coverage investigation, 2026-06-14: `residue.json clean:true/0` coexisted with 192 open gaps because the gate consulted only output residue, never the open-gap count. The two signals are now reconciled into one verdict.)_

### Out of scope

- Removing/hardening the `provided`-scope Struts deps in `pom.xml.j2` (deferred to the review/hardening step; see AC5).
- Fixing the classifier so DispatchAction subtypes classify correctly (separate concern; tracked elsewhere). This gate reports residue regardless of why it remains.
- Re-scanning / de-freezing stale `auto-migrated` manifests (separate follow-up story).
- Any change to the AI `review` path or `run_ai_repair`.

## Tasks / Subtasks

- [x] **Task 1 — Add the deterministic residue gate to the pipeline (AC: 1, 2, 4, 5)**
  - [x] Open `strutsforge/src/strutsforge/pipeline/runner.py`. Locate the completeness-check block that ends at `return int(ExitCode.GAPS_OR_VERIFY_FAILED)` (~line 202) and the `# 9. Verify T0→T1→T2→T3` block (`run_verify`, ~line 204).
  - [x] Insert a new stage **between** them (after completeness passes, before `run_verify`):
    ```python
    # 8b. Deterministic Struts-residue gate (Story 1.16) — runs even with --no-ai.
    ...
    ```
  - [x] Confirm `run_report` and `ExitCode` are already imported in `runner.py` (they are used at the tail); add the `scan_residue/write_residue_json` import inline as shown (or top-of-file, matching house style).
  - [x] Verify the clean path falls through unchanged into `run_verify` (AC3) — no early return when `residue_report.clean` is True.

- [x] **Task 2 — Unit tests for the gate (AC: 1, 3, 6)**
  - [x] In `tests/test_residue_gate.py`, added:
    - residue present: mocked dirty report → assert residue.json clean=false, run returns GAPS_OR_VERIFY_FAILED, run_verify not called.
    - clean tree: mocked clean report → assert residue.json clean=true, gate does not short-circuit, run_verify called.
  - [x] Reuse existing helpers/fixtures from `tests/test_review.py` (the `scan_residue` tests) rather than re-deriving residue assertions.

- [x] **Task 3 — Integration test over a fixture output (AC: 2, 4, 6)**
  - [x] Added `test_integration_dispatch_action_fixture_exit1_residue_json` in `tests/test_residue_gate.py`: runs pipeline against output dir with `SearchDispatchAction.java` importing `org.apache.struts.actions.*`. Asserts exit `GAPS_OR_VERIFY_FAILED`, `residue.json` present with `clean=false`, totalFindings >= 1, report text on stdout, `run_verify` not called.
  - [x] Patch/skip the real Maven `run_verify` tiers — gate fires before `run_verify` (AC4).

- [x] **Task 4 — Regression suite (AC: 6)**
  - [x] Full suite run: 12 failed (same count as baseline), 576 passed (+4 new). Pre-existing git-not-a-repo failures in `test_runner.py` count unchanged.

## Dev Notes

### Reuse — do NOT reinvent the scanner

The residue scanner already exists and is schema-validated. Use it as-is:

- `strutsforge/src/strutsforge/review/residue.py`
  - `scan_residue(project_dir: Path) -> ResidueReport` (`:147`) — walks the project, scans Java/JSP/web.xml for Struts traces (Java patterns include the `org.apache.struts` import at `:56`), returns `ResidueReport(clean, total_findings, by_category, findings)`.
  - `write_residue_json(report, output_path) -> Path` (`:196`) — persists camelCase, schema-validated `residue.json`.
- `ResidueReport` (`:100`) fields: `clean: bool`, `total_findings: int`, `by_category: dict[str,int]`, `findings: list[ResidueFinding]`.
- The coverage report already consumes `residue.json`: `pipeline/stages/report.py:40-48` (`_load_residue`) and `:121-134` (attestation rendering, including the `✗ N residual Struts construct(s) remain` line). No report changes are required — producing `residue.json` deterministically is what flips that section from "not found" to the real status.

### Current state of files being modified

- `pipeline/runner.py` — `Runner.run()` flow (verified): migrate loop → `run_jsp_transform` → `run_gap_report` → `generate_agent_layer` → (skip `run_ai_repair` when `--no-ai`) → `run_completeness_check` (can early-return `GAPS_OR_VERIFY_FAILED` at ~`:202`) → **[insert gate here]** → `run_verify` (`:204`) → exit-code logic (`:211-218`) → `run_report` + `typer.echo` (`:221-223`) → `SUCCESS`/`GAPS_OR_VERIFY_FAILED`. The gate must preserve all of this for the clean path; it only adds a new early-exit for the residue-present path.
- `verify/tiers.py` — T0 (`verify_compile`, `mvn compile`), T1 (boot), T2 (JSP). **No residue awareness** today; this story does not modify tiers.py. T0's green-on-residue behavior is the masking this gate compensates for.
- `scaffolding/templates/pom.xml.j2:46-57` — ships `struts-core` and `javax.servlet-api` at `<scope>provided</scope>` (the masking deps). **Do not edit** (AC5).

### What must be preserved (regression guardrails)

- The clean-output path must reach `run_verify` and return `SUCCESS` exactly as before (AC3). Do not early-return on `clean == true`.
- The completeness-check early-return at `:202` stays as-is; the gate runs only when completeness passes.
- `residue.json` is written on **both** clean and dirty paths (so `report.py` always has real data and the AI `review` loop's `residue_json_path` contract — `agents/wrappers.py:156` — is satisfied by `--no-ai` runs too).
- Exit-code semantics per `architecture.md §5` / `tiers.py` docstring: migration incompleteness ⇒ `1` (GAPS_OR_VERIFY_FAILED); reserve `2` (TOOLCHAIN_ERROR) for environment faults. Residue ⇒ `1`.

### Why gate before `run_verify` (not as a new tier)

Gating before `run_verify` short-circuits the masked-green T0 entirely (AC4) and yields a clean "N residual / N open gaps" signal with zero Maven invocation on the failure path — matching FR-12 ("honest coverage still reported" under `--no-ai`) and avoiding the 71-error compiler dump. Adding it inside `run_verify` would still let the misleading compile run first.

### Project Structure Notes

- New code lives in the existing `pipeline/runner.py`; no new module needed (scanner is reused from `review/residue.py`). Tests follow the existing `tests/test_runner.py` / `tests/test_review.py` conventions. This matches the established pattern (Story 1.13 added the `changed_files` noop guard in the same `runner.py` migrate loop).

### References

- [Investigation: complex-struts1-compile-failures-investigation.md] — Findings 1, 4, 6; Deduction 2 (fix direction "gate on residue, not raw compile").
- [Investigation: strutsforge-conversion-noop-investigation.md] — masking pom Side Finding (`pom.xml.j2:46-56`).
- [epics.md] — FR-7 (completeness invariant), FR-8 (coverage report even with AI disabled), FR-9 (gate every pass on a real build), FR-12 (`--no-ai` honest coverage), NFR-5 (build/test gate blocks non-compiling output).
- [Story 1.13] — precedent: fail-loud guard added to the same `runner.py` migrate flow.
- Code anchors: `review/residue.py:147,196`; `pipeline/stages/report.py:40,121`; `pipeline/runner.py:202,204`; `scaffolding/templates/pom.xml.j2:46-57`.

## Dev Agent Record

### Agent Model Used

claude-sonnet-4-6

### Debug Log References

### Completion Notes List

- Added `scan_residue`, `write_residue_json` top-level imports to `runner.py` (house style; patchable in tests).
- Added `list_gaps` to the manifest import and `GapStatus` to the models import in `runner.py`.
- Inserted gate block (stage 8b) between completeness check and `run_verify` in `PipelineRunner._run()`. Gate computes `effective_clean = residue_report.clean AND open_gap_count == 0` (AC7), writes `residue.json` on both paths (using `model_copy(update={"clean": False})` when overriding), fails loud with report echo + exit 1 on any non-clean verdict.
- Created `tests/test_residue_gate.py` with 4 tests: dirty gate (AC1/AC4), clean pass-through (AC3), open-gaps-override (AC7), integration fixture (AC2/AC4/AC6c).
- All 4 new tests pass; pre-existing failure count unchanged at 12.

### File List

- `strutsforge/src/strutsforge/pipeline/runner.py` (modified — gate block + imports)
- `strutsforge/tests/test_residue_gate.py` (new — 4 tests)

## Change Log

- **2026-06-15** — Story 1.16 implemented: added deterministic Struts-residue gate (stage 8b) to `PipelineRunner._run()`, wiring the existing `scan_residue`/`write_residue_json` into the `--no-ai` path between completeness-check and `run_verify`. AC7 reconciled: `residue.json` can only be `clean: true` when both residue scan is zero AND `gaps.json` has no open entries. Added `tests/test_residue_gate.py` with 4 tests covering ACs 1, 3, 4, 7, and integration AC2/AC6c.
