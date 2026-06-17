"""Coverage report stage — renders to stdout (v1 text report, FR-8)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from strutsforge.logging import JsonLinesLogger
from strutsforge.state.manifest import (
    count_artifacts_by_status,
    count_by_type,
    count_gaps_by_type,
    count_migrated_by_type,
    list_failed_engine_runs,
    summarize_engine_phases,
)

# Human-readable target description for each Struts artifact type, used by the
# "Files Modified" summary (e.g. "40 Action classes → @Controller").
_TYPE_LABELS: dict[str, str] = {
    "ACTION": "Action classes → @Controller",
    "DISPATCH_ACTION": "DispatchAction classes → @Controller (multi-handler)",
    "FORM": "ActionForm classes → POJO + JSR-380",
    "DYNA_FORM": "DynaActionForm definitions → POJO + JSR-380",
    "FORWARD": "ActionForward forwards → view names / redirects",
    "VALIDATION": "Validator rules → JSR-380 annotations",
    "TILES": "Tiles definitions → JSP include composition",
    "MESSAGE": "MessageResources bundles → messages.properties",
    "JSP_TAG": "Struts/Tiles JSP tags → Spring <form:*> + JSTL",
    "TLD": "Custom TLD tag libraries",
    "REQUEST_PROCESSOR": "RequestProcessor → HandlerInterceptor",
    "PLUGIN": "PlugIn → @Configuration / Filter",
    "WEB_XML": "web.xml → Spring Boot configuration",
    "UNCLASSIFIED": "Unclassified artifacts",
}

_MANUAL_AUDIT_CHECKLIST = [
    "Dynamic forwards (computed at runtime via ActionForward built from strings) — "
    "verify no controller returns an unknown view name.",
    "Struts PlugIn initialisation logic (PlugIn.init()) — check SpringBootServletInitializer "
    "or a @Configuration bean replaces this.",
    "Custom RequestProcessor subclass — ensure Spring DispatcherServlet config covers the "
    "same interception logic.",
    "Validator Framework JavaScript generation (html:javascript tag) — "
    "replace with client-side validation library; no Spring MVC equivalent.",
    "Tiles layout placeholders (if tiles-defs.xml was present) — "
    "verify Thymeleaf or plain JSP includes provide equivalent layout.",
    "Session-scoped ActionForm attributes — ensure @SessionAttributes on the "
    "controller replaces Struts session scope.",
    "Message resource bundles referenced by non-standard keys — "
    "verify MessageSource loads all bundles used in JSPs.",
    "Custom TLDs (third-party or in-house tag files) — "
    "any `.tld` artifact is a gap; verify implementation or replacement.",
    "Web.xml filter/listener order — Spring Security or custom filters must be "
    "re-registered in SpringBootServletInitializer or application.properties.",
    "Context path dependencies (hard-coded `request.getContextPath()` in JSPs) — "
    "ensure `${pageContext.request.contextPath}` usage is consistent.",
]


def _load_residue(output_dir: Path) -> dict | None:
    """Read residue.json if it exists; return None when absent/unreadable."""
    residue_path = output_dir / ".strutsforge" / "residue.json"
    if not residue_path.exists():
        return None
    try:
        return json.loads(residue_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def run_report(
    output_dir: Path,
    conn: sqlite3.Connection,
    log: JsonLinesLogger,
    *,
    no_ai: bool = True,
) -> str:
    """Render the coverage report to a string and return it.

    Deterministic and works even with AI disabled (no_ai=True). FR-8 / AC 2.
    """
    status_counts = count_artifacts_by_status(conn)
    type_counts = count_by_type(conn)
    gap_type_counts = count_gaps_by_type(conn)
    failed_runs = list_failed_engine_runs(conn)

    total = sum(status_counts.values())
    auto_migrated = status_counts.get("auto-migrated", 0)
    gap_open = status_counts.get("gap-open", 0)
    resolved = status_counts.get("resolved", 0)
    failed = status_counts.get("failed", 0)
    pending = status_counts.get("pending", 0)
    ignored = status_counts.get("ignored", 0)

    auto_pct = (auto_migrated / total * 100) if total > 0 else 0.0

    lines: list[str] = []
    lines.append("=" * 60)
    lines.append("  StrutsForge Coverage Report")
    if no_ai:
        lines.append("  (--no-ai run: AI gap-closing was skipped)")
    lines.append("=" * 60)
    lines.append("")

    lines.append("## Artifact Summary")
    lines.append(f"  Total artifacts      : {total:>6}")
    lines.append(f"  Auto-migrated        : {auto_migrated:>6}  ({auto_pct:.1f}%)")
    lines.append(f"  Gap-open             : {gap_open:>6}")
    lines.append(f"  Resolved             : {resolved:>6}")
    lines.append(f"  Failed               : {failed:>6}")
    lines.append(f"  Pending (incomplete) : {pending:>6}")
    lines.append(f"  Ignored              : {ignored:>6}")
    lines.append("")

    # --- Phase Summary: deterministic OpenRewrite recipes, scaffold, verify, etc. ---
    phases = summarize_engine_phases(conn)
    lines.append("## Phase Summary")
    if phases:
        lines.append(f"  {'Phase':<16}{'Runs':>6}{'OK':>6}{'Fail':>6}{'Files':>8}")
        lines.append(f"  {'-' * 40}")
        for ph in phases:
            lines.append(
                f"  {ph['stage']:<16}{ph['runs']:>6}{ph['ok']:>6}"
                f"{ph['fail']:>6}{ph['files_changed']:>8}"
            )
    else:
        lines.append("  No engine phases recorded yet.")
    lines.append("")

    # --- Files Modified: what each artifact type was converted into ---
    migrated = count_migrated_by_type(conn)
    lines.append("## Files Modified")
    if migrated:
        total_migrated = 0
        for art_type, counts in sorted(
            migrated.items(), key=lambda kv: kv[1]["total"], reverse=True
        ):
            label = _TYPE_LABELS.get(art_type, art_type)
            n, auto, ai = counts["total"], counts["auto"], counts["ai"]
            total_migrated += n
            detail = f"({auto} deterministic" + (f", {ai} AI" if ai else "") + ")"
            lines.append(f"  {n:>4}  {label}  {detail}")
        lines.append(f"  {'-' * 56}")
        lines.append(f"  {total_migrated:>4}  files modified in total")
    else:
        lines.append("  No files modified yet.")
    lines.append("")

    lines.append("## Artifacts by Type")
    for art_type, count in sorted(type_counts.items()):
        lines.append(f"  {art_type:<30} {count:>6}")
    lines.append("")

    lines.append("## Gaps by Category")
    if gap_type_counts:
        total_gaps = sum(gap_type_counts.values())
        for gap_type, count in sorted(gap_type_counts.items()):
            lines.append(f"  {gap_type:<30} {count:>6}")
        lines.append(f"  {'TOTAL':<30} {total_gaps:>6}")
    else:
        lines.append("  No gaps recorded.")
    lines.append("")

    lines.append("## Failed Verification Items")
    if failed_runs:
        for run in failed_runs:
            tier = run.stage.upper()
            detail = (run.error_detail or "")[:120]
            cluster = run.cluster_id or "—"
            lines.append(f"  [{tier}] cluster={cluster}  {detail}")
    else:
        lines.append("  No verification failures recorded.")
    lines.append("")

    lines.append("## Struts Residue Attestation")
    residue = _load_residue(output_dir)
    if residue is None:
        lines.append("  No residue.json found — run `strutsforge review <project>` to attest.")
    elif residue.get("clean"):
        lines.append("  ✓ CLEAN — no residual Struts constructs detected.")
        lines.append("    Actions, forms, XML config, interceptors, and JSP taglibs all converted.")
    else:
        total_res = residue.get("totalFindings", 0)
        lines.append(f"  ✗ {total_res} residual Struts construct(s) remain:")
        for category, count in sorted(residue.get("byCategory", {}).items()):
            lines.append(f"    {category:<12} {count:>5}")
        lines.append("    See .strutsforge/residue.json for file/line detail.")
    lines.append("")

    lines.append("## Manual / Runtime Audit Checklist")
    lines.append("  The following risks are NOT statically discoverable.")
    lines.append("  Review each item before declaring the migration complete:")
    lines.append("")
    for i, item in enumerate(_MANUAL_AUDIT_CHECKLIST, start=1):
        lines.append(f"  {i:>2}. {item}")
    lines.append("")
    lines.append("=" * 60)

    report_text = "\n".join(lines)
    log.info(
        "report_rendered",
        total_artifacts=total,
        auto_migrated=auto_migrated,
        auto_pct=round(auto_pct, 1),
        total_gaps=sum(gap_type_counts.values()),
        failed_runs=len(failed_runs),
    )
    return report_text
