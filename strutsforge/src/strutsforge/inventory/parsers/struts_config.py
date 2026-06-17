"""Parser for struts-config.xml files (Story 1.3).

Uses lxml for robust XML handling.  All errors are wrapped in ParseError so
callers are never surprised by raw lxml exceptions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree


class ParseError(Exception):
    """Raised when an XML file cannot be parsed."""


@dataclass
class ActionMapping:
    path: str
    type_class: str = ""
    name: str = ""
    forwards: list[str] = field(default_factory=list)
    forward_details: list[Forward] = field(default_factory=list)


@dataclass
class FormBean:
    name: str
    type_class: str = ""


@dataclass
class Forward:
    name: str
    path: str
    redirect: bool = False


@dataclass
class StrutsConfigData:
    action_mappings: list[ActionMapping] = field(default_factory=list)
    form_beans: list[FormBean] = field(default_factory=list)
    global_forwards: list[Forward] = field(default_factory=list)
    has_custom_request_processor: bool = False
    plugins: list[str] = field(default_factory=list)


_DEFAULT_REQUEST_PROCESSOR = "org.apache.struts.action.RequestProcessor"


def parse_struts_config(path: Path) -> StrutsConfigData:
    try:
        tree = etree.parse(str(path))
    except etree.XMLSyntaxError as exc:
        raise ParseError(f"Failed to parse {path}: {exc}") from exc

    root = tree.getroot()
    data = StrutsConfigData()

    # action-mappings
    for action in root.findall(".//{*}action"):
        mapping = ActionMapping(
            path=action.get("path", ""),
            type_class=action.get("type", ""),
            name=action.get("name", ""),
        )
        for fwd in action.findall("{*}forward"):
            fwd_name = fwd.get("name", "")
            fwd_path = fwd.get("path", "")
            fwd_redirect = fwd.get("redirect", "false").lower() == "true"
            mapping.forwards.append(fwd_name)
            mapping.forward_details.append(Forward(name=fwd_name, path=fwd_path, redirect=fwd_redirect))
        data.action_mappings.append(mapping)

    # form-beans
    for fb in root.findall(".//{*}form-bean"):
        data.form_beans.append(FormBean(
            name=fb.get("name", ""),
            type_class=fb.get("type", ""),
        ))

    # global-forwards
    for gf_container in root.findall(".//{*}global-forwards"):
        for fwd in gf_container.findall("{*}forward"):
            data.global_forwards.append(Forward(
                name=fwd.get("name", ""),
                path=fwd.get("path", ""),
                redirect=fwd.get("redirect", "false").lower() == "true",
            ))

    # controller / custom RequestProcessor
    for ctrl in root.findall(".//{*}controller"):
        proc_class = ctrl.get("processorClass", "")
        if proc_class and proc_class != _DEFAULT_REQUEST_PROCESSOR:
            data.has_custom_request_processor = True

    # plug-in elements
    for plugin in root.findall(".//{*}plug-in"):
        class_name = plugin.get("className", "")
        data.plugins.append(class_name)

    return data
