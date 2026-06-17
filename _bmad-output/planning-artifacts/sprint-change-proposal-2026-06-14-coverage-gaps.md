# Sprint Change Proposal — i18n / Validation / Tiles Coverage Gaps

| Field | Value |
| --- | --- |
| Date | 2026-06-14 |
| Project | struts-migration (StrutsForge) |
| Author | Vaibhav (via bmad-correct-course) |
| Trigger | source-vs-output coverage investigation, complex-struts1-app → complex-struts1-app-migrated |
| Mode | Incremental |
| Scope classification | **Moderate** (backlog reorganization — PO/DEV) |
| Status | Approved |

## Section 1 — Issue Summary

A source-vs-output coverage diagnostic on `complex-struts1-app` → `complex-struts1-app-migrated` found that three Struts artifact classes the StrutsForge engine **detects** are never **closed**, while the migration `review` (the deterministic residue gate, `residue.json`) reports `clean: true / 0 findings`:

- **i18n (MESSAGE).** Source `ApplicationResources.properties` (32 keys) has **no** `messages.properties` and **no** `MessageSource` bean in the output. `ChangeLocaleAction` migrated but is inert. This is a **runtime break** — and a **conformance defect**: arch line 202 + Story 1.7 AC require deterministic `MessageResources → messages.properties via MessageSource`, and sprint-status marks Story 1.7 `review — MessageResourcesToSource working`. The recipe was verified only on the sample fixture.
- **Validation.** `validation.xml` / `validator-rules.xml` left `gap-open`; only ad-hoc JSR-380 annotations from an AI pass exist. Surfaces a **plan-internal inconsistency**: arch line 200 ("Validation = JSR-380 annotations on fields", deterministic) vs Story 1.7 AC ("recorded as gaps, deferred to AI/manual").
- **Tiles.** `tiles_defs.py` parser + `TILES` enum exist (detection), but **no recipe and no playbook close it** — silently deferred with no owner.

**Root cause that hid all three:** the residue gate checks output for leftover `org.apache.struts.*` only; un-migrated artifacts leave no residue and consult no open-gap count, so `residue.json` reads `clean` while `gaps.json` holds 192 open entries (MESSAGE×4, VALIDATION×4, TILES×4, plus others).

Evidence: investigation case file `_bmad-output/implementation-artifacts/investigations/source-vs-output-coverage-investigation.md`.

## Section 2 — Impact Analysis

**Epic Impact**
- **Epic 1 (Foundation):** Story 1.7 AC strengthened; new Story 1.19 (i18n verify assertion). Epic still completable.
- **Epic 3 / Story 1.16:** verify gate + coverage report reconcile residue with open-gap count and source→output coverage.
- **Epic 4 (Agent-Portable Gap Closing):** new Story 4.4 (VALIDATION/TILES/MESSAGE playbooks).
- **Epic 5:** characterization should add a locale/i18n parity check (noted; no story added this round).
- No epic obsolete; no new epic required.

**Story Impact**
- Amend: **1.7** (AC), **1.16** (AC), **3.3** (AC).
- Add: **1.19** (i18n coverage assertion), **4.4** (gap-closing playbooks).

**Artifact Conflicts**
- **PRD:** addendum — strengthened completeness invariant (every detected gap type needs a closer; "clean" requires zero open gaps; i18n verified end-to-end). No MVP-scope change (i18n already FR-4).
- **Architecture:** resolve validation line-200-vs-Story-1.7 inconsistency; document verify-gate artifact-coverage assertion + register new playbooks under D8.
- **UX:** N/A (CLI tool).
- **Other:** golden-diff CI (Story 5.3) needs an i18n/validation/Tiles fixture; new `.SKILL.md` playbooks.

**Technical Impact**
- New verify-gate assertions (Python `verify/`), recipe/fixture for MessageResources, 3 playbook templates, coverage-report enumeration of source artifacts. Engine OpenRewrite passes already cover `*.properties`/`validation.xml` parsing (arch line 149), so i18n is a fix-not-build.

## Section 3 — Recommended Approach

**Selected: Option 1 — Direct Adjustment (hybrid across Epics 1/3/4).**

Rationale: all three gaps map cleanly onto existing epics; no rollback (nothing regressed) and no MVP reduction (i18n is already in MVP scope via FR-4). Validation/Tiles closures strengthen the FR-7/8 completeness guarantee rather than expanding scope. Effort: **Medium**; Risk: **Low-Medium**; Timeline: additive within in-progress epics.

**Fix depth — matched to each gap's nature:**
- i18n → deterministic-recipe **defect** + verify assertion (Story 1.7 AC, Story 1.19).
- Validation → keep gap-by-design for complex rules, deterministic JSR-380 for simple ones; add closing playbook (arch note, Story 4.4).
- Tiles → new gap-closing **playbook** + coverage flag (Story 4.4, Story 3.3).
- Cross-cutting → gate counts open gaps; coverage report does source→output (Story 1.16, Story 3.3).

**Sequencing:** Story **1.16** first (gap-count gate), then 1.19 → 4.4; 3.3 amendment alongside.

## Section 4 — Detailed Change Proposals

### Stories / Epics (`epics.md`)

**[Amend] Story 1.7 — Acceptance Criteria, append:**
> **And** end-to-end verification asserts that when the source app contains a MessageResources bundle, the migrated output contains a non-empty `messages.properties` AND a `MessageSource` bean — the run fails loud if the bundle is present in source but absent in output.

**[Add] Story 1.19 — i18n migration coverage assertion in verify gate** (Epic 1, target `ready-for-dev`, after 1.16)
> Given a source app with ≥1 MESSAGE artifact, `strutsforge verify` asserts the output has a non-empty `messages.properties` whose keys ⊇ source keys AND a registered `MessageSource` bean; on any miss it exits 1 listing the MESSAGE gap id(s). Ships a `RewriteTest` + integration fixture.

**[Add] Story 4.4 — Gap-closing playbooks for VALIDATION and TILES (+ i18n fallback)** (Epic 4, target `ready-for-dev`)
> Generate `migrate-validation-gaps.SKILL.md`, `migrate-tiles-gaps.SKILL.md`, `migrate-message-gaps.SKILL.md` — each scoped to its artifactType, prefer-gap-over-guess, edit only named files, mark `resolved` only after green `verify`. VALIDATION → JSR-380 annotations; TILES → Spring layout composition; MESSAGE → bundle + MessageSource. Identical under Copilot and Claude Code; dual-agent validation (4.3) covers ≥1 VALIDATION and ≥1 TILES fixture.

**[Amend] Story 1.16 — Acceptance Criteria, append:**
> **And** the "clean" verdict requires BOTH zero residual `org.apache.struts.*` AND zero open gaps of any closeable artifactType; `residue.json clean:true` MUST NOT be emitted while `gaps.json` has open entries.

**[Amend] Story 3.3 — Acceptance Criteria, append:**
> **And** the coverage report enumerates every SOURCE artifact and flags any with no output counterpart (source→output coverage), grouped by artifactType.

### PRD (`prds/.../addendum.md`)
> Completeness invariant (strengthened): every detectable artifactType must have a closer (recipe or playbook); a detected gap type with no closer is a planning defect. A "clean"/success verdict requires zero open gaps; i18n conversion (FR-4) is verified end-to-end on real input.

### Architecture (`architecture.md`)
> (a) Validation scope note near line 200: simple field rules → deterministic JSR-380; complex/declarative rules + `validation.xml`/`validator-rules.xml` → VALIDATION gaps closed via playbook (narrows Story 1.7's "deferred to AI/manual"). (b) D8/§6: verify gate asserts source→output coverage by artifactType; playbook library adds migrate-validation/tiles/message-gaps.

## Section 5 — Implementation Handoff

**Scope: Moderate → Product Owner / Developer.**

| Recipient | Responsibility |
| --- | --- |
| PO / DEV | Apply the 3 AC amendments + 2 new stories to `epics.md`; add `1-19` and `4-4` to `sprint-status.yaml` (status `backlog`/`ready-for-dev`); apply PRD addendum + architecture edits. |
| DEV | Implement in sequence 1.16 → 1.19 → 4.4; add the i18n/validation/Tiles golden-diff fixture (Story 5.3). |

**Success criteria:** (1) re-running StrutsForge on `complex-struts1-app` with the new gate produces a non-`clean` verdict listing the open MESSAGE/VALIDATION/TILES gaps; (2) after gap-closing, `messages.properties` + `MessageSource` exist, JSR-380 annotations cover simple rules, a Spring layout replaces Tiles; (3) coverage report shows every source artifact with a counterpart.
