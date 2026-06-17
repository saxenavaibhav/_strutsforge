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
import org.openrewrite.DocumentExample;
import org.openrewrite.java.JavaParser;
import org.openrewrite.test.RecipeSpec;
import org.openrewrite.test.RewriteTest;
import org.openrewrite.test.TypeValidation;

import static org.assertj.core.api.Assertions.assertThat;
import static org.openrewrite.java.Assertions.java;

class ActionFormToPojoTest implements RewriteTest {

    @Override
    public void defaults(RecipeSpec spec) {
        spec.recipe(new ActionFormToPojo())
                .parser(JavaParser.fromJavaVersion())
                .typeValidationOptions(TypeValidation.none());
    }

    /**
     * Test 1 — basic ActionForm stripping: extends removed, ActionForm import removed.
     */
    @DocumentExample
    @Test
    void stripsActionFormExtends() {
        rewriteRun(
                java(
                        """
                        package com.example.form;
                        import org.apache.struts.action.ActionForm;
                        public class LoginForm extends ActionForm {
                            private String username;
                            private String password;
                            public String getUsername() { return username; }
                            public void setUsername(String u) { this.username = u; }
                            public String getPassword() { return password; }
                            public void setPassword(String p) { this.password = p; }
                        }
                        """,
                        """
                        package com.example.form;
                        public class LoginForm {
                            private String username;
                            private String password;
                            public String getUsername() { return username; }
                            public void setUsername(String u) { this.username = u; }
                            public String getPassword() { return password; }
                            public void setPassword(String p) { this.password = p; }
                        }
                        """
                )
        );
    }

    /**
     * Test 2 — validate() gap: method preserved, gap comment added, gap row emitted.
     */
    @Test
    void validateMethodPreservedWithGapComment() {
        rewriteRun(
                spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                        assertThat(rows).hasSize(1)
                                .first()
                                .satisfies(row -> {
                                    assertThat(row.getArtifactId()).isEqualTo("RegisterForm");
                                    assertThat(row.getIssue()).contains("validate()");
                                    assertThat(row.getSuggestedTarget()).contains("@Valid");
                                })
                ),
                java(
                        """
                        package com.example.form;
                        import org.apache.struts.action.ActionErrors;
                        import org.apache.struts.action.ActionForm;
                        import org.apache.struts.action.ActionMapping;
                        import javax.servlet.http.HttpServletRequest;
                        public class RegisterForm extends ActionForm {
                            public ActionErrors validate(ActionMapping mapping, HttpServletRequest request) {
                                return new ActionErrors();
                            }
                        }
                        """,
                        """
                        package com.example.form;
                        import org.apache.struts.action.ActionErrors;
                        import org.apache.struts.action.ActionMapping;
                        import javax.servlet.http.HttpServletRequest;
                        public class RegisterForm {
                            // STRUTSFORGE-GAP: Struts Validator rules need manual Spring Validation (@Valid + @NotNull etc.)
                            public ActionErrors validate(ActionMapping mapping, HttpServletRequest request) {
                                return new ActionErrors();
                            }
                        }
                        """
                )
        );
    }

    /**
     * Test 3 — DynaActionForm: gap emitted, class unchanged.
     */
    @Test
    void dynaActionFormEmitsGap() {
        rewriteRun(
                spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                        assertThat(rows).hasSize(1)
                                .first()
                                .satisfies(row -> {
                                    assertThat(row.getArtifactId()).isEqualTo("SearchForm");
                                    assertThat(row.getSuggestedTarget()).contains("DYNA_FORM_GENERATION_REQUIRED");
                                })
                ),
                java(
                        """
                        package com.example.form;
                        import org.apache.struts.action.DynaActionForm;
                        public class SearchForm extends DynaActionForm {
                        }
                        """
                        // No "after" — class must remain unchanged
                )
        );
    }
}
