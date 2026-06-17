"""Canonical Struts→Spring/JSTL tag and namespace mapping table (Stories 2.1, 2.2).

This module is the SINGLE SOURCE OF TRUTH for all taglib URI/prefix mappings
and individual tag-transform rules.
It is zero-AI: no LLM calls, no network, pure data.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class TagTransform:
    target_tag: str
    attr_map: dict[str, str] = field(default_factory=dict)
    required_prefix: str = ""
    notes: str = ""

# Maps Struts taglib URIs → (target_uri, standard_prefix).
# None means no direct mapping — Story 2.2 marks these as gaps.
# Keys cover BOTH the apache.org and jakarta.apache.org URI variants
# (Struts 1.x used both forms across its history).
TAGLIB_URI_MAP: dict[str, tuple[str, str] | None] = {
    # html:* → Spring form taglib
    "http://struts.apache.org/tags-html": ("http://www.springframework.org/tags/form", "form"),
    "http://jakarta.apache.org/struts/tags-html": ("http://www.springframework.org/tags/form", "form"),
    # bean:* → Spring utility tags (bean:write→c:out, bean:message→spring:message — tag-level in 2.2)
    # Transformer adds BOTH spring and c taglibs when a bean: taglib is detected.
    "http://struts.apache.org/tags-bean": ("http://www.springframework.org/tags", "spring"),
    "http://jakarta.apache.org/struts/tags-bean": ("http://www.springframework.org/tags", "spring"),
    # logic:* → JSTL core
    "http://struts.apache.org/tags-logic": ("jakarta.tags.core", "c"),
    "http://jakarta.apache.org/struts/tags-logic": ("jakarta.tags.core", "c"),
    # tiles:* → no Spring MVC equivalent; Story 2.2 marks as gap
    "http://struts.apache.org/tags-tiles": None,
    "http://jakarta.apache.org/struts/tags-tiles": None,
    # nested:* → no equivalent; Story 2.2 marks as gap
    "http://struts.apache.org/tags-nested": None,
    "http://jakarta.apache.org/struts/tags-nested": None,
}

# Maps javax JSP/JSTL taglib URIs → Jakarta equivalents.
# Applied to ALL taglib declarations (not just Struts ones) and inline URI refs.
JAVAX_TO_JAKARTA_URI_MAP: dict[str, str] = {
    "http://java.sun.com/jsp/jstl/core": "jakarta.tags.core",
    "http://java.sun.com/jsp/jstl/fmt": "jakarta.tags.fmt",
    "http://java.sun.com/jsp/jstl/sql": "jakarta.tags.sql",
    "http://java.sun.com/jsp/jstl/xml": "jakarta.tags.xml",
    "http://java.sun.com/jsp/jstl/functions": "jakarta.tags.functions",
    "http://java.sun.com/jstl/core": "jakarta.tags.core",  # older variant
    "http://java.sun.com/jstl/fmt": "jakarta.tags.fmt",
}

TAG_TRANSFORMS: dict[str, TagTransform] = {
    # html:* → form:*
    "html:form": TagTransform(
        target_tag="form:form",
        attr_map={"commandName": "modelAttribute", "action": "action", "method": "method"},
        required_prefix="form",
        notes="html:form.commandName → form:form.modelAttribute; action stays",
    ),
    "html:text": TagTransform(target_tag="form:input", attr_map={"property": "path"}, required_prefix="form"),
    "html:password": TagTransform(target_tag="form:password", attr_map={"property": "path"}, required_prefix="form"),
    "html:hidden": TagTransform(target_tag="form:hidden", attr_map={"property": "path"}, required_prefix="form"),
    "html:checkbox": TagTransform(target_tag="form:checkbox", attr_map={"property": "path"}, required_prefix="form"),
    "html:select": TagTransform(target_tag="form:select", attr_map={"property": "path"}, required_prefix="form"),
    "html:option": TagTransform(target_tag="form:option", attr_map={"value": "value"}, required_prefix="form"),
    "html:options": TagTransform(target_tag="form:options", attr_map={"collection": "items", "property": "itemValue", "labelProperty": "itemLabel"}, required_prefix="form"),
    "html:textarea": TagTransform(target_tag="form:textarea", attr_map={"property": "path"}, required_prefix="form"),
    "html:submit": TagTransform(target_tag="input", attr_map={"value": "value"}, required_prefix="", notes="plain HTML <input type='submit'>"),
    "html:button": TagTransform(target_tag="input", attr_map={"value": "value"}, required_prefix=""),
    "html:errors": TagTransform(target_tag="form:errors", attr_map={"property": "path"}, required_prefix="form"),
    "html:link": TagTransform(target_tag="a", attr_map={"href": "href", "forward": "href"}, required_prefix="", notes="forward→href is a best-effort; verify manually"),
    "html:img": TagTransform(target_tag="img", attr_map={"src": "src"}, required_prefix=""),
    # bean:* → c:/spring:
    "bean:write": TagTransform(target_tag="c:out", attr_map={"name": "value", "property": "value"}, required_prefix="c"),
    "bean:message": TagTransform(target_tag="spring:message", attr_map={"key": "code", "bundle": "text"}, required_prefix="spring"),
    "bean:define": TagTransform(target_tag="c:set", attr_map={"id": "var", "name": "value"}, required_prefix="c"),
    # logic:* → c:
    "logic:iterate": TagTransform(target_tag="c:forEach", attr_map={"collection": "items", "id": "var", "name": "items", "property": "items", "indexId": "varStatus"}, required_prefix="c"),
    "logic:equal":      TagTransform(target_tag="c:if", attr_map={}, required_prefix="c", notes="condition attr requires manual review; gap if complex"),
    "logic:notEqual":   TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
    "logic:present":    TagTransform(target_tag="c:if", attr_map={"name": "test", "property": "test"}, required_prefix="c"),
    "logic:notPresent": TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
    "logic:empty":      TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
    "logic:notEmpty":   TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
    "logic:greaterThan":  TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
    "logic:lessThan":     TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
    "logic:greaterEqual": TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
    "logic:lessEqual":    TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
    "logic:match":        TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
}

UNMAPPABLE_TAGS: frozenset[str] = frozenset({
    "logic:forward",
    "logic:redirect",
    "html:javascript",
    "html:messages",
    # nested:* — ALL nested tags are unmappable; matched by prefix in transformer
    # tiles:* — ALL tiles tags are unmappable; matched by prefix in transformer
})

# Standard required taglib declarations for the replacement taglibs.
# Transformer inserts whichever are needed based on Struts taglibss found.
STANDARD_TAGLIB_DECLARATIONS: dict[str, str] = {
    "form": '<%@ taglib uri="http://www.springframework.org/tags/form" prefix="form" %>',
    "spring": '<%@ taglib uri="http://www.springframework.org/tags" prefix="spring" %>',
    "c": '<%@ taglib uri="jakarta.tags.core" prefix="c" %>',
    "fmt": '<%@ taglib uri="jakarta.tags.fmt" prefix="fmt" %>',
}
