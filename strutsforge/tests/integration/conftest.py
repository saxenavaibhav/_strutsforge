import json
import shutil
from pathlib import Path

import pytest

KNOWN_GAP_FIXTURE_SRC = Path(__file__).parent.parent / "fixtures" / "known-gap-fixture"


@pytest.fixture
def known_gap_project(tmp_path):
    """Copy the known-gap-fixture into a tmp_path and initialise its manifest."""
    project = tmp_path / "known-gap-project"
    shutil.copytree(KNOWN_GAP_FIXTURE_SRC, project, dirs_exist_ok=True)

    # Initialise the SQLite manifest with the pre-seeded gap
    from strutsforge.state.manifest import init_db, record_gap
    from strutsforge.jsp.transformer import GapRecord

    manifest_path = project / ".strutsforge" / "manifest.sqlite"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    conn = init_db(manifest_path)

    gaps_json = json.loads((project / ".strutsforge" / "gaps.json").read_text())
    for g in gaps_json["gaps"]:
        record_gap(conn, GapRecord(
            gap_id=g["id"],
            source_file=g["sourceFile"],
            line_range=str(g["lineRange"][0]) + "-" + str(g["lineRange"][1]),
            struts_snippet=g["strutsSnippet"],
            suggested_spring_target=g["suggestedSpringTarget"],
            instructions=g["instructions"],
            artifact_type=g["artifactType"],
            status=g["status"],
            attempts=g["attempts"],
        ))

    # After record_gap, g.gap_id is the globally assigned ID — keep gaps.json in sync
    gaps_json_path = project / ".strutsforge" / "gaps.json"
    data = json.loads(gaps_json_path.read_text())
    # Re-read all gaps to get their assigned IDs
    from strutsforge.state.manifest import list_gaps
    manifest_gaps = list_gaps(conn)
    for i, manifest_gap in enumerate(manifest_gaps):
        if i < len(data["gaps"]):
            data["gaps"][i]["id"] = manifest_gap.id
    gaps_json_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    conn.commit()
    conn.close()
    return project
