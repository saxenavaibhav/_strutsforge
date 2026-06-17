"""Tests for inventory/scanner.py (Story 1.3)."""

from __future__ import annotations

from pathlib import Path

import pytest

from strutsforge.inventory.scanner import scan_app
from strutsforge.state.models import ArtifactType


def _write(path: Path, content: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _type_map(app_root: Path) -> dict[str, ArtifactType]:
    """Return {relative_path: ArtifactType} for a scan result."""
    return {
        str(p.relative_to(app_root)): t
        for p, t in scan_app(app_root)
    }


# ---------------------------------------------------------------------------
# Individual file-type classification
# ---------------------------------------------------------------------------

def test_web_xml_classified(tmp_path) -> None:
    _write(tmp_path / "WEB-INF" / "web.xml")
    types = _type_map(tmp_path)
    assert types["WEB-INF/web.xml"] == ArtifactType.WEB_XML


def test_validation_xml_in_webinf(tmp_path) -> None:
    _write(tmp_path / "WEB-INF" / "validation.xml")
    types = _type_map(tmp_path)
    assert types["WEB-INF/validation.xml"] == ArtifactType.VALIDATION


def test_validator_xml_in_webinf(tmp_path) -> None:
    _write(tmp_path / "WEB-INF" / "validator-rules.xml")
    types = _type_map(tmp_path)
    assert types["WEB-INF/validator-rules.xml"] == ArtifactType.VALIDATION


def test_tiles_defs_in_webinf(tmp_path) -> None:
    _write(tmp_path / "WEB-INF" / "tiles-defs.xml")
    types = _type_map(tmp_path)
    assert types["WEB-INF/tiles-defs.xml"] == ArtifactType.TILES


def test_tiles_prefix_xml_in_webinf(tmp_path) -> None:
    _write(tmp_path / "WEB-INF" / "tiles-config.xml")
    types = _type_map(tmp_path)
    assert types["WEB-INF/tiles-config.xml"] == ArtifactType.TILES


def test_properties_file_classified_as_message(tmp_path) -> None:
    _write(tmp_path / "resources" / "ApplicationResources.properties")
    types = _type_map(tmp_path)
    assert types["resources/ApplicationResources.properties"] == ArtifactType.MESSAGE


def test_pom_properties_excluded(tmp_path) -> None:
    _write(tmp_path / "META-INF" / "maven" / "com.example" / "app" / "pom.properties")
    types = _type_map(tmp_path)
    assert "META-INF/maven/com.example/app/pom.properties" not in types


def test_action_java_classified(tmp_path) -> None:
    _write(tmp_path / "src" / "com" / "example" / "LoginAction.java")
    types = _type_map(tmp_path)
    assert types["src/com/example/LoginAction.java"] == ArtifactType.ACTION


def test_form_java_classified(tmp_path) -> None:
    _write(tmp_path / "src" / "com" / "example" / "LoginForm.java")
    types = _type_map(tmp_path)
    assert types["src/com/example/LoginForm.java"] == ArtifactType.FORM


def test_jsp_classified(tmp_path) -> None:
    _write(tmp_path / "webapp" / "index.jsp")
    types = _type_map(tmp_path)
    assert types["webapp/index.jsp"] == ArtifactType.JSP_TAG


def test_tag_file_classified(tmp_path) -> None:
    _write(tmp_path / "WEB-INF" / "tags" / "header.tag")
    types = _type_map(tmp_path)
    assert types["WEB-INF/tags/header.tag"] == ArtifactType.JSP_TAG


def test_tld_classified(tmp_path) -> None:
    _write(tmp_path / "WEB-INF" / "tlds" / "custom.tld")
    types = _type_map(tmp_path)
    assert types["WEB-INF/tlds/custom.tld"] == ArtifactType.TLD


def test_unrecognized_java_under_src_is_unclassified(tmp_path) -> None:
    _write(tmp_path / "src" / "com" / "example" / "Helper.java")
    types = _type_map(tmp_path)
    assert types["src/com/example/Helper.java"] == ArtifactType.UNCLASSIFIED


def test_struts_config_skipped(tmp_path) -> None:
    _write(tmp_path / "WEB-INF" / "struts-config.xml")
    types = _type_map(tmp_path)
    assert "WEB-INF/struts-config.xml" not in types


def test_empty_directory_returns_empty(tmp_path) -> None:
    assert scan_app(tmp_path) == []


# ---------------------------------------------------------------------------
# JSP include discovery
# ---------------------------------------------------------------------------

def test_jsp_include_directive_discovered(tmp_path) -> None:
    header = _write(tmp_path / "WEB-INF" / "header.jsp")
    index = _write(
        tmp_path / "index.jsp",
        '<%@ include file="WEB-INF/header.jsp" %>',
    )
    types = _type_map(tmp_path)
    assert "index.jsp" in types
    assert "WEB-INF/header.jsp" in types
    assert types["WEB-INF/header.jsp"] == ArtifactType.JSP_TAG


def test_jsp_include_tag_discovered(tmp_path) -> None:
    _write(tmp_path / "footer.jsp")
    _write(
        tmp_path / "layout.jsp",
        '<jsp:include page="footer.jsp"/>',
    )
    types = _type_map(tmp_path)
    assert "footer.jsp" in types
    assert "layout.jsp" in types


def test_jsp_include_not_duplicated(tmp_path) -> None:
    _write(tmp_path / "shared.jsp")
    _write(
        tmp_path / "page.jsp",
        '<%@ include file="shared.jsp" %>',
    )
    results = scan_app(tmp_path)
    paths = [str(p.relative_to(tmp_path)) for p, _ in results]
    assert paths.count("shared.jsp") == 1


def test_missing_include_target_ignored(tmp_path) -> None:
    _write(
        tmp_path / "page.jsp",
        '<%@ include file="nonexistent.jsp" %>',
    )
    # Should not raise; simply omit the missing include
    types = _type_map(tmp_path)
    assert "page.jsp" in types
    assert "nonexistent.jsp" not in types


# ---------------------------------------------------------------------------
# Multi-file app
# ---------------------------------------------------------------------------

def test_validation_xml_outside_webinf_not_classified_as_validation(tmp_path) -> None:
    _write(tmp_path / "src" / "validation.xml")
    types = _type_map(tmp_path)
    assert types.get("src/validation.xml") != ArtifactType.VALIDATION


def test_tiles_xml_outside_webinf_not_classified_as_tiles(tmp_path) -> None:
    _write(tmp_path / "src" / "tiles-defs.xml")
    types = _type_map(tmp_path)
    assert types.get("src/tiles-defs.xml") != ArtifactType.TILES


def test_alternate_struts_config_name_skipped(tmp_path) -> None:
    _write(tmp_path / "WEB-INF" / "struts-config-default.xml")
    types = _type_map(tmp_path)
    assert "WEB-INF/struts-config-default.xml" not in types


def test_jsp_include_with_absolute_path(tmp_path) -> None:
    _write(tmp_path / "WEB-INF" / "header.jsp")
    _write(tmp_path / "index.jsp", '<%@ include file="/WEB-INF/header.jsp" %>')
    types = _type_map(tmp_path)
    assert "WEB-INF/header.jsp" in types
    assert types["WEB-INF/header.jsp"] == ArtifactType.JSP_TAG


# ---------------------------------------------------------------------------
# Multi-file app
# ---------------------------------------------------------------------------

def test_mixed_struts_app(tmp_path) -> None:
    _write(tmp_path / "WEB-INF" / "web.xml")
    _write(tmp_path / "WEB-INF" / "struts-config.xml")
    _write(tmp_path / "WEB-INF" / "validation.xml")
    _write(tmp_path / "WEB-INF" / "tiles-defs.xml")
    _write(tmp_path / "src" / "LoginAction.java")
    _write(tmp_path / "src" / "LoginForm.java")
    _write(tmp_path / "webapp" / "login.jsp")
    _write(tmp_path / "resources" / "messages.properties")

    types = _type_map(tmp_path)

    assert types["WEB-INF/web.xml"] == ArtifactType.WEB_XML
    assert "WEB-INF/struts-config.xml" not in types  # skipped
    assert types["WEB-INF/validation.xml"] == ArtifactType.VALIDATION
    assert types["WEB-INF/tiles-defs.xml"] == ArtifactType.TILES
    assert types["src/LoginAction.java"] == ArtifactType.ACTION
    assert types["src/LoginForm.java"] == ArtifactType.FORM
    assert types["webapp/login.jsp"] == ArtifactType.JSP_TAG
    assert types["resources/messages.properties"] == ArtifactType.MESSAGE
