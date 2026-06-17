from pathlib import Path
import pytest
from strutsforge.engine.recipes import get_recipe_jar_path


def test_get_recipe_jar_path_excludes_sources_and_javadoc(tmp_path):
    libs = tmp_path / "build" / "libs"
    libs.mkdir(parents=True)
    main_jar = libs / "strutsforge-recipes-0.1.0-SNAPSHOT.jar"
    sources_jar = libs / "strutsforge-recipes-0.1.0-SNAPSHOT-sources.jar"
    javadoc_jar = libs / "strutsforge-recipes-0.1.0-SNAPSHOT-javadoc.jar"
    main_jar.touch()
    sources_jar.touch()
    javadoc_jar.touch()
    # Make sources newer (the bug: sources would have been selected by mtime)
    import time; time.sleep(0.01)
    sources_jar.touch()
    result = get_recipe_jar_path(tmp_path)
    assert result == main_jar


def test_get_recipe_jar_path_returns_none_when_only_sources_present(tmp_path):
    libs = tmp_path / "build" / "libs"
    libs.mkdir(parents=True)
    (libs / "strutsforge-recipes-0.1.0-SNAPSHOT-sources.jar").touch()
    assert get_recipe_jar_path(tmp_path) is None


def test_get_recipe_jar_path_returns_none_when_no_jar(tmp_path):
    (tmp_path / "build" / "libs").mkdir(parents=True)
    assert get_recipe_jar_path(tmp_path) is None
