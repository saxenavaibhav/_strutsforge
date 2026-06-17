"""Java source classifier for Struts 1 feature variant detection (Story 1.3)."""

from __future__ import annotations

import re
from pathlib import Path

from ..state.models import ArtifactType, FeatureVariant

_FORM_SUPERTYPES = {
    "ActionForm",
    "ValidatorForm",
    "ValidatorActionForm",
    "BaseForm",          # struts-crud pattern; common in enterprise Struts apps
}


def detect_java_variants(java_file: Path) -> tuple[ArtifactType, list[FeatureVariant]]:
    """Read a Java source file and infer its Struts artifact type and feature variants.

    Returns (UNCLASSIFIED, []) on any IO error so the scan never crashes.
    """
    try:
        text = java_file.read_text(encoding="utf-8", errors="replace")
    except IOError:
        return (ArtifactType.UNCLASSIFIED, [])

    if re.search(r'\bextends\s+[\w.]*DispatchAction\b', text):
        return (ArtifactType.DISPATCH_ACTION, [FeatureVariant.DISPATCH_ACTION])
    if re.search(r'\bextends\s+[\w.]*RequestProcessor\b', text):
        return (ArtifactType.REQUEST_PROCESSOR, [FeatureVariant.REQUEST_PROCESSOR])
    if re.search(r'\b(?:implements|extends)\s+[\w.]*PlugIn\b', text):
        return (ArtifactType.PLUGIN, [FeatureVariant.PLUG_IN])
    if re.search(r'\bextends\s+[\w.]*DynaActionForm\b', text):
        return (ArtifactType.DYNA_FORM, [FeatureVariant.DYNA_ACTION_FORM])
    if any(re.search(rf'\bextends\s+[\w.]*{t}\b', text) for t in _FORM_SUPERTYPES):
        return (ArtifactType.FORM, [])
    if re.search(r'\bextends\s+[\w.]*Action\b', text):
        return (ArtifactType.ACTION, [])

    return (ArtifactType.UNCLASSIFIED, [])
