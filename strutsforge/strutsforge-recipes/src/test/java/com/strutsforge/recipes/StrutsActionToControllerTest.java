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
import org.openrewrite.test.TypeValidation;
import org.openrewrite.test.RecipeSpec;
import org.openrewrite.test.RewriteTest;

import static org.assertj.core.api.Assertions.assertThat;
import static org.openrewrite.java.Assertions.java;

class StrutsActionToControllerTest implements RewriteTest {

    @Override
    public void defaults(RecipeSpec spec) {
        // Struts 1 JARs are not on Maven Central; we use text-based matching in the recipe
        // and disable type validation since Struts types won't be resolved.
        spec.recipe(new StrutsActionToController())
                .parser(JavaParser.fromJavaVersion()
                        .classpath("spring-context", "spring-webmvc", "servlet-api"))
                .typeValidationOptions(TypeValidation.none());
    }

    /**
     * Test 1 — basic transformation: LoginAction → LoginController with @Controller and @RequestMapping.
     */
    @DocumentExample
    @Test
    void convertsLoginActionToController() {
        rewriteRun(
                java(
                        """
                        package com.example.action;
                        import org.apache.struts.action.Action;
                        import org.apache.struts.action.ActionForm;
                        import org.apache.struts.action.ActionForward;
                        import org.apache.struts.action.ActionMapping;
                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;
                        public class LoginAction extends Action {
                            public ActionForward execute(ActionMapping mapping, ActionForm form,
                                    HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return mapping.findForward("success");
                            }
                        }
                        """,
                        """
                        package com.example.controller;
                        import org.springframework.stereotype.Controller;
                        import org.springframework.web.bind.annotation.RequestMapping;

                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;

                        @Controller
                        public class LoginController {
                            @RequestMapping("/login")
                            public String login(HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return "success";
                            }
                        }
                        """,
                        // The source file must be renamed to match the new public class name AND
                        // relocated into the .controller package directory.
                        spec -> spec.afterRecipe(cu ->
                                assertThat(cu.getSourcePath().toString())
                                        .isEqualTo("com/example/controller/LoginController.java"))
                )
        );
    }

    /**
     * Test 2 — DispatchAction left untransformed; gap data table has one row.
     */
    @Test
    void dispatchActionLeftUntransformed() {
        rewriteRun(
                spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                        assertThat(rows).hasSize(1)
                                .first()
                                .satisfies(row -> {
                                    assertThat(row.getArtifactId()).isEqualTo("SearchAction");
                                    assertThat(row.getIssue()).contains("DispatchAction");
                                })
                ),
                java(
                        """
                        package com.example.action;
                        import org.apache.struts.action.DispatchAction;
                        import org.apache.struts.action.ActionForm;
                        import org.apache.struts.action.ActionForward;
                        import org.apache.struts.action.ActionMapping;
                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;
                        public class SearchAction extends DispatchAction {
                            public ActionForward list(ActionMapping mapping, ActionForm form,
                                    HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return mapping.findForward("list");
                            }
                        }
                        """
                        // No "after" — file must remain unchanged
                )
        );
    }

    /**
     * Test 3 — idempotency: already-converted class (@Controller, no extends Action) → no change.
     */
    @Test
    void idempotentWhenAlreadyConverted() {
        rewriteRun(
                java(
                        """
                        package com.example.controller;
                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;
                        import org.springframework.stereotype.Controller;
                        import org.springframework.web.bind.annotation.RequestMapping;
                        @Controller
                        public class LoginController {
                            @RequestMapping("/login")
                            public String login(HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return "success";
                            }
                        }
                        """
                        // No "after" — file must remain unchanged
                )
        );
    }

    /**
     * Test 4 — package renaming: .action → .controller.
     */
    @Test
    void packageRenamedFromActionToController() {
        rewriteRun(
                java(
                        """
                        package com.example.action;
                        import org.apache.struts.action.Action;
                        import org.apache.struts.action.ActionForm;
                        import org.apache.struts.action.ActionForward;
                        import org.apache.struts.action.ActionMapping;
                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;
                        public class HomeAction extends Action {
                            public ActionForward execute(ActionMapping mapping, ActionForm form,
                                    HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return mapping.findForward("home");
                            }
                        }
                        """,
                        """
                        package com.example.controller;
                        import org.springframework.stereotype.Controller;
                        import org.springframework.web.bind.annotation.RequestMapping;

                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;

                        @Controller
                        public class HomeController {
                            @RequestMapping("/home")
                            public String home(HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return "home";
                            }
                        }
                        """
                )
        );
    }

    /**
     * Test 5 — orphaned Action: class name has no "Action" suffix.
     * Class still extends Action and is transformed, but the method is named
     * "handleRequest" (fallback) and the class gets "Controller" appended.
     */
    @Test
    void orphanedActionClassWithoutActionSuffix() {
        rewriteRun(
                java(
                        """
                        package com.example.action;
                        import org.apache.struts.action.Action;
                        import org.apache.struts.action.ActionForm;
                        import org.apache.struts.action.ActionForward;
                        import org.apache.struts.action.ActionMapping;
                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;
                        public class HandleStuff extends Action {
                            public ActionForward execute(ActionMapping mapping, ActionForm form,
                                    HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return mapping.findForward("success");
                            }
                        }
                        """,
                        """
                        package com.example.controller;
                        import org.springframework.stereotype.Controller;
                        import org.springframework.web.bind.annotation.RequestMapping;

                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;

                        @Controller
                        public class HandleStuffController {
                            @RequestMapping("/handleRequest")
                            public String handleRequest(HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return "success";
                            }
                        }
                        """
                )
        );
    }

    /**
     * Test 6 — class in a non-.action package: class transforms but package is NOT renamed.
     * Only the class suffix and extends clause change; the package declaration is left as-is.
     */
    @Test
    void classInNonActionPackageIsTransformedWithoutPackageRename() {
        rewriteRun(
                java(
                        """
                        package com.example.web;
                        import org.apache.struts.action.Action;
                        import org.apache.struts.action.ActionForm;
                        import org.apache.struts.action.ActionForward;
                        import org.apache.struts.action.ActionMapping;
                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;
                        public class ProfileAction extends Action {
                            public ActionForward execute(ActionMapping mapping, ActionForm form,
                                    HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return mapping.findForward("view");
                            }
                        }
                        """,
                        """
                        package com.example.web;
                        import org.springframework.stereotype.Controller;
                        import org.springframework.web.bind.annotation.RequestMapping;

                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;

                        @Controller
                        public class ProfileController {
                            @RequestMapping("/profile")
                            public String profile(HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return "view";
                            }
                        }
                        """
                )
        );
    }

    /**
     * Test 7 — DispatchAction with multiple dispatch methods: all methods left untouched,
     * exactly one gap row recorded (gap is per-class, not per-method).
     */
    @Test
    void dispatchActionWithMultipleMethodsProducesOneGap() {
        rewriteRun(
                spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                        assertThat(rows).hasSize(1)
                                .first()
                                .satisfies(row -> {
                                    assertThat(row.getArtifactId()).isEqualTo("OrderAction");
                                    assertThat(row.getIssue()).contains("DispatchAction");
                                })
                ),
                java(
                        """
                        package com.example.action;
                        import org.apache.struts.action.DispatchAction;
                        import org.apache.struts.action.ActionForm;
                        import org.apache.struts.action.ActionForward;
                        import org.apache.struts.action.ActionMapping;
                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;
                        public class OrderAction extends DispatchAction {
                            public ActionForward list(ActionMapping mapping, ActionForm form,
                                    HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return mapping.findForward("list");
                            }
                            public ActionForward create(ActionMapping mapping, ActionForm form,
                                    HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return mapping.findForward("form");
                            }
                        }
                        """
                        // No "after" — file must remain unchanged
                )
        );
    }

    /**
     * Test 8 — execute() with multiple conditional return paths: every
     * {@code mapping.findForward("x")} call is converted to {@code "x"} regardless
     * of branching. Validates that the inner return-visitor covers all return statements.
     */
    @Test
    void multipleReturnStatementsAllConverted() {
        rewriteRun(
                java(
                        """
                        package com.example.action;
                        import org.apache.struts.action.Action;
                        import org.apache.struts.action.ActionForm;
                        import org.apache.struts.action.ActionForward;
                        import org.apache.struts.action.ActionMapping;
                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;
                        public class DashboardAction extends Action {
                            public ActionForward execute(ActionMapping mapping, ActionForm form,
                                    HttpServletRequest request, HttpServletResponse response) throws Exception {
                                if (request.getParameter("admin") != null) {
                                    return mapping.findForward("admin");
                                }
                                return mapping.findForward("home");
                            }
                        }
                        """,
                        """
                        package com.example.controller;
                        import org.springframework.stereotype.Controller;
                        import org.springframework.web.bind.annotation.RequestMapping;

                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;

                        @Controller
                        public class DashboardController {
                            @RequestMapping("/dashboard")
                            public String dashboard(HttpServletRequest request, HttpServletResponse response) throws Exception {
                                if (request.getParameter("admin") != null) {
                                    return "admin";
                                }
                                return "home";
                            }
                        }
                        """
                )
        );
    }

    /**
     * Test 9 — .actions (plural) package renamed to .controllers.
     */
    @Test
    void pluralActionsPackageRenamedToControllers() {
        rewriteRun(
                java(
                        """
                        package com.example.actions;
                        import org.apache.struts.action.Action;
                        import org.apache.struts.action.ActionForm;
                        import org.apache.struts.action.ActionForward;
                        import org.apache.struts.action.ActionMapping;
                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;
                        public class UserAction extends Action {
                            public ActionForward execute(ActionMapping mapping, ActionForm form,
                                    HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return mapping.findForward("list");
                            }
                        }
                        """,
                        """
                        package com.example.controllers;
                        import org.springframework.stereotype.Controller;
                        import org.springframework.web.bind.annotation.RequestMapping;

                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;

                        @Controller
                        public class UserController {
                            @RequestMapping("/user")
                            public String user(HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return "list";
                            }
                        }
                        """
                )
        );
    }

    /**
     * Test 10 — new ActionForward("/success.jsp") → "success" (strips leading slash and extension).
     */
    @Test
    void newActionForwardWithPathConverted() {
        rewriteRun(
                java(
                        """
                        package com.example.action;
                        import org.apache.struts.action.Action;
                        import org.apache.struts.action.ActionForm;
                        import org.apache.struts.action.ActionForward;
                        import org.apache.struts.action.ActionMapping;
                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;
                        public class ReportAction extends Action {
                            public ActionForward execute(ActionMapping mapping, ActionForm form,
                                    HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return new ActionForward("/report/view.jsp");
                            }
                        }
                        """,
                        """
                        package com.example.controller;
                        import org.springframework.stereotype.Controller;
                        import org.springframework.web.bind.annotation.RequestMapping;

                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;

                        @Controller
                        public class ReportController {
                            @RequestMapping("/report")
                            public String report(HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return "report/view";
                            }
                        }
                        """
                )
        );
    }

    /**
     * Test 12 — concrete indirect Action subclass: class-level transformation applied, gap emitted for missing execute().
     */
    @Test
    void concreteIndirectActionSubclassIsTransformed() {
        rewriteRun(
            spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                assertThat(rows).hasSize(1)
                    .first()
                    .satisfies(row -> {
                        assertThat(row.getArtifactId()).isEqualTo("LeadAction");
                        assertThat(row.getIssue()).contains("execute()");
                    })
            ),
            java(
                """
                package com.example.controller;
                import org.apache.struts.action.ActionErrors;
                import org.apache.struts.action.ActionForm;
                import org.apache.struts.action.ActionForward;
                import org.apache.struts.action.ActionMapping;
                import javax.servlet.http.HttpServletRequest;
                import javax.servlet.http.HttpServletResponse;
                public class LeadAction extends SecuredAction {
                    public ActionForward lmsExecute(ActionMapping mapping, ActionForm form,
                            HttpServletRequest request, HttpServletResponse response) {
                        return mapping.findForward("home");
                    }
                }
                """,
                """
                package com.example.controller;
                import org.apache.struts.action.ActionErrors;
                import org.springframework.stereotype.Controller;
                import org.springframework.web.bind.annotation.RequestMapping;

                import javax.servlet.http.HttpServletRequest;
                import javax.servlet.http.HttpServletResponse;

                @Controller
                public class LeadController {
                    public ActionForward lmsExecute(ActionMapping mapping, ActionForm form,
                            HttpServletRequest request, HttpServletResponse response) {
                        return mapping.findForward("home");
                    }
                }
                """
            )
        );
    }

    /**
     * Test 13 — abstract Action subclass is left untransformed; gap emitted.
     */
    @Test
    void abstractActionSubclassLeftUntransformedWithGap() {
        rewriteRun(
            spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                assertThat(rows).hasSize(1)
                    .first()
                    .satisfies(row -> {
                        assertThat(row.getArtifactId()).isEqualTo("SecuredAction");
                        assertThat(row.getIssue()).contains("Abstract Action subclass");
                    })
            ),
            java(
                """
                package com.example.action;
                import org.apache.struts.action.Action;
                import org.apache.struts.action.ActionForm;
                import org.apache.struts.action.ActionForward;
                import org.apache.struts.action.ActionMapping;
                import javax.servlet.http.HttpServletRequest;
                import javax.servlet.http.HttpServletResponse;
                public abstract class SecuredAction extends Action {
                    public final ActionForward execute(ActionMapping mapping, ActionForm form,
                            HttpServletRequest request, HttpServletResponse response) {
                        return lmsExecute(mapping, form, request, response);
                    }
                    public abstract ActionForward lmsExecute(ActionMapping mapping, ActionForm form,
                            HttpServletRequest request, HttpServletResponse response);
                }
                """
                // No "after" — file must remain unchanged
            )
        );
    }

    /**
     * Test 14 — class extending a DispatchAction subclass (name ends with "DispatchAction") is untransformed; gap emitted.
     */
    @Test
    void dispatchActionSubclassLeftUntransformed() {
        rewriteRun(
            spec -> spec.dataTable(StrutsGapTable.Row.class, rows ->
                assertThat(rows).hasSize(1)
                    .first()
                    .satisfies(row -> assertThat(row.getIssue()).contains("DispatchAction"))
            ),
            java(
                """
                package com.example.action;
                import org.apache.struts.action.DispatchAction;
                import org.apache.struts.action.ActionForm;
                import org.apache.struts.action.ActionForward;
                import org.apache.struts.action.ActionMapping;
                import javax.servlet.http.HttpServletRequest;
                import javax.servlet.http.HttpServletResponse;
                public class ProductAction extends BaseDispatchAction {
                    public ActionForward list(ActionMapping mapping, ActionForm form,
                            HttpServletRequest request, HttpServletResponse response) {
                        return mapping.findForward("list");
                    }
                }
                """
                // No "after" — file must remain unchanged
            )
        );
    }

    /**
     * Test 11 — new ActionForward("/path", true) → "redirect:/path".
     */
    @Test
    void newActionForwardRedirectConverted() {
        rewriteRun(
                java(
                        """
                        package com.example.action;
                        import org.apache.struts.action.Action;
                        import org.apache.struts.action.ActionForm;
                        import org.apache.struts.action.ActionForward;
                        import org.apache.struts.action.ActionMapping;
                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;
                        public class SaveAction extends Action {
                            public ActionForward execute(ActionMapping mapping, ActionForm form,
                                    HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return new ActionForward("/home.do", true);
                            }
                        }
                        """,
                        """
                        package com.example.controller;
                        import org.springframework.stereotype.Controller;
                        import org.springframework.web.bind.annotation.RequestMapping;

                        import javax.servlet.http.HttpServletRequest;
                        import javax.servlet.http.HttpServletResponse;

                        @Controller
                        public class SaveController {
                            @RequestMapping("/save")
                            public String save(HttpServletRequest request, HttpServletResponse response) throws Exception {
                                return "redirect:/home.do";
                            }
                        }
                        """
                )
        );
    }
}
