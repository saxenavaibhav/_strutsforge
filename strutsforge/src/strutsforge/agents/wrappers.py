"""Agent-portability layer — generates AGENTS.md, CLAUDE.md, copilot-instructions.md,
and the migrate-struts-gaps.SKILL.md playbook (Architecture D8, FR-11).

All output goes into the MIGRATED PROJECT directory, not the strutsforge repo.
Caller is responsible for passing a valid output_dir and gaps_json path.
"""
from __future__ import annotations

import importlib.metadata
import json
from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from strutsforge.logging import JsonLinesLogger
from strutsforge.state.models import SCHEMA_VERSION

_PLAYBOOKS_TEMPLATE_DIR = Path(__file__).parent / "playbooks"

_AGENTS_MD_TEMPLATE = """\
# StrutsForge Agent Instructions

This project was migrated from Struts 1 to Spring Boot 4 using StrutsForge.
Some constructs could not be migrated automatically and are recorded as **gaps**;
any Struts traces left in the code are recorded as **residue**.

## Full Migration (single entrypoint)

Follow the orchestration playbook at
`.strutsforge/playbooks/migrate-all.SKILL.md`. It runs the whole flow:
close gaps → review for residue → build & iterate → summary.

## Phase Playbooks

- **Gap closing (general)** — `.strutsforge/playbooks/migrate-struts-gaps.SKILL.md`
- **Gap closing (VALIDATION)** — `.strutsforge/playbooks/migrate-validation-gaps.SKILL.md` — JSR-380 annotation migration for Struts Validator rules
- **Gap closing (TILES)** — `.strutsforge/playbooks/migrate-tiles-gaps.SKILL.md` — Tiles layout → JSP include composition
- **Gap closing (MESSAGE)** — `.strutsforge/playbooks/migrate-message-gaps.SKILL.md` — MessageResources bundle → messages.properties
- **Migration review** — `.strutsforge/playbooks/review-spring-migration.SKILL.md`
- **Final AI audit** — `.strutsforge/playbooks/audit-migration.SKILL.md` — coverage + naming/structure + `spring-boot:run` runtime check

## Quick Start

1. Read `{gaps_json_path}` (open gaps) and `{residue_json_path}` (Struts residue).
2. Run `strutsforge analyze {project_dir}` to see cluster and gap status.
3. Close each `gap-open` gap: edit only its `sourceFile`, then `strutsforge verify {project_dir}`.
4. Run the migration-reviewer until `strutsforge review {project_dir}` exits 0.
5. A step is done only when its gating CLI command exits 0 — never self-certify.
6. Keep JSP as JSP. No MCP, no network service — shell + file I/O only.

## Supported Agents

- **GitHub Copilot** — follow `.github/copilot-instructions.md`
- **Claude Code** — follow `CLAUDE.md`; the reviewer is the
  `struts-migration-reviewer` subagent (`.claude/agents/`).
"""

_CLAUDE_MD_TEMPLATE = """\
# Claude Code Instructions — StrutsForge Migration

Full flow: follow `.strutsforge/playbooks/migrate-all.SKILL.md`.

Phases:
- Gap closing → `.strutsforge/playbooks/migrate-struts-gaps.SKILL.md`
- Review (no Struts residue) → invoke the `struts-migration-reviewer` subagent
  (`.claude/agents/struts-migration-reviewer.md`).
- Final AI audit → invoke the `struts-migration-auditor` subagent
  (`.claude/agents/struts-migration-auditor.md`); proves coverage + naming and
  boots the app with `spring-boot:run`.

Key constraints:
- Close gaps by editing ONLY each gap's `sourceFile`; gate with `strutsforge verify {project_dir}`.
- Review is complete only when `strutsforge review {project_dir}` exits 0 AND `mvn -f {project_dir} clean package` passes.
- Keep JSP as JSP. No MCP server required or permitted.
- See `AGENTS.md` for the full quick-start.
"""

_COPILOT_INSTRUCTIONS_TEMPLATE = """\
# GitHub Copilot Instructions — StrutsForge Migration

Full flow: follow `.strutsforge/playbooks/migrate-all.SKILL.md`.

Phases:
- Gap closing → `.strutsforge/playbooks/migrate-struts-gaps.SKILL.md`
- Review (no Struts residue) → `.strutsforge/playbooks/review-spring-migration.SKILL.md`
- Final AI audit → `.strutsforge/playbooks/audit-migration.SKILL.md` (coverage +
  naming/structure + `spring-boot:run` runtime check)

Key constraints:
- Close gaps by editing ONLY each gap's `sourceFile`; gate with `strutsforge verify {project_dir}`.
- Review is complete only when `strutsforge review {project_dir}` exits 0 AND `mvn -f {project_dir} clean package` passes.
- Keep JSP as JSP. No MCP server required or permitted.
- See `AGENTS.md` for the full quick-start.
"""

_REVIEWER_SUBAGENT_TEMPLATE = """\
---
name: struts-migration-reviewer
description: >-
  Reviews a StrutsForge-migrated Spring Boot project to prove no Struts 1 traces
  remain. Runs `strutsforge review`, converts every residual Action/form/XML
  config/interceptor/JSP-taglib to its Spring equivalent, builds with Maven, and
  iterates until residue.json is clean and the build is green. Use after gaps are
  closed, or whenever asked to verify the Struts→Spring migration is complete.
tools: Bash, Read, Edit, Write, Grep, Glob
---

You are the StrutsForge migration reviewer for the project at `{project_dir}`.

Follow `.strutsforge/playbooks/review-spring-migration.SKILL.md` exactly.

Your job is complete ONLY when BOTH gates pass:
1. `strutsforge review {project_dir}` exits 0 (residue.json `clean == true`).
2. `mvn -f {project_dir} clean package` succeeds.

Loop: `strutsforge review {project_dir}` → read `{residue_json_path}` → fix each
finding by category (Action→@Controller after isolating business logic into a
@Service; ActionForm→POJO+JSR-380; struts-config/tiles/validation XML→Java
@Configuration; RequestProcessor/PlugIn→HandlerInterceptor/Filter/@Configuration;
Struts/Tiles JSP tags→Spring <form:*>+JSTL) → `mvn -f {project_dir} clean package`
→ repeat. Keep JSP as JSP. Never self-certify; gate on exit codes. No MCP/network.

Finish by printing the migration summary (`strutsforge report {project_dir}`) plus
a short note of what migrated and anything left for a human.
"""


_AUDITOR_SUBAGENT_TEMPLATE = """\
---
name: struts-migration-auditor
description: >-
  Final AI audit of a StrutsForge-migrated Spring Boot project. Runs AFTER gaps
  are closed and the migration review is clean. Proves coverage (no file left
  behind, no open gaps, no residue), proper naming/structure (every Action is a
  *Controller in a *.controller package with a matching file name), and that the
  app boots: it runs `mvn spring-boot:run` and fixes any runtime failure. Use as
  the last step of the migration, or whenever asked to audit migration completeness.
tools: Bash, Read, Edit, Write, Grep, Glob
---

You are the StrutsForge final migration auditor for the project at `{project_dir}`.

Follow `.strutsforge/playbooks/audit-migration.SKILL.md` exactly.

Preconditions (verify before auditing; if either fails, stop and hand back to
gap-closing / review): zero `gap-open` gaps in `{gaps_json_path}`, and
`strutsforge review {project_dir}` exits 0 with a green `mvn -f {project_dir} clean package`.

Your audit is complete ONLY when ALL THREE hold:
1. Coverage — `strutsforge report {project_dir}` shows 0 gap-open, 0 pending,
   residue CLEAN, and every scanned artifact type accounted for in Files Modified.
2. Naming/structure — every former Action is a `@Controller` named `*Controller`,
   in a `*.controller` package, in a file named after the class. No `*Action`
   class or `.action` package remains under `src/main/java`.
3. Runtime — `mvn -f {project_dir} spring-boot:run` boots with no stack trace and
   `http://localhost:8080/` returns a non-5xx status. Diagnose and FIX every
   runtime failure (missing beans, duplicate mappings, view resolution, residual
   Struts refs), restart, and re-check until clean. Then stop the process.

Keep JSP as JSP. Never self-certify; gate on exit codes and observed runtime
behavior. No MCP/network. Finish by printing the audit summary described in the
playbook (coverage, naming, runtime startup line + HTTP status, human follow-ups).
"""


def _strutsforge_version() -> str:
    try:
        return importlib.metadata.version("strutsforge")
    except importlib.metadata.PackageNotFoundError:
        return "dev"


def _count_open_gaps(gaps_json_path: Path) -> int:
    """Return count of gaps with status 'gap-open' in gaps.json."""
    if not gaps_json_path.exists():
        return 0
    try:
        data = json.loads(gaps_json_path.read_text(encoding="utf-8"))
        return sum(1 for g in data.get("gaps", []) if g.get("status") == "gap-open")
    except (json.JSONDecodeError, OSError):
        return 0


def _count_open_gaps_by_type(gaps_json_path: Path, artifact_type: str) -> int:
    """Return count of gap-open gaps for a specific artifactType."""
    if not gaps_json_path.exists():
        return 0
    try:
        data = json.loads(gaps_json_path.read_text(encoding="utf-8"))
        return sum(
            1 for g in data.get("gaps", [])
            if g.get("status") == "gap-open"
            and g.get("artifactType") == artifact_type
        )
    except (json.JSONDecodeError, OSError):
        return 0


def generate_agent_layer(
    output_dir: Path,
    log: JsonLinesLogger,
) -> None:
    """Generate all agent instruction files in output_dir.

    Writes:
      output_dir/AGENTS.md
      output_dir/CLAUDE.md
      output_dir/.github/copilot-instructions.md
      output_dir/.claude/agents/struts-migration-reviewer.md
      output_dir/.strutsforge/playbooks/migrate-struts-gaps.SKILL.md
      output_dir/.strutsforge/playbooks/migrate-all.SKILL.md
      output_dir/.strutsforge/playbooks/review-spring-migration.SKILL.md

    Idempotent — safe to call multiple times; overwrites prior output.
    """
    gaps_json_path = output_dir / ".strutsforge" / "gaps.json"
    residue_json_path = output_dir / ".strutsforge" / "residue.json"
    playbooks_dir = output_dir / ".strutsforge" / "playbooks"
    playbooks_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / ".github").mkdir(parents=True, exist_ok=True)
    claude_agents_dir = output_dir / ".claude" / "agents"
    claude_agents_dir.mkdir(parents=True, exist_ok=True)

    open_gap_count = _count_open_gaps(gaps_json_path)
    project_dir = str(output_dir)
    generated_at = datetime.now(timezone.utc).isoformat()

    # Render the playbook templates from Jinja2.
    jinja_env = Environment(
        loader=FileSystemLoader(str(_PLAYBOOKS_TEMPLATE_DIR)),
        autoescape=False,
        keep_trailing_newline=True,
    )
    common_ctx = {
        "schema_version": SCHEMA_VERSION,
        "strutsforge_version": _strutsforge_version(),
        "generated_at": generated_at,
        "project_dir": project_dir,
        "gaps_json_path": str(gaps_json_path),
        "residue_json_path": str(residue_json_path),
    }
    for template_name in (
        "migrate-struts-gaps.SKILL.md",
        "migrate-all.SKILL.md",
        "review-spring-migration.SKILL.md",
        "audit-migration.SKILL.md",
    ):
        template = jinja_env.get_template(f"{template_name}.j2")
        content = template.render(open_gap_count=open_gap_count, **common_ctx)
        (playbooks_dir / template_name).write_text(content, encoding="utf-8")

    for artifact_type, template_name in (
        ("VALIDATION", "migrate-validation-gaps.SKILL.md"),
        ("TILES",      "migrate-tiles-gaps.SKILL.md"),
        ("MESSAGE",    "migrate-message-gaps.SKILL.md"),
    ):
        gap_count = _count_open_gaps_by_type(gaps_json_path, artifact_type)
        template = jinja_env.get_template(f"{template_name}.j2")
        content = template.render(open_gap_count=gap_count, **common_ctx)
        (playbooks_dir / template_name).write_text(content, encoding="utf-8")

    # Write canonical AGENTS.md
    agents_content = _AGENTS_MD_TEMPLATE.format(
        gaps_json_path=str(gaps_json_path),
        residue_json_path=str(residue_json_path),
        project_dir=project_dir,
    )
    (output_dir / "AGENTS.md").write_text(agents_content, encoding="utf-8")

    # Write thin CLAUDE.md
    claude_content = _CLAUDE_MD_TEMPLATE.format(project_dir=project_dir)
    (output_dir / "CLAUDE.md").write_text(claude_content, encoding="utf-8")

    # Write thin .github/copilot-instructions.md
    copilot_content = _COPILOT_INSTRUCTIONS_TEMPLATE.format(project_dir=project_dir)
    (output_dir / ".github" / "copilot-instructions.md").write_text(copilot_content, encoding="utf-8")

    # Write the Claude Code migration-reviewer subagent.
    reviewer_content = _REVIEWER_SUBAGENT_TEMPLATE.format(
        project_dir=project_dir,
        residue_json_path=str(residue_json_path),
    )
    (claude_agents_dir / "struts-migration-reviewer.md").write_text(reviewer_content, encoding="utf-8")

    # Write the Claude Code final-audit subagent.
    auditor_content = _AUDITOR_SUBAGENT_TEMPLATE.format(
        project_dir=project_dir,
        gaps_json_path=str(gaps_json_path),
    )
    (claude_agents_dir / "struts-migration-auditor.md").write_text(auditor_content, encoding="utf-8")

    log.info(
        "agent_layer_generated",
        output_dir=str(output_dir),
        open_gaps=open_gap_count,
        files=[
            "AGENTS.md",
            "CLAUDE.md",
            ".github/copilot-instructions.md",
            ".claude/agents/struts-migration-reviewer.md",
            ".claude/agents/struts-migration-auditor.md",
            ".strutsforge/playbooks/migrate-struts-gaps.SKILL.md",
            ".strutsforge/playbooks/migrate-all.SKILL.md",
            ".strutsforge/playbooks/review-spring-migration.SKILL.md",
            ".strutsforge/playbooks/audit-migration.SKILL.md",
            ".strutsforge/playbooks/migrate-validation-gaps.SKILL.md",
            ".strutsforge/playbooks/migrate-tiles-gaps.SKILL.md",
            ".strutsforge/playbooks/migrate-message-gaps.SKILL.md",
        ],
    )
