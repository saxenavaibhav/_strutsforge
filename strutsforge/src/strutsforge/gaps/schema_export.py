"""Export JSON Schema for gaps.json to state/schema/ (Architecture D4)."""
from __future__ import annotations

import json
from pathlib import Path

from strutsforge.state.models import GapsDocument

_SCHEMA_DIR = Path(__file__).parent.parent / "state" / "schema"


def export_json_schema(dest_dir: Path | None = None) -> Path:
    """Write GapsDocument JSON Schema to dest_dir/gaps.schema.json.

    Returns path written.
    """
    schema_dir = dest_dir if dest_dir is not None else _SCHEMA_DIR
    schema_dir.mkdir(parents=True, exist_ok=True)
    schema_path = schema_dir / "gaps.schema.json"
    schema = GapsDocument.model_json_schema()
    schema_path.write_text(json.dumps(schema, indent=2), encoding="utf-8")
    return schema_path
