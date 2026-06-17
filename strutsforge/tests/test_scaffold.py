"""Tests for scaffolding/generator.py and pipeline/stages/scaffold.py — Story 1.8."""

from __future__ import annotations

import io
import json
import sqlite3
from pathlib import Path

import pytest

from strutsforge import config
from strutsforge.logging import get_logger
from strutsforge.scaffolding.generator import (
    _app_class_name,
    _derive_group_and_artifact,
    generate_war_project,
)
from strutsforge.pipeline.stages.scaffold import run_scaffold
from strutsforge.exit_codes import ExitCode
from strutsforge.state.manifest import init_db, upsert_artifact
from strutsforge.state.models import Artifact, ArtifactType


def _logger_with_capture() -> tuple[object, io.StringIO]:
    """Return (logger, stream) so tests can inspect emitted log events."""
    stream = io.StringIO()
    return get_logger(stream=stream), stream


def _parse_log_events(stream: io.StringIO) -> list[dict]:
    stream.seek(0)
    return [json.loads(line) for line in stream if line.strip()]


def _logger() -> object:
    return get_logger(stream=io.StringIO())


# ---------------------------------------------------------------------------
# Helper derivation unit tests
# ---------------------------------------------------------------------------


def test_derive_group_and_artifact_multi_segment():
    group, artifact = _derive_group_and_artifact("com.example.myapp")
    assert group == "com.example"
    assert artifact == "myapp"


def test_derive_group_and_artifact_single_segment():
    group, artifact = _derive_group_and_artifact("myapp")
    assert group == "myapp"
    assert artifact == "myapp"


def test_app_class_name():
    assert _app_class_name("myapp") == "MyappApplication"
    assert _app_class_name("petstore") == "PetstoreApplication"
    assert _app_class_name("A") == "AApplication"


def test_app_class_name_hyphenated():
    assert _app_class_name("petstore-app") == "PetstoreAppApplication"


def test_app_class_name_underscored():
    assert _app_class_name("my_project") == "MyProjectApplication"


def test_app_class_name_multiple_separators():
    assert _app_class_name("my-cool_app") == "MyCoolAppApplication"


# ---------------------------------------------------------------------------
# generate_war_project: file creation
# ---------------------------------------------------------------------------


@pytest.fixture()
def scaffolded(tmp_path: Path):
    log = _logger()
    generate_war_project(tmp_path, "com.example.myapp", "myapp", log)
    return tmp_path


def test_pom_xml_created(scaffolded: Path):
    assert (scaffolded / "pom.xml").is_file()


def test_pom_packaging_war(scaffolded: Path):
    assert "<packaging>war</packaging>" in (scaffolded / "pom.xml").read_text()


def test_pom_spring_boot_parent(scaffolded: Path):
    pom = (scaffolded / "pom.xml").read_text()
    assert "spring-boot-starter-parent" in pom
    assert config.SPRING_BOOT_VERSION in pom


def test_pom_tomcat_embed_jasper_provided(scaffolded: Path):
    pom = (scaffolded / "pom.xml").read_text()
    assert "tomcat-embed-jasper" in pom
    assert "<scope>provided</scope>" in pom


def test_pom_jakarta_jstl_api(scaffolded: Path):
    pom = (scaffolded / "pom.xml").read_text()
    assert "jakarta.servlet.jsp.jstl-api" in pom


def test_pom_spring_starter_web(scaffolded: Path):
    pom = (scaffolded / "pom.xml").read_text()
    assert "spring-boot-starter-web" in pom


def test_application_java_extends_initializer(scaffolded: Path):
    java = (scaffolded / "src/main/java/com/example/myapp/MyappApplication.java").read_text()
    assert "extends SpringBootServletInitializer" in java


def test_application_java_configure_override(scaffolded: Path):
    java = (scaffolded / "src/main/java/com/example/myapp/MyappApplication.java").read_text()
    assert "SpringApplicationBuilder configure(" in java
    assert "application.sources(" in java


def test_application_java_package(scaffolded: Path):
    java = (scaffolded / "src/main/java/com/example/myapp/MyappApplication.java").read_text()
    assert "package com.example.myapp;" in java


def test_application_properties_view_prefix(scaffolded: Path):
    props = (scaffolded / "src/main/resources/application.properties").read_text()
    assert "spring.mvc.view.prefix=/WEB-INF/views/" in props


def test_application_properties_view_suffix(scaffolded: Path):
    props = (scaffolded / "src/main/resources/application.properties").read_text()
    assert "spring.mvc.view.suffix=.jsp" in props


def test_smoke_controller_health_path(scaffolded: Path):
    ctrl = (
        scaffolded / "src/main/java/com/example/myapp/controller/SmokeController.java"
    ).read_text()
    assert config.SMOKE_ENDPOINT_PATH in ctrl


def test_smoke_controller_rest_annotation(scaffolded: Path):
    ctrl = (
        scaffolded / "src/main/java/com/example/myapp/controller/SmokeController.java"
    ).read_text()
    assert "@RestController" in ctrl


def test_views_directory_created(scaffolded: Path):
    assert (scaffolded / "src/main/webapp/WEB-INF/views").is_dir()


# ---------------------------------------------------------------------------
# Idempotency
# ---------------------------------------------------------------------------


def test_idempotency(tmp_path: Path):
    log = _logger()
    generate_war_project(tmp_path, "com.example.myapp", "myapp", log)
    # Second call must not raise and must produce identical content.
    generate_war_project(tmp_path, "com.example.myapp", "myapp", log)
    assert "<packaging>war</packaging>" in (tmp_path / "pom.xml").read_text()


# ---------------------------------------------------------------------------
# run_scaffold integration
# ---------------------------------------------------------------------------


def _make_db(tmp_path: Path) -> sqlite3.Connection:
    return init_db(tmp_path / "manifest.db")


def test_run_scaffold_returns_success(tmp_path: Path):
    conn = _make_db(tmp_path)
    output_dir = tmp_path / "output"
    log = _logger()
    result = run_scaffold(tmp_path, output_dir, conn, log)
    assert result == int(ExitCode.SUCCESS)


def test_run_scaffold_creates_pom(tmp_path: Path):
    conn = _make_db(tmp_path)
    output_dir = tmp_path / "output"
    run_scaffold(tmp_path, output_dir, conn, _logger())
    assert (output_dir / "pom.xml").is_file()


def test_run_scaffold_derives_package_from_manifest(tmp_path: Path):
    """When ACTION artifacts exist, their package is used (stripping .action suffix)."""
    conn = _make_db(tmp_path)

    # Write a fake Java file with a package declaration.
    java_file = tmp_path / "src" / "LoginAction.java"
    java_file.parent.mkdir(parents=True)
    java_file.write_text("package com.acme.action;\npublic class LoginAction {}\n")

    artifact = Artifact(
        artifact_id="ACTION:src/LoginAction.java",
        artifact_type=ArtifactType.ACTION,
        source_file=str(java_file),
    )
    upsert_artifact(conn, artifact)

    output_dir = tmp_path / "output"
    run_scaffold(tmp_path, output_dir, conn, _logger())

    # com.acme.action → strip .action → com.acme → group=com, artifact=acme
    pom = (output_dir / "pom.xml").read_text()
    assert "<groupId>com</groupId>" in pom
    assert "<artifactId>acme</artifactId>" in pom
    ctrl = (output_dir / "src/main/java/com/acme/controller/SmokeController.java").read_text()
    assert "package com.acme.controller;" in ctrl


def test_run_scaffold_fallback_package_no_artifacts(tmp_path: Path):
    """With no artifacts, com.migrated default is used: group=com, artifact=migrated."""
    conn = _make_db(tmp_path)
    output_dir = tmp_path / "output"
    run_scaffold(tmp_path, output_dir, conn, _logger())
    pom = (output_dir / "pom.xml").read_text()
    # com.migrated → group=com, artifact=migrated
    assert "<groupId>com</groupId>" in pom
    assert "<artifactId>migrated</artifactId>" in pom


def test_run_scaffold_idempotent(tmp_path: Path):
    conn = _make_db(tmp_path)
    output_dir = tmp_path / "output"
    run_scaffold(tmp_path, output_dir, conn, _logger())
    run_scaffold(tmp_path, output_dir, conn, _logger())
    assert (output_dir / "pom.xml").is_file()


# ---------------------------------------------------------------------------
# _derive_group_and_artifact — additional edge cases
# ---------------------------------------------------------------------------


def test_derive_group_and_artifact_three_segments():
    group, artifact = _derive_group_and_artifact("com.example.deep.myapp")
    assert group == "com.example.deep"
    assert artifact == "myapp"


# ---------------------------------------------------------------------------
# _app_class_name — additional edge cases
# ---------------------------------------------------------------------------


def test_app_class_name_already_capitalized():
    # First letter is already uppercase — no-op on the capitalization step.
    assert _app_class_name("MyApp") == "MyAppApplication"


# ---------------------------------------------------------------------------
# generate_war_project — content gaps
# ---------------------------------------------------------------------------


def test_application_java_spring_boot_annotation(scaffolded: Path):
    java = (scaffolded / "src/main/java/com/example/myapp/MyappApplication.java").read_text()
    assert "@SpringBootApplication" in java


def test_application_java_spring_application_run(scaffolded: Path):
    java = (scaffolded / "src/main/java/com/example/myapp/MyappApplication.java").read_text()
    assert "SpringApplication.run(" in java


def test_smoke_controller_get_mapping_annotation(scaffolded: Path):
    ctrl = (
        scaffolded / "src/main/java/com/example/myapp/controller/SmokeController.java"
    ).read_text()
    assert "@GetMapping(" in ctrl


def test_smoke_controller_returns_ok(scaffolded: Path):
    ctrl = (
        scaffolded / "src/main/java/com/example/myapp/controller/SmokeController.java"
    ).read_text()
    assert 'return "OK"' in ctrl


def test_pom_jstl_glassfish_impl(scaffolded: Path):
    pom = (scaffolded / "pom.xml").read_text()
    assert "org.glassfish.web" in pom
    assert "jakarta.servlet.jsp.jstl" in pom


def test_pom_spring_boot_maven_plugin(scaffolded: Path):
    pom = (scaffolded / "pom.xml").read_text()
    assert "spring-boot-maven-plugin" in pom


def test_pom_java_version_property(scaffolded: Path):
    pom = (scaffolded / "pom.xml").read_text()
    assert f"<java.version>{config.JAVA_VERSION}</java.version>" in pom


def test_pom_group_id_rendered(scaffolded: Path):
    pom = (scaffolded / "pom.xml").read_text()
    assert "<groupId>com.example</groupId>" in pom


def test_pom_artifact_id_rendered(scaffolded: Path):
    pom = (scaffolded / "pom.xml").read_text()
    assert "<artifactId>myapp</artifactId>" in pom


def test_pom_version_snapshot(scaffolded: Path):
    pom = (scaffolded / "pom.xml").read_text()
    assert "0.1.0-SNAPSHOT" in pom


def test_generate_war_project_logs_scaffold_complete(tmp_path: Path):
    log, stream = _logger_with_capture()
    generate_war_project(tmp_path, "com.example.myapp", "myapp", log)
    events = _parse_log_events(stream)
    assert any(e.get("event") == "scaffold_complete" for e in events)


# ---------------------------------------------------------------------------
# _derive_app_package — additional edge cases
# ---------------------------------------------------------------------------


def test_run_scaffold_derives_package_from_dispatch_action(tmp_path: Path):
    """DISPATCH_ACTION artifacts are also scanned for the package."""
    conn = _make_db(tmp_path)

    java_file = tmp_path / "src" / "DispatchAction.java"
    java_file.parent.mkdir(parents=True)
    java_file.write_text("package com.acme.action;\npublic class DispatchAction {}\n")

    artifact = Artifact(
        artifact_id="DISPATCH_ACTION:src/DispatchAction.java",
        artifact_type=ArtifactType.DISPATCH_ACTION,
        source_file=str(java_file),
    )
    upsert_artifact(conn, artifact)

    output_dir = tmp_path / "output"
    run_scaffold(tmp_path, output_dir, conn, _logger())

    pom = (output_dir / "pom.xml").read_text()
    assert "<groupId>com</groupId>" in pom
    assert "<artifactId>acme</artifactId>" in pom


def test_run_scaffold_strips_actions_plural_suffix(tmp_path: Path):
    """`.actions` (plural) suffix is stripped correctly."""
    conn = _make_db(tmp_path)

    java_file = tmp_path / "src" / "SearchAction.java"
    java_file.parent.mkdir(parents=True)
    java_file.write_text("package com.corp.actions;\npublic class SearchAction {}\n")

    artifact = Artifact(
        artifact_id="ACTION:src/SearchAction.java",
        artifact_type=ArtifactType.ACTION,
        source_file=str(java_file),
    )
    upsert_artifact(conn, artifact)

    output_dir = tmp_path / "output"
    run_scaffold(tmp_path, output_dir, conn, _logger())

    pom = (output_dir / "pom.xml").read_text()
    # com.corp.actions → strip .actions → com.corp → group=com, artifact=corp
    assert "<groupId>com</groupId>" in pom
    assert "<artifactId>corp</artifactId>" in pom


def test_derive_package_skips_missing_source_file(tmp_path: Path):
    """An artifact whose source_file does not exist is skipped silently."""
    conn = _make_db(tmp_path)

    artifact = Artifact(
        artifact_id="ACTION:src/Ghost.java",
        artifact_type=ArtifactType.ACTION,
        source_file=str(tmp_path / "src" / "Ghost.java"),  # does not exist
    )
    upsert_artifact(conn, artifact)

    output_dir = tmp_path / "output"
    run_scaffold(tmp_path, output_dir, conn, _logger())

    # Falls back to com.migrated
    pom = (output_dir / "pom.xml").read_text()
    assert "<groupId>com</groupId>" in pom
    assert "<artifactId>migrated</artifactId>" in pom


def test_derive_package_skips_file_with_no_package_declaration(tmp_path: Path):
    """A Java file without a `package` line does not contribute to the tally."""
    conn = _make_db(tmp_path)

    java_file = tmp_path / "src" / "NoPackage.java"
    java_file.parent.mkdir(parents=True)
    java_file.write_text("public class NoPackage {}\n")

    artifact = Artifact(
        artifact_id="ACTION:src/NoPackage.java",
        artifact_type=ArtifactType.ACTION,
        source_file=str(java_file),
    )
    upsert_artifact(conn, artifact)

    output_dir = tmp_path / "output"
    run_scaffold(tmp_path, output_dir, conn, _logger())

    pom = (output_dir / "pom.xml").read_text()
    assert "<artifactId>migrated</artifactId>" in pom


def test_derive_package_most_frequent_wins(tmp_path: Path):
    """When multiple packages appear, the most frequent one is chosen."""
    conn = _make_db(tmp_path)

    src = tmp_path / "src"
    src.mkdir()

    for i, pkg in enumerate(
        ["com.majority.action", "com.majority.action", "com.minority.action"]
    ):
        java_file = src / f"Action{i}.java"
        java_file.write_text(f"package {pkg};\npublic class Action{i} {{}}\n")
        upsert_artifact(
            conn,
            Artifact(
                artifact_id=f"ACTION:src/Action{i}.java",
                artifact_type=ArtifactType.ACTION,
                source_file=str(java_file),
            ),
        )

    output_dir = tmp_path / "output"
    run_scaffold(tmp_path, output_dir, conn, _logger())

    pom = (output_dir / "pom.xml").read_text()
    # com.majority wins (2 votes) → group=com, artifact=majority
    assert "<groupId>com</groupId>" in pom
    assert "<artifactId>majority</artifactId>" in pom


# ---------------------------------------------------------------------------
# run_scaffold — logging & app_name derivation
# ---------------------------------------------------------------------------


def test_run_scaffold_logs_scaffold_start(tmp_path: Path):
    conn = _make_db(tmp_path)
    output_dir = tmp_path / "output"
    log, stream = _logger_with_capture()
    run_scaffold(tmp_path, output_dir, conn, log)
    events = _parse_log_events(stream)
    assert any(e.get("event") == "scaffold_start" for e in events)


def test_run_scaffold_app_name_from_dir(tmp_path: Path):
    """app_name is derived from app_root.name; hyphens are CamelCased → valid Java class name."""
    conn = _make_db(tmp_path)
    app_root = tmp_path / "petstore-app"
    app_root.mkdir()
    output_dir = tmp_path / "output"
    run_scaffold(app_root, output_dir, conn, _logger())
    java_paths = list(output_dir.rglob("*Application.java"))
    assert len(java_paths) == 1
    assert java_paths[0].name == "PetstoreAppApplication.java"


# ---------------------------------------------------------------------------
# _parse_source_deps — unit tests (Story 1.20, AC 1, 2, 3)
# ---------------------------------------------------------------------------


def test_parse_source_deps_absent_pom_returns_defaults(tmp_path: Path):
    from strutsforge.scaffolding.generator import _parse_source_deps, _DEFAULT_SOURCE_DEPS
    deps = _parse_source_deps(tmp_path)  # no pom.xml
    assert deps == list(_DEFAULT_SOURCE_DEPS)


def test_parse_source_deps_resolves_properties(tmp_path: Path):
    from strutsforge.scaffolding.generator import _parse_source_deps
    pom = tmp_path / "pom.xml"
    pom.write_text("""<?xml version="1.0"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <properties><struts.version>1.3.10</struts.version></properties>
  <dependencies>
    <dependency>
      <groupId>org.apache.struts</groupId><artifactId>struts-extras</artifactId>
      <version>${struts.version}</version>
    </dependency>
  </dependencies>
</project>""")
    deps = _parse_source_deps(tmp_path)
    assert any(d["artifactId"] == "struts-extras" and d["version"] == "1.3.10" for d in deps)


def test_parse_source_deps_skips_spring(tmp_path: Path):
    from strutsforge.scaffolding.generator import _parse_source_deps
    pom = tmp_path / "pom.xml"
    pom.write_text("""<?xml version="1.0"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <dependencies>
    <dependency>
      <groupId>org.springframework.boot</groupId><artifactId>spring-boot-starter-web</artifactId>
    </dependency>
    <dependency>
      <groupId>org.apache.struts</groupId><artifactId>struts-core</artifactId>
      <version>1.3.10</version>
    </dependency>
  </dependencies>
</project>""")
    deps = _parse_source_deps(tmp_path)
    groups = [d["groupId"] for d in deps]
    assert "org.springframework.boot" not in groups
    assert "org.apache.struts" in groups


def test_parse_source_deps_skips_test_scope(tmp_path: Path):
    from strutsforge.scaffolding.generator import _parse_source_deps
    pom = tmp_path / "pom.xml"
    pom.write_text("""<?xml version="1.0"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <dependencies>
    <dependency>
      <groupId>junit</groupId><artifactId>junit</artifactId>
      <version>4.13.2</version><scope>test</scope>
    </dependency>
    <dependency>
      <groupId>org.apache.struts</groupId><artifactId>struts-core</artifactId>
      <version>1.3.10</version>
    </dependency>
  </dependencies>
</project>""")
    deps = _parse_source_deps(tmp_path)
    artifacts = [d["artifactId"] for d in deps]
    assert "junit" not in artifacts


def test_parse_source_deps_skips_jakarta_jstl_coordinates(tmp_path: Path):
    from strutsforge.scaffolding.generator import _parse_source_deps
    pom = tmp_path / "pom.xml"
    pom.write_text("""<?xml version="1.0"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <dependencies>
    <dependency>
      <groupId>jakarta.servlet.jsp.jstl</groupId>
      <artifactId>jakarta.servlet.jsp.jstl-api</artifactId>
    </dependency>
  </dependencies>
</project>""")
    deps = _parse_source_deps(tmp_path)
    assert not any(d["groupId"] == "jakarta.servlet.jsp.jstl" for d in deps)


def test_generate_war_project_source_deps_in_pom(tmp_path: Path):
    """Source deps passed as source_deps appear in the rendered pom.xml with provided scope."""
    extra = [{"groupId": "org.apache.struts", "artifactId": "struts-extras", "version": "1.3.10"}]
    generate_war_project(tmp_path, "com.example.myapp", "myapp", _logger(), source_deps=extra)
    pom = (tmp_path / "pom.xml").read_text()
    assert "struts-extras" in pom
    assert "<scope>provided</scope>" in pom


def test_run_scaffold_passes_source_deps_from_pom(tmp_path: Path):
    """run_scaffold reads source pom deps and passes them into the output pom."""
    conn = _make_db(tmp_path)
    app_root = tmp_path / "app"
    app_root.mkdir()
    (app_root / "pom.xml").write_text("""<?xml version="1.0"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <properties><struts.version>1.3.10</struts.version></properties>
  <dependencies>
    <dependency>
      <groupId>org.apache.struts</groupId><artifactId>struts-extras</artifactId>
      <version>${struts.version}</version>
    </dependency>
  </dependencies>
</project>""")
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    run_scaffold(app_root, output_dir, conn, _logger())
    pom = (output_dir / "pom.xml").read_text()
    assert "struts-extras" in pom
