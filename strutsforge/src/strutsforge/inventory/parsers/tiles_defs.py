"""Light parser for Tiles tiles-defs.xml files (Story 1.3)."""

from __future__ import annotations

from pathlib import Path

from lxml import etree

from .struts_config import ParseError


def parse_tiles_defs(path: Path) -> list[str]:
    """Return list of tile definition names from a tiles-defs.xml.

    Raises ParseError if the file cannot be parsed or lacks the expected root element.
    """
    try:
        tree = etree.parse(str(path))
    except etree.XMLSyntaxError as exc:
        raise ParseError(f"Failed to parse {path}: {exc}") from exc

    root = tree.getroot()
    local_name = etree.QName(root.tag).localname if root.tag.startswith("{") else root.tag
    if local_name != "tiles-definitions":
        raise ParseError(f"{path} does not appear to be a Tiles defs file (root: {root.tag})")

    return [
        defn.get("name", "")
        for defn in root.findall(".//{*}definition")
    ]
