"""JSP deterministic transformer — Stories 2.1 (declaration-swap) and 2.2 (tag transforms + gap-marking).

Phase 1: replace Struts <%@ taglib %> declarations with Spring/JSTL equivalents
         and rewrite javax→jakarta URIs.

Phase 2: rewrite individual Struts tags to Spring/JSTL equivalents and wrap
         unmappable constructs with STRUTSFORGE-GAP markers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from strutsforge.logging import JsonLinesLogger

from .namespace import rewrite_javax_uris
from .tag_map import JAVAX_TO_JAKARTA_URI_MAP, STANDARD_TAGLIB_DECLARATIONS, TAGLIB_URI_MAP, TAG_TRANSFORMS, UNMAPPABLE_TAGS

# Matches <%@ taglib uri="..." prefix="..." %> in both attribute orders.
_TAGLIB_DECL_RE = re.compile(
    r'<%@\s*taglib\s+'
    r'(?:uri\s*=\s*"([^"]+)"\s+prefix\s*=\s*"([^"]+)"'
    r'|prefix\s*=\s*"([^"]+)"\s+uri\s*=\s*"([^"]+)")'
    r'\s*%>',
    re.IGNORECASE,
)

# Matches <%@ page ... %> to find insertion anchor.
_PAGE_DIRECTIVE_RE = re.compile(r'<%@\s*page\b[^%]*%>', re.IGNORECASE | re.DOTALL)

# Matches opening Struts tags (html/bean/logic/nested/tiles prefixes).
_OPENING_TAG_RE = re.compile(
    r'<(html|bean|logic|nested|tiles):([\w-]+)(\s[^>]*)?(/>|>)',
    re.DOTALL,
)

# Matches closing Struts tags.
_CLOSING_TAG_RE = re.compile(r'</(html|bean|logic|nested|tiles):([\w-]+)\s*>')

# Matches individual attributes: name="value" or name='value'
_ATTR_RE = re.compile(r'([\w:_-]+)\s*=\s*("(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\')')

# Matches Struts Validator JS onsubmit references
_VALIDATOR_ONSUBMIT_RE = re.compile(r'onsubmit\s*=\s*"[^"]*validate\w*\s*\(', re.IGNORECASE)


@dataclass
class GapRecord:
    gap_id: str
    source_file: str
    line_range: str
    struts_snippet: str
    suggested_spring_target: str
    instructions: str
    artifact_type: str = "JSP_TAG"
    status: str = "gap-open"
    attempts: int = 0


def _parse_attrs(attrs_str: str) -> dict[str, str]:
    """Parse attribute string into ordered {name: quoted_value} dict."""
    result: dict[str, str] = {}
    for m in _ATTR_RE.finditer(attrs_str):
        result[m.group(1)] = m.group(2)
    return result


def _unquote(val: str) -> str:
    """Remove surrounding single or double quotes."""
    if len(val) >= 2 and val[0] in ('"', "'") and val[-1] == val[0]:
        return val[1:-1]
    return val


def _dquote(val: str) -> str:
    """Wrap a raw value in double quotes."""
    return f'"{val}"'


def _attrs_to_str(attrs: dict[str, str]) -> str:
    """Render an attribute dict back to a string (space-separated, already quoted values)."""
    if not attrs:
        return ""
    return " " + " ".join(f"{k}={v}" for k, v in attrs.items())


def _wrap_gap(gap_id: str, original: str) -> str:
    return f"<%-- STRUTSFORGE-GAP:{gap_id} --%>{original}<%-- /STRUTSFORGE-GAP --%>"


def _rename_attrs(attrs: dict[str, str], attr_map: dict[str, str]) -> dict[str, str]:
    """Rename attributes per attr_map; unmapped attrs pass through unchanged."""
    result: dict[str, str] = {}
    for name, val in attrs.items():
        new_name = attr_map.get(name, name)
        # Skip if both source attrs map to the same target (dedup — last one wins)
        result[new_name] = val
    return result


def _build_logic_condition(localname: str, attrs: dict[str, str]) -> str | None:
    """Build JSTL EL test expression for logic:* condition tags.

    Returns None if the condition cannot be constructed deterministically.
    """
    name = _unquote(attrs.get("name", ""))
    prop = _unquote(attrs.get("property", ""))
    value = _unquote(attrs.get("value", ""))

    if name and prop:
        bean_ref = f"{name}.{prop}"
    elif name:
        bean_ref = name
    else:
        return None

    if localname == "present":
        return f"${{not empty {bean_ref}}}"
    if localname == "notPresent":
        return f"${{empty {bean_ref}}}"
    if localname == "empty":
        return f"${{empty {bean_ref}}}"
    if localname == "notEmpty":
        return f"${{not empty {bean_ref}}}"
    if localname in ("equal", "notEqual", "greaterThan", "lessThan", "greaterEqual", "lessEqual"):
        if not value:
            return None  # ambiguous without a value
        op_map = {
            "equal": "==",
            "notEqual": "!=",
            "greaterThan": ">",
            "lessThan": "<",
            "greaterEqual": ">=",
            "lessEqual": "<=",
        }
        op = op_map[localname]
        try:
            float(value)
            return f"${{{bean_ref} {op} {value}}}"
        except ValueError:
            return f"${{{bean_ref} {op} '{value}'}}"
    return None  # logic:match and others → gap


class JspTransformer:
    """Deterministic JSP transformer (Phase 1: declaration swap; Phase 2: tag transforms)."""

    def __init__(
        self,
        tag_map: dict[str, tuple[str, str] | None] | None = None,
        javax_map: dict[str, str] | None = None,
    ) -> None:
        self._tag_map = tag_map if tag_map is not None else TAGLIB_URI_MAP
        self._javax_map = javax_map if javax_map is not None else JAVAX_TO_JAKARTA_URI_MAP

    def transform_declarations(self, content: str) -> tuple[str, list[str]]:
        """Swap Struts taglib declarations → Spring/JSTL; rewrite javax→jakarta.

        Returns:
            (transformed_content, warnings) where warnings lists unmappable taglibs.
        """
        warnings: list[str] = []
        needed_prefixes: set[str] = set()

        found_declarations = list(_TAGLIB_DECL_RE.finditer(content))

        struts_uris: set[str] = set(self._tag_map.keys())

        for m in found_declarations:
            uri = m.group(1) or m.group(4)
            if uri in struts_uris:
                mapping = self._tag_map[uri]
                if mapping is None:
                    tag_name = uri.split("-")[-1]
                    warnings.append(
                        f"UNMAPPABLE_TAGLIB: {tag_name} — will be marked as gap in Story 2.2"
                    )
                else:
                    _target_uri, target_prefix = mapping
                    needed_prefixes.add(target_prefix)
                    if "tags-bean" in uri:
                        needed_prefixes.add("c")

        def _remove_struts(m: re.Match) -> str:  # type: ignore[type-arg]
            uri = m.group(1) or m.group(4)
            if uri in struts_uris:
                return ""
            return m.group(0)

        content = _TAGLIB_DECL_RE.sub(_remove_struts, content)

        content = re.sub(r'\n{3,}', '\n\n', content)

        content = rewrite_javax_uris(content)

        already_present: set[str] = set()
        for m in _TAGLIB_DECL_RE.finditer(content):
            prefix = m.group(2) or m.group(3)
            if prefix in STANDARD_TAGLIB_DECLARATIONS:
                already_present.add(prefix)

        to_insert = [
            STANDARD_TAGLIB_DECLARATIONS[p]
            for p in ("form", "spring", "c", "fmt")
            if p in needed_prefixes and p not in already_present
        ]

        if not to_insert:
            return content, warnings

        page_match = _PAGE_DIRECTIVE_RE.search(content)
        if page_match:
            insert_pos = page_match.end()
            declarations_block = "\n" + "\n".join(to_insert)
            content = content[:insert_pos] + declarations_block + content[insert_pos:]
        else:
            declarations_block = "\n".join(to_insert) + "\n"
            content = declarations_block + content

        return content, warnings

    def transform_tags(self, content: str) -> tuple[str, list[GapRecord]]:
        """Rewrite individual Struts tags → Spring/JSTL; wrap unmappables as gaps (Phase 2).

        Must be called AFTER transform_declarations has been applied.
        Returns (transformed_content, gap_records).
        """
        gaps: list[GapRecord] = []
        gap_counter = [0]

        def _next_gap_id() -> str:
            gap_counter[0] += 1
            return f"GAP-JSP-{gap_counter[0]:04d}"

        def _match_line(m: re.Match) -> str:  # type: ignore[type-arg]
            return str(content[:m.start()].count('\n') + 1)

        def _replace_opening(m: re.Match) -> str:  # type: ignore[type-arg]
            prefix = m.group(1)
            localname = m.group(2)
            attrs_str = m.group(3) or ""
            closing = m.group(4)
            full_key = f"{prefix}:{localname}"
            original = m.group(0)

            # Gap: unmappable by prefix (nested:* and tiles:*)
            if prefix in ("nested", "tiles"):
                gap_id = _next_gap_id()
                gaps.append(GapRecord(
                    gap_id=gap_id,
                    source_file="",
                    line_range=_match_line(m),
                    struts_snippet=original,
                    suggested_spring_target="manual migration required",
                    instructions=f"Unmappable Struts tag '{full_key}' — no Spring/JSTL equivalent; needs manual migration",
                ))
                return _wrap_gap(gap_id, original)

            # Gap: tags explicitly in UNMAPPABLE_TAGS
            if full_key in UNMAPPABLE_TAGS:
                gap_id = _next_gap_id()
                gaps.append(GapRecord(
                    gap_id=gap_id,
                    source_file="",
                    line_range=_match_line(m),
                    struts_snippet=original,
                    suggested_spring_target="manual migration required",
                    instructions=f"Unmappable Struts tag '{full_key}' — needs manual migration",
                ))
                return _wrap_gap(gap_id, original)

            # Not in our transform table → pass through
            if full_key not in TAG_TRANSFORMS:
                return original

            transform = TAG_TRANSFORMS[full_key]
            attrs = _parse_attrs(attrs_str)

            # --- bean:write: EL construction ---
            if full_key == "bean:write":
                return _transform_bean_write(attrs, closing, _next_gap_id, gaps, original, lineno=_match_line(m))

            # --- logic:iterate: EL-wrapped items ---
            if full_key == "logic:iterate":
                return _transform_logic_iterate(attrs, closing)

            # --- logic:* condition tags ---
            if prefix == "logic" and localname in (
                "equal", "notEqual", "present", "notPresent",
                "empty", "notEmpty", "greaterThan", "lessThan",
                "greaterEqual", "lessEqual", "match",
            ):
                test_expr = _build_logic_condition(localname, attrs)
                if test_expr is None:
                    gap_id = _next_gap_id()
                    gaps.append(GapRecord(
                        gap_id=gap_id,
                        source_file="",
                        line_range=_match_line(m),
                        struts_snippet=original,
                        suggested_spring_target=f"c:if test=\"${{...}}\"",
                        instructions=(
                            f"Cannot deterministically construct EL condition for '{full_key}'. "
                            "Review attributes and construct the test expression manually."
                        ),
                    ))
                    return _wrap_gap(gap_id, original)
                new_attrs: dict[str, str] = {"test": _dquote(test_expr)}
                # pass through any unknown attrs
                for k, v in attrs.items():
                    if k not in ("name", "property", "value", "scope"):
                        new_attrs[k] = v
                return f"<{transform.target_tag}{_attrs_to_str(new_attrs)}{closing}"

            # --- html:form: commandName → modelAttribute ---
            if full_key == "html:form":
                new_attrs = _rename_attrs(attrs, transform.attr_map)
                if "modelAttribute" not in new_attrs and "commandName" not in attrs:
                    gap_id = _next_gap_id()
                    gaps.append(GapRecord(
                        gap_id=gap_id,
                        source_file="",
                        line_range=_match_line(m),
                        struts_snippet=original,
                        suggested_spring_target='form:form modelAttribute="..."',
                        instructions="html:form missing commandName — add modelAttribute manually",
                    ))
                    new_attrs["modelAttribute"] = _dquote(f"<!-- GAP:{gap_id} -->")
                return f"<{transform.target_tag}{_attrs_to_str(new_attrs)}{closing}"

            # --- html:submit / html:button: add type attribute ---
            if full_key in ("html:submit", "html:button"):
                new_attrs = _rename_attrs(attrs, transform.attr_map)
                btn_type = "submit" if full_key == "html:submit" else "button"
                new_attrs = {"type": _dquote(btn_type), **new_attrs}
                return f"<{transform.target_tag}{_attrs_to_str(new_attrs)}{closing}"

            # --- html:link: forward attribute → gap ---
            if full_key == "html:link":
                new_attrs = {}
                if "forward" in attrs:
                    fwd_name = _unquote(attrs["forward"])
                    gap_id = _next_gap_id()
                    gaps.append(GapRecord(
                        gap_id=gap_id,
                        source_file="",
                        line_range=_match_line(m),
                        struts_snippet=original,
                        suggested_spring_target=f'<a href="<url for forward \'{fwd_name}\'>">',
                        instructions=(
                            f"html:link forward='{fwd_name}' references a Struts forward name, "
                            "not a URL. Look up the forward in struts-config.xml and replace the href."
                        ),
                    ))
                    new_attrs["href"] = _dquote(f"<!-- GAP:{gap_id}: resolve forward '{fwd_name}' -->")
                    for k, v in attrs.items():
                        if k != "forward":
                            new_attrs[k] = v
                else:
                    new_attrs = _rename_attrs(attrs, transform.attr_map)
                return f"<{transform.target_tag}{_attrs_to_str(new_attrs)}{closing}"

            # Standard rename
            new_attrs = _rename_attrs(attrs, transform.attr_map)
            return f"<{transform.target_tag}{_attrs_to_str(new_attrs)}{closing}"

        content = _OPENING_TAG_RE.sub(_replace_opening, content)

        # Closing tag replacement (second pass)
        def _replace_closing(m: re.Match) -> str:  # type: ignore[type-arg]
            prefix = m.group(1)
            localname = m.group(2)
            full_key = f"{prefix}:{localname}"
            if prefix in ("nested", "tiles"):
                return m.group(0)
            if full_key in TAG_TRANSFORMS:
                t = TAG_TRANSFORMS[full_key]
                return f"</{t.target_tag}>"
            return m.group(0)

        content = _CLOSING_TAG_RE.sub(_replace_closing, content)

        # Validator JS detection: onsubmit="validateXxx(...)"
        for vm in _VALIDATOR_ONSUBMIT_RE.finditer(content):
            gap_id = _next_gap_id()
            gaps.append(GapRecord(
                gap_id=gap_id,
                source_file="",
                line_range=str(content[:vm.start()].count('\n') + 1),
                struts_snippet=vm.group(0),
                suggested_spring_target="Spring MVC validation or Bean Validation (@Valid)",
                instructions=(
                    "Struts Validator JS onsubmit handler detected. "
                    "Replace with Spring MVC server-side validation or client-side HTML5 validation."
                ),
            ))

        return content, gaps

    def transform(self, content: str) -> tuple[str, list[GapRecord]]:
        """Apply Phase 1 (declarations) then Phase 2 (tag transforms).

        Returns (fully_transformed_content, all_gap_records).
        """
        after_declarations, _warnings = self.transform_declarations(content)
        final_content, gaps = self.transform_tags(after_declarations)
        return final_content, gaps

    def transform_file(self, jsp_path: Path, log: JsonLinesLogger) -> tuple[str, list[GapRecord]]:
        """Read *jsp_path*, apply full transform, return (new_content, gap_records).

        Does NOT write the file — caller is responsible for writing.
        UTF-8 is tried first; falls back to latin-1 if UTF-8 fails.
        """
        try:
            content = jsp_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            content = jsp_path.read_text(encoding="latin-1")
            log.warning("jsp_encoding_fallback", path=str(jsp_path), encoding="latin-1")

        new_content, gaps = self.transform(content)
        changed = new_content != content
        log.info(
            "jsp_transform_complete",
            path=str(jsp_path),
            changed=changed,
            gap_count=len(gaps),
        )
        return new_content, gaps


def _transform_bean_write(
    attrs: dict[str, str],
    closing: str,
    next_gap_id: object,
    gaps: list[GapRecord],
    original: str,
    lineno: str = "",
) -> str:
    """Convert bean:write to c:out with EL expression construction."""
    name = _unquote(attrs.get("name", ""))
    prop = _unquote(attrs.get("property", ""))
    filter_false = _unquote(attrs.get("filter", "true")).lower() == "false"

    if name and prop:
        el_val = f"${{{name}.{prop}}}"
    elif name:
        el_val = f"${{{name}}}"
    else:
        # No bean name — can't construct EL
        gap_id = next_gap_id()  # type: ignore[operator]
        gaps.append(GapRecord(
            gap_id=gap_id,
            source_file="",
            line_range=lineno,
            struts_snippet=original,
            suggested_spring_target='<c:out value="${...}"/>',
            instructions="bean:write missing 'name' attribute — cannot construct EL expression",
        ))
        return _wrap_gap(gap_id, original)

    new_attrs: dict[str, str] = {"value": _dquote(el_val)}
    if filter_false:
        new_attrs["escapeXml"] = '"false"'

    # Pass through any remaining unknown attrs
    for k, v in attrs.items():
        if k not in ("name", "property", "filter"):
            new_attrs[k] = v

    return f"<c:out{_attrs_to_str(new_attrs)}{closing}"


def _transform_logic_iterate(attrs: dict[str, str], closing: str) -> str:
    """Convert logic:iterate to c:forEach with EL-wrapped items."""
    new_attrs: dict[str, str] = {}

    # Build items EL expression
    collection = _unquote(attrs.get("collection", ""))
    name = _unquote(attrs.get("name", ""))
    prop = _unquote(attrs.get("property", ""))

    if collection:
        # collection may already be an EL expression
        items_val = collection if collection.startswith("${") else f"${{{collection}}}"
    elif name and prop:
        items_val = f"${{{name}.{prop}}}"
    elif name:
        items_val = f"${{{name}}}"
    else:
        items_val = ""

    if items_val:
        new_attrs["items"] = _dquote(items_val)

    if "id" in attrs:
        new_attrs["var"] = attrs["id"]
    if "indexId" in attrs:
        new_attrs["varStatus"] = attrs["indexId"]

    # Pass through any unknown attrs
    for k, v in attrs.items():
        if k not in ("collection", "name", "property", "id", "indexId"):
            new_attrs[k] = v

    return f"<c:forEach{_attrs_to_str(new_attrs)}{closing}"
