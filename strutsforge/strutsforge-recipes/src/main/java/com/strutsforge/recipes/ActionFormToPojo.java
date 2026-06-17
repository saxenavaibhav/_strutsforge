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
import lombok.EqualsAndHashCode;
import lombok.Value;
import org.openrewrite.ExecutionContext;
import org.openrewrite.Recipe;
import org.openrewrite.TreeVisitor;
import org.openrewrite.java.JavaIsoVisitor;
import org.openrewrite.java.tree.Comment;
import org.openrewrite.java.tree.J;
import org.openrewrite.java.tree.JavaType;
import org.openrewrite.java.tree.Space;
import org.openrewrite.java.tree.TextComment;
import org.openrewrite.java.tree.TypeTree;
import org.openrewrite.marker.Markers;

import java.util.ArrayList;
import java.util.List;

/**
 * Strips the ActionForm superclass from Struts form beans, converting them to plain POJOs.
 * Architecture §D5: one recipe per class, idempotent, ships a RewriteTest.
 * prefer-gap-over-guess:
 *   - DynaActionForm → gap (POJO must be generated from struts-config.xml by Python orchestrator)
 *   - validate() returning ActionErrors → gap (Struts Validator needs manual Spring Validation)
 *   - ValidatorForm / ValidatorActionForm → gap (Struts Validator)
 */
@Value
@EqualsAndHashCode(callSuper = false)
public class ActionFormToPojo extends Recipe {

    transient StrutsGapTable gapTable = new StrutsGapTable(this);

    @Override
    public String getDisplayName() {
        return "Convert ActionForm to POJO";
    }

    @Override
    public String getDescription() {
        return "Strips the ActionForm superclass from Struts form beans. Emits gaps for Struts " +
               "Validator rules (validate() methods) and DynaActionForm usages that require " +
               "manual or orchestrator-driven follow-up.";
    }

    @Override
    public TreeVisitor<?, ExecutionContext> getVisitor() {
        return new JavaIsoVisitor<ExecutionContext>() {

            @Override
            public J.ClassDeclaration visitClassDeclaration(J.ClassDeclaration cd, ExecutionContext ctx) {
                J.CompilationUnit cu = getCursor().firstEnclosingOrThrow(J.CompilationUnit.class);
                if (!hasStrutsFormImport(cu)) {
                    return super.visitClassDeclaration(cd, ctx);
                }

                if (cd.getExtends() == null) {
                    return super.visitClassDeclaration(cd, ctx);
                }

                String extendsName = resolveSimpleName(cd.getExtends());
                if (extendsName == null) {
                    return super.visitClassDeclaration(cd, ctx);
                }

                String sourcePath = cu.getSourcePath().toString();
                String className = cd.getName().getSimpleName();

                // DynaActionForm: no Java source exists — gap for Python orchestrator
                if ("DynaActionForm".equals(extendsName)) {
                    gapTable.insertRow(ctx, new StrutsGapTable.Row(
                            sourcePath, className,
                            "DynaActionForm subclass detected: POJO generation requires " +
                            "<form-property> entries from struts-config.xml.",
                            "extends DynaActionForm",
                            "DYNA_FORM_GENERATION_REQUIRED: generate POJO via Python orchestrator " +
                            "reading struts-config.xml <form-property> elements."
                    ));
                    return super.visitClassDeclaration(cd, ctx);
                }

                boolean isActionForm = "ActionForm".equals(extendsName);
                boolean isValidatorForm = "ValidatorForm".equals(extendsName)
                        || "ValidatorActionForm".equals(extendsName);

                if (!isActionForm && !isValidatorForm) {
                    return super.visitClassDeclaration(cd, ctx);
                }

                if (isValidatorForm) {
                    gapTable.insertRow(ctx, new StrutsGapTable.Row(
                            sourcePath, className,
                            "Class extends " + extendsName + ": Struts Validator rules need " +
                            "manual Spring Validation equivalent.",
                            "extends " + extendsName,
                            "Spring Bean Validation (@Valid + @NotNull etc.)"
                    ));
                }

                // Visit children first: visitMethodDeclaration adds gap comments for validate()
                cd = super.visitClassDeclaration(cd, ctx);

                // Remove the ActionForm extends clause (keep all fields and methods)
                cd = cd.withExtends(null);

                // Remove only the extends-specific imports; ActionErrors/ActionError are left if
                // they are still referenced in the validate() method body (prefer-gap-over-guess).
                maybeRemoveImport("org.apache.struts.action.ActionForm");
                maybeRemoveImport("org.apache.struts.action.DynaActionForm");
                maybeRemoveImport("org.apache.struts.validator.ValidatorForm");
                maybeRemoveImport("org.apache.struts.validator.ValidatorActionForm");

                return cd;
            }

            @Override
            public J.MethodDeclaration visitMethodDeclaration(J.MethodDeclaration method, ExecutionContext ctx) {
                method = super.visitMethodDeclaration(method, ctx);

                if (!"validate".equals(method.getName().getSimpleName())) {
                    return method;
                }

                // Only emit gap for validate() returning ActionErrors
                if (!isActionErrorsType(method.getReturnTypeExpression())) {
                    return method;
                }

                // Confirm we are inside an ActionForm-derived class
                J.ClassDeclaration enclosingClass = getCursor().firstEnclosing(J.ClassDeclaration.class);
                if (enclosingClass == null || enclosingClass.getExtends() == null) {
                    return method;
                }
                String extendsName = resolveSimpleName(enclosingClass.getExtends());
                if (!isFormClassName(extendsName)) {
                    return method;
                }

                J.CompilationUnit cu = getCursor().firstEnclosingOrThrow(J.CompilationUnit.class);
                gapTable.insertRow(ctx, new StrutsGapTable.Row(
                        cu.getSourcePath().toString(),
                        enclosingClass.getName().getSimpleName(),
                        "validate() method uses Struts Validator pattern; needs manual " +
                        "Spring Validation equivalent.",
                        "validate() returning ActionErrors",
                        "Spring Bean Validation (@Valid + @NotNull etc.)"
                ));

                // Add STRUTSFORGE-GAP comment immediately before the method — do NOT remove the method
                method = addGapComment(method,
                        " STRUTSFORGE-GAP: Struts Validator rules need manual Spring Validation (@Valid + @NotNull etc.)");

                return method;
            }

            // ---- Helpers ----

            private J.MethodDeclaration addGapComment(J.MethodDeclaration method, String commentText) {
                Space prefix = method.getPrefix();
                String ws = prefix.getWhitespace();
                // Derive indentation: content after the last newline in the prefix whitespace
                String indent = ws.contains("\n") ? ws.substring(ws.lastIndexOf('\n') + 1) : "";
                Comment gapComment = new TextComment(
                        false,           // single-line (//)
                        commentText,
                        "\n" + indent,   // suffix: newline + same indent before the method
                        Markers.EMPTY
                );
                List<Comment> newComments = new ArrayList<>();
                newComments.add(gapComment);
                newComments.addAll(prefix.getComments());
                return method.withPrefix(prefix.withComments(newComments));
            }

            private String resolveSimpleName(TypeTree typeTree) {
                if (typeTree instanceof J.Identifier) {
                    return ((J.Identifier) typeTree).getSimpleName();
                }
                if (typeTree instanceof J.FieldAccess) {
                    return ((J.FieldAccess) typeTree).getSimpleName();
                }
                JavaType type = typeTree.getType();
                if (type instanceof JavaType.FullyQualified) {
                    String fqn = ((JavaType.FullyQualified) type).getFullyQualifiedName();
                    if (!fqn.startsWith("<")) {
                        int lastDot = fqn.lastIndexOf('.');
                        return lastDot >= 0 ? fqn.substring(lastDot + 1) : fqn;
                    }
                }
                return null;
            }

            private boolean isFormClassName(String name) {
                return "ActionForm".equals(name)
                        || "ValidatorForm".equals(name)
                        || "ValidatorActionForm".equals(name);
            }

            private boolean isActionErrorsType(TypeTree returnType) {
                if (returnType == null) return false;
                if (returnType instanceof J.Identifier) {
                    return "ActionErrors".equals(((J.Identifier) returnType).getSimpleName());
                }
                if (returnType instanceof J.FieldAccess) {
                    return "ActionErrors".equals(((J.FieldAccess) returnType).getSimpleName());
                }
                return false;
            }

            private boolean hasStrutsFormImport(J.CompilationUnit cu) {
                for (J.Import imp : cu.getImports()) {
                    try {
                        String pkg = imp.getPackageName();
                        if (pkg.startsWith("org.apache.struts.action")
                                || pkg.startsWith("org.apache.struts.validator")) {
                            return true;
                        }
                    } catch (Exception e1) {
                        try {
                            String qualid = walkQualid(imp.getQualid());
                            if (qualid.startsWith("org.apache.struts.action")
                                    || qualid.startsWith("org.apache.struts.validator")) {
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
