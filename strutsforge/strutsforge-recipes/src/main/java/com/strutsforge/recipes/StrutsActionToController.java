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
import org.openrewrite.Tree;
import org.openrewrite.TreeVisitor;
import org.openrewrite.java.AddImport;
import org.openrewrite.java.ChangePackage;
import org.openrewrite.java.JavaIsoVisitor;
import org.openrewrite.java.tree.Expression;
import org.openrewrite.java.tree.J;
import org.openrewrite.java.tree.JContainer;
import org.openrewrite.java.tree.JRightPadded;
import org.openrewrite.java.tree.JavaType;
import org.openrewrite.java.tree.Space;
import org.openrewrite.java.tree.Statement;
import org.openrewrite.java.tree.TypeTree;
import org.openrewrite.marker.Markers;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * Converts Struts 1 Action classes to Spring MVC @Controller classes.
 * Architecture §D5: one recipe per class, idempotent, ships a RewriteTest.
 * prefer-gap-over-guess: DispatchAction is left untransformed and recorded as a gap.
 */
@Value
@EqualsAndHashCode(callSuper = false)
public class StrutsActionToController extends Recipe {

    transient StrutsGapTable gapTable = new StrutsGapTable(this);

    @Override
    public String getDisplayName() {
        return "Convert Struts Action to Spring Controller";
    }

    @Override
    public String getDescription() {
        return "Renames *Action classes to *Controller, adds @Controller, converts execute() " +
               "to a @RequestMapping handler method. DispatchAction classes are left untransformed " +
               "and recorded as migration gaps.";
    }

    @Override
    public TreeVisitor<?, ExecutionContext> getVisitor() {
        return new JavaIsoVisitor<ExecutionContext>() {

            @Override
            public J.ClassDeclaration visitClassDeclaration(J.ClassDeclaration cd, ExecutionContext ctx) {
                // Must extend something
                if (cd.getExtends() == null) {
                    return super.visitClassDeclaration(cd, ctx);
                }

                // Resolve extends simple name
                String extendsName = resolveExtendsSimpleName(cd);
                if (extendsName == null) {
                    return super.visitClassDeclaration(cd, ctx);
                }

                // Require a Struts action import to avoid false positives
                J.CompilationUnit cu = getCursor().firstEnclosingOrThrow(J.CompilationUnit.class);
                if (!hasStrutsActionImport(cu)) {
                    return super.visitClassDeclaration(cd, ctx);
                }

                // DispatchAction guard — emit gap and leave unchanged (prefer-gap-over-guess)
                if (extendsName.endsWith("DispatchAction")) {
                    gapTable.insertRow(ctx, new StrutsGapTable.Row(
                            cu.getSourcePath().toString(),
                            cd.getName().getSimpleName(),
                            "DispatchAction cannot be deterministically converted: multiple dispatch targets require manual intervention.",
                            "extends DispatchAction",
                            "Manually convert each dispatch method to a separate @RequestMapping handler."
                    ));
                    return cd; // leave unchanged
                }

                if (!extendsName.endsWith("Action")) {
                    return super.visitClassDeclaration(cd, ctx);
                }

                // Abstract class guard — emit gap and leave unchanged
                boolean isAbstract = cd.getModifiers().stream()
                        .anyMatch(m -> m.getType() == J.Modifier.Type.Abstract);
                if (isAbstract) {
                    gapTable.insertRow(ctx, new StrutsGapTable.Row(
                            cu.getSourcePath().toString(),
                            cd.getName().getSimpleName(),
                            "Abstract Action subclass: intermediate base class cannot be deterministically converted.",
                            "abstract class " + cd.getName().getSimpleName() + " extends " + extendsName,
                            "Manually convert to an abstract Spring MVC base controller or extract shared security/utility logic into a HandlerInterceptor or @ControllerAdvice."
                    ));
                    return cd;
                }

                // Idempotency: if @Controller already present, skip
                if (hasControllerAnnotation(cd)) {
                    return super.visitClassDeclaration(cd, ctx);
                }

                // Capture before visiting children so the name is available for gap row emission
                String oldSimpleName = cd.getName().getSimpleName();

                // Visit children normally (visitMethodDeclaration handles the execute method)
                cd = super.visitClassDeclaration(cd, ctx);

                // If no handler method was generated (no execute() in class body), emit a gap
                boolean hasHandlerMethod = cd.getBody().getStatements().stream()
                        .filter(s -> s instanceof J.MethodDeclaration)
                        .map(s -> (J.MethodDeclaration) s)
                        .flatMap(m -> m.getLeadingAnnotations().stream())
                        .anyMatch(a -> "RequestMapping".equals(a.getSimpleName()));
                if (!hasHandlerMethod) {
                    gapTable.insertRow(ctx, new StrutsGapTable.Row(
                            cu.getSourcePath().toString(),
                            oldSimpleName,
                            "No execute() method found in class body: handler method requires manual conversion. " +
                            "The class may use a non-standard dispatch pattern (e.g. lmsExecute()) inherited from a base class.",
                            "extends " + extendsName + " (no execute() in class body)",
                            "Add a @RequestMapping handler method that contains or delegates to the business logic " +
                            "previously invoked by the base class execute() dispatcher."
                    ));
                }

                // --- Class-level transformations ---
                String newSimpleName = oldSimpleName.endsWith("Action") && oldSimpleName.length() > "Action".length()
                        ? oldSimpleName.substring(0, oldSimpleName.length() - "Action".length()) + "Controller"
                        : oldSimpleName + "Controller";

                // 1. Remove extends clause
                cd = cd.withExtends(null);

                // 2. Rename class
                cd = cd.withName(cd.getName().withSimpleName(newSimpleName));

                // 3. Add @Controller annotation via direct AST construction (avoids Java25Parser
                //    classloader incompatibility in recipe classloader context).
                // Derive the newline+indent that belongs BEFORE the class keyword so the
                // printer places the annotation before it with correct spacing.
                String cdPrefixWs = cd.getPrefix().getWhitespace();
                int cdLastNl = cdPrefixWs.lastIndexOf('\n');
                String cdIndent = cdLastNl >= 0 ? cdPrefixWs.substring(cdLastNl + 1) : "";
                J.Annotation controllerAnnotation = new J.Annotation(
                        Tree.randomId(), Space.EMPTY, Markers.EMPTY,
                        new J.Identifier(Tree.randomId(), Space.EMPTY, Markers.EMPTY,
                                Collections.emptyList(), "Controller",
                                JavaType.ShallowClass.build("org.springframework.stereotype.Controller"),
                                null),
                        null
                );
                List<J.Annotation> classAnnotations = new ArrayList<>(cd.getLeadingAnnotations());
                classAnnotations.add(controllerAnnotation);
                cd = cd.withLeadingAnnotations(classAnnotations);
                // Transfer newline to the first modifier so "public" appears on its own line.
                if (!cd.getModifiers().isEmpty()) {
                    List<J.Modifier> cdMods = new ArrayList<>(cd.getModifiers());
                    cdMods.set(0, cdMods.get(0).withPrefix(Space.build("\n" + cdIndent, Collections.emptyList())));
                    cd = cd.withModifiers(cdMods);
                }
                maybeAddImport("org.springframework.stereotype.Controller");
                // Force-add @RequestMapping import unconditionally (onlyIfReferenced=false) because
                // maybeAddImport's default reference-check fails when the annotation type is unattributed.
                doAfterVisit(new AddImport<>("org.springframework.web.bind.annotation.RequestMapping", null, false));

                // 4. Manage Struts imports
                maybeRemoveImport("org.apache.struts.action.Action");
                maybeRemoveImport("org.apache.struts.action.ActionForward");
                maybeRemoveImport("org.apache.struts.action.ActionMapping");
                maybeRemoveImport("org.apache.struts.action.ActionForm");

                // 5. Schedule package rename: .action -> .controller, .actions -> .controllers
                String oldPkg = cu.getPackageDeclaration() != null
                        ? cu.getPackageDeclaration().getExpression().printTrimmed(getCursor())
                        : "";
                if (!oldPkg.isEmpty()) {
                    String newPkg = transformPackage(oldPkg);
                    if (!oldPkg.equals(newPkg)) {
                        doAfterVisit(new ChangePackage(oldPkg, newPkg, null).getVisitor());
                    }
                }

                // 6. Rename the source file basename so it matches the new public class name.
                //    OpenRewrite renames the class symbol but leaves the file path's basename
                //    (e.g. LoginAction.java) pointing at the old name; Java requires the file to
                //    be named after its public type. ChangePackage above only moves the directory,
                //    so the basename rename is scheduled separately and matches on the old basename
                //    regardless of which directory the file has been relocated into.
                final String oldBaseName = oldSimpleName;
                final String newBaseName = newSimpleName;
                doAfterVisit(new JavaIsoVisitor<ExecutionContext>() {
                    @Override
                    public J.CompilationUnit visitCompilationUnit(J.CompilationUnit compUnit, ExecutionContext c2) {
                        Path src = compUnit.getSourcePath();
                        if (src != null && (oldBaseName + ".java").equals(src.getFileName().toString())) {
                            return compUnit.withSourcePath(src.resolveSibling(newBaseName + ".java"));
                        }
                        return compUnit;
                    }
                });

                return cd;
            }

            @Override
            public J.MethodDeclaration visitMethodDeclaration(J.MethodDeclaration method, ExecutionContext ctx) {
                // Only transform the execute() method
                if (!"execute".equals(method.getName().getSimpleName())) {
                    return super.visitMethodDeclaration(method, ctx);
                }

                // Verify we are inside a Struts Action class (look up the cursor chain)
                J.ClassDeclaration enclosingClass = getCursor().firstEnclosing(J.ClassDeclaration.class);
                if (enclosingClass == null || enclosingClass.getExtends() == null) {
                    return super.visitMethodDeclaration(method, ctx);
                }
                String enclosingExtendsName = resolveExtendsSimpleName(enclosingClass);
                if (enclosingExtendsName == null || !enclosingExtendsName.endsWith("Action")) {
                    return super.visitMethodDeclaration(method, ctx);
                }

                // Verify Struts imports on compilation unit
                J.CompilationUnit cu = getCursor().firstEnclosingOrThrow(J.CompilationUnit.class);
                if (!hasStrutsActionImport(cu)) {
                    return super.visitMethodDeclaration(method, ctx);
                }

                // Capture for ActionForward gap emission inside the inner return-visitor
                final String capSourcePath = cu.getSourcePath().toString();
                final String capArtifactId = enclosingClass.getName().getSimpleName();

                // Derive handler name from enclosing class name
                String className = enclosingClass.getName().getSimpleName();
                String handlerName;
                if (className.endsWith("Action") && className.length() > "Action".length()) {
                    String base = className.substring(0, className.length() - "Action".length());
                    handlerName = Character.toLowerCase(base.charAt(0)) + base.substring(1);
                } else {
                    handlerName = "handleRequest";
                }
                String requestPath = "/" + handlerName;

                // a) Rename method
                method = method.withName(method.getName().withSimpleName(handlerName));

                // b) Change return type: ActionForward → String
                TypeTree retType = method.getReturnTypeExpression();
                if (retType instanceof J.Identifier) {
                    J.Identifier retId = (J.Identifier) retType;
                    method = method.withReturnTypeExpression(
                            retId.withSimpleName("String")
                                 .withType(JavaType.ShallowClass.build("java.lang.String"))
                    );
                }

                // c) Remove ActionMapping and ActionForm parameters
                List<Statement> filtered = new ArrayList<>();
                for (Statement param : method.getParameters()) {
                    if (param instanceof J.VariableDeclarations) {
                        String typeName = getParamTypeName((J.VariableDeclarations) param);
                        if ("ActionMapping".equals(typeName) || "ActionForm".equals(typeName)) {
                            continue;
                        }
                    }
                    filtered.add(param);
                }
                // Fix prefix of new first param (remove leading space from comma separator)
                if (!filtered.isEmpty() && filtered.get(0) instanceof J.VariableDeclarations) {
                    J.VariableDeclarations first = (J.VariableDeclarations) filtered.get(0);
                    filtered.set(0, first.withPrefix(Space.EMPTY));
                }
                method = method.withParameters(filtered);

                // d) Add @RequestMapping annotation via direct AST construction.
                // Same prefix/modifier dance as the class-level @Controller annotation.
                String methPrefixWs = method.getPrefix().getWhitespace();
                int methLastNl = methPrefixWs.lastIndexOf('\n');
                String methIndent = methLastNl >= 0 ? methPrefixWs.substring(methLastNl + 1) : "";
                J.Annotation requestMappingAnnotation = new J.Annotation(
                        Tree.randomId(), Space.EMPTY, Markers.EMPTY,
                        new J.Identifier(Tree.randomId(), Space.EMPTY, Markers.EMPTY,
                                Collections.emptyList(), "RequestMapping",
                                JavaType.ShallowClass.build("org.springframework.web.bind.annotation.RequestMapping"),
                                null),
                        JContainer.build(
                                Space.EMPTY,
                                Collections.singletonList(
                                        JRightPadded.build(
                                                new J.Literal(Tree.randomId(), Space.EMPTY, Markers.EMPTY,
                                                        requestPath, "\"" + requestPath + "\"",
                                                        null, JavaType.Primitive.String)
                                        )
                                ),
                                Markers.EMPTY
                        )
                );
                List<J.Annotation> methodAnnotations = new ArrayList<>(method.getLeadingAnnotations());
                methodAnnotations.add(requestMappingAnnotation);
                method = method.withLeadingAnnotations(methodAnnotations);
                // Transfer newline to the first modifier so "public" appears on its own line.
                if (!method.getModifiers().isEmpty()) {
                    List<J.Modifier> methMods = new ArrayList<>(method.getModifiers());
                    methMods.set(0, methMods.get(0).withPrefix(Space.build("\n" + methIndent, Collections.emptyList())));
                    method = method.withModifiers(methMods);
                }
                // e) Transform return statements to String view names (forward resolution v1)
                method = (J.MethodDeclaration) new JavaIsoVisitor<ExecutionContext>() {
                    @Override
                    public J.Return visitReturn(J.Return ret, ExecutionContext ctx) {
                        ret = super.visitReturn(ret, ctx);
                        Expression expr = ret.getExpression();

                        // Case 1: mapping.findForward("name") → "name"
                        if (expr instanceof J.MethodInvocation) {
                            J.MethodInvocation inv = (J.MethodInvocation) expr;
                            if ("findForward".equals(inv.getName().getSimpleName())
                                    && !inv.getArguments().isEmpty()) {
                                Expression arg = inv.getArguments().get(0);
                                if (arg instanceof J.Literal) {
                                    // Transfer prefix so spacing is preserved
                                    arg = ((J.Literal) arg).withPrefix(inv.getPrefix());
                                    return ret.withExpression(arg);
                                }
                                // Dynamic forward expression → gap
                                gapTable.insertRow(ctx, new StrutsGapTable.Row(
                                        capSourcePath, capArtifactId,
                                        "Dynamic forward: mapping.findForward() with non-literal argument " +
                                        "cannot be deterministically converted.",
                                        inv.printTrimmed(getCursor()),
                                        "Resolve the forward name manually and replace with a literal " +
                                        "string view name or 'redirect:' prefix."
                                ));
                                return ret;
                            }
                        }

                        // Case 2/3/4: new ActionForward(...)
                        if (expr instanceof J.NewClass) {
                            J.NewClass nc = (J.NewClass) expr;
                            if (isActionForwardNew(nc)) {
                                List<Expression> ncArgs = nc.getArguments();
                                if (ncArgs.size() == 1) {
                                    Expression pathArg = ncArgs.get(0);
                                    if (pathArg instanceof J.Literal
                                            && ((J.Literal) pathArg).getValue() instanceof String) {
                                        // new ActionForward("/path.jsp") → "path"
                                        String path = (String) ((J.Literal) pathArg).getValue();
                                        String viewName = stripPathToViewName(path);
                                        return ret.withExpression(makeStringLiteral(viewName, nc.getPrefix()));
                                    }
                                    // Dynamic path → gap
                                    gapTable.insertRow(ctx, new StrutsGapTable.Row(
                                            capSourcePath, capArtifactId,
                                            "Dynamic ActionForward: non-literal path cannot be " +
                                            "deterministically converted.",
                                            nc.printTrimmed(getCursor()),
                                            "Resolve the path and replace with a string view name " +
                                            "or 'redirect:' prefix."
                                    ));
                                } else if (ncArgs.size() == 2) {
                                    Expression pathArg = ncArgs.get(0);
                                    Expression redirectArg = ncArgs.get(1);
                                    if (pathArg instanceof J.Literal
                                            && ((J.Literal) pathArg).getValue() instanceof String) {
                                        String path = (String) ((J.Literal) pathArg).getValue();
                                        boolean isRedirect = redirectArg instanceof J.Literal
                                                && Boolean.TRUE.equals(((J.Literal) redirectArg).getValue());
                                        String value = isRedirect ? "redirect:" + path : stripPathToViewName(path);
                                        return ret.withExpression(makeStringLiteral(value, nc.getPrefix()));
                                    }
                                    // Dynamic path → gap
                                    gapTable.insertRow(ctx, new StrutsGapTable.Row(
                                            capSourcePath, capArtifactId,
                                            "Dynamic ActionForward: non-literal path cannot be " +
                                            "deterministically converted.",
                                            nc.printTrimmed(getCursor()),
                                            "Resolve the path and replace with a string view name " +
                                            "or 'redirect:' prefix."
                                    ));
                                }
                            }
                        }

                        return ret;
                    }

                    private boolean isActionForwardNew(J.NewClass nc) {
                        if (nc.getClazz() instanceof J.Identifier) {
                            return "ActionForward".equals(((J.Identifier) nc.getClazz()).getSimpleName());
                        }
                        if (nc.getClazz() instanceof J.FieldAccess) {
                            return "ActionForward".equals(((J.FieldAccess) nc.getClazz()).getSimpleName());
                        }
                        return false;
                    }

                    private String stripPathToViewName(String path) {
                        if (path.startsWith("/")) {
                            path = path.substring(1);
                        }
                        int dot = path.lastIndexOf('.');
                        if (dot > 0) {
                            path = path.substring(0, dot);
                        }
                        return path;
                    }

                    private J.Literal makeStringLiteral(String value, Space prefix) {
                        return new J.Literal(Tree.randomId(), prefix, Markers.EMPTY,
                                value, "\"" + value + "\"", null, JavaType.Primitive.String);
                    }
                }.visit(method, ctx);

                return method;
            }

            // ---- Helpers ----

            /**
             * Resolves the simple name of the extends clause.
             * Checks AST structure first because JavaType.Unknown implements JavaType.FullyQualified
             * and returns "<unknown>" as its FQN, which would cause false misses if type-checked first.
             */
            private String resolveExtendsSimpleName(J.ClassDeclaration cd) {
                TypeTree ext = cd.getExtends();
                if (ext == null) return null;

                // 1. AST structure: J.Identifier (simple name like "Action", "DispatchAction")
                //    Must be checked BEFORE type attribution — JavaType.Unknown is a FullyQualified
                //    whose FQN is "<unknown>", which would cause early-return with wrong value.
                if (ext instanceof J.Identifier) {
                    String name = ((J.Identifier) ext).getSimpleName();
                    if (!name.startsWith("<")) {
                        return name;
                    }
                }

                // 2. AST structure: J.FieldAccess (fully-qualified in source like "org.apache.struts.action.Action")
                if (ext instanceof J.FieldAccess) {
                    return ((J.FieldAccess) ext).getSimpleName();
                }

                // 3. Type attribution (works when the parent is on the test classpath)
                JavaType type = ext.getType();
                if (type instanceof JavaType.FullyQualified) {
                    String fqn = ((JavaType.FullyQualified) type).getFullyQualifiedName();
                    if (!fqn.startsWith("<")) {
                        int lastDot = fqn.lastIndexOf('.');
                        return lastDot >= 0 ? fqn.substring(lastDot + 1) : fqn;
                    }
                }

                // 4. Print-based fallback
                try {
                    String printed = ext.printTrimmed(getCursor());
                    if (!printed.isEmpty() && !printed.startsWith("<")) {
                        int lastDot = printed.lastIndexOf('.');
                        return lastDot >= 0 ? printed.substring(lastDot + 1) : printed;
                    }
                } catch (Exception ignored) {
                }

                return null;
            }

            private boolean hasStrutsActionImport(J.CompilationUnit cu) {
                for (J.Import imp : cu.getImports()) {
                    try {
                        String pkg = imp.getPackageName();
                        if (pkg.startsWith("org.apache.struts")) {
                            return true;
                        }
                    } catch (Exception e1) {
                        // fallback: walk the qualid manually
                        try {
                            String qualid = walkQualid(imp.getQualid());
                            if (qualid.startsWith("org.apache.struts")) {
                                return true;
                            }
                        } catch (Exception e2) {
                            // skip this import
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

            private boolean hasControllerAnnotation(J.ClassDeclaration cd) {
                return cd.getLeadingAnnotations().stream()
                        .anyMatch(a -> "Controller".equals(a.getSimpleName()));
            }

            private String getParamTypeName(J.VariableDeclarations vd) {
                TypeTree typeExpr = vd.getTypeExpression();
                if (typeExpr instanceof J.Identifier) return ((J.Identifier) typeExpr).getSimpleName();
                if (typeExpr instanceof J.FieldAccess) return ((J.FieldAccess) typeExpr).getSimpleName();
                return null;
            }

            private String transformPackage(String pkg) {
                return pkg
                        .replaceAll("(^|\\.)actions(\\.|$)", "$1controllers$2")
                        .replaceAll("(^|\\.)action(\\.|$)", "$1controller$2");
            }
        };
    }
}
