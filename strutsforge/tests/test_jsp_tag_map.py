"""Tests for jsp/tag_map.py — the canonical Struts→Spring/JSTL mapping table."""

from __future__ import annotations

import pytest

from strutsforge.jsp.tag_map import (
    JAVAX_TO_JAKARTA_URI_MAP,
    STANDARD_TAGLIB_DECLARATIONS,
    TAGLIB_URI_MAP,
)


class TestTaglibUriMap:
    def test_html_apache_org_uri_present(self) -> None:
        assert "http://struts.apache.org/tags-html" in TAGLIB_URI_MAP

    def test_html_jakarta_apache_org_uri_present(self) -> None:
        assert "http://jakarta.apache.org/struts/tags-html" in TAGLIB_URI_MAP

    def test_bean_apache_org_uri_present(self) -> None:
        assert "http://struts.apache.org/tags-bean" in TAGLIB_URI_MAP

    def test_bean_jakarta_apache_org_uri_present(self) -> None:
        assert "http://jakarta.apache.org/struts/tags-bean" in TAGLIB_URI_MAP

    def test_logic_apache_org_uri_present(self) -> None:
        assert "http://struts.apache.org/tags-logic" in TAGLIB_URI_MAP

    def test_logic_jakarta_apache_org_uri_present(self) -> None:
        assert "http://jakarta.apache.org/struts/tags-logic" in TAGLIB_URI_MAP

    def test_tiles_apache_org_uri_present(self) -> None:
        assert "http://struts.apache.org/tags-tiles" in TAGLIB_URI_MAP

    def test_tiles_jakarta_apache_org_uri_present(self) -> None:
        assert "http://jakarta.apache.org/struts/tags-tiles" in TAGLIB_URI_MAP

    def test_nested_apache_org_uri_present(self) -> None:
        assert "http://struts.apache.org/tags-nested" in TAGLIB_URI_MAP

    def test_nested_jakarta_apache_org_uri_present(self) -> None:
        assert "http://jakarta.apache.org/struts/tags-nested" in TAGLIB_URI_MAP

    def test_tiles_is_none(self) -> None:
        assert TAGLIB_URI_MAP["http://struts.apache.org/tags-tiles"] is None
        assert TAGLIB_URI_MAP["http://jakarta.apache.org/struts/tags-tiles"] is None

    def test_nested_is_none(self) -> None:
        assert TAGLIB_URI_MAP["http://struts.apache.org/tags-nested"] is None
        assert TAGLIB_URI_MAP["http://jakarta.apache.org/struts/tags-nested"] is None

    def test_html_maps_to_spring_form(self) -> None:
        uri, prefix = TAGLIB_URI_MAP["http://struts.apache.org/tags-html"]
        assert "springframework" in uri
        assert prefix == "form"

    def test_logic_maps_to_jstl_core(self) -> None:
        uri, prefix = TAGLIB_URI_MAP["http://struts.apache.org/tags-logic"]
        assert "jakarta.tags.core" in uri
        assert prefix == "c"

    def test_no_duplicate_keys(self) -> None:
        # Python dicts silently overwrite duplicate keys in literals.
        # Reconstruct from items to detect if any keys are duplicated.
        keys = list(TAGLIB_URI_MAP.keys())
        assert len(keys) == len(set(keys)), "Duplicate keys in TAGLIB_URI_MAP"


class TestJavaxToJakartaUriMap:
    def test_jstl_core_present(self) -> None:
        assert "http://java.sun.com/jsp/jstl/core" in JAVAX_TO_JAKARTA_URI_MAP

    def test_jstl_fmt_present(self) -> None:
        assert "http://java.sun.com/jsp/jstl/fmt" in JAVAX_TO_JAKARTA_URI_MAP

    def test_jstl_sql_present(self) -> None:
        assert "http://java.sun.com/jsp/jstl/sql" in JAVAX_TO_JAKARTA_URI_MAP

    def test_jstl_xml_present(self) -> None:
        assert "http://java.sun.com/jsp/jstl/xml" in JAVAX_TO_JAKARTA_URI_MAP

    def test_jstl_functions_present(self) -> None:
        assert "http://java.sun.com/jsp/jstl/functions" in JAVAX_TO_JAKARTA_URI_MAP

    def test_old_jstl_core_variant(self) -> None:
        assert "http://java.sun.com/jstl/core" in JAVAX_TO_JAKARTA_URI_MAP

    def test_old_jstl_fmt_variant(self) -> None:
        assert "http://java.sun.com/jstl/fmt" in JAVAX_TO_JAKARTA_URI_MAP

    def test_core_maps_to_jakarta(self) -> None:
        assert JAVAX_TO_JAKARTA_URI_MAP["http://java.sun.com/jsp/jstl/core"] == "jakarta.tags.core"

    def test_fmt_maps_to_jakarta(self) -> None:
        assert JAVAX_TO_JAKARTA_URI_MAP["http://java.sun.com/jsp/jstl/fmt"] == "jakarta.tags.fmt"

    def test_no_duplicate_keys(self) -> None:
        keys = list(JAVAX_TO_JAKARTA_URI_MAP.keys())
        assert len(keys) == len(set(keys)), "Duplicate keys in JAVAX_TO_JAKARTA_URI_MAP"


class TestStandardTaglibDeclarations:
    def test_form_prefix_present(self) -> None:
        assert "form" in STANDARD_TAGLIB_DECLARATIONS

    def test_spring_prefix_present(self) -> None:
        assert "spring" in STANDARD_TAGLIB_DECLARATIONS

    def test_c_prefix_present(self) -> None:
        assert "c" in STANDARD_TAGLIB_DECLARATIONS

    def test_fmt_prefix_present(self) -> None:
        assert "fmt" in STANDARD_TAGLIB_DECLARATIONS

    def test_form_declaration_contains_springframework(self) -> None:
        assert "springframework" in STANDARD_TAGLIB_DECLARATIONS["form"]

    def test_c_declaration_contains_jakarta(self) -> None:
        assert "jakarta.tags.core" in STANDARD_TAGLIB_DECLARATIONS["c"]
