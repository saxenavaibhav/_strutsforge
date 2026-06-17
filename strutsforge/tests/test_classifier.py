"""Tests for inventory/classifier.py (Story 1.3)."""

from __future__ import annotations

import pytest

from strutsforge.inventory.classifier import detect_java_variants
from strutsforge.state.models import ArtifactType, FeatureVariant


def _write_java(tmp_path, filename: str, content: str):
    path = tmp_path / filename
    path.write_text(content, encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# DispatchAction detection
# ---------------------------------------------------------------------------

def test_dispatch_action_extends(tmp_path) -> None:
    path = _write_java(tmp_path, "SearchAction.java", "public class SearchAction extends DispatchAction {}")
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.DISPATCH_ACTION
    assert FeatureVariant.DISPATCH_ACTION in variants


# ---------------------------------------------------------------------------
# DynaActionForm detection
# ---------------------------------------------------------------------------

def test_dyna_action_form_extends(tmp_path) -> None:
    path = _write_java(tmp_path, "LoginForm.java", "public class LoginForm extends DynaActionForm {}")
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.DYNA_FORM
    assert FeatureVariant.DYNA_ACTION_FORM in variants


# ---------------------------------------------------------------------------
# ActionForm detection (no upgrade)
# ---------------------------------------------------------------------------

def test_action_form_stays_form(tmp_path) -> None:
    path = _write_java(tmp_path, "RegistrationForm.java", "public class RegistrationForm extends ActionForm {}")
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.FORM
    assert variants == []


# ---------------------------------------------------------------------------
# Action detection (no upgrade)
# ---------------------------------------------------------------------------

def test_action_stays_action(tmp_path) -> None:
    path = _write_java(tmp_path, "LoginAction.java", "public class LoginAction extends Action {}")
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.ACTION
    assert variants == []


# ---------------------------------------------------------------------------
# UNCLASSIFIED — file with no recognizable Struts base class
# ---------------------------------------------------------------------------

def test_unrecognized_class_returns_unclassified(tmp_path) -> None:
    path = _write_java(tmp_path, "Helper.java", "public class Helper extends Object {}")
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.UNCLASSIFIED
    assert variants == []


# ---------------------------------------------------------------------------
# IOError handling — unreadable file
# ---------------------------------------------------------------------------

def test_io_error_returns_unclassified(tmp_path) -> None:
    path = tmp_path / "Nonexistent.java"
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.UNCLASSIFIED
    assert variants == []


# ---------------------------------------------------------------------------
# DispatchAction takes priority over Action (order matters)
# ---------------------------------------------------------------------------

def test_dispatch_action_takes_priority_over_action(tmp_path) -> None:
    # A real DispatchAction also "extends" something with "Action" in a broader
    # sense; the classifier must detect the more specific match first.
    path = _write_java(
        tmp_path,
        "MultiAction.java",
        "public class MultiAction extends DispatchAction { /* extends Action indirectly */ }",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.DISPATCH_ACTION


# ---------------------------------------------------------------------------
# Indirect inheritance — intermediate base class ending in "Action" (Story 1.11)
# ---------------------------------------------------------------------------

def test_indirect_action_subclass_classified_as_action(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "LeadAction.java",
        "public class LeadAction extends SecuredAction {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.ACTION
    assert variants == []


def test_indirect_dispatch_action_subclass_classified_correctly(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "ProductAction.java",
        "public class ProductAction extends BaseDispatchAction {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.DISPATCH_ACTION
    assert FeatureVariant.DISPATCH_ACTION in variants


def test_action_form_still_classified_as_form_after_regex_change(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "RegistrationForm.java",
        "public class RegistrationForm extends ActionForm {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.FORM


# ---------------------------------------------------------------------------
# Indirect ActionForm inheritance via known superclass list (Story 1.14)
# ---------------------------------------------------------------------------

def test_base_form_classified_as_form(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "LeadForm.java",
        "public class LeadForm extends BaseForm {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.FORM
    assert variants == []


def test_validator_form_classified_as_form(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "LoginForm.java",
        "public class LoginForm extends ValidatorForm {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.FORM
    assert variants == []


def test_dyna_action_form_still_dyna_form_after_form_fix(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "SearchForm.java",
        "public class SearchForm extends DynaActionForm {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.DYNA_FORM
    assert FeatureVariant.DYNA_ACTION_FORM in variants


def test_non_struts_form_stays_unclassified(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "MyForm.java",
        "public class MyForm extends AbstractForm {}",  # not in known list
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.UNCLASSIFIED
    assert variants == []


# ---------------------------------------------------------------------------
# RequestProcessor detection (AC: 1, Story 1.17)
# ---------------------------------------------------------------------------

def test_request_processor_direct(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "CustomRequestProcessor.java",
        "public class CustomRequestProcessor extends RequestProcessor {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.REQUEST_PROCESSOR
    assert FeatureVariant.REQUEST_PROCESSOR in variants


def test_tiles_request_processor_subclass(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "AppRequestProcessor.java",
        "public class AppRequestProcessor extends TilesRequestProcessor {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.REQUEST_PROCESSOR
    assert FeatureVariant.REQUEST_PROCESSOR in variants


# ---------------------------------------------------------------------------
# PlugIn detection (AC: 2, Story 1.17)
# ---------------------------------------------------------------------------

def test_plugin_implements(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "DatabaseInitPlugIn.java",
        "public class DatabaseInitPlugIn implements PlugIn {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.PLUGIN
    assert FeatureVariant.PLUG_IN in variants


def test_plugin_extends(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "AppPlugIn.java",
        "public class AppPlugIn extends BasePlugIn {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.PLUGIN
    assert FeatureVariant.PLUG_IN in variants


# ---------------------------------------------------------------------------
# Regression guards — indirect DispatchAction variants (AC: 3, Story 1.17)
# ---------------------------------------------------------------------------

def test_lookup_dispatch_action(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "CatalogAction.java",
        "public class CatalogAction extends LookupDispatchAction {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.DISPATCH_ACTION
    assert FeatureVariant.DISPATCH_ACTION in variants


def test_mapping_dispatch_action(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "OrderAction.java",
        "public class OrderAction extends MappingDispatchAction {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.DISPATCH_ACTION
    assert FeatureVariant.DISPATCH_ACTION in variants


def test_event_dispatch_action(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "WizardAction.java",
        "public class WizardAction extends EventDispatchAction {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.DISPATCH_ACTION
    assert FeatureVariant.DISPATCH_ACTION in variants


def test_base_abstract_action_classified_as_action(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "LoginAction.java",
        "public class LoginAction extends BaseAbstractAction {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.ACTION
    assert variants == []


def test_validator_form_regression(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "EmployeeForm.java",
        "public class EmployeeForm extends ValidatorForm {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.FORM
    assert variants == []


# ---------------------------------------------------------------------------
# Negative guards — boundary conditions (AC: 3, Story 1.17)
# ---------------------------------------------------------------------------

def test_action_form_suffix_not_captured_as_action(tmp_path) -> None:
    """extends SomeActionForm must NOT match the *Action rule — it's a Form."""
    path = _write_java(
        tmp_path,
        "SearchActionForm.java",
        "public class SearchActionForm extends ActionForm {}",
    )
    art_type, _ = detect_java_variants(path)
    assert art_type == ArtifactType.FORM


def test_request_processor_helper_form_not_captured_as_request_processor(tmp_path) -> None:
    """Word-boundary anchor prevents 'RequestProcessorHelperForm' from matching *RequestProcessor rule."""
    path = _write_java(
        tmp_path,
        "HelperForm.java",
        "public class HelperForm extends RequestProcessorHelperForm {}",
    )
    art_type, _ = detect_java_variants(path)
    # *RequestProcessor\b does NOT match "RequestProcessorHelperForm" — should be UNCLASSIFIED
    assert art_type == ArtifactType.UNCLASSIFIED


# ---------------------------------------------------------------------------
# FQN extends — fully-qualified superclass references
# ---------------------------------------------------------------------------

def test_fqn_action_classified_as_action(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "LoginAction.java",
        "public class LoginAction extends org.apache.struts.action.Action {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.ACTION
    assert variants == []


def test_fqn_dispatch_action_classified_as_dispatch_action(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "EmployeeAction.java",
        "public class EmployeeAction extends org.apache.struts.actions.DispatchAction {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.DISPATCH_ACTION
    assert FeatureVariant.DISPATCH_ACTION in variants


def test_fqn_request_processor_classified_correctly(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "AppProcessor.java",
        "public class AppProcessor extends org.apache.struts.action.RequestProcessor {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.REQUEST_PROCESSOR
    assert FeatureVariant.REQUEST_PROCESSOR in variants


def test_fqn_plugin_implements_classified_correctly(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "InitPlugin.java",
        "public class InitPlugin implements org.apache.struts.action.PlugIn {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.PLUGIN
    assert FeatureVariant.PLUG_IN in variants


def test_fqn_action_form_classified_as_form(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "SearchForm.java",
        "public class SearchForm extends org.apache.struts.action.ActionForm {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.FORM
    assert variants == []


def test_fqn_dyna_action_form_classified_as_dyna_form(tmp_path) -> None:
    path = _write_java(
        tmp_path,
        "LoginForm.java",
        "public class LoginForm extends org.apache.struts.action.DynaActionForm {}",
    )
    art_type, variants = detect_java_variants(path)
    assert art_type == ArtifactType.DYNA_FORM
    assert FeatureVariant.DYNA_ACTION_FORM in variants


def test_fqn_action_form_not_matched_by_action_rule(tmp_path) -> None:
    """FQN ActionForm must not be captured by the *Action rule."""
    path = _write_java(
        tmp_path,
        "MyForm.java",
        "public class MyForm extends org.apache.struts.action.ActionForm {}",
    )
    art_type, _ = detect_java_variants(path)
    assert art_type == ArtifactType.FORM
