"""Pipeline orchestrator — manifest-driven, idempotent, resumable (Stories 1.9, 2.2, 2.3).

Implements architecture D9 (pipeline orchestration) and D6 (transactional mutation).
Stage sequence (v1, --no-ai):
    1. Doctor preflight
    2. Inventory (scan)
    3. Plan
    4. Scaffold
    5. OpenRewrite transform per cluster (commit-per-cluster + rollback on failure)
    6. JSP transform + gap-marking
    7. Verify T0 (mvn compile), T1 (boot), T2 (JSP render)
"""

from __future__ import annotations

import csv as _csv
from pathlib import Path

from strutsforge.doctor import run_doctor
from strutsforge.engine.maven import run_rewrite
from strutsforge.engine.recipes import build_recipe_jar, get_recipe_jar_path
from strutsforge.exit_codes import ExitCode
from strutsforge.git_ops import commit_cluster, has_uncommitted_changes, init_if_needed, rollback, stage_all
from strutsforge.logging import JsonLinesLogger, get_logger
from strutsforge.agents.wrappers import generate_agent_layer
from strutsforge.pipeline.stages.ai_repair import run_ai_repair
from strutsforge.gaps.completeness import run_completeness_check
from strutsforge.gaps.exporter import export_gaps_json
from strutsforge.pipeline.stages.gap_report import run_gap_report
from strutsforge.pipeline.stages.jsp_transform import run_jsp_transform
from strutsforge.pipeline.stages.plan import run_plan
from strutsforge.pipeline.stages.report import run_report
from strutsforge.pipeline.stages.scan import run_scan
from strutsforge.pipeline.stages.scaffold import run_scaffold
from strutsforge.pipeline.stages.verify import run_verify
from strutsforge.review.residue import scan_residue, write_residue_json
from strutsforge.state.manifest import (
    count_by_type,
    init_db,
    list_artifacts,
    list_clusters,
    list_gaps,
    mark_artifacts_auto_migrated,
    reset_manifest,
    update_cluster_status,
)
from strutsforge.verify.i18n import verify_i18n_coverage
from strutsforge.state.models import ArtifactStatus, ArtifactType, ClusterStatus, GapStatus


_GAP_CSV_NAME = "com.strutsforge.recipes.tables.StrutsGapTable.csv"


def _pkg_rel(path: str) -> str:
    """Return the path relative to the Java source root, separators normalized.

    Strips src/main/java/, src/main/kotlin/, or src/java/ so that pre-scaffold
    source paths (src/java/…) and post-scaffold output paths (src/main/java/…)
    resolve to the same package-relative form for cross-matching.
    """
    norm = path.replace("\\", "/")
    for marker in ("src/main/java/", "src/main/kotlin/", "src/java/"):
        idx = norm.find(marker)
        if idx != -1:
            return norm[idx + len(marker):]
    return norm


def _ingest_gap_csv(output_dir: Path) -> set[str] | None:
    """Return package-relative gap paths from the latest StrutsGapTable CSV, or None if absent.

    Returns None (not empty set) when the CSV is absent so callers can distinguish
    "no data — skip reconciliation" from "CSV present, zero gaps — all converted".

    Only the NEWEST timestamp directory is examined. If OpenRewrite created a newer
    directory but crashed before writing the CSV (partial cluster failure), this returns
    None rather than falling back to a stale CSV from a previous run — which would
    incorrectly mark artifacts AUTO_MIGRATED that are still gaps.
    """
    datatable_base = output_dir / "target" / "rewrite" / "datatables"
    if not datatable_base.is_dir():
        return None
    ts_dirs = sorted(
        (p for p in datatable_base.iterdir() if p.is_dir()), reverse=True
    )
    if not ts_dirs:
        return None
    csv_path = ts_dirs[0] / _GAP_CSV_NAME
    if not csv_path.is_file():
        return None
    gap_paths: set[str] = set()
    with csv_path.open(encoding="utf-8", newline="") as fh:
        reader = _csv.reader(fh)
        next(reader, None)  # column names row
        next(reader, None)  # column descriptions row
        for row in reader:
            if row and row[0]:
                gap_paths.add(_pkg_rel(row[0]))
    return gap_paths


class PipelineRunner:
    def __init__(
        self,
        app_root: Path,
        output_dir: Path | None = None,
        no_ai: bool = True,
        log: JsonLinesLogger | None = None,
        recipes_root: Path | None = None,
        verify_tiers: list[str] | None = None,
        fresh: bool = False,
        in_place: bool = False,
    ) -> None:
        self.app_root = app_root
        self.in_place = in_place
        # In-place mode migrates the working directory itself: the source IS the
        # output. Any explicit output_dir is ignored (the CLI rejects the combo).
        if in_place:
            self.output_dir = app_root
        else:
            self.output_dir = output_dir if output_dir is not None else app_root.parent / f"{app_root.name}-migrated"
        self.no_ai = no_ai
        self.log = log if log is not None else get_logger()
        self.recipes_root = recipes_root
        # Default verify_tiers: full T0→T1→T2→T3 chain (Story 5.2 adds T3)
        self.verify_tiers = verify_tiers if verify_tiers is not None else ["T0", "T1", "T2", "T3"]
        self.fresh = fresh

    def run(self) -> int:
        """Execute all pipeline stages in order; return an ExitCode int."""
        # Initialise manifest in the source app (scan/analyze work from source).
        strutsforge_dir = self.app_root / ".strutsforge"
        strutsforge_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = strutsforge_dir / "manifest.sqlite"
        conn = init_db(manifest_path)

        # Write a manifest pointer into the output dir so `strutsforge verify`
        # can locate the manifest when advancing gap statuses after T0.
        out_sf_dir = self.output_dir / ".strutsforge"
        out_sf_dir.mkdir(parents=True, exist_ok=True)
        (out_sf_dir / "manifest-path.txt").write_text(
            str(manifest_path), encoding="utf-8"
        )

        try:
            return self._run(conn)
        finally:
            conn.close()

    def _run(self, conn) -> int:  # type: ignore[no-untyped-def]
        # 1. Doctor preflight
        doctor_code = run_doctor(self.log)
        if doctor_code == int(ExitCode.TOOLCHAIN_ERROR):
            self.log.error("pipeline_aborted", reason="doctor_failed", stage="preflight")
            return int(ExitCode.TOOLCHAIN_ERROR)

        # 1b. In-place baseline: snapshot the working tree before any mutation so
        # every change is reversible via git, and a failed-rewrite rollback
        # (git clean -fd / git checkout) cannot destroy the user's originals.
        # Also gitignores .strutsforge/ so the live manifest is never tracked and
        # therefore never reverted/removed by rollback (output_dir == app_root here).
        if self.in_place:
            self._commit_inplace_baseline()

        # 2. Inventory — reset manifest if --fresh requested, then scan if empty
        if self.fresh:
            reset_manifest(conn)
            self.log.info("pipeline_manifest_reset", reason="fresh_requested")

        if count_by_type(conn):
            self.log.info("pipeline_stage_skip", stage="inventory", reason="manifest_populated")
            if any(c.status == ClusterStatus.AUTO_MIGRATED for c in list_clusters(conn)):
                self.log.warning(
                    "pipeline_stale_manifest_reuse",
                    detail="Reusing cached manifest with auto-migrated clusters; "
                           "scan/plan/migrate are skipped. Re-run with --fresh to re-scan "
                           "after source or tool changes.",
                )
        else:
            run_scan(self.app_root, conn, self.log)

        # 3. Plan — skip if clusters already exist
        if list_clusters(conn):
            self.log.info("pipeline_stage_skip", stage="plan", reason="clusters_exist")
        else:
            run_plan(self.app_root, conn, self.log)

        # 4. Scaffold — skip if output project already bootstrapped.
        # In-place mode can't gate on pom.xml (the SOURCE app may already ship a
        # Maven pom that scaffold overwrites), so it gates on a written marker.
        self.output_dir.mkdir(parents=True, exist_ok=True)
        scaffold_marker = self.output_dir / ".strutsforge" / "scaffold.done"
        if self.in_place:
            already_scaffolded = scaffold_marker.exists()
            skip_reason = "scaffold_marker"
        else:
            already_scaffolded = (self.output_dir / "pom.xml").exists()
            skip_reason = "pom_exists"
        if already_scaffolded:
            self.log.info("pipeline_stage_skip", stage="scaffold", reason=skip_reason)
            fresh_scaffold = False
        else:
            run_scaffold(self.app_root, self.output_dir, conn, self.log)
            scaffold_marker.parent.mkdir(parents=True, exist_ok=True)
            scaffold_marker.write_text("1", encoding="utf-8")
            fresh_scaffold = True

        # Initialise output dir as a git repo for transactional commits (D6)
        init_if_needed(self.output_dir, self.log)

        # 4b. Copy Struts 1 Java sources into output project so OpenRewrite can transform them.
        # Source layout: app_root/src/java/... → output_dir/src/main/java/...
        # Idempotent: existing files are overwritten silently.
        self._copy_java_sources()

        # 4c. Initial scaffold commit — track scaffold + copied sources so rollback (git clean -fd)
        # only removes files added by a failed OpenRewrite run, not the scaffold itself.
        import subprocess as _sp
        if has_uncommitted_changes(self.output_dir):
            stage_all(self.output_dir)
            _sp.run(
                ["git", "commit", "-m", "scaffold: initial Spring Boot project + source copy"],
                cwd=self.output_dir,
                capture_output=True,
            )
            self.log.info("pipeline_scaffold_committed", output_dir=str(self.output_dir))

        # 4d. Stale-manifest guard: a fresh scaffold combined with no pending clusters means the
        # output was deleted after a prior run without clearing the manifest (e.g. the user ran
        # `rm -rf` on the output dir). Reset terminal clusters to PENDING so OpenRewrite re-runs
        # them this session. Use --fresh to also re-scan and re-plan from scratch.
        pending_clusters = list_clusters(conn, status=ClusterStatus.PENDING)
        if fresh_scaffold and not pending_clusters:
            terminal = [
                c for c in list_clusters(conn)
                if c.status in (ClusterStatus.AUTO_MIGRATED, ClusterStatus.FAILED)
            ]
            if terminal:
                self.log.warning(
                    "pipeline_manifest_output_mismatch",
                    detail=(
                        "Fresh output detected but all clusters are in terminal states — "
                        "manifest is stale (output was deleted). Resetting to PENDING. "
                        "Use --fresh to also re-scan and re-plan from scratch."
                    ),
                    cluster_count=len(terminal),
                )
                for c in terminal:
                    update_cluster_status(conn, c.cluster_id, ClusterStatus.PENDING)
                pending_clusters = list_clusters(conn, status=ClusterStatus.PENDING)

        # 5. OpenRewrite transform — single run covers all pending clusters.
        # run_rewrite applies the master recipe to the entire project in one Maven invocation;
        # running it once per cluster was a noop after the first iteration because commit_cluster
        # calls git add -A, committing all OpenRewrite changes under the first cluster's name
        # and leaving nothing for subsequent iterations.
        any_failed = False
        any_rewrite_failed = False
        auto_migrated_in_run = 0

        if pending_clusters:
            recipe_jar = self._resolve_recipe_jar()
            if recipe_jar is None:
                self.log.error("pipeline_aborted", reason="recipe_jar_missing", stage="openrewrite")
                return int(ExitCode.TOOLCHAIN_ERROR)

            rewrite_result = run_rewrite(self.output_dir, recipe_jar, self.log)
            if not rewrite_result.success:
                self.log.error(
                    "pipeline_rewrite_failed",
                    stage="openrewrite",
                    exit_code=rewrite_result.exit_code,
                    cluster_count=len(pending_clusters),
                )
                for c in pending_clusters:
                    update_cluster_status(conn, c.cluster_id, ClusterStatus.FAILED)
                try:
                    rollback(self.output_dir, self.log)
                except RuntimeError as exc:
                    self.log.error("pipeline_rollback_failed", error=str(exc))
                any_failed = True
                any_rewrite_failed = True
            elif not rewrite_result.changed_files:
                self.log.error(
                    "pipeline_cluster_noop",
                    stage="openrewrite",
                    reason="no_files_changed",
                    cluster_count=len(pending_clusters),
                )
                for c in pending_clusters:
                    update_cluster_status(conn, c.cluster_id, ClusterStatus.FAILED)
                any_failed = True
            else:
                try:
                    commit_cluster(
                        self.output_dir,
                        "openrewrite-batch",
                        f"{len(pending_clusters)}-clusters",
                        "SpringController",
                        "auto",
                        self.log,
                    )
                    for c in pending_clusters:
                        update_cluster_status(conn, c.cluster_id, ClusterStatus.AUTO_MIGRATED)
                    auto_migrated_in_run = len(pending_clusters)
                except RuntimeError as exc:
                    self.log.error("pipeline_git_commit_failed", error=str(exc))
                    try:
                        rollback(self.output_dir, self.log)
                    except RuntimeError:
                        pass
                    for c in pending_clusters:
                        update_cluster_status(conn, c.cluster_id, ClusterStatus.FAILED)
                    any_failed = True

        # AC6: If OpenRewrite returned a real error (not a noop) and no clusters were
        # auto-migrated, abort with TOOLCHAIN_ERROR rather than producing misleading output.
        if any_rewrite_failed and auto_migrated_in_run == 0 and pending_clusters:
            self.log.error(
                "pipeline_all_clusters_failed",
                reason="zero_clusters_converted",
                cluster_count=len(pending_clusters),
            )
            return int(ExitCode.TOOLCHAIN_ERROR)

        # 5b. Reconcile per-artifact status with what OpenRewrite actually converted.
        # Without this, every artifact stays PENDING and the completeness sweep (step 8)
        # mislabels even successfully-converted Action classes as UNCLASSIFIED
        # "not processed by any migration pass."
        #
        # The conversion signal is the controller-package move: StrutsActionToController
        # repackages a converted Action into a `controller`/`controllers` package, while
        # by-design gaps (DispatchAction-family / abstract) are left in their `action` package.
        # We detect this from the OUTPUT FILESYSTEM (ground truth) rather than from
        # rewrite_result.changed_files: a package move deletes the tracked action file and
        # creates an UNTRACKED controller file, which `git diff` (the basis of changed_files)
        # does not report. The filesystem check also handles rollback correctly — a rolled-back
        # cluster's untracked controller files are removed by `git clean`, so they won't match.
        #
        # Only ACTION artifacts are eligible (a DispatchAction is never repackaged). FORM artifacts
        # are excluded — forms are not repackaged on conversion, so they have no path signal; they
        # ride on the deferred datatable-ingestion work. Safe-direction limitation: an action NOT in
        # an `action`/`actions` package produces no controller path and is left as a (false) gap.
        java_root = self.output_dir / "src" / "main" / "java"

        matched: list[str] = []
        for artifact in list_artifacts(conn, status=ArtifactStatus.PENDING):
            if artifact.artifact_type != ArtifactType.ACTION:
                continue
            rel = _pkg_rel(artifact.source_file)
            controller_rel = rel.replace("/actions/", "/controllers/").replace("/action/", "/controller/")
            if controller_rel == rel:
                continue  # not in an action package — no controller-move signal
            if (java_root / controller_rel).is_file():
                matched.append(artifact.source_file)
        if matched:
            mark_artifacts_auto_migrated(conn, matched)
            self.log.info("pipeline_artifacts_reconciled", marked=len(matched))

        # 5c. Datatable-based reconciliation for FORM/DYNA_FORM and non-action-package ACTION
        # artifacts. The StrutsGapTable CSV lists only the artifacts the recipe could NOT fully
        # convert. Anything PENDING and NOT in that set was converted → AUTO_MIGRATED.
        # CSV absent (None) → skip entirely; empty set → zero gaps → all eligible are converted.
        _DATATABLE_TYPES = {ArtifactType.FORM, ArtifactType.DYNA_FORM, ArtifactType.ACTION}
        gap_paths = _ingest_gap_csv(self.output_dir)
        if gap_paths is not None:
            dt_matched: list[str] = []
            for artifact in list_artifacts(conn, status=ArtifactStatus.PENDING):
                if artifact.artifact_type not in _DATATABLE_TYPES:
                    continue
                if _pkg_rel(artifact.source_file) not in gap_paths:
                    dt_matched.append(artifact.source_file)
            if dt_matched:
                mark_artifacts_auto_migrated(conn, dt_matched)
                self.log.info("pipeline_datatable_reconciled", marked=len(dt_matched))

        # 6. JSP transform + gap-marking
        run_jsp_transform(self.app_root, self.output_dir, conn, self.log, in_place=self.in_place)

        # 7. Gap-report stage: collect gaps from JSP markers + gap-open artifacts → gaps.json
        run_gap_report(self.output_dir, conn, self.log)

        # 7b. Agent-layer codegen — emit playbook + wrappers into output project
        # Runs even with --no-ai so wrappers are always present in the output project.
        generate_agent_layer(self.output_dir, self.log)

        # 7c. ai-repair stage: skipped in --no-ai mode; only entered when an agent is driving
        if not self.no_ai:
            run_ai_repair(self.output_dir, conn, self.log)

        # 8. Completeness check: promote pending → UNCLASSIFIED gaps; reconcile files vs artifacts
        completeness = run_completeness_check(conn, self.log)
        gaps_json_path = self.output_dir / ".strutsforge" / "gaps.json"
        if completeness.promoted_count > 0:
            export_gaps_json(conn, gaps_json_path)
            self.log.info(
                "gaps_json_updated_after_completeness",
                promoted=completeness.promoted_count,
            )
        if not completeness.reconciliation_ok:
            self.log.error(
                "pipeline_completeness_failed",
                unmatched_files=completeness.unmatched_files,
            )
            export_gaps_json(conn, gaps_json_path)
            return int(ExitCode.GAPS_OR_VERIFY_FAILED)

        # 8b. Deterministic Struts-residue gate (Story 1.16) — runs even with --no-ai.
        # The scaffold pom keeps struts-core/javax.servlet-api at `provided` scope
        # (pom.xml.j2:46-57), so T0 `mvn compile` is green even when unconverted Struts
        # remains. That masking is why a "successful" run later crashed with 71
        # `package org.apache.struts.actions does not exist` errors once those deps were
        # removed. Gate on residue here so an incomplete migration fails loud with an
        # open-gap count instead of a masked-green T0. Contract: the provided Struts deps
        # must remain until residue.json is clean; pom hardening is gated on that, elsewhere.
        residue_report = scan_residue(self.output_dir)
        open_gap_count = len(list_gaps(conn, status=GapStatus.GAP_OPEN))
        residue_json_path = self.output_dir / ".strutsforge" / "residue.json"

        # AC7: clean verdict requires both zero residue AND zero open gaps.
        effective_clean = residue_report.clean and open_gap_count == 0
        report_to_write = residue_report if effective_clean else residue_report.model_copy(update={"clean": False})
        write_residue_json(report_to_write, residue_json_path)

        if not effective_clean:
            self.log.error(
                "verify_residue_failed",
                total_findings=residue_report.total_findings,
                open_gaps=open_gap_count,
                by_category=residue_report.by_category,
                residue_json=str(residue_json_path),
            )
            report_text = run_report(self.output_dir, conn, self.log, no_ai=self.no_ai)
            import typer
            typer.echo(report_text)
            return int(ExitCode.GAPS_OR_VERIFY_FAILED)

        # 8c. i18n coverage gate (Story 1.19) — fires after residue gate, before compile.
        # Fails loud when source has MESSAGE artifacts but output lacks messages.properties
        # or a MessageSource registration.  No-op when no MESSAGE artifacts exist.
        i18n_result = verify_i18n_coverage(self.output_dir, conn, self.log)
        if not i18n_result.success:
            return int(ExitCode.GAPS_OR_VERIFY_FAILED)

        # 9. Verify T0→T1→T2→T3 (Story 5.2: full tier chain with manifest attribution)
        verify_result = run_verify(
            self.output_dir,
            self.log,
            verify_tiers=self.verify_tiers,
            conn=conn,
        )
        if not verify_result.success:
            _exit = (
                verify_result.exit_code
                if verify_result.exit_code in (int(ExitCode.GAPS_OR_VERIFY_FAILED), int(ExitCode.TOOLCHAIN_ERROR))
                else int(ExitCode.GAPS_OR_VERIFY_FAILED)
            )
            return _exit

        # Final stage: render and log coverage report
        report_text = run_report(self.output_dir, conn, self.log, no_ai=self.no_ai)
        import typer
        typer.echo(report_text)

        if any_failed:
            return int(ExitCode.GAPS_OR_VERIFY_FAILED)
        return int(ExitCode.SUCCESS)

    def _copy_java_sources(self) -> None:
        """Relocate Struts 1 Java sources into the output Spring Boot project.

        Maps app_root/src/java/** → output_dir/src/main/java/** so OpenRewrite
        finds the Struts 1 code and can transform it.  Idempotent.

        In-place mode MOVES the files (and prunes the now-empty src/java tree) so
        the originals don't linger under a non-Maven source root where the residue
        scanner would flag them and OpenRewrite would never reach them. Separate-
        output mode copies, leaving the source app untouched.

        No-op when the app already uses the standard src/main/java layout (there is
        no src/java to relocate) — OpenRewrite then transforms src/main/java in place.
        """
        import shutil

        src_root = self.app_root / "src" / "java"
        if not src_root.is_dir():
            self.log.info("copy_java_sources_skip", reason="no_src_java_dir", app_root=str(self.app_root))
            return

        dest_root = self.output_dir / "src" / "main" / "java"
        moved = 0
        for java_file in src_root.rglob("*.java"):
            rel = java_file.relative_to(src_root)
            dest = dest_root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if self.in_place:
                if dest.exists():
                    dest.unlink()
                shutil.move(str(java_file), str(dest))
            else:
                shutil.copy2(java_file, dest)
            moved += 1

        if self.in_place:
            self._prune_empty_dirs(src_root)

        self.log.info(
            "copy_java_sources_complete",
            files_copied=moved,
            dest=str(dest_root),
            relocated=self.in_place,
        )

    @staticmethod
    def _prune_empty_dirs(root: Path) -> None:
        """Remove empty directories under (and including) *root*, deepest first."""
        if not root.exists():
            return
        for d in sorted((p for p in root.rglob("*") if p.is_dir()), reverse=True):
            try:
                d.rmdir()
            except OSError:
                pass  # non-empty (held a non-java sibling) — leave it
        try:
            root.rmdir()
        except OSError:
            pass

    def _commit_inplace_baseline(self) -> None:
        """Snapshot the working tree as a recoverable git commit before mutating it.

        Ensures .strutsforge/ (live SQLite manifest + tool state) and target/ are
        gitignored so rollback's ``git clean -fd`` / ``git checkout -- .`` — which
        run on app_root in in-place mode — can never revert or delete them. Then
        commits whatever is present as the pre-migration baseline.
        """
        import subprocess as _sp

        self._ensure_gitignore()
        init_if_needed(self.app_root, self.log)
        if has_uncommitted_changes(self.app_root):
            stage_all(self.app_root)
            _sp.run(
                ["git", "commit", "-m", "strutsforge: pre-migration baseline"],
                cwd=self.app_root,
                capture_output=True,
            )
            self.log.info("pipeline_inplace_baseline_committed", app_root=str(self.app_root))
        else:
            self.log.info("pipeline_inplace_baseline_clean", app_root=str(self.app_root))

    def _ensure_gitignore(self) -> None:
        """Append tool-state / build-output ignores to app_root/.gitignore if missing."""
        gitignore = self.app_root / ".gitignore"
        existing_lines = (
            gitignore.read_text(encoding="utf-8").splitlines() if gitignore.exists() else []
        )
        existing = {line.strip() for line in existing_lines}
        needed = [".strutsforge/", "target/"]
        to_add = [n for n in needed if n not in existing]
        if not to_add:
            return
        with gitignore.open("a", encoding="utf-8") as fh:
            if existing_lines and existing_lines[-1].strip() != "":
                fh.write("\n")
            fh.write("# StrutsForge tool state / build output\n")
            for n in to_add:
                fh.write(n + "\n")

    def _resolve_recipe_jar(self) -> Path | None:
        """Locate the recipe JAR, building it if necessary."""
        if self.recipes_root is None:
            # Convention: strutsforge-recipes/ sibling of the Python project root
            self.recipes_root = Path(__file__).parent.parent.parent.parent / "strutsforge-recipes"

        jar = get_recipe_jar_path(self.recipes_root)
        if jar is not None:
            return jar
        self.log.info("recipe_jar_not_found", recipes_root=str(self.recipes_root), action="building")
        return build_recipe_jar(self.recipes_root, self.log)
