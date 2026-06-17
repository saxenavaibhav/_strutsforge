"""Verify stage: full T0→T1→T2→T3 tier chain (Stories 1.9, 2.3, 5.2).

``run_verify()`` is the pipeline integration point. It runs the requested tiers
in fixed order (T0 compile → T1 boot → T2 JSP render → T3 characterization),
stops at the first failure, records each result to the manifest (when a
connection is supplied), and returns the final VerifyResult — the first failing
tier's result, or the last passing tier's result when all requested tiers pass.
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from strutsforge.logging import JsonLinesLogger
from strutsforge.state.manifest import record_engine_run
from strutsforge.state.models import EngineRun
from strutsforge.verify.tiers import VerifyResult

# Canonical tier execution order — never reorder.
_TIER_ORDER: list[str] = ["T0", "T1", "T2", "T3"]


def run_verify(
    output_dir: Path,
    log: JsonLinesLogger,
    verify_tiers: list[str] | None = None,
    conn: sqlite3.Connection | None = None,
) -> VerifyResult:
    """Execute the requested verification tiers in canonical order.

    Args:
        output_dir:    Root of the migrated Spring Boot project.
        log:           Structured JSON-lines logger.
        verify_tiers:  Which tiers to run, e.g. ["T0", "T1"].  Defaults to all
                       four tiers when None.  Unknown tier names are silently
                       ignored so callers do not need to track which tiers exist.
        conn:          Open SQLite connection for recording tier results to the
                       manifest.  When None the results are not persisted
                       (standalone CLI path or unit tests that don't need it).

    Returns:
        The VerifyResult of the first failing tier (if any tier fails), or the
        VerifyResult of the last requested tier when all pass.  If no tiers were
        requested, returns a synthetic success result with tier="none".
    """
    # Lazy imports for all tier functions so patches on the source modules work
    # correctly in tests (patching strutsforge.verify.tiers.verify_compile etc.).
    from strutsforge.verify.tiers import verify_compile, verify_boot, verify_jsp_render  # Story 1.9, 2.3
    from strutsforge.verify.characterization import verify_characterization  # Story 5.1

    if verify_tiers is None:
        verify_tiers = list(_TIER_ORDER)

    tier_funcs = {
        "T0": verify_compile,
        "T1": verify_boot,
        "T2": verify_jsp_render,
        "T3": verify_characterization,
    }

    last_result: VerifyResult | None = None

    for tier_name in _TIER_ORDER:
        if tier_name not in verify_tiers:
            continue

        tier_fn = tier_funcs[tier_name]
        started_at = datetime.now(timezone.utc).isoformat()
        result = tier_fn(output_dir, log)
        completed_at = datetime.now(timezone.utc).isoformat()
        last_result = result

        if conn is not None:
            _record_tier(conn, result, started_at, completed_at)

        if not result.success:
            log.error(
                "verify_tier_failed",
                tier=tier_name,
                exit_code=result.exit_code,
                failed_artifacts_count=len(result.failed_artifacts),
            )
            return result  # Stop — do NOT execute subsequent tiers

        log.info("verify_tier_passed", tier=tier_name)

    if last_result is None:
        # No tiers were requested (empty verify_tiers list)
        return VerifyResult(
            tier="none",
            success=True,
            exit_code=0,
            stdout="no tiers requested",
            stderr="",
        )
    return last_result


def _record_tier(
    conn: sqlite3.Connection,
    result: VerifyResult,
    started_at: str,
    completed_at: str,
) -> None:
    """Write a single VerifyResult to the engine_runs manifest table."""
    run = EngineRun(
        run_id=f"verify-{result.tier.lower()}-{uuid.uuid4().hex[:8]}",
        stage=result.tier,
        started_at=started_at,
        completed_at=completed_at,
        success=result.success,
        exit_code=result.exit_code,
        failed_artifacts=result.failed_artifacts,
        error_detail=(
            f"{result.tier} failed: {len(result.failed_artifacts)} artifact(s)"
            if not result.success
            else None
        ),
    )
    record_engine_run(conn, run)
