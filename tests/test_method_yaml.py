"""YAML recipes retain configuration semantics and editable comments when copied."""

import json
from pathlib import Path

import pytest

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.method import load_method, prepare_method
from robouse_rsi.methods import catalog


@pytest.mark.parametrize("method", [item.name for item in catalog.available()])
def test_yaml_recipe_and_external_json_produce_the_same_run(method, tmp_path):
    source = catalog.describe(method).settings_path
    assert {path.name for path in source.parent.glob("*.yaml")} == {
        "settings.yaml",
        "runtime.yaml",
        "components.yaml",
    }
    # A resolved recipe keeps declaration-relative paths when saved elsewhere.
    external = tmp_path / "external.json"
    external.write_text(json.dumps(load_method(source)))
    assert prepare_method(source) == prepare_method(external)


def test_component_file_errors_identify_the_missing_or_duplicated_definition(tmp_path):
    settings = tmp_path / "settings.yaml"
    settings.write_text(
        "schema_version: 3\ncomponents_file: components.yaml\ncomponents: {policy: {}}\n"
    )
    with pytest.raises(FileNotFoundError, match="components.yaml"):
        load_method(settings)
    (tmp_path / "components.yaml").write_text("components: {policy: {}}\n")
    with pytest.raises(ValueError, match="both settings and components.yaml.*policy"):
        load_method(settings)


def test_yaml_child_can_remove_json_parent_values_without_losing_false_or_lists(tmp_path):
    (tmp_path / "parent.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "components": {
                    "workflow": {
                        "factory": "example:Workflow",
                        "settings": {"enabled": True, "roles": ["a", "b"]},
                    },
                    "learning": {"factory": "example:Learning"},
                },
            }
        )
    )
    child = tmp_path / "child.yaml"
    child.write_text("""extends: parent.json
components:
  workflow:
    settings:
      enabled: false   # This is a switch, not a missing value.
      roles: [reviewer]
  learning: null       # Remove the inherited component.
""")
    recipe = load_method(child)
    assert "learning" not in recipe["components"]
    assert recipe["components"]["workflow"]["settings"] == {"enabled": False, "roles": ["reviewer"]}


def test_copy_retains_yaml_comments_and_rebinds_multiline_metadata(tmp_path):
    source = catalog.create("seed", root=tmp_path)
    settings = source / "settings.yaml"
    settings.write_text(
        settings.read_text().replace("runner:", "runner:  # Keep deployment separate.")
    )
    runtime = source / "runtime.yaml"
    runtime.write_text(
        runtime.read_text() + "# Keep my service notes.\nexperiment: {method: seed}\n"
    )
    settings.write_text(
        settings.read_text().replace('title: "seed"', "title: |\n    Temporary name")
    )
    copied = catalog.create("copy", source="seed", root=tmp_path)
    assert "# Keep deployment separate." in (copied / "settings.yaml").read_text()
    assert "# Keep my service notes." in (copied / "runtime.yaml").read_text()
    assert {p.name for p in copied.glob("*.yaml")} == {
        "settings.yaml",
        "runtime.yaml",
        "components.yaml",
    }
    assert load_mapping(copied / "runtime.yaml")["experiment"]["method"] == "copy"
    assert load_mapping(copied / "settings.yaml")["method"]["title"] == "copy"
    assert "description" in load_mapping(copied / "settings.yaml")["method"]
    assert "robouse_rsi.methods.copy.campaign:prepare" in (copied / "components.yaml").read_text()
    assert not list(copied.glob("*.json"))


@pytest.mark.parametrize("suffix", [".yaml", ".yml", ".json"])
def test_catalog_reads_one_configuration_format_and_rejects_ambiguous_copies(tmp_path, suffix):
    directory = tmp_path / "local"
    directory.mkdir()
    # JSON is also valid YAML; the non-JSON syntax is exercised in the other cases above.
    (directory / f"method{suffix}").write_text(
        json.dumps({"title": "Local", "description": "Fixture"})
    )
    (directory / f"settings{suffix}").write_text('{"schema_version": 1}')
    assert catalog.available(root=tmp_path)[0].settings_path.suffix == suffix
    duplicate = ".yaml" if suffix == ".json" else ".json"
    (directory / f"settings{duplicate}").write_text('{"schema_version": 1}')
    with pytest.raises(ValueError, match="Keep only one"):
        catalog.describe("local", root=tmp_path)


def test_all_yaml_method_resources_are_included_in_package_data():
    tomllib = pytest.importorskip("tomllib")

    root = Path(__file__).resolve().parents[1]
    config = tomllib.loads((root / "pyproject.toml").read_text())
    patterns = config["tool"]["setuptools"]["package-data"]["robouse_rsi"]
    packaged = {path for pattern in patterns for path in (root / "robouse_rsi").glob(pattern)}
    assert set(catalog.METHODS_ROOT.rglob("*.yaml")) <= packaged
    assert set((root / "robouse_rsi/config/presets").rglob("*.yaml")) <= packaged
    assert not list(catalog.METHODS_ROOT.rglob("*.json"))


@pytest.mark.parametrize("suffix", [".yaml", ".yml", ".json"])
def test_inline_metadata_is_discoverable_in_all_supported_formats(tmp_path, suffix):
    directory = tmp_path / "local"
    directory.mkdir()
    (directory / f"settings{suffix}").write_text(
        json.dumps(
            {"schema_version": 3, "method": {"title": "Local", "description": "A custom method"}}
        )
    )
    assert catalog.available(root=tmp_path) == (catalog.describe("local", root=tmp_path),)


def test_copy_preserves_packaged_parent_and_sibling_method_references(tmp_path):
    seed = catalog.create("seed", source="robo_icl", root=tmp_path)
    settings = seed / "settings.yaml"
    settings.write_text("extends: robouse_rsi/methods/template.yaml\n" + settings.read_text())
    readme = seed / "README.md"
    readme.write_text("methods/seed_extra/prompts/controller.md")
    (seed / "local.py").write_text("from robouse_rsi.methods.seed import memory\n")
    copy = catalog.create("variant", source="seed", root=tmp_path)
    assert catalog.describe("variant", root=tmp_path).directory == copy
    assert load_mapping(copy / "settings.yaml")["extends"] == "robouse_rsi/methods/template.yaml"
    assert (copy / "README.md").read_text() == readme.read_text()
    assert (copy / "local.py").read_text() == "from robouse_rsi.methods.variant import memory\n"
