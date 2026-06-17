# Investigation: `--no-ai` run reports Action classes / folders as unconverted

## Hand-off Brief

1. **What happened.** A `--no-ai --fresh` run on `complex-struts1-app` *did* deterministically convert 6 simple Action classes to `@Controller`s, yet `gaps.json` labels **all 67 artifacts** (including the converted ones) as `UNCLASSIFIED — "not processed by any migration pass"`, while 5 other Action classes plus the `mapping`/`plugin`/`processor`/etc. folders were correctly left untouched by design.
2. **Where the case stands.** Root cause **Confirmed**: `pipeline/runner.py` never calls `mark_artifacts_auto_migrated()`, so every artifact stays `PENDING` after OpenRewrite and the completeness sweep promotes them all to `UNCLASSIFIED`. Two by-design behaviors were mistaken for bugs; two genuine secondary defects also found.
3. **What's needed next.** Wire `mark_artifacts_auto_migrated(conn, rewrite_result.changed_files)` into the engine post-processing loop in `runner.py` (the function and its tests already exist) → trivial fix, route to `bmad-quick-dev`.

## Case Info

| Field            | Value                                                                      |
| ---------------- | -------------------------------------------------------------------------- |
| Ticket           | N/A                                                                        |
| Date opened      | 2026-06-15                                                                 |
| Status           | Concluded                                                                  |
| System           | macOS (darwin 24.6.0); `uv run strutsforge run --no-ai --fresh`            |
| Evidence sources | source code, run output dir `complex-struts1-app-migrated`, `gaps.json`    |

## Problem Statement

User reported (running `uv run strutsforge run --no-ai --fresh -o .../complex-struts1-app-migrated .../complex-struts1-app`): some Action classes were not converted (e.g. `BaseAbstractAction`, `EmployeeDispatchAction`), and `mapping`, `plugin` and many other folders' files were not changed.

This is a hypothesis. Evidence shows it is **partly a reporting artifact** (converted files mislabeled as unconverted), **partly by-design** (gaps deferred to the AI stage that `--no-ai` skips), and **partly two real secondary defects**.

## Confirmed Findings

### Finding 1: 6 Action classes WERE deterministically converted

**Evidence:** `complex-struts1-app-migrated/src/main/java/com/example/struts1/controller/{LoginAction,ChangeLocaleAction,TokenAction,StreamAction,FileUploadAction,ProcessTokenAction}.java`

**Detail:** Each was moved to the `.controller` package, had its class renamed to `*Controller` (e.g. `public class LoginController`), and received `@Controller`. So the OpenRewrite deterministic stage ran and produced output — the conversion did not silently no-op.

### Finding 2: All 67 artifacts are reported as UNCLASSIFIED "not processed by any migration pass"

**Evidence:** `complex-struts1-app-migrated/.strutsforge/gaps.json` — `Counter({'UNCLASSIFIED': 48, 'JSP_TAG': 19})`. `GAP-UNCLASS-0004` for `LoginAction.java` reads: *"Artifact 'ACTION:…/LoginAction.java' (ACTION) was not processed by any migration pass."* — yet Finding 1 proves `LoginAction` WAS processed.

**Detail:** The gap report contradicts the actual file output. Even successfully-converted classes are flagged as untouched. This is the core of the user's confusion.

### Finding 3: Only message-resource artifacts ever leave `PENDING` status

**Evidence:** `src/strutsforge/pipeline/stages/scaffold.py:113` is the only production call to `update_artifact_status(..., ArtifactStatus.AUTO_MIGRATED)`, inside the message-bundle merge loop.

**Detail:** The OpenRewrite engine post-processing in `runner.py:144-189` updates **cluster** status (`update_cluster_status`) only — it never transitions per-artifact status.

### Finding 4: `mark_artifacts_auto_migrated()` exists, is tested, but is never called in production

**Evidence:** Definition at `src/strutsforge/state/manifest.py:326`. Callers found only in `tests/test_manifest.py` and `tests/test_engine_manifest_integration.py:192`. `runner.py` does not import it (import line `runner.py:36` omits it).

**Detail:** `tests/test_engine_manifest_integration.py:4` documents the *intended* flow: `run_rewrite (mocked) → record_engine_run → mark_artifacts_auto_migrated`. The reconciliation step exists and is unit-tested but was never wired into the live pipeline (built in Story 1.5 Task 4 per the test comment; engine adapter is Story 1.5).

### Finding 5: completeness sweep promotes every still-`PENDING` artifact to UNCLASSIFIED

**Evidence:** `src/strutsforge/gaps/completeness.py:42-63` — Phase 1 lists `ArtifactStatus.PENDING` artifacts and emits a `GAP-UNCLASS-####` for each with instructions "was not processed by any migration pass."

**Detail:** This is the exact string seen in `gaps.json`, confirming the path from Finding 3/4 to the symptom.

### Finding 6: The 5 untouched Action classes are by-design recipe gaps

**Evidence:** Source `extends` clauses + `StrutsActionToController.java:88-116`:
- `EmployeeDispatchAction extends DispatchAction`, `WizardEventAction extends EventDispatchAction`, `UserMappingAction extends MappingDispatchAction`, `SettingsLookupAction extends LookupDispatchAction` → all end with `DispatchAction` → DispatchAction guard (recipe line 89) leaves them unchanged + emits a gap.
- `BaseAbstractAction` is `abstract` → abstract guard (recipe line 104) leaves it unchanged + emits a gap.

**Detail:** This is intentional "prefer-gap-over-guess" behavior. These require the AI gap-closing stage, which `--no-ai` deliberately skips. So with `--no-ai` they correctly remain unconverted. The two classes the user named (`BaseAbstractAction`, `EmployeeDispatchAction`) fall in this category — **not bugs**.

### Finding 7: `mapping`/`plugin`/`processor`/`listener`/`validator`/`tag`/`exception` have no deterministic recipe

**Evidence:** Recipe inventory `strutsforge-recipes/src/main/java/com/strutsforge/recipes/` — recipes target only Action→Controller, ActionForm→POJO, struts-config→routing, message-resources, bootstrap. No recipe targets `SecureActionMapping` (custom `ActionMapping`), `DatabaseInitPlugIn` (`PlugIn`), `CustomRequestProcessor`, custom tags, validators, etc.

**Detail:** These Struts extension points are inherently AI/manual gap territory. With `--no-ai`, leaving them untouched is expected (they are correctly classified by Story 1.17's custom-extension-point classifier and routed to gaps).

## Deduced Conclusions

### Deduction 1: The runner never reconciles OpenRewrite output back to artifact state

**Based on:** Findings 1, 3, 4, 5.

**Reasoning:** OpenRewrite changes files (Finding 1) and returns `rewrite_result.changed_files`, but the runner uses that list only for a no-op check (`runner.py:161`) and cluster commit — never to mark the corresponding artifacts AUTO_MIGRATED. With the only artifact-status writer (Finding 3) limited to message bundles, every Action/Form/config/etc. artifact remains `PENDING` and is swept by completeness (Finding 5).

**Conclusion:** The "not processed by any migration pass" labels are false negatives produced by missing state reconciliation, not by missing transformations.

## Hypothesized Paths

### Hypothesis 1: Recipe-emitted gap reasons (StrutsGapTable) are discarded

**Status:** Confirmed

**Theory:** The recipe writes rich, specific gap rows via `StrutsGapTable` (e.g. "DispatchAction cannot be deterministically converted", "Abstract Action subclass…"), but the Python pipeline never ingests them, so the generic UNCLASSIFIED reason replaces them.

**Supporting indicators:** `engine/maven.py:84` passes `-Drewrite.exportDatatables=true`, yet a repo-wide search for datatable/CSV/`StrutsGap` ingestion in `src/` finds no consumer. All Action gaps in `gaps.json` carry the generic completeness string, none carry the recipe's specific reasons.

**Resolution:** Confirmed by absence of any datatable reader in `src/strutsforge/`. Secondary defect: even when gaps are legitimate (Finding 6), their actionable reason is lost.

### Hypothesis 2: Converted classes will not compile — class renamed but file not renamed

**Status:** Confirmed

**Theory:** Class renamed to `*Controller` but the `.java` file keeps its `*Action.java` name (e.g. `controller/LoginAction.java` contains `public class LoginController`). A public class whose name ≠ filename is a Java compile error.

**Supporting indicators:** Directory listing shows `controller/LoginAction.java` → `public class LoginController`; same mismatch for all 6 converted files. The recipe renames the class (`StrutsActionToController.java:156`) but OpenRewrite class rename does not move/rename the source file.

**Resolution:** Confirmed by file listing vs. `grep "public class"`. Real secondary defect in the deterministic path (independent of the reporting bug). Note: converted handlers also keep `doExecute`/`execute`-less bodies → recipe correctly emits a "no execute() in class body" gap for the base-class dispatch pattern.

## Missing Evidence

| Gap                          | Impact                                                        | How to Obtain                                      |
| ---------------------------- | ------------------------------------------------------------ | -------------------------------------------------- |
| Run JSON-lines log           | Would show `completeness_promote_pending` count + cluster outcomes per stage | Re-run with log capture; inspect `pipeline_*` events |
| `manifest.sqlite` is 0 bytes | Final manifest not persisted to disk → can't post-mortem artifact states directly (worked around via gaps.json) | Investigate manifest persistence/commit separately |

## Final Conclusion

**Confidence: High** (Confirmed root cause with deterministic evidence chain Findings 1→3→4→5).

The user observed three different things conflated into one symptom:

1. **Primary bug (reporting/state):** `mark_artifacts_auto_migrated()` is never called from `pipeline/runner.py`, so every artifact stays `PENDING` after OpenRewrite and the completeness check labels **all** of them — including the 6 that were actually converted — `UNCLASSIFIED "not processed by any migration pass."` This is the misleading report the user reacted to.
2. **By-design, not a bug:** `BaseAbstractAction` (abstract) and `EmployeeDispatchAction`/`WizardEventAction`/`UserMappingAction`/`SettingsLookupAction` (DispatchAction family), plus the `mapping`/`plugin`/`processor`/`listener`/`validator`/`tag`/`exception` folders, have no deterministic recipe and are deferred to the AI gap stage — which `--no-ai` intentionally skips.
3. **Secondary real defects:** (a) recipe-emitted gap reasons (`StrutsGapTable` datatables) are exported but never ingested, so specific gap guidance is lost; (b) converted classes are renamed `*Controller` but their files keep `*Action.java` names → will not compile.

## Fix Direction

- **Primary (trivial, highest value):** In `runner.py` engine post-processing (the per-cluster success branch, ~line 180), call `mark_artifacts_auto_migrated(conn, rewrite_result.changed_files)` and add it to the manifest import. Function + tests already exist (`manifest.py:326`, `test_engine_manifest_integration.py:192`). This stops the false UNCLASSIFIED labels for genuinely-converted files.
- **Secondary A:** Ingest OpenRewrite datatable output (the `StrutsGapTable` CSV produced by `-Drewrite.exportDatatables=true`) into `upsert_gap`, so DispatchAction/abstract/no-execute gaps carry their specific reasons instead of the generic completeness string.
- **Secondary B:** Rename the source file when the recipe renames the class (`*Action.java` → `*Controller.java`), or use an OpenRewrite type-rename that relocates the file, so output compiles.
- **Note:** the changed_files paths are post-scaffold (`src/main/java/.../controller/…`) while artifact `source_file` values are pre-scaffold (`src/java/.../action/…`). The wiring fix must reconcile these (path mapping) or `mark_artifacts_auto_migrated`'s `source_file = ?` match will silently miss — verify the join key when implementing.
```

## Reproduction Plan

1. `uv run strutsforge run --no-ai --fresh -o /tmp/out /path/to/complex-struts1-app`
2. `ls /tmp/out/src/main/java/com/example/struts1/controller/` → confirms `*Controller` classes exist (conversion happened).
3. `python3 -c "import json;d=json.load(open('/tmp/out/.strutsforge/gaps.json'));print({g['id']:g['instructions'][:40] for g in d['gaps'] if 'LoginAction' in g.get('sourceFile','')})"` → confirms the converted file is still labeled "not processed by any migration pass."
