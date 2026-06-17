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

import lombok.EqualsAndHashCode;
import lombok.Value;
import org.openrewrite.ExecutionContext;
import org.openrewrite.Recipe;
import org.openrewrite.TreeVisitor;
import org.openrewrite.java.JavaIsoVisitor;
import org.openrewrite.java.JavaParser;
import org.openrewrite.java.JavaTemplate;
import org.openrewrite.java.tree.Expression;
import org.openrewrite.java.tree.J;
import org.openrewrite.java.tree.TypeTree;

import java.util.HashSet;
import java.util.List;
import java.util.Set;

/**
 * Replaces Struts MessageResources usage with Spring MessageSource injection.
 * Architecture §D5: one recipe per class, idempotent, ships a RewriteTest.
 * Transformation:
 *   resources.getMessage(locale, key)       → messageSource.getMessage(key, null, locale)
 *   resources.getMessage(locale, key, args) → messageSource.getMessage(key, args, locale)
 * An @Autowired MessageSource field is injected into each transformed class.
 */
@Value
@EqualsAndHashCode(callSuper = false)
public class MessageResourcesToSource extends Recipe {

    @Override
    public String getDisplayName() {
        return "Replace Struts MessageResources with Spring MessageSource";
    }

    @Override
    public String getDescription() {
        return "Injects a Spring MessageSource via @Autowired and replaces all " +
               "MessageResources.getMessage() calls with the equivalent MessageSource API. " +
               "The MessageResources local variable declaration is left in place; " +
               "it can be removed once the migration is validated.";
    }

    @Override
    public TreeVisitor<?, ExecutionContext> getVisitor() {
        return new JavaIsoVisitor<ExecutionContext>() {

            // Per-class state: reset in visitClassDeclaration
            private final Set<String> mrVarNames = new HashSet<>();
            private boolean needsMessageSourceField = false;

            @Override
            public J.ClassDeclaration visitClassDeclaration(J.ClassDeclaration cd, ExecutionContext ctx) {
                // Reset per-class state (handles one class per file; nested-class edge case ignored for v1)
                mrVarNames.clear();
                needsMessageSourceField = false;

                J.CompilationUnit cu = getCursor().firstEnclosingOrThrow(J.CompilationUnit.class);
                if (!hasMessageResourcesImport(cu)) {
                    return super.visitClassDeclaration(cd, ctx);
                }

                // First pass: collect all variable names declared with type MessageResources
                collectMessageResourcesVarNames(cd);

                if (mrVarNames.isEmpty()) {
                    return super.visitClassDeclaration(cd, ctx);
                }

                // Second pass (via super): visitMethodInvocation replaces getMessage calls
                cd = super.visitClassDeclaration(cd, ctx);

                if (needsMessageSourceField && !hasMessageSourceField(cd)) {
                    JavaTemplate fieldTemplate = JavaTemplate.builder(
                                    "@Autowired\nprivate MessageSource messageSource;\n")
                            .imports("org.springframework.context.MessageSource",
                                    "org.springframework.beans.factory.annotation.Autowired")
                            .javaParser(JavaParser.fromJavaVersion()
                                    .classpath("spring-context", "spring-beans"))
                            .build();
                    cd = fieldTemplate.apply(
                            updateCursor(cd),
                            cd.getBody().getCoordinates().firstStatement());

                    maybeAddImport("org.springframework.context.MessageSource");
                    maybeAddImport("org.springframework.beans.factory.annotation.Autowired");
                }

                return cd;
            }

            @Override
            public J.MethodInvocation visitMethodInvocation(J.MethodInvocation mi, ExecutionContext ctx) {
                mi = super.visitMethodInvocation(mi, ctx);

                if (!"getMessage".equals(mi.getName().getSimpleName())) {
                    return mi;
                }

                // Require receiver to be an identifier matching a tracked MessageResources variable
                Expression select = mi.getSelect();
                if (!(select instanceof J.Identifier)) {
                    return mi;
                }
                String receiverName = ((J.Identifier) select).getSimpleName();
                if (!mrVarNames.contains(receiverName)) {
                    return mi;
                }

                List<Expression> args = mi.getArguments();

                if (args.size() == 2) {
                    // getMessage(locale, key) → messageSource.getMessage(key, null, locale)
                    Expression locale = args.get(0);
                    Expression key = args.get(1);
                    needsMessageSourceField = true;
                    JavaTemplate twoArg = JavaTemplate.builder(
                                    "messageSource.getMessage(#{any()}, (Object[]) null, #{any()})")
                            .javaParser(JavaParser.fromJavaVersion().classpath("spring-context"))
                            .build();
                    return twoArg.apply(updateCursor(mi), mi.getCoordinates().replace(), key, locale);
                }

                if (args.size() == 3) {
                    // getMessage(locale, key, args) → messageSource.getMessage(key, args, locale)
                    Expression locale = args.get(0);
                    Expression key = args.get(1);
                    Expression msgArgs = args.get(2);
                    needsMessageSourceField = true;
                    JavaTemplate threeArg = JavaTemplate.builder(
                                    "messageSource.getMessage(#{any()}, #{any()}, #{any()})")
                            .javaParser(JavaParser.fromJavaVersion().classpath("spring-context"))
                            .build();
                    return threeArg.apply(updateCursor(mi), mi.getCoordinates().replace(),
                            key, msgArgs, locale);
                }

                return mi;
            }

            // ---- Helpers ----

            private void collectMessageResourcesVarNames(J.ClassDeclaration cd) {
                new JavaIsoVisitor<Void>() {
                    @Override
                    public J.VariableDeclarations visitVariableDeclarations(J.VariableDeclarations vd, Void unused) {
                        if (isMessageResourcesType(vd.getTypeExpression())) {
                            vd.getVariables().forEach(v -> mrVarNames.add(v.getName().getSimpleName()));
                        }
                        return super.visitVariableDeclarations(vd, unused);
                    }
                }.visit(cd, null);
            }

            private boolean isMessageResourcesType(TypeTree typeExpr) {
                if (typeExpr instanceof J.Identifier) {
                    return "MessageResources".equals(((J.Identifier) typeExpr).getSimpleName());
                }
                if (typeExpr instanceof J.FieldAccess) {
                    return "MessageResources".equals(((J.FieldAccess) typeExpr).getSimpleName());
                }
                return false;
            }

            private boolean hasMessageSourceField(J.ClassDeclaration cd) {
                return cd.getBody().getStatements().stream()
                        .filter(s -> s instanceof J.VariableDeclarations)
                        .map(s -> (J.VariableDeclarations) s)
                        .anyMatch(vd -> isMessageSourceType(vd.getTypeExpression()));
            }

            private boolean isMessageSourceType(TypeTree typeExpr) {
                if (typeExpr instanceof J.Identifier) {
                    return "MessageSource".equals(((J.Identifier) typeExpr).getSimpleName());
                }
                if (typeExpr instanceof J.FieldAccess) {
                    return "MessageSource".equals(((J.FieldAccess) typeExpr).getSimpleName());
                }
                return false;
            }

            private boolean hasMessageResourcesImport(J.CompilationUnit cu) {
                for (J.Import imp : cu.getImports()) {
                    try {
                        String pkg = imp.getPackageName();
                        if (pkg.startsWith("org.apache.struts.util")) {
                            return true;
                        }
                    } catch (Exception e1) {
                        try {
                            String qualid = walkQualid(imp.getQualid());
                            if (qualid.startsWith("org.apache.struts.util")) {
                                return true;
                            }
                        } catch (Exception ignored) {
                        }
                    }
                }
                return false;
            }

            private String walkQualid(J.FieldAccess fa) {
                StringBuilder sb = new StringBuilder();
                J.FieldAccess current = fa;
                while (true) {
                    sb.insert(0, current.getSimpleName());
                    if (current.getTarget() instanceof J.FieldAccess) {
                        sb.insert(0, ".");
                        current = (J.FieldAccess) current.getTarget();
                    } else if (current.getTarget() instanceof J.Identifier) {
                        sb.insert(0, ((J.Identifier) current.getTarget()).getSimpleName() + ".");
                        break;
                    } else {
                        break;
                    }
                }
                return sb.toString();
            }
        };
    }
}
