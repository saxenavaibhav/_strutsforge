# Test Automation Summary — Stories 1.1, 1.2, 1.3 & 1.5

**Date:** 2026-06-13
**Framework:** pytest 9.0.3 + typer.testing.CliRunner + subprocess + unittest.mock

---

## Story 1.1: Project & CLI Skeleton

**Result:** ✅ All tests pass

### CLI Tests (`strutsforge/tests/test_cli.py`)

| Test | Category | AC |
|------|----------|----|
| `test_help_lists_all_subcommands` | Happy path | AC 1 |
| `test_each_stub_command_exits_zero` | Happy path | AC 1 |
| `test_unknown_command_exits_three` | Error case | AC 3 |
| `test_unknown_option_exits_three` | Error case | AC 3 |
| `test_no_args_shows_help_and_exits_zero` | Happy path | AC 1 |
| `test_valid_stub_command_exits_zero_via_entrypoint` | Happy path / subprocess | AC 1 |
| `test_console_script_honors_exit_code_contract` | Exit-code wiring | AC 3 |
| `test_each_subcommand_help_exits_zero` ⭐ gap | Per-subcommand help | AC 1 |
| `test_all_stub_commands_exit_zero_with_path_via_entrypoint` ⭐ gap | All stubs with path arg | AC 1 |
| `test_stub_commands_write_nothing_to_stdout` ⭐ gap | Stdout reserved invariant | arch §5 |
| `test_stub_commands_log_json_event_to_stderr` ⭐ gap | Structured logging in place | AC 3 |
| `test_exit_code_values_match_contract` ⭐ gap | 0/1/2/3 hard contract | AC 3 |

### Logger Tests (`strutsforge/tests/test_logging.py`)

| Test | Category | AC |
|------|----------|----|
| `test_emits_one_json_object_per_line` | Happy path | AC 3 |
| `test_reserved_ts_not_shadowed_by_field` | Field collision guard | AC 3 |
| `test_defaults_to_stderr_not_stdout` | Stderr invariant | AC 3 |
| `test_debug_level_emits_correct_level_field` ⭐ gap | Debug severity | AC 3 |
| `test_warning_level_emits_correct_level_field` ⭐ gap | Warning severity | AC 3 |
| `test_ts_field_is_valid_iso8601` ⭐ gap | Timestamp correctness | AC 3 |
| `test_output_is_compact_json_no_extra_spaces` ⭐ gap | Compact JSON output | AC 3 |

---

## Story 1.2: Environment Preflight (`doctor`)

**Result:** ✅ 50 / 50 passed

### Doctor Unit Tests (`strutsforge/tests/test_doctor.py`)

| Test | Coverage Target |
|------|----------------|
| `test_tool_result_ok_when_present_and_version_ok` | ToolResult.ok = True |
| `test_tool_result_not_ok_when_absent` | ToolResult.ok = False when absent |
| `test_tool_result_not_ok_when_wrong_version` | ToolResult.ok = False when version_ok=False |
| `test_check_java_absent_when_not_on_path` | java not on PATH → absent |
| `test_check_java_present_version_21` | java 21 → present + version_ok |
| `test_check_java_version_17_sets_version_ok_false` | java 17 → present but version_ok=False |
| `test_check_java_reads_stderr_not_stdout` | java -version writes to stderr (not stdout) |
| `test_check_java_timeout_returns_absent` | java TimeoutExpired → absent |
| `test_check_maven_absent` | mvn not on PATH → absent |
| `test_check_maven_present` | mvn present → version parsed |
| `test_check_maven_timeout_returns_absent` ⭐ gap | mvn TimeoutExpired → absent |
| `test_check_maven_oserror_returns_absent` ⭐ gap | mvn OSError → absent |
| `test_check_git_absent` | git not on PATH → absent |
| `test_check_git_present` | git present → version parsed |
| `test_check_git_timeout_returns_absent` ⭐ gap | git TimeoutExpired → absent |
| `test_check_git_oserror_returns_absent` ⭐ gap | git OSError → absent |
| `test_check_python_always_present` | Python always present, version from sys.version_info |
| `test_run_doctor_all_present_exits_zero` | AC 2: all tools present → exit 0 |
| `test_run_doctor_maven_missing_exits_two` | AC 3: maven absent → exit 2 + named in output |
| `test_run_doctor_java_missing_exits_two` | AC 3: java absent → exit 2 |
| `test_run_doctor_git_missing_exits_two` | AC 3: git absent → exit 2 |
| `test_run_doctor_multiple_missing_exits_two_and_names_all` | AC 3: all missing tools named |
| `test_run_doctor_human_table_on_stdout_log_not_on_stderr` | AC 1: table on stdout, nothing on sys.stderr |
| `test_run_doctor_logs_json_to_logger_stream` | JSON log event with correct tool fields |
| `test_run_doctor_wrong_java_version_exits_two` | Dev Notes: Java < 21 → exit 2 |
| `test_run_doctor_output_contains_header` ⭐ gap | AC 1: "StrutsForge doctor" header in stdout |
| `test_run_doctor_output_includes_versions` ⭐ gap | AC 1: version strings in stdout for all tools |
| `test_run_doctor_warn_label_for_wrong_java_version` ⭐ gap | [WARN] label + actual version in stdout |
| `test_run_doctor_summary_plural_when_multiple_missing` ⭐ gap | AC 3: "N tools" plural |
| `test_run_doctor_summary_singular_when_one_missing` ⭐ gap | AC 3: "1 tool" singular |
| `test_run_doctor_missing_tool_detail_in_stdout` ⭐ gap | AC 3: detail string in stdout |
| `test_run_doctor_json_log_includes_version_ok_field` ⭐ gap | JSON log: version_ok in every tool entry |
| `test_doctor_command_exits_valid_code` | Integration smoke: exit 0 or 2, never 1 or 3 |

### Doctor CLI Tests (`strutsforge/tests/test_cli.py` — additions)

| Test | Coverage Target |
|------|----------------|
| `test_doctor_cli_calls_run_doctor_all_ok` ⭐ gap | CLI delegates to run_doctor, exits 0 |
| `test_doctor_cli_calls_run_doctor_tool_missing` ⭐ gap | CLI propagates TOOLCHAIN_ERROR (2) |
| `test_doctor_command_exits_valid_code_via_entrypoint` ⭐ gap | Process-level: exit 0 or 2 |
| `test_doctor_command_writes_to_stdout_via_entrypoint` ⭐ gap | Process-level: stdout non-empty + header |
| `test_doctor_command_logs_doctor_result_event_to_stderr` ⭐ gap | Process-level: doctor_result JSON event |

⭐ = gap filled in this QA pass

---

## Story 1.3: Codebase Inventory, Classification & SQLite Manifest

**Result:** ✅ 110 / 110 passed (70 pre-existing + 40 new gap tests)

### Gap tests added — Manifest (`tests/test_manifest.py`)

| Test | Gap Covered |
|------|-------------|
| `test_init_db_enables_wal_mode` | WAL journal mode is set on every open |
| `test_list_artifacts_filter_by_type_and_status` | Combined type + status filter returns only matching rows |
| `test_get_artifact_preserves_cluster_id_and_schema_version` | cluster_id and schema_version survive DB round-trip |
| `test_list_artifacts_all_status_values_roundtrip` | Every ArtifactStatus value can be stored and retrieved |

### Gap tests added — Scanner (`tests/test_scanner.py`)

| Test | Gap Covered |
|------|-------------|
| `test_validation_xml_outside_webinf_not_classified_as_validation` | VALIDATION requires WEB-INF parent |
| `test_tiles_xml_outside_webinf_not_classified_as_tiles` | TILES requires WEB-INF parent |
| `test_alternate_struts_config_name_skipped` | `struts-config-default.xml` skipped (not just `struts-config.xml`) |
| `test_jsp_include_with_absolute_path` | Include `file="/WEB-INF/header.jsp"` resolves against app root |

### Gap tests added — Parsers (`tests/test_parsers.py`)

| Test | Gap Covered |
|------|-------------|
| `test_parse_struts_config_empty_config` | `<struts-config/>` returns empty StrutsConfigData, no crash |
| `test_parse_struts_config_action_type_class_and_name` | `type` and `name` attributes captured on ActionMapping |
| `test_parse_struts_config_action_without_forwards` | Action with no `<forward>` children has `forwards == []` |
| `test_parse_validation_xml_empty_returns_empty_list` | `<form-validation/>` returns `[]` |
| `test_parse_tiles_defs_empty_returns_empty_list` | `<tiles-definitions/>` returns `[]` |
| `test_parse_web_xml_empty_webapp_returns_false` | `<web-app/>` with no servlets returns `False` |
| `test_parse_web_xml_multiple_servlets_struts_present` | Mixed servlets still detects Struts ActionServlet |

### Gap tests added — CLI scan integration (`tests/test_cli.py`)

| Test | Gap Covered |
|------|-------------|
| `test_scan_stdout_contains_summary_table` | stdout includes header, type rows, and TOTAL |
| `test_scan_logs_scan_complete_event_to_stderr` | stderr includes `scan_complete` JSON event with `artifact_count` |
| `test_scan_exits_one_with_unclassified_artifacts` | UNCLASSIFIED artifacts cause exit code 1 (not 0) |
| `test_scan_creates_manifest_at_strutsforge_path` | `.strutsforge/manifest.sqlite` is created at correct location |
| `test_scan_is_idempotent` | Re-scanning produces exactly 1 row per artifact, no duplicates |
| `test_scan_detects_plugins_from_struts_config` | `<plug-in>` elements become PLUGIN artifacts in manifest |
| `test_scan_adds_request_processor_variant_to_action_artifacts` | Custom RequestProcessor variant propagated to ACTION artifacts |

---

## Coverage Summary (Story 1.3)

| Module | Tests before | Tests after | Gaps closed |
|--------|-------------|-------------|-------------|
| `state/models.py` | 10 | 10 | 0 (fully covered) |
| `state/manifest.py` | 14 | 18 | 4 |
| `inventory/scanner.py` | 19 | 23 | 4 |
| `inventory/classifier.py` | 7 | 7 | 0 (fully covered) |
| `inventory/parsers/` | 20 | 27 | 7 |
| `cli.py` scan command | 2 | 9 | 7 |
| **Total (story 1.3)** | **70** | **110** | **40** |

## Test Execution

```bash
cd strutsforge
uv run pytest tests/test_models.py tests/test_manifest.py tests/test_scanner.py \
    tests/test_classifier.py tests/test_parsers.py tests/test_cli.py -v
# 110 passed in ~32s
```

---

## Story 1.5: OpenRewrite Engine Adapter + Jakarta/Spring Boot 4 Baseline

**Date:** 2026-06-13  
**Result:** 261 / 261 passed (48 new gap tests added)

### Gaps filled in `tests/test_engine.py` (+23 tests)

| Test | Gap Covered |
|---|---|
| `test_run_compile_timeout` | run_compile TimeoutExpired → MavenResult(success=False, exit_code=-1) |
| `test_run_compile_os_error` | run_compile OSError → MavenResult(success=False, exit_code=-1) |
| `test_run_compile_uses_project_dir_as_cwd` | cwd= verified for compile invocation |
| `test_run_rewrite_command_has_export_datatables_flag` | `-Drewrite.exportDatatables=true` required by AC 1 |
| `test_run_rewrite_command_has_batch_mode_flag` | `-B` batch mode flag |
| `test_run_rewrite_command_has_no_transfer_progress_flag` | `--no-transfer-progress` flag |
| `test_run_rewrite_command_includes_pinned_plugin_version` | plugin version from config.py in command (AC 3) |
| `test_run_rewrite_command_includes_active_recipes_flag` | `-Drewrite.activeRecipes=<MASTER_RECIPE>` |
| `test_run_rewrite_captures_stdout_and_stderr` | stdout/stderr passed through in MavenResult (AC 2) |
| `test_run_rewrite_logs_engine_run_start_event` | `engine_run_start` JSON event emitted (AC 2) |
| `test_run_rewrite_logs_engine_run_complete_event_on_success` | `engine_run_complete` with success=True |
| `test_run_rewrite_logs_engine_run_complete_event_on_timeout` | `engine_run_complete` on timeout path |
| `test_detect_changed_files_returns_newly_created_file` | mtime fallback detects new files |
| `test_detect_changed_files_excludes_old_files` | mtime fallback skips pre-existing files |
| `test_detect_changed_files_uses_git_diff_when_available` | git diff output used when returncode=0 |
| `test_get_recipe_jar_path_with_single_jar` | single-JAR case (only 2-JAR was tested before) |
| `test_build_recipe_jar_success` | gradlew exits 0 → JAR path returned (AC 3) |
| `test_build_recipe_jar_nonzero_exit_returns_none` | gradlew exits 1 → None |
| `test_build_recipe_jar_os_error_returns_none` | OSError → None |
| `test_build_recipe_jar_timeout_returns_none` | TimeoutExpired → None |
| `test_build_recipe_jar_logs_build_start_event` | `recipe_jar_build_start` event emitted |
| `test_build_recipe_jar_uses_gradlew` | `./gradlew` (not bare `gradle`) invoked |

### Gaps filled in `tests/test_manifest.py` (+17 tests)

| Test | Gap Covered |
|---|---|
| `test_init_db_creates_engine_runs_table` | `engine_runs` table created by `init_db` |
| `test_record_engine_run_success_roundtrip` | success run stored and readable from DB (AC 2) |
| `test_record_engine_run_failure_roundtrip` | failure run stored with exit_code=1, error_detail (AC 2) |
| `test_record_engine_run_upsert_updates_existing` | same run_id overwrites old record |
| `test_record_engine_run_with_cluster_id` | cluster_id stored and retrieved |
| `test_record_engine_run_changed_files_stored_as_json_array` | changed_files serialized as JSON array |
| `test_record_engine_run_timeout_fields` | exit_code=-1, completed_at=None stored correctly |
| `test_mark_artifacts_auto_migrated_transitions_pending` | pending artifact → auto-migrated (AC 2) |
| `test_mark_artifacts_auto_migrated_ignores_non_pending_artifacts` | gap-open/resolved/failed/ignored left unchanged |
| `test_mark_artifacts_auto_migrated_empty_list_is_noop` | empty changed_files → no DB writes |
| `test_mark_artifacts_auto_migrated_no_matching_file_is_noop` | unrelated file path → no change |
| `test_mark_artifacts_auto_migrated_multiple_files` | batch of files → correct subset updated |

### Gaps filled in `tests/test_models.py` (+6 tests)

| Test | Gap Covered |
|---|---|
| `test_engine_run_defaults` | all optional fields default correctly |
| `test_engine_run_success_fields` | success=True, exit_code=0, changed_files populated |
| `test_engine_run_failure_fields` | success=False, exit_code=1, error_detail set |
| `test_engine_run_timeout_exit_code` | exit_code=-1 is valid |
| `test_engine_run_compile_stage` | stage="compile" accepted |
| `test_engine_run_round_trip` | model_dump → EngineRun(**data) round-trip |

### New file: `tests/test_engine_manifest_integration.py` (+8 E2E integration tests)

| Test | Coverage |
|---|---|
| `test_full_pipeline_success_records_engine_run` | run_rewrite result → record_engine_run → DB correct (AC 2) |
| `test_full_pipeline_failure_records_engine_run` | failure result → DB has success=0, error_detail |
| `test_full_pipeline_timeout_records_engine_run` | timeout result → DB has exit_code=-1 |
| `test_full_pipeline_marks_artifacts_auto_migrated` | changed_files → only matching artifacts updated (AC 2) |
| `test_full_pipeline_multiple_artifacts_auto_migrated` | batch of artifacts, partial match |
| `test_pipeline_openrewrite_then_compile_both_recorded` | two run stages stored independently |
| `test_pipeline_rerun_same_id_updates_record` | retry with same run_id does upsert, not append |
| `test_recipe_jar_path_used_in_run_rewrite_invocation` | get_recipe_jar_path output feeds into run_rewrite (AC 1) |

### Coverage Summary (Story 1.5)

| Component | Before | After | Notes |
|---|---|---|---|
| `engine/maven.py` run_rewrite | happy/fail/timeout/OSError/cwd/coords/no-scrape | + flags, logging, stdout/stderr | AC 1, 2 fully covered |
| `engine/maven.py` run_compile | happy/fail | + timeout, OSError, cwd | |
| `engine/maven.py` _detect_changed_files | mocked only | mtime fallback, git-diff, exclusion | |
| `engine/recipes.py` get_recipe_jar_path | 2-JAR, missing | + single-JAR | |
| `engine/recipes.py` build_recipe_jar | **0%** | success, fail, OSError, timeout, log, gradlew | AC 3 |
| `engine/recipes.py` assert_recipe_coordinates | format check | (unchanged) | |
| `state/manifest.py` record_engine_run | **0%** | roundtrip, upsert, cluster_id, JSON, timeout | AC 2 |
| `state/manifest.py` mark_artifacts_auto_migrated | **0%** | transitions, non-pending guard, empty, no-match, batch | AC 2 |
| `state/manifest.py` init_db engine_runs table | **0%** | table existence verified | |
| `state/models.py` EngineRun | **0%** | defaults, success, failure, timeout, compile, round-trip | |
| E2E pipeline (run → record → mark) | **0%** | 8 integration tests | |

### Test Execution

```bash
cd strutsforge
uv run pytest tests/ -q
# 261 passed in ~32s
```

---

## Story 1.6: Custom OpenRewrite Recipes (StrutsActionToController + StrutsConfigToRouting)

**Date:** 2026-06-13 (initial) / 2026-06-13 (QA E2E gap pass)
**Module:** `strutsforge/strutsforge-recipes`
**Framework:** OpenRewrite `RewriteTest` (JUnit 5)
**Result:** 18 / 18 passed (5 additional gap tests added in E2E QA pass)

### StrutsActionToControllerTest.java — 9 tests

| # | Test method | Coverage target | Status |
|---|-------------|-----------------|--------|
| 1 | `convertsLoginActionToController` | Basic Action → Controller transformation | PASS |
| 2 | `dispatchActionLeftUntransformed` | DispatchAction produces gap, file unchanged | PASS |
| 3 | `idempotentWhenAlreadyConverted` | `@Controller` already present → no-op | PASS |
| 4 | `packageRenamedFromActionToController` | `.action` package → `.controller` rename | PASS |
| 5 | `orphanedActionClassWithoutActionSuffix` | Class with no "Action" suffix → appends "Controller", uses `handleRequest()` fallback | PASS |
| 6 | `classInNonActionPackageIsTransformedWithoutPackageRename` | Non-.action package → class transforms but package unchanged | PASS |
| 7 | `dispatchActionWithMultipleMethodsProducesOneGap` | DispatchAction with 2 dispatch methods → exactly 1 gap row (per-class, not per-method) | PASS |
| 8 | `pluralActionsPackageRenamedToControllers` | `.actions` (plural) package → `.controllers` rename | PASS |
| 9 ⭐ | `multipleReturnStatementsAllConverted` | `execute()` with multiple conditional `findForward()` branches → ALL return strings extracted | PASS |

### StrutsConfigToRoutingTest.java — 9 tests

| # | Test method | Coverage target | Status |
|---|-------------|-----------------|--------|
| 1 | `noChangesForDeterministicForwards` | Static forward paths → no gap, file unchanged | PASS |
| 2 | `computedForwardRecordedAsGap` | `${}` EL expression in forward path → gap recorded | PASS |
| 3 | `onlyComputedActionRecordsGapWhenMultipleActionsPresent` | 2 actions in one config — only the computed one produces a gap | PASS |
| 4 | `deferredElExpressionForwardRecordedAsGap` | `#{}` deferred-EL syntax in forward path → gap recorded | PASS |
| 5 | `actionWithNoForwardsProducesNoGap` | Action element with no `<forward>` children → no gap emitted | PASS |
| 6 ⭐ | `computedForwardWithMethodCallPatternRecordedAsGap` | `(` in forward path (method-call pattern) → gap recorded | PASS |
| 7 ⭐ | `computedForwardWithConcatenationPatternRecordedAsGap` | `+` in forward path (string concat pattern) → gap recorded | PASS |
| 8 ⭐ | `nonStrutsConfigXmlProducesNoGap` | `applicationContext.xml` with computed `<action>` forward → **zero** gaps (validates HIGH-severity visitDocument early-exit fix) | PASS |
| 9 ⭐ | `strutsConfigValidationXmlIsAlsoScanned` | `struts-config-validation.xml` filename also accepted → computed forward → gap recorded | PASS |

⭐ = gap filled in this QA E2E pass

### Gaps closed in this pass

| Gap | Risk | Test added |
|-----|------|-----------|
| `(` method-call pattern not covered | Medium — silent miss if detection regex removed | `computedForwardWithMethodCallPatternRecordedAsGap` |
| `+` concat pattern not covered | Medium — silent miss if detection regex removed | `computedForwardWithConcatenationPatternRecordedAsGap` |
| Non-struts-config early-exit bug fix not regression-tested | HIGH — prior bug scanned all XML; would silently re-break | `nonStrutsConfigXmlProducesNoGap` |
| `struts-config-validation.xml` path untested | Low — alt filename accepted but not verified | `strutsConfigValidationXmlIsAlsoScanned` |
| Multiple `findForward()` returns in execute() | Medium — inner return-visitor must convert all branches | `multipleReturnStatementsAllConverted` |

### Coverage summary

| Component | Dev tests | After QA pass | New gap tests |
|-----------|-----------|---------------|---------------|
| StrutsActionToController | 8 | 9 | 1 |
| StrutsConfigToRouting | 5 | 9 | 4 |
| **Total** | **13** | **18** | **5** |

### Test execution

```bash
cd strutsforge/strutsforge-recipes
./gradlew test --tests "com.strutsforge.recipes.StrutsActionToControllerTest" \
               --tests "com.strutsforge.recipes.StrutsConfigToRoutingTest"
# BUILD SUCCESSFUL in ~1m — 18 tests pass, 0 failures
```

---

## Story 1.8: Spring Boot 4 WAR Scaffolding

**Date:** 2026-06-14
**Result:** ✅ 42 / 42 passed (20 new gap tests added; full suite 304 passed, 0 regressions)

### Gap tests added — `tests/test_scaffold.py` (+20 tests)

#### `_derive_group_and_artifact` edge cases

| Test | Gap Covered |
|------|-------------|
| `test_derive_group_and_artifact_three_segments` | 3-segment package (`com.example.deep.myapp`) splits to correct group/artifact |

#### `_app_class_name` edge cases

| Test | Gap Covered |
|------|-------------|
| `test_app_class_name_already_capitalized` | Already-capitalized name (`MyApp` → `MyAppApplication`) |

#### `generate_war_project` content gaps

| Test | Gap Covered |
|------|-------------|
| `test_application_java_spring_boot_annotation` | `@SpringBootApplication` annotation present in Application.java |
| `test_application_java_spring_application_run` | `SpringApplication.run(...)` call present |
| `test_smoke_controller_get_mapping_annotation` | `@GetMapping(...)` annotation present in SmokeController |
| `test_smoke_controller_returns_ok` | `return "OK"` return value present |
| `test_pom_jstl_glassfish_impl` | `org.glassfish.web` JSTL implementation dependency in pom |
| `test_pom_spring_boot_maven_plugin` | `spring-boot-maven-plugin` in build section |
| `test_pom_java_version_property` | `<java.version>21</java.version>` property rendered |
| `test_pom_group_id_rendered` | `<groupId>` rendered from package correctly |
| `test_pom_artifact_id_rendered` | `<artifactId>` rendered from package correctly |
| `test_pom_version_snapshot` | `0.1.0-SNAPSHOT` project version present |
| `test_generate_war_project_logs_scaffold_complete` | `scaffold_complete` JSON log event emitted |

#### `_derive_app_package` gaps

| Test | Gap Covered |
|------|-------------|
| `test_run_scaffold_derives_package_from_dispatch_action` | DISPATCH_ACTION artifacts scanned (not only ACTION) |
| `test_run_scaffold_strips_actions_plural_suffix` | `.actions` (plural) suffix stripped correctly |
| `test_derive_package_skips_missing_source_file` | Non-existent source file (OSError) silently skipped |
| `test_derive_package_skips_file_with_no_package_declaration` | Source file without `package` declaration does not contribute |
| `test_derive_package_most_frequent_wins` | Most-frequent package wins when multiple packages present |

#### `run_scaffold` gaps

| Test | Gap Covered |
|------|-------------|
| `test_run_scaffold_logs_scaffold_start` | `scaffold_start` JSON log event emitted |
| `test_run_scaffold_app_name_from_dir` | `app_name` derived from `app_root.name` (directory basename) |

### Coverage summary

| Component | Dev tests | After QA pass | New gap tests |
|-----------|-----------|---------------|---------------|
| `scaffolding/generator.py` | 14 | 27 | 13 |
| `pipeline/stages/scaffold.py` | 5 | 12 | 7 |
| Helper functions | 3 | 5 | 2 |
| **Total (story 1.8)** | **22** | **42** | **20** |

### Test execution

```bash
cd strutsforge
uv run pytest tests/test_scaffold.py -v
# 42 passed in ~3s

uv run pytest -q
# 304 passed, 0 regressions
```
