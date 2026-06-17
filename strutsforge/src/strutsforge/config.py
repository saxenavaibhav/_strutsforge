# Pinned toolchain versions — determinism contract (architecture.md §7)
# Update these ONLY with explicit intent to change the deterministic baseline.
REWRITE_MAVEN_PLUGIN_VERSION: str = "6.23.0"
STRUTSFORGE_RECIPES_GROUP_ID: str = "com.strutsforge"
STRUTSFORGE_RECIPES_ARTIFACT_ID: str = "strutsforge-recipes"
STRUTSFORGE_RECIPES_VERSION: str = "0.1.0-SNAPSHOT"
MASTER_RECIPE: str = "com.strutsforge.MigrateStruts1ToSpringBoot4"
SPRING_BOOT_VERSION: str = "4.0.0"
TOMCAT_VERSION: str = "11.0.x"
JAKARTA_JSTL_VERSION: str = "3.0.1"
JAVA_VERSION: str = "21"
MAVEN_COMPILE_TIMEOUT_SECONDS: int = 300
REWRITE_RUN_TIMEOUT_SECONDS: int = 600
SMOKE_ENDPOINT_PATH: str = "/_strutsforge/health"
APP_BOOT_PORT: int = 8080
APP_BOOT_TIMEOUT_SECONDS: int = 60
APP_BOOT_POLL_INTERVAL: float = 2.0
MAVEN_BOOT_TIMEOUT_SECONDS: int = 120

# ── T3 Characterization ──────────────────────────────────────────────────────
T3_FIXTURE_DIR_NAME: str = ".strutsforge/fixtures"   # relative to output project root
T3_TEST_CLASS_NAME: str = "CharacterizationTest"
T3_TEST_PACKAGE_SUFFIX: str = "verify"               # appended to app package for test placement
MAVEN_TEST_TIMEOUT_SECONDS: int = 300                # wall-clock timeout for mvn test run
