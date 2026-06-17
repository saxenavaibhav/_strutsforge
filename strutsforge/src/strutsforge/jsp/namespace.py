"""javax→jakarta taglib URI rewriter (Story 2.1).

Applied after Struts taglib declarations have been swapped to catch any
remaining java.sun.com URIs (e.g., pre-existing JSTL declarations the
app already had).
"""

from __future__ import annotations

import re

from .tag_map import JAVAX_TO_JAKARTA_URI_MAP

# Matches <%@ taglib uri="..." prefix="..." %> in both attribute orders.
_TAGLIB_RE = re.compile(
    r'(<%@\s*taglib\s+)'
    r'(?:(uri\s*=\s*"([^"]+)")(\s+)(prefix\s*=\s*"([^"]+)")'
    r'|(prefix\s*=\s*"([^"]+)")(\s+)(uri\s*=\s*"([^"]+)"))'
    r'(\s*%>)',
    re.IGNORECASE,
)


def rewrite_javax_uris(content: str) -> str:
    """Replace javax JSP/JSTL taglib URIs with Jakarta equivalents in JSP content."""

    def _replace_uri(match: re.Match) -> str:  # type: ignore[type-arg]
        full = match.group(0)
        for javax_uri, jakarta_uri in JAVAX_TO_JAKARTA_URI_MAP.items():
            if javax_uri in full:
                return full.replace(javax_uri, jakarta_uri)
        return full

    return _TAGLIB_RE.sub(_replace_uri, content)
