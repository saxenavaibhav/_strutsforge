"""Tests for jsp/transformer.py — declaration-swap (Story 2.1) and tag transforms (Story 2.2)."""

from __future__ import annotations

from pathlib import Path

from strutsforge.jsp.transformer import GapRecord, JspTransformer
from strutsforge.logging import get_logger


class TestTransformDeclarations:
    def setup_method(self) -> None:
        self.t = JspTransformer()

    # --- Struts html: ---
    def test_html_taglib_replaced_with_form(self) -> None:
        jsp = '<%@ taglib uri="http://struts.apache.org/tags-html" prefix="html" %>\n<html:form action="/x.do"></html:form>'
        new, warnings = self.t.transform_declarations(jsp)
        assert '<%@ taglib uri="http://www.springframework.org/tags/form" prefix="form" %>' in new
        assert 'struts.apache.org/tags-html' not in new

    def test_html_jakarta_uri_variant_recognized(self) -> None:
        jsp = '<%@ taglib uri="http://jakarta.apache.org/struts/tags-html" prefix="html" %>'
        new, warnings = self.t.transform_declarations(jsp)
        assert 'springframework' in new
        assert 'jakarta.apache.org/struts/tags-html' not in new

    # --- Struts bean: → both spring AND c ---
    def test_bean_taglib_adds_spring_and_c(self) -> None:
        jsp = '<%@ taglib uri="http://struts.apache.org/tags-bean" prefix="bean" %>'
        new, warnings = self.t.transform_declarations(jsp)
        assert '<%@ taglib uri="http://www.springframework.org/tags" prefix="spring" %>' in new
        assert '<%@ taglib uri="jakarta.tags.core" prefix="c" %>' in new
        assert 'struts.apache.org/tags-bean' not in new

    # --- Struts logic: → c ---
    def test_logic_taglib_adds_jstl_core(self) -> None:
        jsp = '<%@ taglib uri="http://struts.apache.org/tags-logic" prefix="logic" %>'
        new, warnings = self.t.transform_declarations(jsp)
        assert '<%@ taglib uri="jakarta.tags.core" prefix="c" %>' in new
        assert 'struts.apache.org/tags-logic' not in new

    # --- tiles: no replacement, warning ---
    def test_tiles_removed_no_replacement_and_warning(self) -> None:
        jsp = '<%@ taglib uri="http://struts.apache.org/tags-tiles" prefix="tiles" %>'
        new, warnings = self.t.transform_declarations(jsp)
        assert 'struts.apache.org/tags-tiles' not in new
        assert any('UNMAPPABLE_TAGLIB' in w for w in warnings)

    def test_tiles_jakarta_uri_also_warned(self) -> None:
        jsp = '<%@ taglib uri="http://jakarta.apache.org/struts/tags-tiles" prefix="tiles" %>'
        new, warnings = self.t.transform_declarations(jsp)
        assert any('UNMAPPABLE_TAGLIB' in w for w in warnings)

    # --- pre-existing javax URI rewritten ---
    def test_pre_existing_jstl_core_javax_rewritten_to_jakarta(self) -> None:
        jsp = '<%@ taglib uri="http://java.sun.com/jsp/jstl/core" prefix="c" %>'
        new, warnings = self.t.transform_declarations(jsp)
        assert 'jakarta.tags.core' in new
        assert 'java.sun.com' not in new

    # --- no Struts taglibss → unchanged ---
    def test_no_struts_taglibss_unchanged(self) -> None:
        jsp = '<html><body>Hello</body></html>'
        new, warnings = self.t.transform_declarations(jsp)
        assert new == jsp
        assert warnings == []

    # --- duplicate avoidance ---
    def test_no_duplicate_c_declaration_when_both_logic_and_pre_existing_c(self) -> None:
        jsp = (
            '<%@ taglib uri="http://java.sun.com/jsp/jstl/core" prefix="c" %>\n'
            '<%@ taglib uri="http://struts.apache.org/tags-logic" prefix="logic" %>\n'
        )
        new, _ = self.t.transform_declarations(jsp)
        count = new.count('prefix="c"')
        assert count == 1, f"Expected exactly 1 c prefix declaration, got {count}"

    # --- insertion position ---
    def test_declarations_inserted_before_existing_content(self) -> None:
        jsp = '<%@ page contentType="text/html" %>\n<%@ taglib uri="http://struts.apache.org/tags-html" prefix="html" %>\n<html:form>'
        new, _ = self.t.transform_declarations(jsp)
        form_idx = new.index('springframework')
        page_idx = new.index('page contentType')
        assert form_idx > page_idx, "New declarations should be after <%@ page %>"


class TestTransformFile:
    def test_transform_file_reads_and_returns_content(self, tmp_path: Path) -> None:
        jsp_file = tmp_path / "test.jsp"
        jsp_file.write_text(
            '<%@ taglib uri="http://struts.apache.org/tags-html" prefix="html" %>\n<html:form>',
            encoding="utf-8",
        )
        t = JspTransformer()
        log = get_logger()
        new_content, gaps = t.transform_file(jsp_file, log)
        assert 'springframework' in new_content
        # File must NOT be written by transform_file
        original = jsp_file.read_text(encoding="utf-8")
        assert 'struts.apache.org/tags-html' in original

    def test_transform_file_latin1_fallback(self, tmp_path: Path) -> None:
        jsp_file = tmp_path / "latin.jsp"
        # Write a file with a latin-1 encoded byte (ñ = 0xf1)
        jsp_file.write_bytes(
            b'<%@ taglib uri="http://struts.apache.org/tags-html" prefix="html" %>\n'
            b'<p>caf\xe9</p>'
        )
        t = JspTransformer()
        log = get_logger()
        new_content, _ = t.transform_file(jsp_file, log)
        assert 'springframework' in new_content


# ---------------------------------------------------------------------------
# Story 2.2 — tag-level transforms
# ---------------------------------------------------------------------------

class TestTransformTags:
    def setup_method(self) -> None:
        self.t = JspTransformer()

    def test_html_form_commandName_to_modelAttribute(self) -> None:
        jsp = '<html:form action="/login.do" commandName="loginForm">'
        result, gaps = self.t.transform_tags(jsp)
        assert '<form:form' in result
        assert 'modelAttribute="loginForm"' in result
        assert 'action="/login.do"' in result
        assert gaps == []

    def test_html_text_property_to_path(self) -> None:
        result, gaps = self.t.transform_tags('<html:text property="username" />')
        assert '<form:input' in result
        assert 'path="username"' in result
        assert gaps == []

    def test_html_errors_property_to_path(self) -> None:
        result, gaps = self.t.transform_tags('<html:errors property="username" />')
        assert '<form:errors' in result
        assert 'path="username"' in result
        assert gaps == []

    def test_bean_message_key_to_code(self) -> None:
        result, gaps = self.t.transform_tags('<bean:message key="welcome.title" />')
        assert '<spring:message' in result
        assert 'code="welcome.title"' in result
        assert gaps == []

    def test_logic_iterate_name_and_id(self) -> None:
        result, gaps = self.t.transform_tags('<logic:iterate name="items" id="item">')
        assert '<c:forEach' in result
        assert 'items="${items}"' in result
        assert 'var="item"' in result
        assert gaps == []

    def test_closing_html_form(self) -> None:
        result, gaps = self.t.transform_tags('</html:form>')
        assert result == '</form:form>'
        assert gaps == []

    def test_closing_logic_iterate(self) -> None:
        result, gaps = self.t.transform_tags('</logic:iterate>')
        assert result == '</c:forEach>'

    def test_logic_forward_gap_marked(self) -> None:
        jsp = '<logic:forward name="success" />'
        result, gaps = self.t.transform_tags(jsp)
        assert 'STRUTSFORGE-GAP' in result
        assert len(gaps) == 1
        assert gaps[0].struts_snippet == jsp
        assert gaps[0].artifact_type == "JSP_TAG"

    def test_nested_tag_gap_marked(self) -> None:
        jsp = '<nested:property property="address.street" />'
        result, gaps = self.t.transform_tags(jsp)
        assert 'STRUTSFORGE-GAP' in result
        assert len(gaps) == 1

    def test_tiles_tag_gap_marked(self) -> None:
        jsp = '<tiles:insert attribute="body" />'
        result, gaps = self.t.transform_tags(jsp)
        assert 'STRUTSFORGE-GAP' in result
        assert len(gaps) == 1

    def test_gap_ids_unique_within_single_transform(self) -> None:
        jsp = '<logic:forward name="a" />\n<logic:redirect href="b" />'
        _result, gaps = self.t.transform_tags(jsp)
        ids = [g.gap_id for g in gaps]
        assert len(ids) == len(set(ids)), "Gap IDs must be unique"

    def test_original_tag_preserved_inside_gap_markers(self) -> None:
        original_tag = '<logic:forward name="success" />'
        result, gaps = self.t.transform_tags(original_tag)
        assert original_tag in result
        assert gaps[0].struts_snippet == original_tag

    def test_bean_write_el_construction(self) -> None:
        result, gaps = self.t.transform_tags('<bean:write name="user" property="name" />')
        assert '<c:out' in result
        assert 'value="${user.name}"' in result
        assert gaps == []

    def test_bean_write_name_only(self) -> None:
        result, gaps = self.t.transform_tags('<bean:write name="username" />')
        assert '<c:out' in result
        assert 'value="${username}"' in result
        assert gaps == []

    def test_html_submit_adds_type_attribute(self) -> None:
        result, gaps = self.t.transform_tags('<html:submit value="Login" />')
        assert '<input' in result
        assert 'type="submit"' in result
        assert 'value="Login"' in result
        assert gaps == []


class TestTransformFull:
    """Tests for the combined transform() method (Phase 1 + Phase 2)."""

    def setup_method(self) -> None:
        self.t = JspTransformer()

    def test_full_transform_declarations_and_tags(self) -> None:
        jsp = (
            '<%@ taglib uri="http://struts.apache.org/tags-html" prefix="html" %>\n'
            '<%@ taglib uri="http://struts.apache.org/tags-logic" prefix="logic" %>\n'
            '<html:form action="/login.do" commandName="loginForm">\n'
            '  <html:text property="username" />\n'
            '  <html:submit value="Login" />\n'
            '</html:form>\n'
            '<logic:forward name="success" />\n'
        )
        result, gaps = self.t.transform(jsp)
        # Phase 1: declarations replaced
        assert 'struts.apache.org/tags-html' not in result
        assert 'struts.apache.org/tags-logic' not in result
        assert 'springframework' in result
        # Phase 2: tags replaced
        assert '<form:form' in result
        assert 'modelAttribute="loginForm"' in result
        assert '<form:input' in result
        assert '</form:form>' in result
        # Phase 2: gap-marked
        assert 'STRUTSFORGE-GAP' in result
        assert len(gaps) == 1

    def test_transform_returns_gap_records_for_unmappable(self) -> None:
        jsp = '<tiles:insert attribute="header" />\n<nested:iterate name="items">'
        result, gaps = self.t.transform(jsp)
        assert len(gaps) == 2
        for g in gaps:
            assert g.gap_id.startswith("GAP-JSP-")
            assert g.artifact_type == "JSP_TAG"
