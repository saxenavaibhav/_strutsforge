"""Light parser for Struts validation.xml files (Story 1.3)."""

from __future__ import annotations

from pathlib import Path

from lxml import etree

from .struts_config import ParseError


def parse_validation_xml(path: Path) -> list[str]:
    """Return list of form names declared in a Struts validation.xml.

    Raises ParseError if the file cannot be parsed or lacks the expected root element.
    """
    try:
        tree = etree.parse(str(path))
    except etree.XMLSyntaxError as exc:
        raise ParseError(f"Failed to parse {path}: {exc}") from exc

    root = tree.getroot()
    local_name = etree.QName(root.tag).localname if root.tag.startswith("{") else root.tag
    if local_name != "form-validation":
        raise ParseError(f"{path} does not appear to be a Struts validation.xml (root: {root.tag})")

    return [
        form.get("name", "")
        for form in root.findall(".//{*}form")
    ]
