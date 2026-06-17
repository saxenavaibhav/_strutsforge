"""Tests for inventory/parsers/ (Story 1.3)."""

from __future__ import annotations

import pytest

from strutsforge.inventory.parsers.struts_config import (
    ParseError,
    parse_struts_config,
)
from strutsforge.inventory.parsers.tiles_defs import parse_tiles_defs
from strutsforge.inventory.parsers.validation_xml import parse_validation_xml
from strutsforge.inventory.parsers.web_xml import parse_web_xml


def _xml_file(tmp_path, name: str, content: str):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# struts_config.py
# ---------------------------------------------------------------------------

_STRUTS_CONFIG_SIMPLE = """\
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE struts-config PUBLIC
  "-//Apache Software Foundation//DTD Struts Configuration 1.3//EN"
  "http://struts.apache.org/dtds/struts-config_1_3.dtd">
<struts-config>
  <form-beans>
    <form-bean name="loginForm" type="com.example.LoginForm"/>
    <form-bean name="searchForm" type="com.example.SearchForm"/>
  </form-beans>
  <global-forwards>
    <forward name="welcome" path="/welcome.jsp" redirect="false"/>
    <forward name="error" path="/error.jsp" redirect="true"/>
  </global-forwards>
  <action-mappings>
    <action path="/login" type="com.example.LoginAction" name="loginForm">
      <forward name="success" path="/home.jsp"/>
      <forward name="failure" path="/login.jsp"/>
    </action>
    <action path="/search" type="com.example.SearchAction" name="searchForm"/>
  </action-mappings>
</struts-config>
"""

_STRUTS_CONFIG_WITH_FEATURES = """\
<?xml version="1.0" encoding="UTF-8"?>
<struts-config>
  <controller processorClass="com.example.CustomRequestProcessor"/>
  <plug-in className="com.example.TilesPlugin">
    <set-property property="definitions-config" value="/WEB-INF/tiles-defs.xml"/>
  </plug-in>
  <plug-in className="com.example.ValidatorPlugin"/>
  <action-mappings>
    <action path="/home" type="com.example.HomeAction"/>
  </action-mappings>
</struts-config>
"""


def test_parse_struts_config_action_mappings(tmp_path) -> None:
    path = _xml_file(tmp_path, "struts-config.xml", _STRUTS_CONFIG_SIMPLE)
    data = parse_struts_config(path)
    assert len(data.action_mappings) == 2
    paths = {a.path for a in data.action_mappings}
    assert "/login" in paths
    assert "/search" in paths


def test_parse_struts_config_form_beans(tmp_path) -> None:
    path = _xml_file(tmp_path, "struts-config.xml", _STRUTS_CONFIG_SIMPLE)
    data = parse_struts_config(path)
    assert len(data.form_beans) == 2
    names = {fb.name for fb in data.form_beans}
    assert "loginForm" in names
    assert "searchForm" in names


def test_parse_struts_config_global_forwards(tmp_path) -> None:
    path = _xml_file(tmp_path, "struts-config.xml", _STRUTS_CONFIG_SIMPLE)
    data = parse_struts_config(path)
    assert len(data.global_forwards) == 2
    fwd_names = {f.name for f in data.global_forwards}
    assert "welcome" in fwd_names
    assert "error" in fwd_names
    error_fwd = next(f for f in data.global_forwards if f.name == "error")
    assert error_fwd.redirect is True


def test_parse_struts_config_action_forwards(tmp_path) -> None:
    path = _xml_file(tmp_path, "struts-config.xml", _STRUTS_CONFIG_SIMPLE)
    data = parse_struts_config(path)
    login_action = next(a for a in data.action_mappings if a.path == "/login")
    assert "success" in login_action.forwards
    assert "failure" in login_action.forwards


def test_parse_struts_config_no_custom_request_processor(tmp_path) -> None:
    path = _xml_file(tmp_path, "struts-config.xml", _STRUTS_CONFIG_SIMPLE)
    data = parse_struts_config(path)
    assert data.has_custom_request_processor is False


def test_parse_struts_config_custom_request_processor(tmp_path) -> None:
    path = _xml_file(tmp_path, "struts-config.xml", _STRUTS_CONFIG_WITH_FEATURES)
    data = parse_struts_config(path)
    assert data.has_custom_request_processor is True


def test_parse_struts_config_plugins(tmp_path) -> None:
    path = _xml_file(tmp_path, "struts-config.xml", _STRUTS_CONFIG_WITH_FEATURES)
    data = parse_struts_config(path)
    assert len(data.plugins) == 2
    assert "com.example.TilesPlugin" in data.plugins
    assert "com.example.ValidatorPlugin" in data.plugins


def test_parse_struts_config_default_request_processor_not_flagged(tmp_path) -> None:
    xml = """\
<struts-config>
  <controller processorClass="org.apache.struts.action.RequestProcessor"/>
</struts-config>
"""
    path = _xml_file(tmp_path, "struts-config.xml", xml)
    data = parse_struts_config(path)
    assert data.has_custom_request_processor is False


def test_parse_struts_config_malformed_xml_raises_parse_error(tmp_path) -> None:
    path = _xml_file(tmp_path, "struts-config.xml", "<struts-config><unclosed>")
    with pytest.raises(ParseError):
        parse_struts_config(path)


def test_parse_struts_config_empty_config(tmp_path) -> None:
    path = _xml_file(tmp_path, "struts-config.xml", "<struts-config/>")
    data = parse_struts_config(path)
    assert data.action_mappings == []
    assert data.form_beans == []
    assert data.global_forwards == []
    assert data.has_custom_request_processor is False
    assert data.plugins == []


def test_parse_struts_config_action_type_class_and_name(tmp_path) -> None:
    xml = """<struts-config>
      <action-mappings>
        <action path="/login" type="com.example.LoginAction" name="loginForm"/>
      </action-mappings>
    </struts-config>"""
    path = _xml_file(tmp_path, "struts-config.xml", xml)
    data = parse_struts_config(path)
    assert data.action_mappings[0].type_class == "com.example.LoginAction"
    assert data.action_mappings[0].name == "loginForm"


def test_parse_struts_config_action_without_forwards(tmp_path) -> None:
    xml = """<struts-config>
      <action-mappings>
        <action path="/simple" type="com.example.SimpleAction"/>
      </action-mappings>
    </struts-config>"""
    path = _xml_file(tmp_path, "struts-config.xml", xml)
    data = parse_struts_config(path)
    assert data.action_mappings[0].forwards == []


def test_parse_struts_config_malformed_does_not_raise_raw_lxml(tmp_path) -> None:
    from lxml import etree

    path = _xml_file(tmp_path, "struts-config.xml", "<struts-config><unclosed>")
    with pytest.raises(ParseError):
        parse_struts_config(path)
    # Verify we never let lxml's own exception leak
    # (indirectly confirmed: if it raised etree.XMLSyntaxError here instead, the
    # above would catch the wrong type and fail)


# ---------------------------------------------------------------------------
# validation_xml.py
# ---------------------------------------------------------------------------

_VALIDATION_XML = """\
<?xml version="1.0" encoding="UTF-8"?>
<form-validation>
  <formset>
    <form name="loginForm">
      <field property="username" depends="required"/>
    </form>
    <form name="searchForm">
      <field property="query" depends="required"/>
    </form>
  </formset>
</form-validation>
"""


def test_parse_validation_xml_returns_form_names(tmp_path) -> None:
    path = _xml_file(tmp_path, "validation.xml", _VALIDATION_XML)
    form_names = parse_validation_xml(path)
    assert "loginForm" in form_names
    assert "searchForm" in form_names


def test_parse_validation_xml_empty_returns_empty_list(tmp_path) -> None:
    path = _xml_file(tmp_path, "validation.xml", "<form-validation/>")
    assert parse_validation_xml(path) == []


def test_parse_validation_xml_wrong_root_raises(tmp_path) -> None:
    path = _xml_file(tmp_path, "validation.xml", "<struts-config/>")
    with pytest.raises(ParseError):
        parse_validation_xml(path)


def test_parse_validation_xml_malformed_raises(tmp_path) -> None:
    path = _xml_file(tmp_path, "validation.xml", "<form-validation><unclosed>")
    with pytest.raises(ParseError):
        parse_validation_xml(path)


# ---------------------------------------------------------------------------
# tiles_defs.py
# ---------------------------------------------------------------------------

_TILES_XML = """\
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE tiles-definitions PUBLIC
  "-//Apache Software Foundation//DTD Tiles Configuration 1.1//EN"
  "http://struts.apache.org/dtds/tiles-config_1_1.dtd">
<tiles-definitions>
  <definition name="layout" path="/WEB-INF/layout.jsp"/>
  <definition name="home" extends="layout">
    <put name="content" value="/home.jsp"/>
  </definition>
</tiles-definitions>
"""


def test_parse_tiles_defs_returns_names(tmp_path) -> None:
    path = _xml_file(tmp_path, "tiles-defs.xml", _TILES_XML)
    names = parse_tiles_defs(path)
    assert "layout" in names
    assert "home" in names


def test_parse_tiles_defs_empty_returns_empty_list(tmp_path) -> None:
    path = _xml_file(tmp_path, "tiles-defs.xml", "<tiles-definitions/>")
    assert parse_tiles_defs(path) == []


def test_parse_tiles_defs_wrong_root_raises(tmp_path) -> None:
    path = _xml_file(tmp_path, "tiles-defs.xml", "<struts-config/>")
    with pytest.raises(ParseError):
        parse_tiles_defs(path)


def test_parse_tiles_defs_malformed_raises(tmp_path) -> None:
    path = _xml_file(tmp_path, "tiles-defs.xml", "<tiles-definitions><unclosed>")
    with pytest.raises(ParseError):
        parse_tiles_defs(path)


# ---------------------------------------------------------------------------
# web_xml.py
# ---------------------------------------------------------------------------

_WEB_XML_STRUTS = """\
<?xml version="1.0" encoding="UTF-8"?>
<web-app>
  <servlet>
    <servlet-name>action</servlet-name>
    <servlet-class>org.apache.struts.action.ActionServlet</servlet-class>
  </servlet>
</web-app>
"""

_WEB_XML_NOT_STRUTS = """\
<?xml version="1.0" encoding="UTF-8"?>
<web-app>
  <servlet>
    <servlet-name>spring</servlet-name>
    <servlet-class>org.springframework.web.servlet.DispatcherServlet</servlet-class>
  </servlet>
</web-app>
"""


def test_parse_web_xml_detects_struts(tmp_path) -> None:
    path = _xml_file(tmp_path, "web.xml", _WEB_XML_STRUTS)
    assert parse_web_xml(path) is True


def test_parse_web_xml_non_struts_returns_false(tmp_path) -> None:
    path = _xml_file(tmp_path, "web.xml", _WEB_XML_NOT_STRUTS)
    assert parse_web_xml(path) is False


def test_parse_web_xml_empty_webapp_returns_false(tmp_path) -> None:
    path = _xml_file(tmp_path, "web.xml", "<web-app/>")
    assert parse_web_xml(path) is False


def test_parse_web_xml_multiple_servlets_struts_present(tmp_path) -> None:
    xml = """\
<web-app>
  <servlet>
    <servlet-name>spring</servlet-name>
    <servlet-class>org.springframework.web.servlet.DispatcherServlet</servlet-class>
  </servlet>
  <servlet>
    <servlet-name>action</servlet-name>
    <servlet-class>org.apache.struts.action.ActionServlet</servlet-class>
  </servlet>
</web-app>"""
    path = _xml_file(tmp_path, "web.xml", xml)
    assert parse_web_xml(path) is True


def test_parse_web_xml_malformed_raises(tmp_path) -> None:
    path = _xml_file(tmp_path, "web.xml", "<web-app><unclosed>")
    with pytest.raises(ParseError):
        parse_web_xml(path)
