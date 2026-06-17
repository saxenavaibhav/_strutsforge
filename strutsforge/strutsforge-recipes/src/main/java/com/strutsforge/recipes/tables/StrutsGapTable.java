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
package com.strutsforge.recipes.tables;

import com.fasterxml.jackson.annotation.JsonIgnoreType;
import lombok.Value;
import org.openrewrite.Column;
import org.openrewrite.DataTable;
import org.openrewrite.Recipe;

@JsonIgnoreType
public class StrutsGapTable extends DataTable<StrutsGapTable.Row> {

    public StrutsGapTable(Recipe recipe) {
        super(recipe, "Struts Migration Gaps",
                "Ambiguous or unsupported Struts patterns left untransformed (prefer-gap-over-guess).");
    }

    @Value
    public static class Row {
        @Column(displayName = "Source file",
                description = "Path to the source file containing the gap.")
        String sourceFile;

        @Column(displayName = "Artifact ID",
                description = "The artifact identifier (class name) for this file.")
        String artifactId;

        @Column(displayName = "Issue",
                description = "Description of why the file could not be automatically transformed.")
        String issue;

        @Column(displayName = "Struts snippet",
                description = "The Struts code pattern that could not be converted.")
        String strutsSnippet;

        @Column(displayName = "Suggested target",
                description = "Suggested Spring MVC equivalent or manual steps.")
        String suggestedTarget;
    }
}
