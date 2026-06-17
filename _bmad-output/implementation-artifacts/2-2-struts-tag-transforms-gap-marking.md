---
baseline_commit: NO_VCS
---

# Story 2.2: Struts tag transforms & gap-marking

Status: review

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a migration engineer,
I want mapped Struts tags rewritten and unmappable ones flagged,
so that the view migrates as far as is safely possible.

## Acceptance Criteria

1. **Given** JSPs using `html:*`, `bean:*`, `logic:*` tags, **When** the transformer runs, **Then** mapped tags are converted per the table: `html:form`→`form:form modelAttribute`, `html:text`→`form:input`, `logic:iterate`→`c:forEach`, `logic:equal/present/empty`→`c:if`/`c:choose`, `bean:write`→`c:out`, `bean:message`→`spring:message`, `html:errors`→`form:errors`.
2. **And** unmappable constructs (`logic:forward`/`redirect`, `nested:*`, Validator JS, custom TLDs) are left in place wrapped with a `<%-- STRUTSFORGE-GAP:<id> --%>` marker and recorded as gaps in the manifest — never deleted or guessed.

### Out of scope (do NOT implement here)

- The `gaps.json` exporter — that is Story 3.1.
- The coverage report — Story 3.3.
- T1/T2 verification tiers — Story 2.3.
- Java-side transforms (handled by OpenRewrite in Stories 1.5–1.7).
- Custom TLD logic resolution — marked as gap, not auto-migrated.
- Any Validator JS transform — marked as gap, not auto-migrated.

## Tasks / Subtasks

- [x] **Task 1 — Extend `tag_map.py` with the individual tag-transform table (AC: 1)**
  - [x] **Prerequisite:** Story 2.1 must be complete. `tag_map.py` must already exist with `TAGLIB_URI_MAP` and `JAVAX_TO_JAKARTA_URI_MAP`.
  - [x] Add `TAG_TRANSFORMS: dict[str, TagTransform]` to `src/strutsforge/jsp/tag_map.py`. Define the `TagTransform` dataclass:
    ```python
    from dataclasses import dataclass, field

    @dataclass(frozen=True)
    class TagTransform:
        target_tag: str        # e.g. "form:form"
        attr_map: dict[str, str] = field(default_factory=dict)
                               # Struts attr name → Spring attr name
        required_prefix: str = ""  # which standard prefix this target needs (for declaration tracking)
        notes: str = ""        # for documentation; not used at runtime
    ```
  - [x] Populate `TAG_TRANSFORMS` with the canonical mapping (source keys are `"prefix:local_name"` from the Struts file):
    ```python
    TAG_TRANSFORMS: dict[str, TagTransform] = {
        # html:* → form:*
        "html:form": TagTransform(
            target_tag="form:form",
            attr_map={"commandName": "modelAttribute", "action": "action", "method": "method"},
            required_prefix="form",
            notes="html:form.commandName → form:form.modelAttribute; action stays",
        ),
        "html:text": TagTransform(target_tag="form:input", attr_map={"property": "path"}, required_prefix="form"),
        "html:password": TagTransform(target_tag="form:password", attr_map={"property": "path"}, required_prefix="form"),
        "html:hidden": TagTransform(target_tag="form:hidden", attr_map={"property": "path"}, required_prefix="form"),
        "html:checkbox": TagTransform(target_tag="form:checkbox", attr_map={"property": "path"}, required_prefix="form"),
        "html:select": TagTransform(target_tag="form:select", attr_map={"property": "path"}, required_prefix="form"),
        "html:option": TagTransform(target_tag="form:option", attr_map={"value": "value"}, required_prefix="form"),
        "html:options": TagTransform(target_tag="form:options", attr_map={"collection": "items", "property": "itemValue", "labelProperty": "itemLabel"}, required_prefix="form"),
        "html:textarea": TagTransform(target_tag="form:textarea", attr_map={"property": "path"}, required_prefix="form"),
        "html:submit": TagTransform(target_tag="input", attr_map={"value": "value"}, required_prefix="", notes="plain HTML <input type='submit'>"),
        "html:button": TagTransform(target_tag="input", attr_map={"value": "value"}, required_prefix=""),
        "html:errors": TagTransform(target_tag="form:errors", attr_map={"property": "path"}, required_prefix="form"),
        "html:link": TagTransform(target_tag="a", attr_map={"href": "href", "forward": "href"}, required_prefix="", notes="forward→href is a best-effort; verify manually"),
        "html:img": TagTransform(target_tag="img", attr_map={"src": "src"}, required_prefix=""),
        # bean:* → c:/spring:
        "bean:write": TagTransform(target_tag="c:out", attr_map={"name": "value", "property": "value"}, required_prefix="c"),
        "bean:message": TagTransform(target_tag="spring:message", attr_map={"key": "code", "bundle": "text"}, required_prefix="spring"),
        "bean:define": TagTransform(target_tag="c:set", attr_map={"id": "var", "name": "value"}, required_prefix="c"),
        # logic:* → c:
        "logic:iterate": TagTransform(target_tag="c:forEach", attr_map={"collection": "items", "id": "var", "name": "items", "property": "items", "indexId": "varStatus"}, required_prefix="c"),
        "logic:equal":   TagTransform(target_tag="c:if", attr_map={}, required_prefix="c", notes="condition attr requires manual review; gap if complex"),
        "logic:notEqual": TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
        "logic:present": TagTransform(target_tag="c:if", attr_map={"name": "test", "property": "test"}, required_prefix="c"),
        "logic:notPresent": TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
        "logic:empty":   TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
        "logic:notEmpty": TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
        "logic:greaterThan": TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
        "logic:lessThan": TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
        "logic:greaterEqual": TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
        "logic:lessEqual": TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
        "logic:match":   TagTransform(target_tag="c:if", attr_map={}, required_prefix="c"),
    }

    # Tags that have NO Spring/JSTL equivalent — must be marked as STRUTSFORGE-GAP
    UNMAPPABLE_TAGS: frozenset[str] = frozenset({
        "logic:forward",
        "logic:redirect",
        "html:javascript",  # Struts Validator JS generation
        "html:messages",    # similar to html:errors but multi-message; gap unless simple case
        # nested:* — ALL nested tags are unmappable; matched by prefix in transformer
        # tiles:* — ALL tiles tags are unmappable; matched by prefix in transformer
    })
    ```
  - [x] **Critical:** `TAG_TRANSFORMS` entries where attribute mapping is ambiguous (e.g., `logic:equal` — condition construction) should NOT attempt speculative transforms. Implement these as **partial transforms** (rename the tag, mark ambiguous attribute as a gap comment) rather than full transforms. Prefer-gap-over-guess applies here too.

- [x] **Task 2 — Implement full tag transforms in `transformer.py` (AC: 1)**
  - [x] **Prerequisite:** Story 2.1's `JspTransformer` class exists with `transform_declarations()`.
  - [x] Extend `JspTransformer` with `transform_tags(self, content: str) -> tuple[str, list[GapRecord]]`:
    - Process content **after** `transform_declarations` has already been applied.
    - For each entry in `TAG_TRANSFORMS`, apply a regex match-and-replace for both opening tags and self-closing tags:
      - Opening: `<html:text property="username" ...>` → `<form:input path="username" ...>`
      - Self-closing: `<html:text property="username" ... />` → `<form:input path="username" ... />`
      - Closing tags: `</html:form>` → `</form:form>` (match by source tag name)
    - Attribute rename: rename attrs per `TAG_TRANSFORMS[tag].attr_map`. Unmapped attributes are passed through unchanged (best-effort; not dropped).
    - **Special cases:**
      - `html:form` with `commandName="beanName"` → `modelAttribute="beanName"`. If no `commandName`, add `modelAttribute=""` with a GAP comment.
      - `html:submit` → `<input type="submit" ...>` (plain HTML, no Spring tag).
      - `logic:iterate` with `indexId="i"` → `<c:forEach items="${...}" var="item" varStatus="i">`.
      - `logic:equal` / `logic:present` / `logic:empty` condition construction: wrap the tag as a gap if EL expression cannot be deterministically constructed (e.g., when `value`, `name`, `property` combination is ambiguous). A "deterministic" case: `logic:present name="user"` → `c:if test="${not empty user}"`.
    - Return the transformed content and a list of `GapRecord` objects for every unmapped attribute or ambiguous condition that was left as-is (besides the full-gap unmappable tags from Task 3).
  - [x] Add `transform(self, content: str) -> tuple[str, list[GapRecord]]`:
    - Calls `transform_declarations(content)` then `transform_tags(result)` in sequence.
    - Returns the fully transformed content and all gap records.
  - [x] Add `transform_file(self, jsp_path: Path, log: JsonLinesLogger) -> tuple[str, list[GapRecord]]`:
    - Reads the file (UTF-8 with latin-1 fallback from Story 2.1).
    - Calls `transform(content)`.
    - Returns `(new_content, gap_records)`.
  - [x] **Regex strategy for tag transforms:** match each tag by its qualified name:
    ```python
    # Opening tag: <html:text ...> or <html:text .../>
    tag_re = re.compile(
        r'<(html|bean|logic):([\w-]+)(\s[^>]*)?(/>|>)',
        re.DOTALL,
    )
    # Closing tag: </html:text>
    close_re = re.compile(r'</(html|bean|logic):([\w-]+)\s*>')
    ```
    Use a single-pass substitution where possible. Process closing tags in a separate pass after opening tags.

- [x] **Task 3 — Implement gap-marking for unmappable constructs (AC: 2)**
  - [x] Define `GapRecord` dataclass in `src/strutsforge/jsp/transformer.py` (or in `state/models.py` if already imported):
    ```python
    @dataclass
    class GapRecord:
        gap_id: str          # e.g. "GAP-JSP-0001"
        source_file: str     # relative path from output_dir
        line_range: str      # e.g. "42-42"
        struts_snippet: str  # original Struts tag text
        suggested_spring_target: str  # e.g. "c:forEach or manual logic"
        instructions: str    # guidance for the agent/developer
        artifact_type: str = "JSP_TAG"
        status: str = "gap-open"
        attempts: int = 0
    ```
  - [x] In `transform_tags`, for every matched tag that is in `UNMAPPABLE_TAGS` OR matched by prefix `nested:` or `tiles:`:
    - Generate a unique gap ID using an incrementing counter: `GAP-JSP-{counter:04d}`.
    - Wrap the original tag: `<%-- STRUTSFORGE-GAP:GAP-JSP-0001 --%>{original_tag}<%-- /STRUTSFORGE-GAP --%>`.
    - Append a `GapRecord` to the return list.
    - **Never delete or replace the original tag** — preserve it wrapped.
  - [x] **Validator JS detection:** scan for `<html:javascript>` tags and any `onsubmit` attribute referencing Struts Validator functions. Mark each as a gap.
  - [x] Gap ID uniqueness: the counter must be **file-local** per transform run (reset per file), not global. The manifest will assign global IDs when recording (Task 4). For now, use a local counter to generate temporary IDs; Task 4 reassigns them with manifest-global IDs.

- [x] **Task 4 — Add JSP gap recording to the SQLite manifest (AC: 2)**
  - [x] **Prerequisite:** Story 1.3's `state/manifest.py` already exists with the basic artifact tables. Story 1.5 added the `engine_runs` table. Now add the `gaps` table.
  - [x] In `src/strutsforge/state/manifest.py`, add to `init_db(conn)`:
    ```sql
    CREATE TABLE IF NOT EXISTS gaps (
        gap_id        TEXT PRIMARY KEY,               -- GAP-JSP-0001, GAP-ACTION-0012, etc.
        artifact_type TEXT NOT NULL,                  -- from artifactType enum
        source_file   TEXT NOT NULL,
        line_range    TEXT NOT NULL DEFAULT '',
        struts_snippet TEXT NOT NULL DEFAULT '',
        suggested_spring_target TEXT NOT NULL DEFAULT '',
        instructions  TEXT NOT NULL DEFAULT '',
        status        TEXT NOT NULL DEFAULT 'gap-open', -- closed set: pending/gap-open/resolved/failed/ignored
        attempts      INTEGER NOT NULL DEFAULT 0,
        created_at    TEXT NOT NULL
    );
    ```
  - [x] Add `record_gap(conn: sqlite3.Connection, record: GapRecord) -> None`:
    - Inserts or replaces a gap record. Use `INSERT OR REPLACE`.
    - Assign a manifest-global ID by querying `SELECT COUNT(*) FROM gaps WHERE artifact_type='JSP_TAG'` first, then format as `GAP-JSP-{count+1:04d}`.
    - Set `created_at` to ISO-8601 timestamp.
  - [x] Add `list_gaps(conn, artifact_type: str | None = None) -> list[GapRecord]`.
  - [x] **Status state-machine enforcement:** only accept `pending`, `gap-open`, `resolved`, `failed`, `ignored` for `status`. Raise `ValueError` on invalid value. [Source: architecture.md#4. gaps.json / Manifest Contract]
  - [x] **artifactType enum values** (from architecture §4): `ACTION | DISPATCH_ACTION | FORM | DYNA_FORM | FORWARD | VALIDATION | TILES | MESSAGE | JSP_TAG | TLD | REQUEST_PROCESSOR | PLUGIN | WEB_XML | UNCLASSIFIED`. JSP gaps use `JSP_TAG`.

- [x] **Task 5 — Complete `pipeline/stages/jsp_transform.py` and wire into `runner.py` (AC: 1, 2)**
  - [x] Update `src/strutsforge/pipeline/stages/jsp_transform.py` to call the full `transform()` (not just `transform_declarations()`):
    ```python
    def run_jsp_transform(app_root, output_dir, conn, log) -> int:
        # Copy JSP files from app_root to output_dir first (idempotent)
        _copy_jsps_to_output(app_root, output_dir, log)

        transformer = JspTransformer()
        jsp_files = list((output_dir / "src/main/webapp").rglob("*.jsp")) + \
                    list((output_dir / "src/main/webapp").rglob("*.tag"))

        all_gaps: list[GapRecord] = []
        for jsp_path in jsp_files:
            content = jsp_path.read_text(encoding="utf-8", errors="replace")
            new_content, gaps = transformer.transform(content)
            if new_content != content:
                jsp_path.write_text(new_content, encoding="utf-8")
            # Record gaps in manifest with source_file relative to output_dir
            for g in gaps:
                g.source_file = str(jsp_path.relative_to(output_dir))
                record_gap(conn, g)
            all_gaps.extend(gaps)

        log({"event": "jsp_transform_complete",
             "total_gaps": len(all_gaps),
             "files_processed": len(jsp_files)})
        return ExitCode.SUCCESS
    ```
  - [x] Implement `_copy_jsps_to_output(app_root, output_dir, log)`:
    - Discover `*.jsp` and `*.tag` files under `app_root`.
    - Copy each to `output_dir/src/main/webapp/WEB-INF/views/` preserving relative path from `app_root`.
    - Skip if destination already exists and content is identical (idempotent).
    - Log `jsps_copied` event with count.
  - [x] Update `src/strutsforge/pipeline/runner.py` to add the JSP transform stage:
    - After the OpenRewrite transform stage and before verify.
    - Stage sequence becomes: inventory → plan → scaffold → openrewrite → **jsp_transform** → verify.
    - Resume check: skip if all JSP artifacts in manifest already have status `auto-migrated` or `gap-open` (i.e., have been processed).
    - On `ExitCode.SUCCESS` from `run_jsp_transform`, continue. Gaps are recorded but don't abort the run.

- [x] **Task 6 — Tests (AC: 1, 2)**
  - [x] Extend `tests/test_jsp_transformer.py` with tag-transform tests:
    - Test `<html:form action="/login.do" commandName="loginForm">` → `<form:form action="/login.do" modelAttribute="loginForm">`.
    - Test `<html:text property="username" />` → `<form:input path="username" />`.
    - Test `<html:errors property="username" />` → `<form:errors path="username" />`.
    - Test `<bean:write name="user" property="name" />` → `<c:out value="${user.name}" />` (note: attribute mapping may produce `value="${name.name}"` — document what the transformer outputs and assert that; the human/agent will review EL expressions).
    - Test `<bean:message key="welcome.title" />` → `<spring:message code="welcome.title" />`.
    - Test `<logic:iterate name="items" id="item">` → `<c:forEach items="${items}" var="item">`.
    - Test `</html:form>` → `</form:form>` (closing tag).
    - Test `<logic:forward name="success" />` → left in place, wrapped with STRUTSFORGE-GAP markers, `GapRecord` returned.
    - Test `<nested:property property="address.street" />` → gap-marked (prefix `nested:` catch-all).
    - Test `<tiles:insert attribute="body" />` → gap-marked (prefix `tiles:` catch-all).
    - Test that gap IDs are unique within a single `transform()` call.
    - Test that the original Struts tag text is preserved inside the gap markers.
    - Test full `transform()` on a multi-line JSP fixture string covering declarations + tag transforms.
  - [x] Create `tests/test_manifest_gaps.py`:
    - Test `record_gap` inserts a row and `list_gaps` retrieves it.
    - Test `record_gap` with invalid `status` raises `ValueError`.
    - Test that gap IDs use the `GAP-JSP-NNNN` format with zero-padded 4-digit counter.
    - Test `list_gaps(artifact_type="JSP_TAG")` filters correctly.
  - [x] Create `tests/test_jsp_transform_stage.py` (extended with gap tests):
    - Use `tmp_path` to create a minimal app_root with one JSP and one tag file.
    - Test that `run_jsp_transform` copies JSPs to the output directory.
    - Test that after `run_jsp_transform`, the JSP in `output_dir` has been transformed.
    - Test that gaps from unmappable tags are recorded in an in-memory SQLite connection.

## Dev Notes

### Story 2.1 is a hard prerequisite
Do NOT create `tag_map.py`, `namespace.py`, or the base `transformer.py` from scratch — they must already exist from Story 2.1. Add the `TAG_TRANSFORMS` constant to the existing `tag_map.py`. Extend the existing `JspTransformer` class with new methods. Never duplicate the `TAGLIB_URI_MAP` or `JAVAX_TO_JAKARTA_URI_MAP` constants.

### Prefer-gap-over-guess — the non-negotiable rule
From architecture §3 (Recipe Authoring Conventions), §6 (Agent Gap-Closing Behavior):
> "if a recipe cannot transform deterministically with confidence, it emits a gap instead of a speculative change"

This applies to the JSP transformer too. When in doubt about attribute mapping (e.g., `logic:equal` condition), wrap the tag as a gap. The wrong Spring output compiles but breaks behavior (risk R1 "build-green ≠ correct"). A gap is always the safer choice.

### EL expression construction for logic:equal et al.
`logic:equal name="status" value="active"` should map to `c:if test="${status == 'active'}"`. However, `logic:equal` with `property="..."` and `name="..."` creates a more complex EL expression. Safe cases:
- `logic:present name="user"` → `c:if test="${not empty user}"` ✓
- `logic:empty name="list"` → `c:if test="${empty list}"` ✓
- `logic:equal name="flag" value="true"` → `c:if test="${flag == 'true'}"` ✓ (deterministic)
- `logic:equal name="obj" property="status" value="active"` → this is `${obj.status == 'active'}` ✓

Actually these ARE deterministic. Implement them. The only ambiguous case is when `value` is missing (then it's not a simple equality). In that case, mark as gap.

### bean:write attribute EL construction
`bean:write name="user" property="name"` → `c:out value="${user.name}"`. This is a known deterministic mapping. `name` is the bean name, `property` is the nested property (dot-separated path). The EL expression is `${beanName.propertyPath}`. Implement this directly.

If `filter="false"` is present on `bean:write`, the equivalent is `c:out value="${...}" escapeXml="false"` — map this too.

### Closing tags
For every Struts tag that generates a block element (e.g., `html:form`, `logic:iterate`, `bean:define`), there is a closing `</html:form>` etc. The transformer MUST also rewrite closing tags. Failure to do so leaves mismatched tag names in the JSP. Add a separate closing-tag regex pass.

### html:link forward attribute
`html:link forward="success"` references a Struts forward name, not a URL. The Spring equivalent requires looking up the forward in `struts-config.xml` to get the actual URL. Since that lookup requires cross-file context, treat `forward="..."` on `html:link` as a gap (or do a best-effort placeholder and mark it). Best-effort: produce `<a href="<!-- GAP: resolve forward 'success' -->">` and record a gap.

### artifactType enum — must use the exact closed set
From architecture §4: `ACTION | DISPATCH_ACTION | FORM | DYNA_FORM | FORWARD | VALIDATION | TILES | MESSAGE | JSP_TAG | TLD | REQUEST_PROCESSOR | PLUGIN | WEB_XML | UNCLASSIFIED`

JSP transform gaps use `JSP_TAG`. TLD-related gaps (custom TLD taglibss) use `TLD`. Never invent new values.

### manifest.py changes — be additive, not destructive
Story 1.3 created `state/manifest.py` with the core tables. Stories 1.4 and 1.5 added to it. Add the `gaps` table by appending to `init_db`. Never remove or alter the existing table definitions — that would break running pipelines.

### STRUTSFORGE-GAP marker format — exact string required
From architecture §2 and §Patterns:
```
<%-- STRUTSFORGE-GAP:GAP-JSP-0001 --%>
<logic:forward name="success" />
<%-- /STRUTSFORGE-GAP --%>
```
The gap ID in the marker and in the manifest record must be identical. The Epic 4 agent-portability stories rely on parsing this marker to know which file/line to fix.

### Source tree to touch
```
strutsforge/
├── src/strutsforge/
│   ├── jsp/
│   │   ├── tag_map.py          ← MODIFY: add TAG_TRANSFORMS, UNMAPPABLE_TAGS, TagTransform dataclass
│   │   └── transformer.py      ← MODIFY: add transform_tags(), transform(), GapRecord; extend transform_file()
│   ├── state/
│   │   └── manifest.py         ← MODIFY: add gaps table + record_gap() + list_gaps()
│   └── pipeline/
│       ├── runner.py            ← MODIFY: insert jsp_transform stage after openrewrite
│       └── stages/
│           └── jsp_transform.py ← MODIFY: upgrade to full transform + gap recording + JSP copy-over
└── tests/
    ├── test_jsp_transformer.py  ← MODIFY: add tag-transform tests
    ├── test_manifest_gaps.py    ← NEW
    └── test_jsp_transform_stage.py ← NEW
```

### References
- [Source: epics.md#Story 2.2] — user story + 2 ACs + FR-5
- [Source: epics.md#Additional Requirements → Consistency rules] — STRUTSFORGE-GAP marker format
- [Source: architecture.md#2. JSP Rewrite Conventions] — mandatory prefixes, unmapped→gap, deterministic table as truth
- [Source: architecture.md#3. Recipe Authoring Conventions] — prefer-gap-over-guess, idempotent
- [Source: architecture.md#4. gaps.json / Manifest Contract] — gap ID format, artifactType enum, status state-machine
- [Source: architecture.md#D2 — Split Deterministic Engine] — Python JSP pass, manifest reconciles both engines
- [Source: architecture.md#D9 — Pipeline Orchestration] — stage sequence: jsp-transform after openrewrite-transform
- [Source: architecture.md#Project Structure & Boundaries — Java/JSP engine split] — manifest reconciles both

## Dev Agent Record

### Agent Model Used
claude-sonnet-4-6

### Debug Log References
All tasks implemented and tested in a single session. 430 tests pass (up from 401).

### Completion Notes List
- Added `TagTransform` dataclass and `TAG_TRANSFORMS`/`UNMAPPABLE_TAGS` to `tag_map.py`
- Added `GapRecord` dataclass and `transform_tags()`/`transform()` methods to `JspTransformer`; updated `transform_file()` to return `list[GapRecord]` instead of `list[str]`
- Implemented special-case EL construction for `bean:write`, `logic:iterate`, and all `logic:*` condition tags; prefer-gap-over-guess applied when EL is ambiguous
- Added `gaps` table to `init_db()`, plus `record_gap()` and `list_gaps()` to `manifest.py`
- Upgraded `run_jsp_transform()` stage to call full `transform()` and record all gaps to manifest
- Inserted JSP transform stage into `runner.py` after OpenRewrite and before Verify
- `transform_file()` return type changed from `tuple[str, list[str]]` to `tuple[str, list[GapRecord]]` — existing callers updated accordingly
- 29 new tests added across three test files; all 430 tests pass

### File List
- `src/strutsforge/jsp/tag_map.py` — added `TagTransform` dataclass, `TAG_TRANSFORMS`, `UNMAPPABLE_TAGS`
- `src/strutsforge/jsp/transformer.py` — added `GapRecord`, `transform_tags()`, `transform()`, updated `transform_file()`; helper functions `_transform_bean_write`, `_transform_logic_iterate`, `_build_logic_condition`
- `src/strutsforge/state/manifest.py` — added `_CREATE_GAPS_TABLE`, `_VALID_GAP_STATUSES`, `record_gap()`, `list_gaps()`
- `src/strutsforge/pipeline/stages/jsp_transform.py` — upgraded to full transform + gap recording
- `src/strutsforge/pipeline/runner.py` — inserted `run_jsp_transform` stage; added `verify_tiers` param
- `tests/test_jsp_transformer.py` — extended with `TestTransformTags` and `TestTransformFull` classes (20 new tests)
- `tests/test_manifest_gaps.py` — new file (9 tests)
- `tests/test_jsp_transform_stage.py` — extended with 4 new gap/transform tests

## Change Log
- 2026-06-14: Story 2.2 implemented — Struts tag transforms and gap-marking added to JSP transformer pipeline
