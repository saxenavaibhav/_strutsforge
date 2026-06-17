"""File scanner for Struts 1 app artifact discovery (Story 1.3)."""

from __future__ import annotations

import re
from pathlib import Path

from ..state.models import ArtifactType

_INCLUDE_RE = re.compile(
    r'<%@\s*include\s+file="([^"]+)"\s*%>'
    r'|<jsp:include\b[^>]*?\bpage="([^"]+)"',
    re.IGNORECASE,
)


def scan_app(app_root: Path) -> list[tuple[Path, ArtifactType]]:
    """Scan app_root recursively and return (absolute_path, ArtifactType) pairs.

    File-name classification is applied first.  Java files get ACTION/FORM by
    name only — callers should run detect_java_variants() to refine the type.
    struts-config*.xml files are skipped; their *contents* produce artifacts
    when parsed by the CLI (architecture.md §D3).
    """
    seen: set[Path] = set()
    results: list[tuple[Path, ArtifactType]] = []

    def _add(abs_path: Path, artifact_type: ArtifactType) -> None:
        resolved = abs_path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            results.append((abs_path, artifact_type))

    for path in sorted(app_root.rglob("*")):
        if not path.is_file():
            continue

        rel = path.relative_to(app_root)
        parts = rel.parts
        name = path.name

        # struts-config.xml contents produce artifacts; the file itself is not stored.
        if name.startswith("struts-config") and name.endswith(".xml"):
            continue

        if name == "web.xml":
            _add(path, ArtifactType.WEB_XML)
            continue

        # XML files inside WEB-INF
        if name.endswith(".xml") and "WEB-INF" in parts:
            if name == "validation.xml" or name.startswith("validator"):
                _add(path, ArtifactType.VALIDATION)
                continue
            if name.startswith("tiles"):
                _add(path, ArtifactType.TILES)
                continue

        # *.properties (exclude pom.properties — Maven build metadata, not messages)
        if name.endswith(".properties") and name != "pom.properties":
            _add(path, ArtifactType.MESSAGE)
            continue

        # *Action.java — initial type; detect_java_variants() may upgrade to DISPATCH_ACTION
        if name.endswith("Action.java"):
            _add(path, ArtifactType.ACTION)
            continue

        # *Form.java — initial type; detect_java_variants() may upgrade to DYNA_FORM
        if name.endswith("Form.java"):
            _add(path, ArtifactType.FORM)
            continue

        if name.endswith(".jsp") or name.endswith(".tag"):
            _add(path, ArtifactType.JSP_TAG)
            continue

        if name.endswith(".tld"):
            _add(path, ArtifactType.TLD)
            continue

        # All other *.java under src/ that did not match above
        if name.endswith(".java") and "src" in parts:
            _add(path, ArtifactType.UNCLASSIFIED)
            continue

    # JSP include discovery: expand <%@ include file="..."%> and <jsp:include page="..."/>
    jsp_paths = [p for p, t in results if t == ArtifactType.JSP_TAG and p.suffix == ".jsp"]
    for jsp in jsp_paths:
        _discover_includes(jsp, app_root, seen, results)

    return results


def _discover_includes(
    jsp: Path,
    app_root: Path,
    seen: set[Path],
    results: list[tuple[Path, ArtifactType]],
) -> None:
    try:
        text = jsp.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return

    for match in _INCLUDE_RE.finditer(text):
        include = (match.group(1) or match.group(2) or "").strip()
        if not include:
            continue

        # Try relative to the including JSP's directory first, then web-root relative
        candidate = (jsp.parent / include).resolve()
        if not candidate.exists():
            candidate = (app_root / include.lstrip("/")).resolve()

        if candidate.exists() and candidate not in seen:
            seen.add(candidate)
            results.append((candidate, ArtifactType.JSP_TAG))
