# Investigation: StrutsForge Deterministic Pipeline Bypass on Re-run

## Hand-off Brief

1. **What happened.** The `strutsforge run --all` invocation at 05:50 UTC completed in ~1.5 seconds and emitted 112 open gaps / 130 residue findings because all pipeline stages that invoke OpenRewrite were bypassed — confirmed by `pipeline_stale_manifest_reuse` and `pipeline_stage_skip` log events, and by the empty `pending_clusters` list at runtime.
2. **Where the case stands.** Root cause is Confirmed. The manifest at `/Users/Vaibhav/Downloads/complex-struts1-app/.strutsforge/manifest.sqlite` was pre-populated by a prior run at 05:07 UTC; all 11 clusters are in terminal states (1 `auto-migrated`, 10 `failed`), so `list_clusters(status=PENDING)` returns empty and the OpenRewrite loop runs 0 iterations. A secondary structural bug causes 10/11 clusters to become `failed` (noop) even in a clean run because `commit_cluster` uses `git add -A`, committing all OpenRewrite changes under the first cluster's commit and leaving nothing for subsequent iterations.
3. **What's needed next.** Re-run with `--fresh` to reset the manifest, then investigate why 10/11 clusters produce a noop — likely the secondary bug or a pom dependency gap.

## Case Info

| Field            | Value |
| ---------------- | ----- |
| Ticket           | N/A |
| Date opened      | 2026-06-15 |
| Status           | Concluded |
| System           | macOS Darwin 24.6.0, Python 3.12.7, JDK 21.0.8, Maven 3.9.16 |
| Evidence sources | strutsforge CLI source (`pipeline/runner.py`, `engine/maven.py`, `git_ops.py`), `manifest.sqlite`, run log from chat |

## Problem Statement

User reported: "In the last run with `/strutsforge-migrate` the deterministic flow ran in a few seconds and showed 112 open gaps, 130 residue findings — I don't think the deterministic pipeline even ran."

## Evidence Inventory

| Source | Status | Notes |
| ------ | ------- | ----- |
| Run log (chat) | Available | Contains `pipeline_stale_manifest_reuse` warning and stage-skip events |
| `strutsforge/src/strutsforge/pipeline/runner.py` | Available | Full source read; caching conditions at lines 150–171 and 206–210 |
| `strutsforge/src/strutsforge/engine/maven.py` | Available | `run_rewrite` runs on entire project, not per-cluster |
| `strutsforge/src/strutsforge/git_ops.py` | Available | `commit_cluster` calls `stage_all` (git add -A) — commits all changed files |
| `manifest.sqlite` (source app) | Available | 11 clusters all terminal; 8 artifacts `auto-migrated`; `engine_runs` table empty |
| Output dir (`complex-struts1-app-migrated`) | Missing | Deleted after prior run; no git history recoverable |

## Investigation Backlog

| # | Path to Explore | Priority | Status | Notes |
| - | --------------- | -------- | ------ | ----- |
| 1 | Why do 10/11 clusters fail with noop in a clean `--fresh` run? | High | Open | Secondary bug: `run_rewrite` converts all actions in one pass; subsequent per-cluster iterations find nothing to change → all `failed` |
| 2 | Does the pom.xml.j2 dep gap (`struts-extras`/`tiles`/`taglib`/`jsp-api`) cause OpenRewrite compile errors? | High | Open | Memory record suggests it does; would explain why some actions aren't converted by the recipe |
| 3 | Manifest-output sync: detect output dir deletion and auto-invalidate stale auto-migrated/failed states | Medium | Open | No current mechanism; `--fresh` is the manual workaround |

## Timeline of Events

| Time (UTC) | Event | Source | Confidence |
| ----------- | ----- | ------- | ---------- |
| 2026-06-15 05:07:04 | Prior run: scan + plan complete; 11 clusters created | `manifest.sqlite` created_at column | Confirmed |
| 05:07:04 – 05:07:58 | cluster-base-abstract: OpenRewrite ran for ~54s, converted BaseAbstractAction (and likely all other convertible actions in the same pass) | manifest updated_at=05:07:58 | Confirmed |
| 05:07:58 – 05:09:31 | Clusters 2–11: OpenRewrite ran per-cluster; each found nothing to change (already committed in iteration 1) → all `failed` with noop | manifest updated_at range | Confirmed |
| 05:09:31 | Prior run ended; output dir existed with some Spring controllers | Deduced from manifest state | Deduced |
| Unknown | Output dir (`complex-struts1-app-migrated`) was deleted | ls confirms absence | Confirmed |
| 05:50:27.779 | Current run started: `count_by_type(conn)` non-zero → `pipeline_stage_skip inventory` | Run log | Confirmed |
| 05:50:27.781 | Warning: `pipeline_stale_manifest_reuse` — scan/plan/migrate skipped | Run log | Confirmed |
| 05:50:27.786 | `pipeline_stage_skip plan reason=clusters_exist` | Run log | Confirmed |
| 05:50:27.796 | Scaffold ran (pom.xml absent in fresh output dir) | Run log `scaffold_start` | Confirmed |
| 05:50:28.049 | Raw Struts source copied to output (`copy_java_sources_complete`, 21 files) | Run log | Confirmed |
| 05:50:28.868 | Scaffold committed; OpenRewrite loop entered with `pending_clusters = []` → 0 iterations | `runner.py:206`; run log shows no `engine_run_start` event | Confirmed |
| 05:50:29.129 | Residue gate: 130 findings, 112 open gaps → exit 1 | Run log `verify_residue_failed` | Confirmed |
| 05:50:29.511 | Run complete in ~1.73s total | Log timestamp delta | Confirmed |

## Confirmed Findings

### Finding 1: OpenRewrite ran 0 iterations in the last run

**Evidence:** Run log shows no `engine_run_start` event. Log timestamps span 05:50:27.779 to 05:50:29.511 (1.73 seconds) — far too fast for any Maven invocation. `pipeline_stale_manifest_reuse` warning and two `pipeline_stage_skip` events are present.

**Detail:** `runner.py:155–163` — if `count_by_type(conn)` is non-zero (manifest has artifacts), scan is skipped. `runner.py:168–171` — if clusters exist, plan is skipped. `runner.py:206` — `pending_clusters = list_clusters(conn, status=ClusterStatus.PENDING)`. With all 11 clusters in terminal states (`auto-migrated` or `failed`), this list is empty and the loop body at `runner.py:208` never executes.

### Finding 2: Manifest is in the SOURCE app, not the output

**Evidence:** `runner.py:125–127` — `manifest_path = strutsforge_dir / "manifest.sqlite"` where `strutsforge_dir = self.app_root / ".strutsforge"`. Confirmed by `manifest.sqlite` existing at `/Users/Vaibhav/Downloads/complex-struts1-app/.strutsforge/manifest.sqlite` with data from the 05:07 run.

**Detail:** The manifest survives output-dir deletion. There is no mechanism to detect that the output has been removed and the manifest is stale relative to it.

### Finding 3: Prior run DID invoke OpenRewrite, but only one cluster produced changed files

**Evidence:** `manifest.sqlite` cluster timestamps: all created at 05:07:04, `cluster-base-abstract` updated at 05:07:58 (status `auto-migrated`), remaining 10 updated between 05:08:08 and 05:09:31 (status `failed`). Approximately 2.5 minutes of elapsed time — consistent with real Maven/OpenRewrite runs.

**Detail:** `run_rewrite` in `maven.py` runs `mvn rewrite:run` against the ENTIRE project on each call, not against one cluster's files. `commit_cluster` in `git_ops.py:70` calls `stage_all` (git add -A) before committing — so ALL files changed by OpenRewrite (across all clusters) are committed under the first cluster's commit. Subsequent per-cluster iterations find `git diff` empty → `changed_files = []` → `pipeline_cluster_noop` → `FAILED`.

### Finding 4: The 8 "auto-migrated" manifest artifacts are phantom — the actual converted files are gone

**Evidence:** Output dir does not exist (`ls` confirms). Manifest marks 6 ACTION artifacts and 1 FORM + 1 MESSAGE as `auto-migrated`, but the Spring controllers they correspond to were committed into the output dir's git — which no longer exists.

**Detail:** The current run re-ran scaffold (fresh output) and copied raw Struts source files (`copy_java_sources_complete: 21 files`). The manifest's `auto-migrated` status for those 8 artifacts does not reflect what is actually in the output. Reconciliation step 5b (`runner.py:292–303`) only checks PENDING artifacts — the already-`auto-migrated` ones are not re-checked.

## Deduced Conclusions

### Deduction 1: The 112 gaps and 130 residue findings are accurate for the current output state

**Based on:** Findings 1, 4

**Reasoning:** Raw Struts 1 sources were copied to the output; OpenRewrite did not run; all Java files are unconverted. The gap report and residue scan operate on the current output, producing correct counts for what is actually there.

**Conclusion:** The numbers are real — they reflect 100% unconverted source, not a partially-migrated state. The manifest lying about 8 "auto-migrated" artifacts inflates the auto-migrated count from 0 to 8 in the report but does not change the gap or residue counts.

### Deduction 2: Per-cluster loop is structurally broken for multi-cluster apps

**Based on:** Finding 3

**Reasoning:** `run_rewrite` processes the entire project. `commit_cluster` stages and commits ALL pending file changes. So iteration 1 converts everything and commits it all. Iterations 2–11 each find an empty diff → `pipeline_cluster_noop` → `FAILED`. Only 1 cluster can ever reach `AUTO_MIGRATED` in a normal run; the others are always `failed` by this mechanism.

**Conclusion:** The cluster-loop design assumes OpenRewrite can be scoped per-cluster (it cannot with the current Maven invocation). This is a latent bug that surfaces even in a `--fresh` run with a multi-cluster app.

## Hypothesized Paths

### Hypothesis 1: pom.xml.j2 missing struts-extras/tiles/taglib deps causes OpenRewrite compile errors

**Status:** Open

**Theory:** The scaffold pom lacks source app transitive deps → `mvn rewrite:run` fails to resolve types → recipe produces no changes for those files → those artifacts remain gaps even after a `--fresh` run.

**Supporting indicators:** Memory record ("scaffold pom hardcodes deps — pom.xml.j2 omits source app's struts-extras/tiles/taglib/jsp-api → compile fails → OpenRewrite no-ops on every file → no controllers"). Only 8 of 48 artifacts were auto-migrated in the prior run (16.7%), consistent with limited recipe coverage.

**Would confirm:** Run `--fresh`, check Maven output for `package ... does not exist` errors during `engine_run_start`; or check that StrutsGapTable CSV lists the same artifacts that are currently `gap-open`.

**Would refute:** `--fresh` run produces 0 cluster noops and more than 8 auto-migrated artifacts with the same pom.

**Resolution:** (Open — requires a `--fresh` run to observe)

## Missing Evidence

| Gap | Impact | How to Obtain |
| --- | ------- | ------------- |
| Maven stdout/stderr from the prior run's OpenRewrite invocations | Would confirm whether OpenRewrite produced compile errors (pom dep gap) or cleanly converted | Re-run with `--fresh` and add verbose Maven logging |
| `target/rewrite/datatables/*/StrutsGapTable.csv` from the prior run | Would show exactly which artifacts the recipe couldn't convert vs. which it converted in the first-cluster pass | Re-run with `--fresh`; file is generated at `output_dir/target/rewrite/datatables/<ts>/...` |
| Git history of the now-deleted output dir | Would show exactly which Spring controllers were created in the prior run | Unrecoverable — output dir deleted |

## Source Code Trace

| Element | Detail |
| ------- | ------- |
| Skip condition (inventory) | `runner.py:155` — `if count_by_type(conn):` skips scan when any artifact exists in manifest |
| Skip condition (plan) | `runner.py:168` — `if list_clusters(conn):` skips plan when any cluster exists |
| Zero-iteration OpenRewrite loop | `runner.py:206` — `pending_clusters = list_clusters(conn, status=ClusterStatus.PENDING)`; all 11 clusters in terminal state → empty list |
| Noop detection | `runner.py:231–239` — `if not rewrite_result.changed_files:` → `ClusterStatus.FAILED` |
| Why all-files-committed-in-first-cluster | `git_ops.py:70` — `commit_cluster` calls `stage_all` (git add -A) before commit |
| `--fresh` reset | `runner.py:151–153` — `if self.fresh: reset_manifest(conn)` |
| Manifest location (source app, not output) | `runner.py:125–127` — `app_root / ".strutsforge" / "manifest.sqlite"` |
| `engine_runs` table | Populated only by verify tiers (T0/T1/T2/T3) at `verify.py:108–123`, NOT by OpenRewrite runs — empty table is expected when residue gate fires before T0 verify |

## Conclusion

**Confidence:** High

The deterministic pipeline (scan → plan → OpenRewrite transform) did not run in the last invocation. This is fully confirmed by source code inspection and manifest state:
- `count_by_type(conn)` was non-zero → inventory stage skipped
- `list_clusters(conn, status=PENDING)` returned empty (all 11 clusters terminal) → OpenRewrite loop ran 0 iterations
- The entire run completed in 1.73 seconds, producing a fresh scaffold containing raw Struts source code with 0 conversions

A secondary structural bug (Deduction 2) means even a `--fresh` run will likely produce 10/11 FAILED clusters for the same reason — `run_rewrite` converts the whole project in the first cluster's iteration, leaving nothing for subsequent ones. The primary question to answer after `--fresh` is whether the recipe successfully converts the expected controllers in that first pass or fails due to pom dependency gaps (Hypothesis 1).

## Recommended Next Steps

### Fix direction

**Immediate:** Re-run with `--fresh` to force full re-scan and re-plan:
```bash
strutsforge run --all /Users/Vaibhav/Downloads/complex-struts1-app \
  --output-dir /Users/Vaibhav/Downloads/complex-struts1-app-migrated \
  --fresh
```

**Structural bug (per-cluster noop):** The per-cluster loop in `runner.py:208` calls `run_rewrite` on the entire project each iteration. Fix options:
1. Run `run_rewrite` once before the loop (convert everything in one pass), then use the datatable/filesystem signals to attribute results to clusters.
2. Scope OpenRewrite to per-cluster files via `-Drewrite.exclusions` or by filtering the recipe's scope.

**Manifest-output sync gap:** Add a guard in `_run()` that checks whether the output dir exists and whether its git log contains commits for each `AUTO_MIGRATED` cluster. If not, warn and prompt for `--fresh`.

### Diagnostic

After the `--fresh` run:
1. Check whether `engine_run_start` events appear for each cluster iteration — confirms OpenRewrite was attempted.
2. Check `target/rewrite/datatables/*/StrutsGapTable.csv` — lists artifacts the recipe couldn't convert; compare against what's still `gap-open`.
3. If Maven output shows `package ... does not exist` errors, the pom dep gap (Hypothesis 1) is confirmed and `pom.xml.j2` needs the source app's transitive deps added.

## Reproduction Plan

1. Delete output dir: `rm -rf /Users/Vaibhav/Downloads/complex-struts1-app-migrated`
2. Run WITHOUT `--fresh`: `strutsforge run --all /Users/Vaibhav/Downloads/complex-struts1-app --output-dir /Users/Vaibhav/Downloads/complex-struts1-app-migrated`
3. Observe: completes in <5 seconds, `pipeline_stale_manifest_reuse` warning, 112 gaps, 130 residue — same as the run under investigation.
4. Fix: add `--fresh` to step 2, observe full run including `engine_run_start` events and >1.73s runtime.

## Side Findings

- **`engine_runs` table empty is not a bug.** It is only written to by the T0–T3 verify tiers (`verify.py:108`). The residue gate fires before T0 in both the prior and current run, so no verify runs were recorded. This is expected behavior.
- **8 auto-migrated artifacts are phantom.** They correspond to Spring controllers committed to the now-deleted output dir. The report's "Auto-migrated: 8 (16.7%)" is misleading in the current run — effective auto-migration is 0.
- **1 of 11 clusters genuinely auto-migrated in the prior run** (`cluster-base-abstract`). The recipe CAN convert at least some Action classes; the per-cluster-noop structural bug is what hides the others.
