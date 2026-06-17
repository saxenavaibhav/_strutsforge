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

import org.junit.jupiter.api.Test;
import org.openrewrite.DocumentExample;
import org.openrewrite.java.JavaParser;
import org.openrewrite.test.RecipeSpec;
import org.openrewrite.test.RewriteTest;
import org.openrewrite.test.TypeValidation;

import static org.openrewrite.java.Assertions.java;

class MessageResourcesToSourceTest implements RewriteTest {

    @Override
    public void defaults(RecipeSpec spec) {
        spec.recipe(new MessageResourcesToSource())
                .parser(JavaParser.fromJavaVersion()
                        .classpath("spring-context", "spring-beans"))
                .typeValidationOptions(TypeValidation.none());
    }

    /**
     * Test 1 — getMessage(locale, key) → messageSource.getMessage(key, null, locale).
     * An @Autowired MessageSource field is injected; MessageResources local variable is preserved.
     */
    @DocumentExample
    @Test
    void replacesGetMessageTwoArg() {
        rewriteRun(
                java(
                        """
                        package com.example.web;
                        import org.apache.struts.util.MessageResources;
                        import java.util.Locale;
                        public class WelcomeAction {
                            public String getMsg(Locale locale) {
                                MessageResources resources = MessageResources.getMessageResources("AppResources");
                                return resources.getMessage(locale, "welcome.message");
                            }
                        }
                        """,
                        """
                        package com.example.web;
                        import org.apache.struts.util.MessageResources;
                        import org.springframework.beans.factory.annotation.Autowired;
                        import org.springframework.context.MessageSource;

                        import java.util.Locale;

                        public class WelcomeAction {
                            @Autowired
                            private MessageSource messageSource;
                            public String getMsg(Locale locale) {
                                MessageResources resources = MessageResources.getMessageResources("AppResources");
                                return messageSource.getMessage("welcome.message", (Object[]) null, locale);
                            }
                        }
                        """
                )
        );
    }

    /**
     * Test 2 — idempotency: class without MessageResources import is not modified.
     */
    @Test
    void noChangeWhenNoMessageResourcesImport() {
        rewriteRun(
                java(
                        """
                        package com.example.web;
                        import java.util.Locale;
                        public class OtherClass {
                            public String getMsg(Locale locale) {
                                return "hello";
                            }
                        }
                        """
                        // No "after" — file must remain unchanged
                )
        );
    }
}
