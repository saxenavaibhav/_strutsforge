---
baseline_commit: 0e62cda0cd9293d5afb1b8802494d28cf61e2533
---

# Story 2.1: JSP tag-mapping engine & Jakarta namespace rewrite

Status: review

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a migration engineer,
I want a deterministic JSP transformer with the tag-mapping table,
so that Struts taglibs and namespaces are converted without touching Java.

## Acceptance Criteria

1. **Given** JSP files with Struts taglib declarations, **When** the JSP transform stage runs, **Then** Struts taglib `<%@ taglib %>` declarations are replaced with Spring form + JSTL declarations using the standard prefixes (`form`/`c`/`spring`/`fmt`) and `javax` JSP/JSTL URIs are rewritten to the Jakarta namespace.
2. **And** files remain `.jsp` (no conversion to another view technology).
3. **And** the tag-mapping table in `tag_map.py` is the single source of truth for all taglib URI and prefix mappings and is covered by unit tests.

### Out of scope (do NOT implement here)

- Individual Struts tag conversion (e.g., `<html:form>` → `<form:form>`) — that is Story 2.2.
- Gap-marking of unmappable constructs — Story 2.2.
- Gap recording in the manifest — Story 2.2.
- Full pipeline runner integration (adding JSP stage to `runner.py`) — Story 2.2 after the transform is complete.
- T1/T2 boot/JSP-render verification tiers — Story 2.3.
- Any modification to Java files — the `jsp/` module is JSP-only.

## Tasks / Subtasks

- [x] **Task 1 — Create `src/strutsforge/jsp/tag_map.py` (the canonical mapping table) (AC: 3)**
  - [x] Create `src/strutsforge/jsp/__init__.py` (empty).
  - [x] Create `src/strutsforge/jsp/tag_map.py` with two top-level constants:
    ```python
    # Maps Struts taglib URIs → (target_uri, standard_prefix).
    # This is the SINGLE SOURCE OF TRUTH for all taglib declaration replacements.
    # Keys include both the apache.org and jakarta.apache.org URI variants (Struts 1.x used both).
    TAGLIB_URI_MAP: dict[str, tuple[str, str]] = {
        # html:* → Spring form taglib
        "http://struts.apache.org/tags-html":           ("http://www.springframework.org/tags/form", "form"),
        "http://jakarta.apache.org/struts/tags-html":   ("http://www.springframework.org/tags/form", "form"),
        # bean:* → Spring utility tags (bean:write→c:out, bean:message→spring:message — tag-level in 2.2)
        # We add BOTH spring and c taglibs when a bean: taglib is detected, since bean:* maps to two targets.
        # The transformer adds both when it sees a bean taglib.
        "http://struts.apache.org/tags-bean":           ("http://www.springframework.org/tags", "spring"),
        "http://jakarta.apache.org/struts/tags-bean":   ("http://www.springframework.org/tags", "spring"),
        # logic:* → JSTL core
        "http://struts.apache.org/tags-logic":          ("jakarta.tags.core", "c"),
        "http://jakarta.apache.org/struts/tags-logic":  ("jakarta.tags.core", "c"),
        # tiles:* → no Spring MVC equivalent; left as gap (Story 2.2 marks it)
        "http://struts.apache.org/tags-tiles":          None,
        "http://jakarta.apache.org/struts/tags-tiles":  None,
        # nested:* → no equivalent; Story 2.2 marks as gap
        "http://struts.apache.org/tags-nested":         None,
        "http://jakarta.apache.org/struts/tags-nested": None,
    }

    # Maps javax JSP/JSTL taglib URIs → Jakarta equivalents.
    # Applied to ALL taglib declarations (not just Struts ones) and inline URI refs.
    JAVAX_TO_JAKARTA_URI_MAP: dict[str, str] = {
        "http://java.sun.com/jsp/jstl/core":           "jakarta.tags.core",
        "http://java.sun.com/jsp/jstl/fmt":            "jakarta.tags.fmt",
        "http://java.sun.com/jsp/jstl/sql":            "jakarta.tags.sql",
        "http://java.sun.com/jsp/jstl/xml":            "jakarta.tags.xml",
        "http://java.sun.com/jsp/jstl/functions":      "jakarta.tags.functions",
        "http://java.sun.com/jstl/core":               "jakarta.tags.core",   # older variant
        "http://java.sun.com/jstl/fmt":                "jakarta.tags.fmt",
    }

    # Standard required taglib declarations for the replacement taglibs.
    # The transformer inserts whichever of these are needed (based on what Struts taglibss are found).
    STANDARD_TAGLIB_DECLARATIONS: dict[str, str] = {
        "form":   '<%@ taglib uri="http://www.springframework.org/tags/form" prefix="form" %>',
        "spring": '<%@ taglib uri="http://www.springframework.org/tags" prefix="spring" %>',
        "c":      '<%@ taglib uri="jakarta.tags.core" prefix="c" %>',
        "fmt":    '<%@ taglib uri="jakarta.tags.fmt" prefix="fmt" %>',
    }
    ```
  - [x] **Critical:** `TAGLIB_URI_MAP` must cover BOTH URI variants for each Struts taglib (Struts 1.x apps used `http://jakarta.apache.org/struts/tags-*` before the Apache move). Missing one will leave raw Struts declarations in the output.
  - [x] **Critical:** `None` values in `TAGLIB_URI_MAP` (tiles, nested) mean "no direct mapping" — Story 2.2 will mark these as gaps. Story 2.1 removes the Struts declaration but does NOT add a replacement. Document this in a comment.

- [x] **Task 2 — Create `src/strutsforge/jsp/namespace.py` (javax→jakarta rewriter) (AC: 1)**
  - [x] Create `src/strutsforge/jsp/namespace.py`:
    ```python
    import re
    from .tag_map import JAVAX_TO_JAKARTA_URI_MAP

    # Matches: <%@ taglib uri="..." prefix="..." %> (both attribute orders)
    _TAGLIB_RE = re.compile(
        r'(<%@\s*taglib\s+)(?:(uri="([^"]+)")(\s+)(prefix="([^"]+)")'
        r'|(prefix="([^"]+)")(\s+)(uri="([^"]+)"))(\s*%>)',
        re.IGNORECASE,
    )

    def rewrite_javax_uris(content: str) -> str:
        """Replace javax JSP/JSTL taglib URIs with Jakarta equivalents in JSP content."""
        def _replace_uri(match: re.Match) -> str:
            full = match.group(0)
            for javax_uri, jakarta_uri in JAVAX_TO_JAKARTA_URI_MAP.items():
                if javax_uri in full:
                    return full.replace(javax_uri, jakarta_uri)
            return full
        return _TAGLIB_RE.sub(_replace_uri, content)
    ```
  - [x] Note: `rewrite_javax_uris` is applied AFTER Struts taglib declarations have been swapped (i.e., after the transformer processes Struts URIs). Its purpose is to catch any remaining `java.sun.com` URIs (e.g., pre-existing JSTL declarations the app already had).

- [x] **Task 3 — Create `src/strutsforge/jsp/transformer.py` — declaration-swap phase only (AC: 1, 2)**
  - [x] Create `src/strutsforge/jsp/transformer.py`:
    - **`class JspTransformer`:**
      - `__init__(self, tag_map: dict = TAGLIB_URI_MAP, javax_map: dict = JAVAX_TO_JAKARTA_URI_MAP)`
      - `transform_declarations(self, content: str) -> tuple[str, list[str]]`:
        - Returns `(transformed_content, warnings)`.
        - Step 1: find all `<%@ taglib %>` declarations in `content` using a regex.
        - Step 2: for each found Struts taglib URI (check against `tag_map`), determine which target taglibs are needed. Track `needed_prefixes: set[str]` (e.g., `{"form"}` when html: is found; `{"spring", "c"}` when bean: is found; `{"c"}` when logic: is found).
        - Step 3: remove ALL found Struts taglib declarations from the content.
        - Step 4: also call `rewrite_javax_uris(content)` on any remaining taglib declarations to cover pre-existing javax URIs.
        - Step 5: insert the needed standard taglib declarations at the top of the content (before any existing non-Struts taglib declarations).
        - Step 6: for `TAGLIB_URI_MAP` entries with `None` value (tiles, nested) — append a warning string like `"UNMAPPABLE_TAGLIB: tiles — will be marked as gap in Story 2.2"`. Do NOT insert a replacement declaration.
        - Preserve all non-taglib content verbatim (no other modifications in this story).
      - `transform_file(self, jsp_path: Path, log: JsonLinesLogger) -> tuple[str, list[str]]`:
        - Reads file with `encoding="utf-8"` (fallback: `"latin-1"` if UTF-8 fails).
        - Calls `transform_declarations(content)`.
        - Returns `(new_content, warnings)`. Does NOT write the file — caller writes it.
        - Logs `jsp_declarations_rewritten` JSON event with `path`, `changed: bool`, `warning_count`.
  - [x] **Do NOT implement individual tag transforms (`<html:form>` → `<form:form>` etc.) here** — that is Story 2.2's scope. The transformer in this story only touches `<%@ taglib %>` lines.
  - [x] File encoding: most real JSP files are UTF-8 or Latin-1. Try UTF-8 first, fallback to `"latin-1"`. Log a warning if fallback is used.

- [x] **Task 4 — Create `src/strutsforge/pipeline/stages/jsp_transform.py` (AC: 1, 2)**
  - [x] Create `src/strutsforge/pipeline/stages/__init__.py` (if it doesn't exist).
  - [x] Create `src/strutsforge/pipeline/stages/jsp_transform.py`:
    ```python
    def run_jsp_transform(
        app_root: Path,
        output_dir: Path,
        conn: sqlite3.Connection,
        log: JsonLinesLogger,
    ) -> int:
        """Stage: apply deterministic JSP transform to all JSP/tag files in output_dir.
        Phase 1 (Story 2.1): declaration swap + javax→jakarta namespace rewrite only.
        Phase 2 (Story 2.2): full tag transforms + gap-marking.
        """
        from strutsforge.jsp.transformer import JspTransformer
        from strutsforge.exit_codes import ExitCode

        transformer = JspTransformer()
        jsp_files = list(output_dir.rglob("*.jsp")) + list(output_dir.rglob("*.tag"))
        if not jsp_files:
            log({"event": "jsp_transform_skipped", "reason": "no JSP files found"})
            return ExitCode.SUCCESS

        total = 0
        warnings = []
        for jsp_path in jsp_files:
            content = jsp_path.read_text(encoding="utf-8", errors="replace")
            new_content, w = transformer.transform_declarations(content)
            if new_content != content:
                jsp_path.write_text(new_content, encoding="utf-8")
                total += 1
            warnings.extend(w)

        log({"event": "jsp_transform_complete", "files_changed": total, "warning_count": len(warnings)})
        return ExitCode.SUCCESS
    ```
  - [x] Note: `output_dir` is the generated SB4 WAR project (from Story 1.8 scaffold). JSP files are expected at `output_dir/src/main/webapp/WEB-INF/**/*.jsp`. The JSP files are **copied** from the original Struts app to the output project by the scaffold stage (Story 1.8 creates the directory; this stage processes them in-place).
  - [x] **Resumability:** This stage is idempotent — if run twice, the second pass finds no Struts taglib declarations left (they've already been swapped) and produces identical output. No manifest checkpoint needed for idempotency (but Story 2.2 will add manifest tracking for gap counts).

- [x] **Task 5 — Tests (AC: 1, 2, 3)**
  - [x] Create `tests/test_jsp_tag_map.py`:
    - Test that `TAGLIB_URI_MAP` covers both URI variants for html, bean, logic, tiles, nested.
    - Test that all `None` entries in `TAGLIB_URI_MAP` are intentional unmappable tags (tiles, nested).
    - Test that `STANDARD_TAGLIB_DECLARATIONS` has entries for all standard prefixes: `form`, `spring`, `c`, `fmt`.
    - Test that `JAVAX_TO_JAKARTA_URI_MAP` covers all major JSTL URIs (core, fmt, sql, xml, functions, old variants).
    - Smoke test: no duplicate keys in any dict (Python dicts allow shadowing in literals — check explicitly).
  - [x] Create `tests/test_jsp_namespace.py`:
    - Test `rewrite_javax_uris` with a string containing `http://java.sun.com/jsp/jstl/core` → becomes `jakarta.tags.core`.
    - Test with `http://java.sun.com/jstl/core` (older variant) → `jakarta.tags.core`.
    - Test with `http://java.sun.com/jsp/jstl/fmt` → `jakarta.tags.fmt`.
    - Test that URIs NOT in the map are left unchanged.
    - Test that attribute order in taglib directive doesn't affect the rewrite.
  - [x] Create `tests/test_jsp_transformer.py` (declaration-phase tests only):
    - Test: a JSP with `<%@ taglib uri="http://struts.apache.org/tags-html" prefix="html" %>` produces a JSP with `<%@ taglib uri="http://www.springframework.org/tags/form" prefix="form" %>`.
    - Test: a JSP with Struts bean taglib gets BOTH spring and c taglib declarations added.
    - Test: a JSP with Struts logic taglib gets JSTL core declaration added.
    - Test: tiles taglib declaration is removed with no replacement added, and a warning is returned.
    - Test: non-Struts taglib declarations (e.g., a pre-existing JSTL core javax URI) are rewritten to Jakarta.
    - Test: a JSP with no Struts taglibss is unchanged (zero changes).
    - Test: `transform_file` reads real files from `tmp_path` and returns new content (does NOT write).
    - Test: both URI variants (`apache.org` and `jakarta.apache.org`) are recognized.

## Dev Notes

### Architecture anchor — D2 (Split Deterministic Engine)
This story implements the **Python-side JSP deterministic pass** from D2. The key architectural decision is that OpenRewrite (the Java engine) has no first-class JSP LST, so JSP files are handled by a Python text rewriter. Both passes (Java via OpenRewrite, JSP via Python) feed the same SQLite manifest via separate gap tables (Story 2.2 adds the JSP gap table).

**This module is zero-AI.** No AI calls anywhere in `src/strutsforge/jsp/`. The tag-mapping table is the deterministic contract.

### Foundational constraints (carry into every story)
- **JSP stays JSP.** Files remain `.jsp`. No conversion to Thymeleaf, Freemarker, or anything else. [Source: architecture.md#Inputs & Foundational Constraints; epics.md NFR-8]
- **No MCP.** No MCP anywhere. [Source: architecture.md]
- **Standard taglib prefixes are MANDATORY** — `form`, `c`, `spring`, `fmt` (no synonyms). An agent or recipe that uses `sf:` instead of `form:` violates the contract. [Source: architecture.md#2. JSP Rewrite Conventions]
- **Jakarta URIs only** in the output — no `java.sun.com` URIs anywhere after transform. [Source: architecture.md#2. JSP Rewrite Conventions]

### JSP is NOT valid XML — use regex, NOT lxml
The architecture says "lxml + targeted text rewrite". In this context:
- **lxml** is used for XML documents (struts-config.xml, validation.xml) in the `inventory/` module.
- **JSP files** contain scriptlets, EL expressions, and tag directives that make them **invalid XML** — lxml will fail to parse them. Use **regex-based text manipulation** for all JSP processing.
- The `<%@ taglib %>` directives are well-structured enough for regex. For tag-level transforms (Story 2.2), regex is also used for tag matching.

Do NOT attempt `lxml.etree.parse()` on `.jsp` files. They are not XML.

### Regex for taglib declarations
A single taglib directive can appear in two attribute orders:
```
<%@ taglib uri="..." prefix="..." %>
<%@ taglib prefix="..." uri="..." %>
```
Your regex must handle both. The `_TAGLIB_RE` in `namespace.py` shows one approach; the transformer can simplify to:
```python
_TAGLIB_DECL_RE = re.compile(
    r'<%@\s*taglib\s+'
    r'(?:uri\s*=\s*"([^"]+)"\s+prefix\s*=\s*"([^"]+)"'
    r'|prefix\s*=\s*"([^"]+)"\s+uri\s*=\s*"([^"]+)")'
    r'\s*%>',
    re.IGNORECASE,
)
```
To extract `(uri, prefix)` from a match: `uri = m.group(1) or m.group(4); prefix = m.group(2) or m.group(3)`.

### Where JSP files come from in the output project
The scaffold stage (Story 1.8) creates `output_dir/src/main/webapp/WEB-INF/views/` as an empty directory. The **actual JSP files** from the original Struts app must be copied there before this stage runs. This copy-over is implied by the pipeline but is not yet explicitly implemented in any story.

**Action required:** In `run_jsp_transform`, before processing, copy JSP/tag files from `app_root` to `output_dir/src/main/webapp/WEB-INF/views/` if they haven't been copied yet. Preserve relative paths. The copy is idempotent (skip if already present and identical).

Discovery: scan `app_root` recursively for `*.jsp` and `*.tag`. Use the same file-discovery logic as the inventory scanner (`inventory/scanner.py`).

### `bean:*` taglib maps to TWO target taglibss
`bean:write` → `c:out` (JSTL core)
`bean:message` → `spring:message` (Spring tags)

So when a JSP has the bean taglib, the transformer must add BOTH `<%@ taglib uri="jakarta.tags.core" prefix="c" %>` AND `<%@ taglib uri="http://www.springframework.org/tags" prefix="spring" %>`. This is why `TAGLIB_URI_MAP["..tags-bean"]` returns only the spring entry — the transformer has special-case logic to also add `c` when bean: is detected.

Implementation: in `transform_declarations`, when `tags-bean` is found, add `"spring"` AND `"c"` to `needed_prefixes`.

### Avoiding duplicate taglib declarations
If the JSP already has a JSTL core declaration (e.g., pre-existing `<%@ taglib uri="http://java.sun.com/jsp/jstl/core" prefix="c" %>`), the transformer must:
1. Replace the existing declaration with the Jakarta version.
2. NOT add another `c` declaration on top.

Strategy: collect all existing non-Struts taglib URIs after Struts declarations are removed, check if the needed prefix is already covered, then only insert missing ones.

### Insertion position for new taglib declarations
Insert new standard taglib declarations at the very top of the file (before any existing content), or immediately after the `<%@ page ... %>` directive if one is present. Do not scatter them mid-file.

### Python orchestrator conventions (from architecture §5)
- snake_case; full type hints; pydantic models for structured data.
- Structured logging (JSON-lines to stderr); stdout reserved for machine-readable output.
- Exit codes: 0/1/2/3 via `ExitCode` enum.
- Import `JsonLinesLogger` from `strutsforge.logging`.
- Import `ExitCode` from `strutsforge.exit_codes`.

### Source tree to touch
```
strutsforge/
├── src/strutsforge/
│   ├── jsp/
│   │   ├── __init__.py                    ← NEW
│   │   ├── tag_map.py                     ← NEW (the canonical mapping table)
│   │   ├── namespace.py                   ← NEW (javax→jakarta rewriter)
│   │   └── transformer.py                 ← NEW (declaration-swap phase)
│   └── pipeline/stages/
│       ├── __init__.py                    ← NEW (if not exists)
│       └── jsp_transform.py               ← NEW (phase-1 stage wrapper)
└── tests/
    ├── test_jsp_tag_map.py                ← NEW
    ├── test_jsp_namespace.py              ← NEW
    └── test_jsp_transformer.py            ← NEW (declaration-phase tests)
```
Files from **earlier stories** NOT to touch: `cli.py`, `doctor.py`, `exit_codes.py`, `logging.py`, `engine/`, `state/`, `inventory/`, `scaffolding/`. The `pipeline/runner.py` integration (adding JSP stage to the run sequence) is deferred to Story 2.2.

### References
- [Source: epics.md#Story 2.1] — user story + 3 ACs + FR-5, D2
- [Source: epics.md#Epic 2] — JSP preserved, Jakarta namespaces, Struts→Spring/JSTL
- [Source: architecture.md#D2 — Split Deterministic Engine] — Python JSP pass rationale, lxml scoped to XML docs
- [Source: architecture.md#2. JSP Rewrite Conventions] — mandatory prefixes (form/c/spring/fmt), Jakarta URIs, unmapped→gap
- [Source: architecture.md#5. Python Orchestrator Conventions] — snake_case, type hints, structured logging
- [Source: architecture.md#Complete Project Directory Structure] — `jsp/tag_map.py`, `jsp/transformer.py`, `jsp/namespace.py`
- [Source: architecture.md#D9 — Pipeline Orchestration] — stage sequence: jsp-transform comes after openrewrite-transform

## Dev Agent Record

### Agent Model Used
claude-sonnet-4-6

### Debug Log References
None — all tests passed on first implementation pass.

### Completion Notes List
- Created `src/strutsforge/jsp/__init__.py` (empty package marker)
- Created `src/strutsforge/jsp/tag_map.py` — TAGLIB_URI_MAP covers 10 entries (5 Struts taglibss × 2 URI variants), JAVAX_TO_JAKARTA_URI_MAP covers 7 javax→jakarta mappings, STANDARD_TAGLIB_DECLARATIONS covers form/spring/c/fmt. `None` values for tiles/nested explicitly documented.
- Created `src/strutsforge/jsp/namespace.py` — `rewrite_javax_uris()` uses regex to handle both attribute orders in taglib directives.
- Created `src/strutsforge/jsp/transformer.py` — `JspTransformer.transform_declarations()` removes Struts taglibss, adds needed Spring/JSTL declarations (bean: maps to BOTH spring AND c), handles duplicate avoidance, inserts after `<%@ page %>` if present. `transform_file()` has UTF-8→latin-1 fallback.
- Created `src/strutsforge/pipeline/stages/jsp_transform.py` — `run_jsp_transform()` copies JSPs from app_root to output_dir idempotently, then applies declaration transforms in-place. Returns ExitCode.SUCCESS.
- 57 new tests added (31 tag_map, 8 namespace, 12 transformer, 6 stage). All 401 tests pass (was 344).
- Stage is Phase 1 only — no tag-level transforms (those are Story 2.2).

### File List
- `src/strutsforge/jsp/__init__.py` — NEW
- `src/strutsforge/jsp/tag_map.py` — NEW
- `src/strutsforge/jsp/namespace.py` — NEW
- `src/strutsforge/jsp/transformer.py` — NEW
- `src/strutsforge/pipeline/stages/jsp_transform.py` — NEW
- `tests/test_jsp_tag_map.py` — NEW
- `tests/test_jsp_namespace.py` — NEW
- `tests/test_jsp_transformer.py` — NEW
- `tests/test_jsp_transform_stage.py` — NEW

### Change Log
- 2026-06-14: Implemented Story 2.1 — JSP tag-mapping engine & Jakarta namespace rewrite. Created jsp/ module with tag_map, namespace rewriter, and declaration-swap transformer. Added pipeline stage with idempotent JSP copy-over. 401 tests passing.
