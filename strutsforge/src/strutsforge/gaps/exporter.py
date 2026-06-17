"""Export gaps.json from the SQLite manifest (Architecture D4, FR-7)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from strutsforge.state.manifest import list_gaps
from strutsforge.state.models import GapsDocument


def export_gaps_json(conn: sqlite3.Connection, output_path: Path) -> GapsDocument:
    """Read all gaps from manifest and write gaps.json.

    Every write is schema-validated via pydantic (constructing GapsDocument
    validates all Gap entries against the closed status/type enums).
    Returns the GapsDocument written.
    """
    gaps = list_gaps(conn)
    doc = GapsDocument(gaps=gaps)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(doc.model_dump(by_alias=True), indent=2),
        encoding="utf-8",
    )
    return doc
