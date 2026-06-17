"""Pydantic models for the StrutsForge migration manifest.

ArtifactType and ArtifactStatus are closed enums — adding or renaming values
is a breaking schema change (architecture.md §D4).
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

SCHEMA_VERSION = "1.0.0"


class ArtifactType(str, Enum):
    ACTION = "ACTION"
    DISPATCH_ACTION = "DISPATCH_ACTION"
    FORM = "FORM"
    DYNA_FORM = "DYNA_FORM"
    FORWARD = "FORWARD"
    VALIDATION = "VALIDATION"
    TILES = "TILES"
    MESSAGE = "MESSAGE"
    JSP_TAG = "JSP_TAG"
    TLD = "TLD"
    REQUEST_PROCESSOR = "REQUEST_PROCESSOR"
    PLUGIN = "PLUGIN"
    WEB_XML = "WEB_XML"
    UNCLASSIFIED = "UNCLASSIFIED"


class ArtifactStatus(str, Enum):
    PENDING = "pending"
    AUTO_MIGRATED = "auto-migrated"
    GAP_OPEN = "gap-open"
    RESOLVED = "resolved"
    FAILED = "failed"
    IGNORED = "ignored"


class FeatureVariant(str, Enum):
    DISPATCH_ACTION = "DispatchAction"
    DYNA_ACTION_FORM = "DynaActionForm"
    REQUEST_PROCESSOR = "RequestProcessor"
    PLUG_IN = "PlugIn"


class Artifact(BaseModel):
    artifact_id: str
    artifact_type: ArtifactType
    source_file: str
    status: ArtifactStatus = ArtifactStatus.PENDING
    feature_variants: list[FeatureVariant] = Field(default_factory=list)
    cluster_id: str | None = None
    schema_version: str = SCHEMA_VERSION


class ClusterStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in-progress"
    AUTO_MIGRATED = "auto-migrated"
    FAILED = "failed"
    SKIPPED = "skipped"


class Cluster(BaseModel):
    cluster_id: str
    action_class: str
    form_class: str | None = None
    forwards: list[str] = Field(default_factory=list)
    jsp_files: list[str] = Field(default_factory=list)
    status: ClusterStatus = ClusterStatus.PENDING
    schema_version: str = SCHEMA_VERSION


class EngineRun(BaseModel):
    run_id: str
    stage: str
    cluster_id: str | None = None
    started_at: str
    completed_at: str | None = None
    success: bool = False
    exit_code: int | None = None
    changed_files: list[str] = Field(default_factory=list)
    error_detail: str | None = None
    failed_artifacts: list[str] = Field(default_factory=list)  # NEW — Story 5.2


class GapStatus(str, Enum):
    PENDING = "pending"
    GAP_OPEN = "gap-open"
    RESOLVED = "resolved"
    FAILED = "failed"
    IGNORED = "ignored"


class Gap(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    id: str
    artifact_type: ArtifactType
    source_file: str
    line_range: list[int] | None = None
    struts_snippet: str = ""
    suggested_spring_target: str = ""
    instructions: str = ""
    status: GapStatus = GapStatus.GAP_OPEN
    attempts: int = 0
    schema_version: str = SCHEMA_VERSION


class GapsDocument(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    schema_version: str = SCHEMA_VERSION
    gaps: list[Gap] = Field(default_factory=list)
