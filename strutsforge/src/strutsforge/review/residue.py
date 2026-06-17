"""Deterministic Struts-residue scanner (zero AI).

Walks a migrated Spring Boot project and flags any remaining Struts 1
constructs across the five migration categories the review agent must close:

    action       Struts Action / DispatchAction subclasses → @Controller/@RestController
    form         ActionForm / ValidatorForm beans         → POJO + JSR-380 validation
    config       struts-config / tiles / validation XML     → Java @Configuration / annotations
    interceptor  RequestProcessor / PlugIn / ActionServlet  → Spring HandlerInterceptor / Filter
    view         Struts/Tiles JSP taglibs                   → Spring <form:> tags + JSTL

The scan is filename + regex based — fully static, no compilation, no AI, no
network. It returns a :class:`ResidueReport` and (optionally) writes
``residue.json`` for the agent layer to consume.

A project is ``clean`` when ``findings`` is empty: no Struts traces remain.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from strutsforge.state.models import SCHEMA_VERSION

# Directories never worth scanning (build output, VCS, tool state, venvs).
_SKIP_DIRS = {".git", "target", "build", ".strutsforge", ".venv", "node_modules", ".gradle", ".idea"}

# Files whose mere presence is residue (Struts config carried over verbatim).
# (glob pattern, category, detail, suggested Spring target)
_RESIDUE_FILES: list[tuple[str, str, str, str]] = [
    ("struts-config*.xml", "config", "Struts module configuration file", "Replace with Spring @Configuration / annotation-driven @RequestMapping; delete this file."),
    ("tiles-defs*.xml", "config", "Struts Tiles layout definitions", "Replace with JSP include-based layout or Spring layout config; delete this file."),
    ("validation.xml", "form", "Struts Validator rule bindings", "Replace with JSR-380 annotations (@NotNull/@Size/...) on the POJO form; delete this file."),
    ("validator-rules.xml", "form", "Struts Validator rule definitions", "Remove — JSR-380 supplies built-in constraints; delete this file."),
]

# Java line patterns. (compiled regex, category, detail, suggested target)
_JAVA_PATTERNS: list[tuple[re.Pattern[str], str, str, str]] = [
    (re.compile(r"\bextends\s+(?:Lookup|Mapping)?DispatchAction\b"), "action",
     "Struts DispatchAction subclass", "Split each dispatch method into a @RequestMapping handler on a @Controller; move business logic into a @Service."),
    (re.compile(r"\bextends\s+Action\b"), "action",
     "Struts Action subclass", "Refactor into a @Controller/@RestController; isolate execute() business logic into a @Service before migrating."),
    (re.compile(r"\bextends\s+(?:Validator(?:Action)?Form|Dyna(?:Validator)?ActionForm|ActionForm)\b"), "form",
     "Struts form bean", "Replace with a plain POJO using JSR-380 annotations (@NotNull/@Size) bound via @ModelAttribute."),
    (re.compile(r"\bextends\s+RequestProcessor\b"), "interceptor",
     "Custom Struts RequestProcessor", "Re-map to a Spring HandlerInterceptor (or Filter) registered via WebMvcConfigurer."),
    (re.compile(r"\bimplements\s+PlugIn\b"), "interceptor",
     "Struts PlugIn lifecycle hook", "Move init/destroy logic into a @Configuration bean (@PostConstruct/@PreDestroy) or ApplicationListener."),
    (re.compile(r"^\s*import\s+org\.apache\.struts\b"), "action",
     "Struts API import", "Remove the org.apache.struts import; use the Spring MVC equivalent (Model/BindingResult/@RequestMapping)."),
    (re.compile(r"\b(?:ActionMapping|ActionForward|ActionErrors|ActionMessages|ActionServlet)\b"), "action",
     "Struts runtime type reference", "Replace with Spring MVC types (String/ModelAndView view names, BindingResult, MessageSource)."),
]

# JSP / tag-file patterns.
_JSP_PATTERNS: list[tuple[re.Pattern[str], str, str, str]] = [
    (re.compile(r"struts\.apache\.org/tags-|jakarta\.apache\.org/struts"), "view",
     "Struts JSP taglib declaration", "Replace the taglib with Spring's form taglib (spring-form.tld) and JSTL (c:/fmt)."),
    (re.compile(r"<(?:html|bean|logic|nested)\s*:"), "view",
     "Struts JSP custom tag", "Replace with Spring <form:*> tags and JSTL (<c:*>/<fmt:*>); keep the page as JSP."),
    (re.compile(r"<tiles\s*:"), "view",
     "Struts Tiles JSP tag", "Replace with <jsp:include>/<%@ include %> layout composition or a Spring layout."),
]

# web.xml content patterns.
_WEB_XML_PATTERNS: list[tuple[re.Pattern[str], str, str, str]] = [
    (re.compile(r"org\.apache\.struts\.action\.ActionServlet"), "interceptor",
     "Struts ActionServlet registration", "Remove — Spring Boot's DispatcherServlet auto-registers; map handlers with @RequestMapping."),
    (re.compile(r"<url-pattern>\s*\*\.do\s*</url-pattern>"), "config",
     "Legacy *.do URL mapping", "Re-express the route as a @RequestMapping path on a @Controller."),
]

CATEGORY_LABELS: dict[str, str] = {
    "action": "Action classes → @Controller/@RestController",
    "form": "Form beans → POJO + JSR-380 validation",
    "config": "XML config (struts-config/tiles/validation) → Java config",
    "interceptor": "Interceptors/PlugIns/sessions → Spring filters & HandlerInterceptors",
    "view": "JSP Struts/Tiles taglibs → Spring form tags + JSTL",
}


class ResidueFinding(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    id: str
    category: str
    file: str  # path relative to project root
    line: int | None = None
    snippet: str = ""
    detail: str = ""
    suggested_target: str = ""


class ResidueReport(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    schema_version: str = SCHEMA_VERSION
    generated_at: str = ""
    project_dir: str = ""
    clean: bool = True
    total_findings: int = 0
    by_category: dict[str, int] = Field(default_factory=dict)
    findings: list[ResidueFinding] = Field(default_factory=list)


def _iter_files(project_dir: Path):
    """Yield files under project_dir, skipping build/VCS/tool directories."""
    for path in sorted(project_dir.rglob("*")):
        if not path.is_file():
            continue
        if any(part in _SKIP_DIRS for part in path.relative_to(project_dir).parts):
            continue
        yield path


def _scan_lines(
    rel: str,
    text: str,
    patterns: list[tuple[re.Pattern[str], str, str, str]],
    findings: list[ResidueFinding],
    counter: dict[str, int],
) -> None:
    for lineno, raw in enumerate(text.splitlines(), start=1):
        for regex, category, detail, target in patterns:
            if regex.search(raw):
                counter[category] = counter.get(category, 0) + 1
                findings.append(
                    ResidueFinding(
                        id=f"RES-{category.upper()}-{len(findings) + 1:04d}",
                        category=category,
                        file=rel,
                        line=lineno,
                        snippet=raw.strip()[:200],
                        detail=detail,
                        suggested_target=target,
                    )
                )
                break  # one finding per line is enough


def scan_residue(project_dir: Path) -> ResidueReport:
    """Scan a migrated project for residual Struts constructs (no AI)."""
    findings: list[ResidueFinding] = []
    counter: dict[str, int] = {}

    for path in _iter_files(project_dir):
        rel = str(path.relative_to(project_dir))
        name = path.name.lower()
        suffix = path.suffix.lower()

        # Residue-by-presence files (struts-config.xml, validation.xml, ...).
        for glob_pat, category, detail, target in _RESIDUE_FILES:
            if path.match(glob_pat):
                counter[category] = counter.get(category, 0) + 1
                findings.append(
                    ResidueFinding(
                        id=f"RES-{category.upper()}-{len(findings) + 1:04d}",
                        category=category,
                        file=rel,
                        line=None,
                        snippet=path.name,
                        detail=detail,
                        suggested_target=target,
                    )
                )
                break

        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        if suffix == ".java":
            _scan_lines(rel, text, _JAVA_PATTERNS, findings, counter)
        elif suffix in (".jsp", ".jspx", ".jspf", ".tag", ".tagx"):
            _scan_lines(rel, text, _JSP_PATTERNS, findings, counter)
        elif name == "web.xml":
            _scan_lines(rel, text, _WEB_XML_PATTERNS, findings, counter)

    return ResidueReport(
        generated_at=datetime.now(timezone.utc).isoformat(),
        project_dir=str(project_dir),
        clean=len(findings) == 0,
        total_findings=len(findings),
        by_category=dict(sorted(counter.items())),
        findings=findings,
    )


def write_residue_json(report: ResidueReport, output_path: Path) -> Path:
    """Persist a ResidueReport to residue.json (camelCase, schema-validated)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report.model_dump(by_alias=True), indent=2),
        encoding="utf-8",
    )
    return output_path
