"""Generate a runnable Spring Boot 4 WAR project via Jinja2 templates (Story 1.8)."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import jinja2

from strutsforge import config
from strutsforge.logging import JsonLinesLogger

_SKIP_GROUP_PREFIXES = (
    "org.springframework",
    "org.apache.tomcat.embed",
)
_SKIP_COORDINATES = {
    ("jakarta.servlet.jsp.jstl", "jakarta.servlet.jsp.jstl-api"),
    ("org.glassfish.web", "jakarta.servlet.jsp.jstl"),
}

# Compile-critical Struts 1 + servlet/JSP API deps. Every Struts 1 app needs these
# to type-resolve and compile under OpenRewrite; if even one is missing, javac
# fails, the rewrite Maven plugin cannot build the LST, and EVERY recipe no-ops
# (no controllers are ever produced). They are therefore guaranteed in the
# migrated pom regardless of how complete the source pom is — the migration
# recipes strip them from the final WAR. Struts 1.3 is modular, so a source pom
# that declares only `struts-core` still needs extras/taglib/tiles added here.
_BASELINE_PROVIDED_DEPS: list[dict[str, str]] = [
    {"groupId": "org.apache.struts", "artifactId": "struts-core",    "version": "1.3.10"},
    {"groupId": "org.apache.struts", "artifactId": "struts-extras",  "version": "1.3.10"},
    {"groupId": "org.apache.struts", "artifactId": "struts-taglib",  "version": "1.3.10"},
    {"groupId": "org.apache.struts", "artifactId": "struts-tiles",   "version": "1.3.10"},
    {"groupId": "javax.servlet",     "artifactId": "javax.servlet-api",     "version": "3.1.0"},
    {"groupId": "javax.servlet.jsp", "artifactId": "javax.servlet.jsp-api", "version": "2.3.3"},
]

# Ant-app fallback (no pom to parse): the baseline plus the persistence layer a
# typical Struts 1 app compiles against.
_DEFAULT_SOURCE_DEPS: list[dict[str, str]] = [
    *_BASELINE_PROVIDED_DEPS,
    {"groupId": "org.hibernate", "artifactId": "hibernate-core", "version": "5.6.15.Final"},
]


def _merge_baseline(deps: list[dict[str, str]]) -> list[dict[str, str]]:
    """Append every _BASELINE_PROVIDED_DEPS entry not already present by coordinate.

    Source-declared versions win (a coordinate the source already pins is left
    untouched); only the missing compile-critical siblings are added.
    """
    seen = {(d["groupId"], d["artifactId"]) for d in deps}
    merged = list(deps)
    for base in _BASELINE_PROVIDED_DEPS:
        if (base["groupId"], base["artifactId"]) not in seen:
            merged.append(dict(base))
    return merged


def _parse_source_deps(app_root: Path) -> list[dict[str, str]]:
    """Return the provided-scope deps the migrated pom needs to compile.

    If app_root/pom.xml is absent or unparseable (Ant app), returns
    _DEFAULT_SOURCE_DEPS. Otherwise: parses the source pom's non-Spring/non-Tomcat
    deps, then guarantees the compile-critical Struts 1 + servlet/JSP baseline is
    present (via _merge_baseline) so a partial source pom can't starve OpenRewrite.

    Maven property placeholders (${x}) are resolved from the <properties> block.
    Deps whose groupId starts with a _SKIP_GROUP_PREFIXES entry, or whose
    (groupId, artifactId) pair is in _SKIP_COORDINATES, are excluded because the
    static pom.xml.j2 template already provides them. Deps left with an empty or
    still-unresolved (${...}) version are dropped: rendering them would produce a
    pom Maven cannot resolve, which would fail the whole build (and the baseline
    already covers the versions that actually matter for compilation).
    """
    pom_path = app_root / "pom.xml"
    if not pom_path.exists():
        return list(_DEFAULT_SOURCE_DEPS)

    try:
        tree = ET.parse(pom_path)
    except ET.ParseError:
        return list(_DEFAULT_SOURCE_DEPS)

    ns = {"m": "http://maven.apache.org/POM/4.0.0"}
    root = tree.getroot()

    props: dict[str, str] = {}
    for prop in root.findall("m:properties/*", ns):
        tag = prop.tag.split("}")[-1] if "}" in prop.tag else prop.tag
        props[tag] = (prop.text or "").strip()

    def _resolve(value: str) -> str:
        return re.sub(
            r"\$\{([^}]+)\}",
            lambda m: props.get(m.group(1), m.group(0)),
            value,
        )

    # Dedupe source deps by coordinate, preferring an entry that carries a
    # concrete version (the same coordinate can appear in both <dependencies> and
    # <dependencyManagement>).
    by_coord: dict[tuple[str, str], dict[str, str]] = {}
    for dep in root.findall(".//m:dependencies/m:dependency", ns):
        scope_el = dep.find("m:scope", ns)
        scope = (scope_el.text or "").strip() if scope_el is not None else "compile"
        if scope == "test":
            continue

        g_el = dep.find("m:groupId", ns)
        a_el = dep.find("m:artifactId", ns)
        v_el = dep.find("m:version", ns)
        if g_el is None or a_el is None:
            continue

        g = _resolve((g_el.text or "").strip())
        a = _resolve((a_el.text or "").strip())
        v = _resolve((v_el.text or "").strip()) if v_el is not None else ""

        if any(g.startswith(pfx) for pfx in _SKIP_GROUP_PREFIXES):
            continue
        if (g, a) in _SKIP_COORDINATES:
            continue
        # Drop unrenderable versions — an empty or unresolved ${...} version would
        # make the generated pom non-resolvable and fail the entire build.
        if not v or "${" in v:
            continue

        by_coord[(g, a)] = {"groupId": g, "artifactId": a, "version": v}

    return _merge_baseline(list(by_coord.values()))


def _derive_group_and_artifact(app_package: str) -> tuple[str, str]:
    """Split ``com.example.myapp`` into (``com.example``, ``myapp``)."""
    parts = app_package.rsplit(".", 1)
    if len(parts) == 2:
        return parts[0], parts[1]
    return app_package, app_package


def _app_class_name(app_name: str) -> str:
    """Convert an arbitrary name to a valid CamelCase Java class name + ``Application``.

    ``myapp`` → ``MyappApplication``, ``petstore-app`` → ``PetstoreAppApplication``.
    Hyphens and underscores become word boundaries; other non-alphanumeric chars are stripped.
    """
    parts = re.split(r"[-_]+", app_name)
    camel = "".join(p[:1].upper() + p[1:] for p in parts if p)
    return camel + "Application"


def generate_war_project(
    output_dir: Path,
    app_package: str,
    app_name: str,
    log: JsonLinesLogger,
    source_deps: list[dict[str, str]] | None = None,
) -> None:
    """Render Spring Boot 4 WAR scaffold into *output_dir*.

    Idempotent: existing files are overwritten only; directories are created
    with ``exist_ok=True``.
    """
    env = jinja2.Environment(
        loader=jinja2.PackageLoader("strutsforge.scaffolding", "templates"),
        autoescape=False,
        keep_trailing_newline=True,
    )

    group_id, artifact_id = _derive_group_and_artifact(app_package)
    app_class = _app_class_name(app_name)
    pkg_path = app_package.replace(".", "/")

    context = {
        "spring_boot_version": config.SPRING_BOOT_VERSION,
        "java_version": config.JAVA_VERSION,
        "group_id": group_id,
        "artifact_id": artifact_id,
        "app_package": app_package,
        "app_class_name": app_class,
        "smoke_endpoint_path": config.SMOKE_ENDPOINT_PATH,
        "source_deps": source_deps if source_deps is not None else _DEFAULT_SOURCE_DEPS,
    }

    def _render(template_name: str, rel_path: str) -> None:
        dest = output_dir / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        content = env.get_template(template_name).render(context)
        dest.write_text(content, encoding="utf-8")

    _render("pom.xml.j2", "pom.xml")
    _render("Application.java.j2", f"src/main/java/{pkg_path}/{app_class}.java")
    _render(
        "SmokeController.java.j2",
        f"src/main/java/{pkg_path}/controller/SmokeController.java",
    )
    _render("application.properties.j2", "src/main/resources/application.properties")

    views_dir = output_dir / "src/main/webapp/WEB-INF/views"
    views_dir.mkdir(parents=True, exist_ok=True)

    log.info("scaffold_complete", output_dir=str(output_dir), app_package=app_package)
