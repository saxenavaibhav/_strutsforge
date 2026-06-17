/*
 * Copyright 2025 the original author or authors.
 * <p>
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 * <p>
 * https://www.apache.org/licenses/LICENSE-2.0
 * <p>
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */
package com.strutsforge.recipes;

import com.strutsforge.recipes.tables.StrutsGapTable;
import org.junit.jupiter.api.Test;
import org.openrewrite.test.RecipeSpec;
import org.openrewrite.test.RewriteTest;

import static org.assertj.core.api.Assertions.assertThat;
import static org.openrewrite.xml.Assertions.xml;

class StrutsConfigToRoutingTest implements RewriteTest {

    @Override
    public void defaults(RecipeSpec spec) {
        spec.recipe(new StrutsConfigToRouting());
    }

    /**
     * Simple struts-config.xml with no computed forwards — no changes, no gaps.
     */
    @Test
    void noChangesForDeterministicForwards() {
        rewriteRun(
                xml(
                        """
                        <?xml version="1.0" encoding="UTF-8"?>
                        <!DOCTYPE struts-config PUBLIC
                            "-//Apache Software Foundation//DTD Struts Configuration 1.3//EN"
                            "http://struts.apache.org/dtds/struts-config_1_3.dtd">
                        <struts-config>
                            <action-mappings>
                                <action path="/login" type="com.example.action.LoginAction" name="loginForm" scope="request">
                                    <forward name="success" path="/WEB-INF/jsp/home.jsp"/>
                                    <forward name="failure" path="/WEB-INF/jsp/login.jsp"/>
                                </action>
                            </action-mappings>
                        </struts-config>
                        """,
                        spec -> spec.path("struts-config.xml")
                )
                // No "after" — file must remain unchanged
        );
    }

    /**
     * Struts config with computed forward (EL expression) → gap recorded, file unchanged.
     */
    @Test
    void computedForwardRecordedAsGap() {
        rewriteRun(
                spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                        assertThat(rows).hasSize(1)
                                .first()
                                .satisfies(row -> {
                                    assertThat(row.getIssue()).contains("computed forward");
                                    assertThat(row.getStrutsSnippet()).contains("/search");
                                })
                ),
                xml(
                        """
                        <?xml version="1.0" encoding="UTF-8"?>
                        <struts-config>
                            <action-mappings>
                                <action path="/search" type="com.example.action.SearchAction">
                                    <forward name="result" path="${searchResultPath}"/>
                                </action>
                            </action-mappings>
                        </struts-config>
                        """,
                        spec -> spec.path("struts-config.xml")
                )
                // No "after" — file must remain unchanged (gaps, not transformations)
        );
    }

    /**
     * Multiple actions in one struts-config.xml: only the action with a computed
     * forward generates a gap; the deterministic action produces no gap.
     * Exactly one gap row is recorded and the file is left unchanged.
     */
    @Test
    void onlyComputedActionRecordsGapWhenMultipleActionsPresent() {
        rewriteRun(
                spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                        assertThat(rows).hasSize(1)
                                .first()
                                .satisfies(row -> {
                                    assertThat(row.getIssue()).contains("computed forward");
                                    assertThat(row.getStrutsSnippet()).contains("/dashboard");
                                })
                ),
                xml(
                        """
                        <?xml version="1.0" encoding="UTF-8"?>
                        <struts-config>
                            <action-mappings>
                                <action path="/login" type="com.example.action.LoginAction" name="loginForm" scope="request">
                                    <forward name="success" path="/WEB-INF/jsp/home.jsp"/>
                                    <forward name="failure" path="/WEB-INF/jsp/login.jsp"/>
                                </action>
                                <action path="/dashboard" type="com.example.action.DashboardAction">
                                    <forward name="view" path="${dashboardViewPath}"/>
                                </action>
                            </action-mappings>
                        </struts-config>
                        """,
                        spec -> spec.path("struts-config.xml")
                )
                // No "after" — file must remain unchanged
        );
    }

    /**
     * JSTL deferred-expression syntax #{} in a forward path is also detected
     * as a computed forward and recorded as a gap.
     */
    @Test
    void deferredElExpressionForwardRecordedAsGap() {
        rewriteRun(
                spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                        assertThat(rows).hasSize(1)
                                .first()
                                .satisfies(row -> {
                                    assertThat(row.getIssue()).contains("computed forward");
                                    assertThat(row.getStrutsSnippet()).contains("/report");
                                })
                ),
                xml(
                        """
                        <?xml version="1.0" encoding="UTF-8"?>
                        <struts-config>
                            <action-mappings>
                                <action path="/report" type="com.example.action.ReportAction">
                                    <forward name="output" path="#{reportOutputPath}"/>
                                </action>
                            </action-mappings>
                        </struts-config>
                        """,
                        spec -> spec.path("struts-config.xml")
                )
                // No "after" — file must remain unchanged
        );
    }

    /**
     * Action element with no forward children produces no gap and leaves the file unchanged.
     * This covers redirect-only or chain-only actions (e.g., logout).
     */
    @Test
    void actionWithNoForwardsProducesNoGap() {
        rewriteRun(
                xml(
                        """
                        <?xml version="1.0" encoding="UTF-8"?>
                        <struts-config>
                            <action-mappings>
                                <action path="/logout" type="com.example.action.LogoutAction"/>
                            </action-mappings>
                        </struts-config>
                        """,
                        spec -> spec.path("struts-config.xml")
                )
                // No "after" — file must remain unchanged; no gap expected
        );
    }

    /**
     * Forward path containing a method-call pattern (parentheses) is detected as a computed
     * forward and recorded as a gap. Covers the '(' branch of the detection logic.
     */
    @Test
    void computedForwardWithMethodCallPatternRecordedAsGap() {
        rewriteRun(
                spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                        assertThat(rows).hasSize(1)
                                .first()
                                .satisfies(row -> {
                                    assertThat(row.getIssue()).contains("computed forward");
                                    assertThat(row.getStrutsSnippet()).contains("/profile");
                                })
                ),
                xml(
                        """
                        <?xml version="1.0" encoding="UTF-8"?>
                        <struts-config>
                            <action-mappings>
                                <action path="/profile" type="com.example.action.ProfileAction">
                                    <forward name="view" path="getViewPath()"/>
                                </action>
                            </action-mappings>
                        </struts-config>
                        """,
                        spec -> spec.path("struts-config.xml")
                )
                // No "after" — file must remain unchanged (scan-only recipe)
        );
    }

    /**
     * Forward path containing a string-concatenation pattern ('+') is detected as a computed
     * forward and recorded as a gap. Covers the '+' branch of the detection logic.
     */
    @Test
    void computedForwardWithConcatenationPatternRecordedAsGap() {
        rewriteRun(
                spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                        assertThat(rows).hasSize(1)
                                .first()
                                .satisfies(row -> {
                                    assertThat(row.getIssue()).contains("computed forward");
                                    assertThat(row.getStrutsSnippet()).contains("/order");
                                })
                ),
                xml(
                        """
                        <?xml version="1.0" encoding="UTF-8"?>
                        <struts-config>
                            <action-mappings>
                                <action path="/order" type="com.example.action.OrderAction">
                                    <forward name="result" path="/WEB-INF/jsp/+orderView"/>
                                </action>
                            </action-mappings>
                        </struts-config>
                        """,
                        spec -> spec.path("struts-config.xml")
                )
                // No "after" — file must remain unchanged (scan-only recipe)
        );
    }

    /**
     * A non-struts-config XML file (e.g. applicationContext.xml) containing {@code <action>}
     * elements with computed forward paths must produce zero gap entries.
     * This validates the visitDocument early-exit guard added to fix the HIGH-severity bug
     * where all XML documents were scanned regardless of file name.
     *
     * Strategy: run both files together. struts-config.xml has a computed forward that SHOULD
     * emit a gap; applicationContext.xml has a computed forward that must NOT emit one.
     * Asserting exactly 1 gap row proves the non-Struts file was skipped.
     */
    @Test
    void nonStrutsConfigXmlProducesNoGap() {
        rewriteRun(
                spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                        assertThat(rows).hasSize(1)
                                .first()
                                .satisfies(row ->
                                        assertThat(row.getStrutsSnippet()).contains("/struts-only")
                                )
                ),
                xml(
                        """
                        <?xml version="1.0" encoding="UTF-8"?>
                        <struts-config>
                            <action-mappings>
                                <action path="/struts-only" type="com.example.action.StrutsOnlyAction">
                                    <forward name="result" path="${dynamicPath}"/>
                                </action>
                            </action-mappings>
                        </struts-config>
                        """,
                        spec -> spec.path("struts-config.xml")
                ),
                xml(
                        """
                        <?xml version="1.0" encoding="UTF-8"?>
                        <beans>
                            <action-mappings>
                                <action path="/spring-beans" type="com.example.action.SecureAction">
                                    <forward name="result" path="${dynamicTarget}"/>
                                </action>
                            </action-mappings>
                        </beans>
                        """,
                        spec -> spec.path("applicationContext.xml")
                )
                // Exactly 1 gap (from struts-config.xml only); applicationContext.xml must be ignored
        );
    }

    /**
     * The recipe must also scan {@code struts-config-validation.xml} (an alternate Struts config
     * file name accepted by the visitDocument guard). Computed forwards in that file are recorded
     * as gaps just like in {@code struts-config.xml}.
     */
    @Test
    void strutsConfigValidationXmlIsAlsoScanned() {
        rewriteRun(
                spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                        assertThat(rows).hasSize(1)
                                .first()
                                .satisfies(row -> {
                                    assertThat(row.getIssue()).contains("computed forward");
                                    assertThat(row.getStrutsSnippet()).contains("/validate");
                                })
                ),
                xml(
                        """
                        <?xml version="1.0" encoding="UTF-8"?>
                        <struts-config>
                            <action-mappings>
                                <action path="/validate" type="com.example.action.ValidateAction">
                                    <forward name="error" path="${errorPage}"/>
                                </action>
                            </action-mappings>
                        </struts-config>
                        """,
                        spec -> spec.path("struts-config-validation.xml")
                )
                // No "after" — file must remain unchanged (scan-only recipe)
        );
    }
}
