# Investigation: Deterministic run on complex-struts1-app — 71 T0 compile failures and "zero changed files"

## Hand-off Brief

1. **What happened.** The deterministic migrate never ran (all clusters pre-marked `auto-migrated` ⇒ skipped), so the output is scaffold + verbatim-copied Struts; T0 later failed with 71 `org.apache.struts.actions does not exist` errors once the pom's Struts deps were removed while that residue remained. **[Confirmed]**
2. **Where the case stands.** Root cause **Confirmed (High)**: the two symptoms have **different** causes and **neither is rollback** — "zero changed files" = frozen-manifest no-op; "71 compile failures" = unconverted Struts residue meeting a Struts-less classpath. The classifier gap is real but secondary (stale in the manifest; DispatchAction stays residue by design even when classified).
3. **What's needed next.** Two tracked stories: (a) treat residual `org.apache.struts.*` in the output as a hard verify failure / block pom-hardening until gaps are closed; (b) make a populated manifest with `auto-migrated` clusters re-scannable (or fail loud) so stale state can't silently freeze a run. Recommend `bmad-create-story`.

## Case Info

| Field            | Value                                                                                          |
| ---------------- | ---------------------------------------------------------------------------------------------- |
| Ticket           | N/A                                                                                            |
| Date opened      | 2026-06-14                                                                                     |
| Status           | Concluded                                                                                       |
| System           | macOS (darwin 24.6.0); StrutsForge pipeline; JDK 21; rewrite-maven-plugin 6.23.0; Python 3.13  |
| Evidence sources | `complex-struts1-app/.strutsforge/manifest.sqlite` (engine_runs, artifacts, clusters); output `complex-struts1-app-migrated` (+git); StrutsForge source under `strutsforge/` |

## Problem Statement

User (Hypothesis #1, verbatim): *"Why does the deterministic run on complex-struts1-app produce 71 compile failures and zero changed files — separate the rollback cause from the classifier gap."* Two candidate mechanisms: (A) **rollback** — recipes changed files, a failed compile reverted them to net-zero; (B) **classifier gap** — handlers never classified, never sent to OpenRewrite, leaving uncompilable residue. Verdict: **A is Refuted; B is real but secondary; the actual proximate causes are frozen-manifest state + residue-vs-dep-removal.**

## Evidence Inventory

| Source | Status | Notes |
| ------ | ------ | ----- |
| `engine_runs` | Available | 5 rows, **all verify (T0/T1)**, no migrate-stage rows. 15:51 T0 row carries the 71-error compiler output. |
| `clusters` | Available | 8 clusters, all `auto-migrated` at 2026-06-14 10:29:04 — present **before** the failing run. |
| `artifacts` | Available | ACTION 7, DISPATCH_ACTION 1, FORM 2, UNCLASSIFIED 11; paths recorded `src/main/java/...` (output-relative). |
| Output git (`complex-struts1-app-migrated`) | Available | One commit `scaffold: initial Spring Boot project + source copy`; **no `migrate(...)` commits**. Working tree: all `com/example/struts1/*` **deleted**, `com/migrated/*` untracked, `pom.xml` modified. |
| `runner.py` skip guards + scaffold/copy/migrate flow | Available | `runner.py:77` (inventory skip), `:117` (PENDING-only migrate loop), `:101` (`_copy_java_sources`). |
| `classifier.py` | Available | `:28` DispatchAction regex; verified it *does* match `LookupDispatchAction` etc. ⇒ manifest UNCLASSIFIED labels are stale. |
| `StrutsActionToController.java` | Available | `:45,:89` DispatchAction left untransformed + gap by design. |
| Pipeline JSONL run log | **Missing** | StrutsForge logs to a stream, not a persisted `.jsonl` in `.strutsforge/`; migrate accounting reconstructed from git + clusters instead. |

## Timeline of Events

| Time (UTC) | Event | Source | Confidence |
| ---------- | ----- | ------ | ---------- |
| 2026-06-14 10:29:04 | 8 clusters already `auto-migrated` (from an earlier run/seed) | clusters table | Confirmed |
| (scaffold) | Output commit: Spring Boot skeleton + **verbatim copy** of all Struts Java into `com.example.struts1.*`; **no migrate commits** | output git log | Confirmed |
| 10:31:07 | T0 verify **pass** — unconverted residue compiles because scaffold pom ships Struts deps (masking) | engine_runs; pom.xml.j2:46-56 (prior case) | Confirmed |
| 10:31:08 | T1 verify fail "1 artifact(s)" | engine_runs | Confirmed |
| 15:37:50 | T0 verify **pass** (Struts deps still present) | engine_runs | Confirmed |
| 15:38–15:51 | `pom.xml` hardened — Struts deps removed (residue still present) | `M pom.xml` + delta between 15:37 pass and 15:51 fail | Deduced |
| 15:51:24 | T0 verify **fail "71 artifact(s)"** — `org.apache.struts.actions does not exist` across residue files | engine_runs.failed_artifacts | Confirmed |
| ~21:13–21:57 | AI/manual pass: residue **deleted**, `com.migrated.*` controllers added | git status; `.strutsforge/` mtimes | Confirmed |

## Confirmed Findings

### Finding 1: The 71 T0 failures are unconverted Struts residue, not corrupted recipe output

**Evidence:** `engine_runs` row `verify-t0-9eb38511` (15:51), `failed_artifacts`: `EmployeeDispatchAction.java:[7,33] package org.apache.struts.actions does not exist`, same for `SettingsLookupAction`, `UserMappingAction`, `WizardEventAction`, `processor/CustomRequestProcessor.java`. All at the **original** `com.example.struts1.*` package inside the output tree.

**Detail:** Struts code copied verbatim into a project whose pom no longer provides Struts. Signature of missing transformation, not broken OpenRewrite output.

### Finding 2: The deterministic migrate loop never executed — output has zero migrate commits

**Evidence:** Output git log = single `scaffold: initial Spring Boot project + source copy` (`bb68c33`); reflog shows nothing else. `clusters` all `auto-migrated` at 10:29:04. `runner.py:117`: migrate loop is `list_clusters(conn, status=PENDING)`; comment at `:117-118` states `AUTO_MIGRATED` clusters are excluded.

**Detail:** With every cluster already `auto-migrated`, the PENDING set was empty, so the OpenRewrite transform loop produced no edits and no commits. The output is scaffold + verbatim copy only. **There were no migrate edits to roll back.**

### Finding 3: The "zero changed" state is frozen-manifest, reinforced by two skip guards

**Evidence:** `runner.py:77` `if count_by_type(conn): pipeline_stage_skip stage=inventory` (skips re-scan when manifest populated); `runner.py:117` PENDING-only migrate loop.

**Detail:** A populated manifest with `auto-migrated` clusters makes a re-run a no-op for both scan and migrate. The manifest predates the current code (artifact paths `src/main/java/...`, stale UNCLASSIFIED labels), so the frozen state also carries stale classifications forward.

### Finding 4: Masking pom is why T0 first passed — false green on unconverted code

**Evidence:** T0 pass at 10:31 and 15:37 vs fail at 15:51 over the *same* residue; `M pom.xml` in working tree; scaffold `pom.xml.j2:46-56` ships `struts-core`+`javax.servlet-api` (Confirmed in prior `strutsforge-conversion-noop-investigation.md`).

**Detail:** Unconverted Struts residue compiles only while the scaffold pom carries Struts deps. Removing those deps (pom hardening) with residue still present flips T0 from green to 71 errors. The early green was a masking artifact, not evidence of conversion.

### Finding 5: Classifier gap is real but stale and secondary

**Evidence:** `classifier.py:28` `re.search(r'\bextends\s+\w*DispatchAction\b', text)` — verified to match `LookupDispatchAction`/`MappingDispatchAction`/`EventDispatchAction` (`DISPATCH match: True`). Yet the manifest labels those classes `UNCLASSIFIED`.

**Detail:** Current (uncommitted) classifier code would classify them correctly; the manifest's UNCLASSIFIED labels were written by an **older** classifier and frozen in by Finding 3. So the classifier gap is not the proximate cause of either symptom in this run — it is stale state.

### Finding 6: DispatchAction-family is residue *by design* — classifying it doesn't make it compile

**Evidence:** `StrutsActionToController.java:45` "prefer-gap-over-guess: DispatchAction is left untransformed and recorded as a gap"; `:89` `if (extendsName.endsWith("DispatchAction"))` → emits a gap and returns unchanged.

**Detail:** Even with correct classification and a healthy (non-frozen) run, `*DispatchAction` classes (and the custom `CustomRequestProcessor`) remain Struts residue awaiting AI gap-closing. That residue still fails to compile once Struts deps are removed. The structural defect is **pom-hardening / dep-removal occurring before gaps are closed**, not the classifier alone.

## Deduced Conclusions

### Deduction 1: The two symptoms have independent causes; rollback explains neither

**Based on:** Findings 1–4.
**Reasoning:** Zero-change follows from Findings 2–3 (migrate loop never ran). The 71 failures follow from Findings 1+4 (residue + dep removal). Rollback (apply-then-revert) requires migrate edits that Finding 2 shows never existed.
**Conclusion:** H1 (rollback) Refuted. "Zero changed" = frozen-manifest no-op (H3). "71 failures" = residue meeting Struts-less classpath.

### Deduction 2: A `--no-ai` run cannot, by design, produce a compiling output once the pom is hardened

**Based on:** Findings 4, 6.
**Reasoning:** `--no-ai` intentionally leaves gaps (DispatchAction, custom processors) as residue; that residue only compiles under the masking pom. Hardening the pom before AI gap-closing guarantees `org.apache.struts.*` compile errors.
**Conclusion:** The verify gate must either keep Struts deps until gaps are closed, or treat residual `org.apache.struts.*` imports in the output as an explicit gate failure — not a raw compile error surfaced after the fact.

## Hypothesized Paths

### Hypothesis 1 (user premise, Mechanism A): Rollback caused net-zero
**Status:** **Refuted.** **Resolution:** Finding 2 — no migrate commits ever existed in the output; the migrate loop was skipped (empty PENDING set). Nothing was applied, so nothing was rolled back.

### Hypothesis 2 (Mechanism B): Classifier gap drives the 71 failures
**Status:** **Partially Confirmed, Secondary.** **Resolution:** Findings 5–6 — the gap is real but the manifest's UNCLASSIFIED labels are stale; current code classifies these supertypes, and even correctly classified DispatchAction stays residue by design. Not the proximate cause.

### Hypothesis 3: "Zero changed files" is frozen-manifest state
**Status:** **Confirmed.** **Resolution:** Findings 2–3 — clusters pre-`auto-migrated`, PENDING-only migrate loop, inventory-skip guard.

## Missing Evidence

| Gap | Impact | How to Obtain |
| --- | ------ | ------------- |
| Persisted pipeline JSONL | Would show migrate-stage events directly (currently inferred from git) | Add a file sink to `logging.py` / `--log-file`; re-run on fresh manifest |
| Exact pom delta (which Struts deps removed, by what) | Confirms Deduction 1 mechanism precisely | `git -C complex-struts1-app-migrated diff bb68c33 -- pom.xml` |

## Source Code Trace

| Element | Detail |
| ------- | ------ |
| Error origin | T0 verify compile of output; failing files `com/example/struts1/action/*DispatchAction.java`, `processor/CustomRequestProcessor.java` |
| Trigger | T0 (`mvn compile`) over output containing unconverted Struts after pom Struts-deps removed |
| Condition (symptom 1) | `runner.py:77` inventory-skip + `:117` PENDING-only migrate, with clusters pre-`auto-migrated` ⇒ migrate no-op |
| Condition (symptom 2) | Residue present (Finding 6 by-design gaps + Finding 5 stale labels) + masking pom hardened (Finding 4) |
| Related files | `runner.py:77,101,117`; `classifier.py:28,34`; `StrutsActionToController.java:45,89`; `scaffolding/templates/pom.xml.j2:46-56` |

## Conclusion

**Confidence: High.** Root cause is Confirmed with a deterministic mechanism. The premise's two symptoms have **separate** causes and **rollback is not one of them**:

- **Zero changed Java** — the deterministic migrate loop never ran. The manifest already held all 8 clusters as `auto-migrated`, so `runner.py:117` (PENDING-only) produced no edits and `runner.py:77` skipped re-scan. The output is scaffold + verbatim Struts copy; there were no edits to revert (H1 rollback **Refuted**, H3 frozen-state **Confirmed**).
- **71 compile failures** — unconverted Struts residue (`org.apache.struts.actions`) remained in the output and stopped compiling once the pom's Struts deps were removed while gaps were still open. Early T0 green was a masking artifact of the scaffold pom shipping Struts.
- **Classifier gap** — real but **secondary and stale**: current code classifies the DispatchAction subtypes; even correctly classified, DispatchAction is residue by design pending AI gap-closing.

## Recommended Next Steps

### Fix direction (by mechanism)

- **Gate on residue, not raw compile (Deduction 2, High).** Make verify fail explicitly when any `org.apache.struts.*` import remains in the output, and/or keep Struts deps in the pom until gaps are closed — so `--no-ai` runs fail with a clear "N open gaps / residue" signal instead of a downstream 71-error compile crash after pom hardening.
- **De-freeze stale manifests (Finding 3, High).** A populated manifest with `auto-migrated` clusters should be re-scannable (or the run should fail loud) rather than silently skipping inventory+migrate. At minimum, surface `pipeline_stage_skip stage=inventory` and the auto-migrated-skip prominently.
- **Classifier (Finding 5, Medium).** Ensure the uncommitted `classifier.py` regex fix is published and the manifest re-scanned; add fixtures for `LookupDispatchAction`/`MappingDispatchAction`/`EventDispatchAction`.

### Reproduction / verification plan

1. `rm complex-struts1-app/.strutsforge/manifest.sqlite` (clear frozen state); republish recipe jar (`./gradlew publishToMavenLocal`).
2. `strutsforge run complex-struts1-app --no-ai -o <fresh-out>`.
3. Expect: migrate commits present; classified Actions → `@Controller`; DispatchAction-family recorded as **gaps** (residue) — and verify should **flag the residue**, not pass-then-crash. Confirms Deductions 1–2.

## Side Findings

- **[Confirmed]** Output `complex-struts1-app-migrated` is a **mixed tree**: deterministic scaffold/copy on `bb68c33`, then an AI/manual pass deleted residue and added `com.migrated.*` controllers (untracked). Its polished appearance is **not** evidence the recipe pipeline worked — `engine_runs` + git show the deterministic engine changed no Java.
- **[Confirmed]** `artifacts.source_file` stored as `src/main/java/...` (output-relative) though source is `src/java/...`; minor path-normalization inconsistency worth a follow-up.
- **[Confirmed]** StrutsForge has no persisted JSONL run log (logs to a stream); migrate-stage accounting had to be reconstructed from git + manifest. A `--log-file` sink would make future diagnosis direct.
