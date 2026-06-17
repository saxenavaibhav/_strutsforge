"""StrutsForge CLI (Typer).

Subcommands (epics.md FR-13): ``scan``, ``analyze``, ``run``, ``verify``,
``report``, ``doctor``.

``scan`` (Story 1.3): discovers and classifies Struts 1 artifacts, persists
them to a SQLite manifest, and prints a human-readable summary.
``doctor`` (Story 1.2): wired to :func:`strutsforge.doctor.run_doctor`.
Remaining subcommands are stubs that exit ``0`` (real behaviour in Stories 1.4–1.9).

Exit-code contract is enforced at the process boundary by :func:`main`, which
remaps Click usage errors (Click's default exit code 2) to StrutsForge's
``USAGE_ERROR`` (3) so they don't collide with ``TOOLCHAIN_ERROR`` (2). See
:mod:`strutsforge.exit_codes`.

``doctor`` (Story 1.2): wired to :func:`strutsforge.doctor.run_doctor`; exits
``0`` when all tools are present, ``2`` (``TOOLCHAIN_ERROR``) otherwise.
"""

from __future__ import annotations

from typing import Optional

import typer

# Typer (>=0.13) vendors its own Click fork; there is no top-level ``click``
# package. ``ClickException`` is the base for usage errors (UsageError /
# NoSuchOption), which carry ``exit_code == 2``. We pin Typer, so this import
# path is stable for the project.
from typer._click import ClickException

from .doctor import run_doctor
from .exit_codes import ExitCode
from .inventory.classifier import detect_java_variants
from .inventory.parsers.struts_config import ParseError, parse_struts_config
from .inventory.scanner import scan_app
from .logging import get_logger
from .state.manifest import count_by_type, get_artifact, init_db, list_clusters, upsert_artifact
from .state.models import Artifact, ArtifactStatus, ArtifactType, FeatureVariant

app = typer.Typer(
    name="strutsforge",
    help="StrutsForge — deterministic Struts 1 → Spring Boot 4 migration CLI.",
    no_args_is_help=True,
    add_completion=False,
)

_log = get_logger()


def _stub(command: str) -> None:
    """Shared stub body: log not-implemented and exit successfully."""
    _log.info("command_not_implemented", command=command)
    raise typer.Exit(code=int(ExitCode.SUCCESS))


@app.command()
def scan(path: str = typer.Argument(..., help="Path to the Struts 1 app to scan.")) -> None:
    """Scan a Struts 1 app and record an artifact inventory."""
    from pathlib import Path as _Path

    app_root = _Path(path)

    if not app_root.is_dir():
        typer.echo(f"Error: '{path}' is not a directory.", err=True)
        raise typer.Exit(code=int(ExitCode.USAGE_ERROR))

    strutsforge_dir = app_root / ".strutsforge"
    strutsforge_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = strutsforge_dir / "manifest.sqlite"
    conn = init_db(manifest_path)

    raw_files = scan_app(app_root)

    has_unclassified = False
    artifacts: list[Artifact] = []

    for abs_path, artifact_type in raw_files:
        rel = str(abs_path.relative_to(app_root))
        variants: list[FeatureVariant] = []

        if abs_path.suffix == ".java":
            artifact_type, variants = detect_java_variants(abs_path)

        if artifact_type == ArtifactType.UNCLASSIFIED:
            has_unclassified = True

        artifact_id = f"{artifact_type.value}:{rel}"
        existing = get_artifact(conn, artifact_id)
        artifacts.append(
            Artifact(
                artifact_id=artifact_id,
                artifact_type=artifact_type,
                source_file=rel,
                feature_variants=variants,
                status=existing.status if existing is not None else ArtifactStatus.PENDING,
                cluster_id=existing.cluster_id if existing is not None else None,
            )
        )

    # Parse struts-config.xml files for RequestProcessor and PlugIn feature variants
    for sc_path in sorted(app_root.rglob("struts-config*.xml")):
        try:
            config_data = parse_struts_config(sc_path)
        except ParseError as exc:
            _log.warning("struts_config_parse_error", path=str(sc_path), error=str(exc))
            continue

        if config_data.has_custom_request_processor:
            for artifact in artifacts:
                if artifact.artifact_type in (ArtifactType.ACTION, ArtifactType.DISPATCH_ACTION):
                    if FeatureVariant.REQUEST_PROCESSOR not in artifact.feature_variants:
                        artifact.feature_variants.append(FeatureVariant.REQUEST_PROCESSOR)

        rel_sc = str(sc_path.relative_to(app_root))
        for plugin_class in config_data.plugins:
            plugin_id = f"{ArtifactType.PLUGIN.value}:{plugin_class}"
            if not any(a.artifact_id == plugin_id for a in artifacts):
                existing_plugin = get_artifact(conn, plugin_id)
                artifacts.append(
                    Artifact(
                        artifact_id=plugin_id,
                        artifact_type=ArtifactType.PLUGIN,
                        source_file=rel_sc,
                        feature_variants=[FeatureVariant.PLUG_IN],
                        status=existing_plugin.status if existing_plugin is not None else ArtifactStatus.PENDING,
                    )
                )

    for artifact in artifacts:
        upsert_artifact(conn, artifact)

    counts = count_by_type(conn)
    total = sum(counts.values())

    print("StrutsForge scan complete\n")
    print(f"{'Artifact Type':<30} {'Count':>6}")
    print("-" * 38)
    for art_type, cnt in sorted(counts.items()):
        print(f"{art_type:<30} {cnt:>6}")
    print("-" * 38)
    print(f"{'TOTAL':<30} {total:>6}")

    _log.info("scan_complete", artifact_count=total, summary=counts)

    raise typer.Exit(code=int(ExitCode.GAPS_OR_VERIFY_FAILED if has_unclassified else ExitCode.SUCCESS))


@app.command()
def analyze(path: str = typer.Argument(..., help="Path to the Struts 1 app to analyze.")) -> None:
    """List Action-clusters from the migration manifest."""
    from pathlib import Path as _Path

    app_root = _Path(path)
    if not app_root.is_dir():
        typer.echo(f"Error: '{path}' is not a directory.", err=True)
        raise typer.Exit(code=int(ExitCode.TOOLCHAIN_ERROR))

    manifest_path = app_root / ".strutsforge" / "manifest.sqlite"
    if not manifest_path.exists():
        typer.echo(
            "Error: No manifest found. Run `strutsforge scan` first to populate the manifest.",
            err=True,
        )
        raise typer.Exit(code=int(ExitCode.TOOLCHAIN_ERROR))

    conn = init_db(manifest_path)
    try:
        clusters = list_clusters(conn)
    finally:
        conn.close()

    print(f"{'Cluster ID':<40} {'Action Class':<45} {'Form Class':<35} {'JSPs':>4} {'Status':<15}")
    print("-" * 141)
    for c in clusters:
        form = c.form_class.split(".")[-1] if c.form_class else "—"
        action = c.action_class.split(".")[-1] if "." in c.action_class else c.action_class
        print(f"{c.cluster_id:<40} {action:<45} {form:<35} {len(c.jsp_files):>4} {c.status.value:<15}")
    print("-" * 141)
    print(f"Total: {len(clusters)} cluster(s)")

    raise typer.Exit(code=int(ExitCode.SUCCESS))


@app.command()
def run(
    path: str = typer.Argument(..., help="Struts 1 app to migrate."),
    no_ai: bool = typer.Option(False, "--no-ai", help="Skip AI gap-closing; deterministic only."),
    output_dir: Optional[str] = typer.Option(None, "--output-dir", "-o", help="Output project directory."),
    in_place: bool = typer.Option(
        False,
        "--in-place",
        help="Migrate the app inside its existing working directory (modify files "
        "in place + add new ones) instead of generating a '{app}-migrated' sibling. "
        "Auto-commits a git baseline first so every change is reversible. "
        "Mutually exclusive with --output-dir.",
    ),
    fresh: bool = typer.Option(False, "--fresh", help="Reset the manifest and re-scan/re-plan from scratch (discard cached state)."),
    all_phases: bool = typer.Option(
        False,
        "--all",
        help="Full agent-driven migration: deterministic pipeline → residue scan → "
        "emit orchestration playbook + migration-reviewer, then hand off to the agent. "
        "Intended to be invoked from a Copilot/Claude chat window.",
    ),
) -> None:
    """Run the full migration pipeline.

    With ``--all`` this becomes the single agent-window entrypoint: after the
    deterministic pipeline it always runs the Struts-residue scan, (re)emits the
    ``migrate-all`` orchestration playbook plus the migration-reviewer agent
    wrappers, and prints a HANDOFF block telling the driving agent how to finish
    (close gaps → review → build → summarise). The post-steps run regardless of
    the pipeline's verify outcome, since closing those gaps is the agent's job.
    """
    from pathlib import Path as _Path

    from .pipeline.runner import PipelineRunner

    if in_place and output_dir:
        typer.echo(
            "Error: --in-place and --output-dir are mutually exclusive "
            "(in-place migrates the working directory itself).",
            err=True,
        )
        raise typer.Exit(code=int(ExitCode.USAGE_ERROR))

    runner = PipelineRunner(
        app_root=_Path(path),
        output_dir=_Path(output_dir) if output_dir else None,
        no_ai=no_ai,
        log=_log,
        fresh=fresh,
        in_place=in_place,
    )
    code = runner.run()

    if all_phases:
        _emit_all_handoff(runner.output_dir)

    raise typer.Exit(code=code)


def _emit_all_handoff(output_dir) -> None:  # type: ignore[no-untyped-def]
    """`run --all` post-steps: residue scan + orchestration handoff for the agent."""
    from .agents.wrappers import generate_agent_layer
    from .review.residue import scan_residue, write_residue_json

    if not output_dir.exists():
        return

    report = scan_residue(output_dir)
    residue_path = output_dir / ".strutsforge" / "residue.json"
    write_residue_json(report, residue_path)

    # Idempotent — guarantees the orchestration + reviewer playbooks exist even
    # if the pipeline returned early before its own agent-layer stage.
    generate_agent_layer(output_dir, _log)

    _log.info("run_all_handoff", residue_findings=report.total_findings, clean=report.clean)

    gaps_path = output_dir / ".strutsforge" / "gaps.json"
    typer.echo("")
    typer.echo("=" * 64)
    typer.echo("  DETERMINISTIC PHASE COMPLETE — AGENT HANDOFF")
    typer.echo("=" * 64)
    typer.echo(f"  Output project : {output_dir}")
    typer.echo(f"  Open gaps      : see {gaps_path}")
    typer.echo(f"  Struts residue : {report.total_findings} finding(s) → {residue_path}")
    typer.echo("")
    typer.echo("  AGENT — continue the migration by following, in order:")
    typer.echo(f"    .strutsforge/playbooks/migrate-all.SKILL.md  (orchestration)")
    typer.echo("  It will: 1) close every gap-open in gaps.json,")
    typer.echo("           2) run the migration-reviewer until residue.json is empty,")
    typer.echo(f"           3) build (`mvn -f {output_dir} clean package`) and iterate,")
    typer.echo("           4) print the final migration summary.")
    typer.echo("=" * 64)


def _advance_open_gaps(project_dir, verify_passed: bool) -> None:  # type: ignore[no-untyped-def]
    """Transition all gap-open gaps in the manifest after a verify run.

    Reads the manifest location from ``project_dir/.strutsforge/manifest-path.txt``
    (written by ``strutsforge run``). No-op when the file is absent or the manifest
    does not exist (standalone verify invocations that pre-date the run).

    After exit 0 (verify_passed=True): gap-open → resolved.
    After any failure (verify_passed=False): gap-open → failed.

    Re-exports gaps.json so the agent sees updated statuses immediately.
    """
    from pathlib import Path as _Path
    from .gaps.exporter import export_gaps_json
    from .pipeline.stages.ai_repair import advance_gap_after_verify
    from .state.manifest import init_db as _init_db, list_gaps
    from .state.models import GapStatus

    manifest_ref = _Path(project_dir) / ".strutsforge" / "manifest-path.txt"
    if not manifest_ref.is_file():
        return
    manifest_path = _Path(manifest_ref.read_text(encoding="utf-8").strip())
    if not manifest_path.is_file():
        return

    gap_conn = _init_db(manifest_path)
    try:
        open_gaps = list_gaps(gap_conn, status=GapStatus.GAP_OPEN)
        for gap in open_gaps:
            advance_gap_after_verify(
                gap_conn, gap.id, verify_passed, _Path(project_dir), _log
            )
        if open_gaps:
            gaps_json_path = _Path(project_dir) / ".strutsforge" / "gaps.json"
            export_gaps_json(gap_conn, gaps_json_path)
            _log.info(
                "verify_gaps_advanced",
                count=len(open_gaps),
                result="resolved" if verify_passed else "failed",
            )
    finally:
        gap_conn.close()


@app.command()
def verify(
    path: str = typer.Argument(..., help="Migrated project directory to verify."),
    tier: str = typer.Option(
        "all",
        "--tier",
        "-t",
        help="Tier to run: t0, t1, t2, t3, all. Default: all (includes doctor preflight).",
    ),
) -> None:
    """Run the full tiered verification gate.

    Default (--tier all): doctor preflight → T0 compile → T1 boot →
    T2 JSP render → T3 characterization, stopping at the first failure.

    Pass --tier t0|t1|t2|t3 to run a single tier in isolation (no doctor
    preflight, no chaining).

    After each run, open gaps in the manifest are advanced: exit 0 marks them
    resolved; any failure marks them failed. gaps.json is re-exported so the
    driving agent sees updated statuses immediately.

    Exit codes: 0=all tiers passed, 1=tier failure, 2=toolchain/port error,
    3=bad --tier value.
    """
    from pathlib import Path as _Path

    from .verify.characterization import verify_characterization
    from .verify.tiers import verify_boot, verify_compile, verify_jsp_render

    project_dir = _Path(path)

    tier = tier.lower()
    _valid = {"all", "t0", "t1", "t2", "t3"}
    if tier not in _valid:
        typer.echo(
            f"Error: --tier must be one of {sorted(_valid)!r}, got {tier!r}.",
            err=True,
        )
        raise typer.Exit(code=int(ExitCode.USAGE_ERROR))

    run_t0 = tier in ("all", "t0")
    run_t1 = tier in ("all", "t1")
    run_t2 = tier in ("all", "t2")
    run_t3 = tier in ("all", "t3")

    # Doctor preflight — only when running the full ladder (--tier all).
    if tier == "all":
        doctor_code = run_doctor(_log)
        if doctor_code != int(ExitCode.SUCCESS):
            typer.echo(
                "[PREFLIGHT FAIL] Toolchain check failed — run `strutsforge doctor` for details.",
                err=False,
            )
            raise typer.Exit(code=int(ExitCode.TOOLCHAIN_ERROR))

    if run_t0:
        r = verify_compile(project_dir, _log)
        if not r.success:
            for artifact in r.failed_artifacts:
                typer.echo(f"[T0 FAIL] {artifact}", err=False)
            if not r.failed_artifacts:
                typer.echo("[T0 FAIL] Compilation failed — no artifact details available.", err=False)
            _advance_open_gaps(project_dir, verify_passed=False)
            raise typer.Exit(code=int(ExitCode.GAPS_OR_VERIFY_FAILED))
        typer.echo("[T0 PASS] Compile gate passed.")

    if run_t1:
        r = verify_boot(project_dir, _log)
        if not r.success:
            _exit = (
                int(ExitCode.TOOLCHAIN_ERROR)
                if r.exit_code == int(ExitCode.TOOLCHAIN_ERROR)
                else int(ExitCode.GAPS_OR_VERIFY_FAILED)
            )
            for artifact in r.failed_artifacts:
                typer.echo(f"[T1 FAIL] {artifact}", err=False)
            if not r.failed_artifacts:
                detail = r.stderr[:200].replace("\n", " ") if r.stderr else "boot timed out"
                typer.echo(f"[T1 FAIL] Boot failed: {detail}", err=False)
            _advance_open_gaps(project_dir, verify_passed=False)
            raise typer.Exit(code=_exit)
        typer.echo("[T1 PASS] Boot smoke passed.")

    if run_t2:
        r = verify_jsp_render(project_dir, _log)
        if not r.success:
            for artifact in r.failed_artifacts:
                typer.echo(f"[T2 FAIL] {artifact}", err=False)
            if not r.failed_artifacts:
                typer.echo("[T2 FAIL] JSP render check failed.", err=False)
            _advance_open_gaps(project_dir, verify_passed=False)
            raise typer.Exit(code=int(ExitCode.GAPS_OR_VERIFY_FAILED))
        typer.echo("[T2 PASS] JSP render gate passed.")

    if run_t3:
        r = verify_characterization(project_dir, _log)
        if not r.success:
            for artifact in r.failed_artifacts:
                typer.echo(f"[T3 FAIL] {artifact}", err=False)
            if not r.failed_artifacts:
                typer.echo("[T3 FAIL] Characterization replay failed.", err=False)
            # Propagate T3's specific exit code (1=parity, 2=toolchain)
            exit_code = r.exit_code if r.exit_code in (1, 2) else int(ExitCode.GAPS_OR_VERIFY_FAILED)
            _advance_open_gaps(project_dir, verify_passed=False)
            raise typer.Exit(code=exit_code)
        typer.echo("[T3 PASS] Characterization gate passed.")

    tiers_run = [
        name
        for name, active in [("T0", run_t0), ("T1", run_t1), ("T2", run_t2), ("T3", run_t3)]
        if active
    ]
    typer.echo(f"All {len(tiers_run)} verification tier(s) passed: {', '.join(tiers_run)}")
    _advance_open_gaps(project_dir, verify_passed=True)
    raise typer.Exit(code=int(ExitCode.SUCCESS))


@app.command()
def review(
    path: str = typer.Argument(..., help="Migrated Spring Boot project to review for Struts residue."),
) -> None:
    """Scan a migrated project for residual Struts constructs (deterministic, zero-AI).

    Writes ``.strutsforge/residue.json`` and prints a per-category summary.

    Exit codes: 0 = clean (no Struts traces left), 1 = residue found,
    3 = bad path. The migration-reviewer agent calls this to gate its work:
    the review is only complete when this exits 0 AND the project builds.
    """
    from pathlib import Path as _Path

    from .review.residue import CATEGORY_LABELS, scan_residue, write_residue_json

    project_dir = _Path(path)
    if not project_dir.is_dir():
        typer.echo(f"Error: '{path}' is not a directory.", err=True)
        raise typer.Exit(code=int(ExitCode.USAGE_ERROR))

    report = scan_residue(project_dir)
    residue_path = project_dir / ".strutsforge" / "residue.json"
    write_residue_json(report, residue_path)

    print("StrutsForge residue review\n")
    if report.clean:
        print("✓ CLEAN — no residual Struts constructs detected.")
    else:
        print(f"✗ {report.total_findings} residual Struts construct(s) found:\n")
        print(f"{'Category':<12} {'Count':>6}  Target")
        print("-" * 78)
        for category, count in report.by_category.items():
            label = CATEGORY_LABELS.get(category, category)
            print(f"{category:<12} {count:>6}  {label}")
        print("-" * 78)
        print(f"\nFull detail (file/line/snippet/suggested target): {residue_path}")

    _log.info("review_complete", total_findings=report.total_findings, clean=report.clean)
    raise typer.Exit(
        code=int(ExitCode.SUCCESS if report.clean else ExitCode.GAPS_OR_VERIFY_FAILED)
    )


@app.command()
def report(
    path: str = typer.Argument(..., help="Migrated project directory (contains .strutsforge/manifest.sqlite)."),
    no_ai: bool = typer.Option(False, "--no-ai", help="Mark report as produced without AI."),
) -> None:
    """Render the migration coverage report."""
    from pathlib import Path as _Path
    from .pipeline.stages.report import run_report

    project_dir = _Path(path)
    manifest_path = project_dir / ".strutsforge" / "manifest.sqlite"
    if not manifest_path.exists():
        typer.echo(
            f"Error: No manifest found at '{manifest_path}'. "
            "Run `strutsforge run` or `strutsforge scan` first.",
            err=True,
        )
        raise typer.Exit(code=int(ExitCode.USAGE_ERROR))

    conn = init_db(manifest_path)
    try:
        report_text = run_report(project_dir, conn, _log, no_ai=no_ai)
    finally:
        conn.close()

    typer.echo(report_text)
    raise typer.Exit(code=int(ExitCode.SUCCESS))


@app.command()
def doctor(path: Optional[str] = typer.Argument(None, help="(reserved — unused)")) -> None:
    """Verify the local toolchain (JDK 21 / Maven / git / Python)."""
    result = run_doctor(_log)
    raise typer.Exit(code=result)


def main() -> None:
    """Console-script entry point with the StrutsForge exit-code contract.

    Runs the Typer app with ``standalone_mode=False`` so that Click usage errors
    propagate as exceptions instead of triggering Click's own ``sys.exit(2)``.
    Usage errors are remapped to ``USAGE_ERROR`` (3); ``typer.Exit(code)`` raised
    by commands is honored verbatim (so a future ``TOOLCHAIN_ERROR`` of 2 is not
    clobbered).
    """
    try:
        code = app(standalone_mode=False)
    except typer.Abort:
        typer.echo("Aborted!", err=True)
        raise SystemExit(int(ExitCode.GAPS_OR_VERIFY_FAILED))
    except ClickException as exc:
        # `no_args_is_help` surfaces as a ClickException with exit_code 2, but it
        # is the friendly "no command given, show help" path (Typer already
        # rendered the help) — that is success, not a usage error.
        if type(exc).__name__ == "NoArgsIsHelpError":
            raise SystemExit(int(ExitCode.SUCCESS)) from None
        exc.show()
        # Real Click usage errors (unknown command/option, bad params) use
        # exit_code 2, which collides with StrutsForge's TOOLCHAIN_ERROR (2) —
        # remap them to USAGE_ERROR (3).
        if exc.exit_code == 2:
            raise SystemExit(int(ExitCode.USAGE_ERROR)) from exc
        raise SystemExit(exc.exit_code) from exc
    raise SystemExit(int(code) if code else int(ExitCode.SUCCESS))


if __name__ == "__main__":
    main()
