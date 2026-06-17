"""Tests for jsp/namespace.py — javax→jakarta URI rewriter."""

from __future__ import annotations

from strutsforge.jsp.namespace import rewrite_javax_uris


class TestRewriteJavaxUris:
    def test_jstl_core_rewritten(self) -> None:
        jsp = '<%@ taglib uri="http://java.sun.com/jsp/jstl/core" prefix="c" %>'
        result = rewrite_javax_uris(jsp)
        assert "jakarta.tags.core" in result
        assert "java.sun.com" not in result

    def test_old_jstl_core_variant_rewritten(self) -> None:
        jsp = '<%@ taglib uri="http://java.sun.com/jstl/core" prefix="c" %>'
        result = rewrite_javax_uris(jsp)
        assert "jakarta.tags.core" in result

    def test_jstl_fmt_rewritten(self) -> None:
        jsp = '<%@ taglib uri="http://java.sun.com/jsp/jstl/fmt" prefix="fmt" %>'
        result = rewrite_javax_uris(jsp)
        assert "jakarta.tags.fmt" in result
        assert "java.sun.com" not in result

    def test_unknown_uri_unchanged(self) -> None:
        jsp = '<%@ taglib uri="http://example.com/mytags" prefix="my" %>'
        result = rewrite_javax_uris(jsp)
        assert result == jsp

    def test_prefix_first_attribute_order(self) -> None:
        # prefix before uri
        jsp = '<%@ taglib prefix="c" uri="http://java.sun.com/jsp/jstl/core" %>'
        result = rewrite_javax_uris(jsp)
        assert "jakarta.tags.core" in result
        assert "java.sun.com" not in result

    def test_no_taglib_directives_unchanged(self) -> None:
        content = "<html><body><p>Hello</p></body></html>"
        assert rewrite_javax_uris(content) == content

    def test_multiple_taglibs_rewritten(self) -> None:
        jsp = (
            '<%@ taglib uri="http://java.sun.com/jsp/jstl/core" prefix="c" %>\n'
            '<%@ taglib uri="http://java.sun.com/jsp/jstl/fmt" prefix="fmt" %>\n'
        )
        result = rewrite_javax_uris(jsp)
        assert "jakarta.tags.core" in result
        assert "jakarta.tags.fmt" in result
        assert "java.sun.com" not in result

    def test_non_javax_taglib_preserved(self) -> None:
        jsp = '<%@ taglib uri="http://www.springframework.org/tags/form" prefix="form" %>'
        result = rewrite_javax_uris(jsp)
        assert result == jsp
