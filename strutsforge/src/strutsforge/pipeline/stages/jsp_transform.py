"""Pipeline stage: JSP deterministic transform (Stories 2.1 + 2.2).

Copies JSP/tag files from the Struts app root to the output directory, then
applies the full transform pipeline: declaration-swap + tag-level rewrites +
gap-marking, recording all gaps in the SQLite manifest.
"""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from strutsforge.exit_codes import ExitCode
from strutsforge.logging import JsonLinesLogger

# Build/VCS/tool dirs whose JSPs must never be relocated (in-place mode).
_SKIP_DIRS = {".git", "target", "build", ".strutsforge", ".venv", "node_modules", ".gradle", ".idea"}


def _copy_jsps_to_output(
    app_root: Path, output_dir: Path, log: JsonLinesLogger, in_place: bool = False
) -> int:
    """Relocate *.jsp and *.tag files from *app_root* into the webapp views dir.

    Destination: output_dir/src/main/webapp/WEB-INF/views/ (preserving relative
    path from app_root). Separate-output mode copies and skips byte-identical
    files. In-place mode (output_dir == app_root) MOVES files instead, and skips
    any source already inside the webapp tree or under a build/VCS/tool dir — so it
    never re-relocates its own output into a nested path or double-processes on
    re-run. Returns the count of files relocated.
    """
    webapp_dir = output_dir / "src" / "main" / "webapp" / "WEB-INF" / "views"
    webapp_dir.mkdir(parents=True, exist_ok=True)
    webapp_tree = output_dir / "src" / "main" / "webapp"

    jsp_files = list(app_root.rglob("*.jsp")) + list(app_root.rglob("*.tag"))
    copied = 0
    for src in jsp_files:
        try:
            rel = src.relative_to(app_root)
        except ValueError:
            rel = Path(src.name)

        if in_place:
            if any(part in _SKIP_DIRS for part in rel.parts):
                continue
            # Already under the webapp tree → it's the target (or already moved);
            # leave it for the in-place transform pass, don't relocate it.
            try:
                src.relative_to(webapp_tree)
                continue
            except ValueError:
                pass

        dest = webapp_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if in_place:
            if dest.exists():
                dest.unlink()
            shutil.move(str(src), str(dest))
            copied += 1
        else:
            if dest.exists() and dest.read_bytes() == src.read_bytes():
                continue
            shutil.copy2(src, dest)
            copied += 1

    log.info("jsps_copied", count=copied, dest=str(webapp_dir), relocated=in_place)
    return copied


def run_jsp_transform(
    app_root: Path,
    output_dir: Path,
    conn: sqlite3.Connection,
    log: JsonLinesLogger,
    in_place: bool = False,
) -> int:
    """Stage: apply full JSP transform (declarations + tags + gaps) to all JSP/tag files.

    Relocates JSP files into the output webapp dir first, then transforms in-place.
    Gaps are recorded in the manifest; they do not abort the stage.
    """
    from strutsforge.jsp.transformer import JspTransformer
    from strutsforge.state.manifest import record_gap

    _copy_jsps_to_output(app_root, output_dir, log, in_place=in_place)

    webapp_root = output_dir / "src" / "main" / "webapp"
    if not webapp_root.exists():
        log.info("jsp_transform_skipped", reason="no webapp directory in output")
        return ExitCode.SUCCESS

    jsp_files = list(webapp_root.rglob("*.jsp")) + list(webapp_root.rglob("*.tag"))
    if not jsp_files:
        log.info("jsp_transform_skipped", reason="no JSP files found")
        return ExitCode.SUCCESS

    transformer = JspTransformer()
    all_gaps = []

    for jsp_path in jsp_files:
        try:
            content = jsp_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            content = jsp_path.read_text(encoding="latin-1")
            log.warning("jsp_encoding_fallback", path=str(jsp_path), encoding="latin-1")

        new_content, gaps = transformer.transform(content)
        if new_content != content:
            jsp_path.write_text(new_content, encoding="utf-8")

        for g in gaps:
            g.source_file = str(jsp_path.relative_to(output_dir))
            record_gap(conn, g)
        all_gaps.extend(gaps)

    log.info(
        "jsp_transform_complete",
        files_processed=len(jsp_files),
        total_gaps=len(all_gaps),
    )
    return ExitCode.SUCCESS
