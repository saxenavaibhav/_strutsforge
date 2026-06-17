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
import org.openrewrite.xml.XmlIsoVisitor;
import org.openrewrite.xml.tree.Xml;

import java.util.Optional;

/**
 * Scans struts-config.xml and records computed-forward gaps in the StrutsGapTable.
 * Does not modify the XML — it only identifies actions that cannot be deterministically
 * converted to Spring @RequestMapping (prefer-gap-over-guess, architecture §3).
 *
 * The Spring-side annotation generation is handled by StrutsActionToController which
 * derives route paths from the action class name when no struts-config.xml is present,
 * or can be composed with this recipe via the master recipe (Story 1.7).
 */
@Value
@EqualsAndHashCode(callSuper = false)
public class StrutsConfigToRouting extends Recipe {

    transient StrutsGapTable gapTable = new StrutsGapTable(this);

    @Override
    public String getDisplayName() {
        return "Scan Struts config for routing gaps";
    }

    @Override
    public String getDescription() {
        return "Reads struts-config.xml action mappings and records actions with computed forwards " +
               "(EL expressions or dynamic path concatenations) as migration gaps. Does not modify " +
               "source files. DispatchAction gaps are detected at the Java source level by " +
               "StrutsActionToController.";
    }

    @Override
    public TreeVisitor<?, ExecutionContext> getVisitor() {
        return new XmlIsoVisitor<ExecutionContext>() {

            @Override
            public Xml.Document visitDocument(Xml.Document document, ExecutionContext ctx) {
                String path = document.getSourcePath().toString();
                if (!path.endsWith("struts-config.xml") && !path.endsWith("struts-config-validation.xml")) {
                    // Not a Struts config file — skip entirely so we don't produce
                    // false-positive gap entries for <action> elements in other XML files
                    // (e.g., Spring Security config, web.xml, etc.).
                    return document;
                }
                return super.visitDocument(document, ctx);
            }

            @Override
            public Xml.Tag visitTag(Xml.Tag tag, ExecutionContext ctx) {
                tag = super.visitTag(tag, ctx);

                if (!"action".equals(tag.getName())) {
                    return tag;
                }

                String actionPath = attr(tag, "path").orElse("");
                String actionType = attr(tag, "type").orElse("(unknown)");
                String sourcePath = getCursor().firstEnclosingOrThrow(Xml.Document.class)
                        .getSourcePath().toString();

                // Check for computed forwards inside this <action> element
                boolean hasComputedForward = tag.getContent() != null && tag.getContent().stream()
                        .filter(c -> c instanceof Xml.Tag)
                        .map(c -> (Xml.Tag) c)
                        .filter(child -> "forward".equals(child.getName()))
                        .anyMatch(fwd -> {
                            String fwdPath = attr(fwd, "path").orElse("");
                            // Computed forward: contains EL expression or method call patterns
                            return fwdPath.contains("${") || fwdPath.contains("#{")
                                    || fwdPath.contains("(") || fwdPath.contains("+");
                        });

                if (hasComputedForward) {
                    gapTable.insertRow(ctx, new StrutsGapTable.Row(
                            sourcePath,
                            actionType,
                            "Action '" + actionPath + "' has computed forward paths that cannot be " +
                            "deterministically converted to @RequestMapping.",
                            "<action path=\"" + actionPath + "\" type=\"" + actionType + "\">",
                            "Manually inspect forward conditions and create separate @RequestMapping methods."
                    ));
                }

                return tag;
            }

            private Optional<String> attr(Xml.Tag tag, String name) {
                return tag.getAttributes().stream()
                        .filter(a -> name.equals(a.getKeyAsString()))
                        .map(Xml.Attribute::getValueAsString)
                        .findFirst();
            }
        };
    }
}
