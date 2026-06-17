"""Light parser for web.xml — confirms the app uses Struts (Story 1.3)."""

from __future__ import annotations

from pathlib import Path

from lxml import etree

from .struts_config import ParseError

_ACTION_SERVLET = "org.apache.struts.action.ActionServlet"


def parse_web_xml(path: Path) -> bool:
    """Return True if web.xml declares a Struts ActionServlet.

    Raises ParseError if the file cannot be parsed.
    """
    try:
        tree = etree.parse(str(path))
    except etree.XMLSyntaxError as exc:
        raise ParseError(f"Failed to parse {path}: {exc}") from exc

    root = tree.getroot()
    for servlet_class in root.findall(".//{*}servlet-class"):
        if servlet_class.text and servlet_class.text.strip() == _ACTION_SERVLET:
            return True
    return False
